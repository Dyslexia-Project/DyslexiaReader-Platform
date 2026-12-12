"""Dyslexia-aware EN/RO contextual post-processor.

This module turns literal HTR line predictions into a clean reconstructed text with
per-word provenance annotations (``ReconstructedWordSpan``). It is intentionally
conservative: it abstains rather than overcorrect, honours Unicode NFC equivalence,
and never claims a correction it cannot justify with a cheap, bounded edit.

Design references:
- docs/design/dyslexic-handwriting-taxonomy.md (categories TX-01..TX-12)
- docs/design/reconstruction-feedback.md (span/offset contract, safe abstention)
- docs/contracts/document-extract-v1.schema.json (wire ``correctionKind`` enum)

The ``correctionKind`` enum is closed: NONE, MIRROR_REVERSAL, TRANSPOSITION,
PHONETIC_SPELLING, DIACRITIC_RESTORATION, LOW_CONFIDENCE.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache, lru_cache
from importlib import resources

from app.schemas import CorrectionKind, DocumentLanguage, ReconstructedWordSpan
from ml_core.models.base import LinePrediction

# --------------------------------------------------------------------------------------
# Confusion-matrix weights (PROJECT HYPOTHESIS weights, not calibrated frequencies).
# Lower cost => more plausible dyslexia-related edit.
# --------------------------------------------------------------------------------------

_COST_MIRROR = 0.35
_COST_TRANSPOSITION = 0.40
_COST_DIACRITIC = 0.20
_COST_PHONETIC = 0.30
_COST_DEFAULT_SUB = 1.0
_COST_INDEL = 1.0

# Symmetric mirror/orientation reversal pairs (TX-02 style): b<->d, p<->q, u<->n, m<->w.
_MIRROR_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset(pair) for pair in (("b", "d"), ("p", "q"), ("u", "n"), ("m", "w"))
)

# Romanian diacritic restoration: ASCII base letter -> accented letter(s) (TX-08).
_DIACRITIC_MAP: dict[str, tuple[str, ...]] = {
    "a": ("ă", "â"),
    "i": ("î",),
    "s": ("ș",),
    "t": ("ț",),
}

# Phonetic multi-character substitution rules (TX-07), bidirectional (left<->right).
# Each tuple is (observed_fragment, candidate_fragment).
_PHONETIC_RULES: tuple[tuple[str, str], ...] = (
    ("ph", "f"),
    ("f", "ph"),
    ("ck", "k"),
    ("k", "ck"),
    ("gh", "f"),
    ("f", "gh"),
    ("ee", "ea"),
    ("ea", "ee"),
    ("ie", "e"),
    ("e", "ie"),
    ("sh", "ș"),
    ("ș", "sh"),
    ("tz", "ț"),
    ("ț", "tz"),
)

_KEEP_CONFIDENCE = 0.70  # token already valid & >= this stays untouched (also low-conf cut)
_MERGED_WORD_MAX_RANK = 500
_MERGED_WORD_MAX_SCORE = 18.0
_MERGED_WORD_MIN_MARGIN = math.log(5.0)
_CAPITALIZED_SPLIT_STARTS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "but",
        "can",
        "do",
        "for",
        "he",
        "i",
        "if",
        "in",
        "is",
        "it",
        "my",
        "no",
        "of",
        "on",
        "or",
        "she",
        "so",
        "the",
        "they",
        "this",
        "to",
        "we",
        "what",
        "when",
        "where",
        "who",
        "will",
        "would",
        "you",
    }
)

# Confidence floors reported for an accepted correction, by kind.
_CORRECTION_CONFIDENCE: dict[str, float] = {
    "MIRROR_REVERSAL": 0.80,
    "TRANSPOSITION": 0.82,
    "DIACRITIC_RESTORATION": 0.85,
    "PHONETIC_SPELLING": 0.78,
}

# Maximum weighted edit distance a candidate may cost to be accepted as a correction.
_MAX_CANDIDATE_COST = 0.95

_WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(slots=True)
class PostProcessResult:
    """Outcome of post-processing one or more HTR line predictions."""

    raw_text: str
    reconstructed_text: str
    word_spans: list[ReconstructedWordSpan] = field(default_factory=list)
    overall_confidence: float = 0.0


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


@lru_cache(maxsize=8)
def _load_lexicon(resource_name: str) -> dict[str, int]:
    """Load a frequency-ranked lexicon resource into {nfc_lowercased_word: rank}."""
    lexicon: dict[str, int] = {}
    data = (
        resources.files("ml_core.lexicons").joinpath(resource_name).read_text(encoding="utf-8")
    )
    for line in data.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t") if "\t" in line else line.split()
        word = _nfc(parts[0]).lower()
        try:
            rank = int(parts[1]) if len(parts) > 1 else len(lexicon) + 1
        except ValueError:
            rank = len(lexicon) + 1
        # Keep the best (lowest) rank seen for a word.
        if word not in lexicon or rank < lexicon[word]:
            lexicon[word] = rank
    return lexicon


def _lexicon_for(language: DocumentLanguage) -> dict[str, int]:
    if language == "ro-RO":
        return _load_lexicon("ro_core.txt")
    if language == "bilingual-en-ro":
        merged = dict(_load_lexicon("en_core.txt"))
        for word, rank in _load_lexicon("ro_core.txt").items():
            if word not in merged or rank < merged[word]:
                merged[word] = rank
        return merged
    return _load_lexicon("en_core.txt")


def _weighted_distance(a: str, b: str) -> float:
    """Confusion-weighted Damerau-Levenshtein distance between two lowercased words.

    Substitution cost is reduced for mirror-reversal pairs (``b/d``, ``p/q``, ``u/n``,
    ``m/w``). Adjacent transposition uses its own dedicated cost. Diacritic-only
    substitutions (ASCII base letter -> Romanian accented form) and single-rule phonetic
    bridges are priced by the caller via :func:`_candidate_cost`; this routine prices the
    generic shape of the edit.
    """
    la, lb = len(a), len(b)
    if la == 0:
        return lb * _COST_INDEL
    if lb == 0:
        return la * _COST_INDEL

    # prev2 = row i-2, prev = row i-1, cur = row i (for Damerau transposition lookback).
    prev2 = [0.0] * (lb + 1)
    prev = [j * _COST_INDEL for j in range(lb + 1)]
    cur = [0.0] * (lb + 1)

    for i in range(1, la + 1):
        cur[0] = i * _COST_INDEL
        for j in range(1, lb + 1):
            if a[i - 1] == b[j - 1]:
                sub_cost = 0.0
            elif frozenset((a[i - 1], b[j - 1])) in _MIRROR_PAIRS:
                sub_cost = _COST_MIRROR
            elif _is_diacritic_sub(a[i - 1], b[j - 1]):
                sub_cost = _COST_DIACRITIC
            else:
                sub_cost = _COST_DEFAULT_SUB
            best = min(
                prev[j] + _COST_INDEL,          # deletion
                cur[j - 1] + _COST_INDEL,        # insertion
                prev[j - 1] + sub_cost,          # substitution / match
            )
            if (
                i > 1
                and j > 1
                and a[i - 1] == b[j - 2]
                and a[i - 2] == b[j - 1]
            ):
                best = min(best, prev2[j - 2] + _COST_TRANSPOSITION)
            cur[j] = best
        prev2, prev, cur = prev, cur, prev2
    return prev[lb]


def _is_diacritic_sub(x: str, y: str) -> bool:
    """True if y is an accented Romanian form of ASCII base letter x (or vice versa)."""
    return y in _DIACRITIC_MAP.get(x, ()) or x in _DIACRITIC_MAP.get(y, ())


def _candidate_cost(observed: str, candidate: str) -> float:
    """Price observed -> candidate, preferring the cheapest explanation.

    A single phonetic rule (e.g. ``ph<->f``, ``ee<->ea``) that bridges the two forms is
    priced at :data:`_COST_PHONETIC`, which can beat the generic weighted distance for
    multi-character spellings. Otherwise fall back to the weighted Damerau-Levenshtein.
    """
    distance = _weighted_distance(observed, candidate)
    if _phonetic_bridges(observed, candidate):
        return min(distance, _COST_PHONETIC)
    return distance


def _classify_edit(observed: str, candidate: str) -> CorrectionKind:
    """Pick the most specific correctionKind that explains observed -> candidate.

    Preference order follows the taxonomy: encoding-equivalent changes are never a
    correction (handled before this is called); otherwise prefer a single mechanism.
    """
    obs = observed.lower()
    cand = candidate.lower()

    # Diacritic restoration: same string once diacritics are stripped (TX-08).
    if obs != cand and _strip_diacritics(obs) == _strip_diacritics(cand):
        return "DIACRITIC_RESTORATION"

    # Adjacent transposition: exactly one neighbouring swap (TX-03).
    if _is_single_transposition(obs, cand):
        return "TRANSPOSITION"

    # Mirror reversal: equal length, differences only within mirror pairs (TX-02).
    if len(obs) == len(cand):
        diffs = [(x, y) for x, y in zip(obs, cand, strict=False) if x != y]
        if diffs and all(frozenset((x, y)) in _MIRROR_PAIRS for x, y in diffs):
            return "MIRROR_REVERSAL"

    # Phonetic spelling: a single known phonetic rule bridges the two forms (TX-07).
    if _phonetic_bridges(obs, cand):
        return "PHONETIC_SPELLING"

    # Fall back to phonetic as the generic "spelling candidate" label when nothing
    # more specific applied but the forms are close; callers only reach here for an
    # accepted low-cost candidate.
    return "PHONETIC_SPELLING"


_DIACRITIC_STRIP = str.maketrans(
    {
        "ă": "a",
        "â": "a",
        "î": "i",
        "ș": "s",
        "ț": "t",
        "Ă": "A",
        "Â": "A",
        "Î": "I",
        "Ș": "S",
        "Ț": "T",
    }
)


def _strip_diacritics(text: str) -> str:
    return text.translate(_DIACRITIC_STRIP)


def _is_single_transposition(a: str, b: str) -> bool:
    if len(a) != len(b) or a == b:
        return False
    diff = [k for k in range(len(a)) if a[k] != b[k]]
    if len(diff) != 2:
        return False
    i, j = diff
    return j == i + 1 and a[i] == b[j] and a[j] == b[i]


def _phonetic_bridges(observed: str, candidate: str) -> bool:
    """True if applying exactly one phonetic rule to observed can produce candidate."""
    for src, dst in _PHONETIC_RULES:
        start = 0
        while (idx := observed.find(src, start)) != -1:
            transformed = observed[:idx] + dst + observed[idx + len(src) :]
            if transformed == candidate:
                return True
            start = idx + 1
    return False


def _is_mixed_case(token: str) -> bool:
    """True for camelCase / studly-case tokens (an uppercase letter after position 0).

    ``iPhone``, ``eBay``, ``macOS`` match; plain lowercase, ALL-CAPS, and TitleCase
    (capital only at position 0) do not.
    """
    return any(ch.isupper() for ch in token[1:])


class DyslexiaPostProcessor:
    """Conservative EN/RO contextual reconstruction over HTR line predictions."""

    def __init__(self, low_confidence_threshold: float = _KEEP_CONFIDENCE) -> None:
        self._low_confidence_threshold = low_confidence_threshold

    # -- public API ---------------------------------------------------------------

    def process_lines(
        self,
        predictions: list[LinePrediction],
        language: DocumentLanguage = "en-US",
    ) -> PostProcessResult:
        lexicon = _lexicon_for(language)

        raw_parts: list[str] = []
        recon_parts: list[str] = []
        spans: list[ReconstructedWordSpan] = []
        confidences: list[float] = []
        cursor = 0  # running offset in the (joined) reconstructed text

        for line_idx, line in enumerate(predictions):
            if line_idx > 0:
                # Newline separates lines in both raw and reconstructed text.
                raw_parts.append("\n")
                recon_parts.append("\n")
                cursor += 1

            tokens = self._tokens_for_line(line)
            line_raw_segments: list[str] = []
            line_recon_segments: list[str] = []

            for literal, confidence, leading_ws in tokens:
                # Emit leading whitespace/punctuation verbatim, including before the first
                # token (e.g. an opening quote in `"Ifyou,"`), so nothing is dropped.
                sep = leading_ws
                if sep:
                    line_raw_segments.append(sep)
                    line_recon_segments.append(sep)
                    cursor += len(sep)

                reconstructed, span = self._process_token(
                    literal, confidence, lexicon, language, cursor
                )
                line_raw_segments.append(literal)
                line_recon_segments.append(reconstructed)
                cursor += len(reconstructed)
                confidences.append(confidence)
                if span is not None:
                    spans.append(span)

            raw_parts.append("".join(line_raw_segments))
            recon_parts.append("".join(line_recon_segments))

        reconstructed_text = "".join(recon_parts)
        raw_text = "".join(raw_parts)
        overall = sum(confidences) / len(confidences) if confidences else 0.0

        # Hard invariant guarantee: every span must be an exact substring slice.
        # Use an explicit check (not `assert`) so `python -O` cannot strip it.
        for span in spans:
            if reconstructed_text[span.start : span.end] != span.reconstructedText:
                raise RuntimeError(
                    f"span offset invariant violated at [{span.start}:{span.end}]"
                )

        return PostProcessResult(
            raw_text=raw_text,
            reconstructed_text=reconstructed_text,
            word_spans=spans,
            overall_confidence=round(overall, 4),
        )

    # -- internals ------------------------------------------------------------------

    def _tokens_for_line(
        self, line: LinePrediction
    ) -> list[tuple[str, float, str]]:
        """Return (literal_token, confidence, leading_whitespace) tuples for a line.

        The full line is normalized to NFC *before* tokenization so separately tokenized
        combining marks (e.g. ``s`` + ``\\u0326`` + ``coala`` + ``\\u0306``) compose into
        clean NFC words (``școală``) without duplication. When the recognizer supplied
        per-token confidences, each resulting word takes the lowest confidence among the
        raw tokens that overlap it; otherwise the shared line confidence is used.
        """
        text = _nfc(line.text)
        if line.tokens:
            return self._split_with_token_confidence(text, line)
        return self._split_preserving(text, line.confidence)

    @staticmethod
    def _split_preserving(text: str, confidence: float) -> list[tuple[str, float, str]]:
        """Split text into word tokens, capturing the whitespace that precedes each.

        Non-word runs (punctuation + spaces) are attached as the *leading_ws* of the
        following word token, and any trailing non-word run is appended as a final
        pseudo-token with no word content so it is emitted verbatim.
        """
        result: list[tuple[str, float, str]] = []
        pending_ws = ""
        last_end = 0
        for match in _WORD_RE.finditer(text):
            gap = text[last_end : match.start()]
            pending_ws += gap
            result.append((match.group(), confidence, pending_ws))
            pending_ws = ""
            last_end = match.end()
        trailing = text[last_end:]
        if trailing:
            # Emit trailing punctuation/space as a verbatim token (never corrected).
            result.append((trailing, 1.0, ""))
        return result

    @staticmethod
    def _split_with_token_confidence(
        text: str, line: LinePrediction
    ) -> list[tuple[str, float, str]]:
        """Tokenize the NFC line, mapping each word to the recognizer token confidences.

        Confidences are assigned by scanning the raw tokens in order against the NFC line:
        a word receives the minimum confidence of the raw tokens whose spans overlap it.
        Falls back to the line confidence for words no raw token covers (e.g. after NFC
        merged combining marks into a neighbouring letter).
        """
        # Character-level confidence profile over the NFC text.
        char_conf: list[float | None] = [None] * len(text)
        search_from = 0
        for tok in line.tokens:
            literal = _nfc(tok.text)
            if not literal:
                continue
            pos = text.find(literal, search_from)
            if pos == -1:
                # Try from the start in case ordering drifted; otherwise skip this token.
                pos = text.find(literal)
                if pos == -1:
                    continue
            for offset in range(pos, pos + len(literal)):
                existing = char_conf[offset]
                char_conf[offset] = (
                    tok.confidence if existing is None else min(existing, tok.confidence)
                )
            search_from = pos + len(literal)

        result: list[tuple[str, float, str]] = []
        pending_ws = ""
        last_end = 0
        for match in _WORD_RE.finditer(text):
            gap = text[last_end : match.start()]
            pending_ws += gap
            covered = [
                char_conf[i]
                for i in range(match.start(), match.end())
                if char_conf[i] is not None
            ]
            confidence = min(covered) if covered else line.confidence
            result.append((match.group(), confidence, pending_ws))
            pending_ws = ""
            last_end = match.end()
        trailing = text[last_end:]
        if trailing:
            result.append((trailing, 1.0, ""))
        return result

    def _process_token(
        self,
        literal: str,
        confidence: float,
        lexicon: dict[str, int],
        language: DocumentLanguage,
        start: int,
    ) -> tuple[str, ReconstructedWordSpan | None]:
        """Decide the reconstructed form of a single token and its optional span.

        Returns (reconstructed_text, span_or_None). The span, when present, is already
        positioned against the final reconstructed text via ``start``.
        """
        literal = _nfc(literal)

        # Pure punctuation / whitespace token: emit verbatim, no annotation.
        if not _WORD_RE.fullmatch(literal):
            return literal, None

        normalized = literal.lower()
        in_vocab = normalized in lexicon

        # Already a valid word with adequate confidence: keep unchanged (TX-10 safe,
        # ambiguous words like RO "fata" are left alone without disambiguating context).
        if in_vocab and confidence >= self._low_confidence_threshold:
            return literal, None

        # Low confidence: try a safe correction; if none clears the margin, abstain.
        candidate, kind, cand_conf = self._best_candidate(
            literal, normalized, in_vocab, lexicon, language
        )

        if candidate is None and not in_vocab:
            split_words = self._maybe_split(literal, normalized, confidence, lexicon, language)
            if split_words is not None:
                reconstructed = self._match_split_case(literal, split_words)
                span = ReconstructedWordSpan(
                    start=start,
                    end=start + len(reconstructed),
                    literalText=literal,
                    reconstructedText=reconstructed,
                    confidence=_CORRECTION_CONFIDENCE["PHONETIC_SPELLING"],
                    correctionKind="PHONETIC_SPELLING",
                )
                return reconstructed, span

        if candidate is not None and kind is not None:
            reconstructed = self._match_case(literal, candidate)
            span = ReconstructedWordSpan(
                start=start,
                end=start + len(reconstructed),
                literalText=literal,
                reconstructedText=reconstructed,
                confidence=round(cand_conf, 4),
                correctionKind=kind,
            )
            return reconstructed, span

        if in_vocab:
            # Valid word but low confidence and no better candidate: keep as-is, no flag.
            return literal, None

        # Not in vocabulary and no safe candidate: preserve literal, flag LOW_CONFIDENCE.
        span = ReconstructedWordSpan(
            start=start,
            end=start + len(literal),
            literalText=literal,
            reconstructedText=literal,
            confidence=round(min(confidence, self._low_confidence_threshold), 4),
            correctionKind="LOW_CONFIDENCE",
        )
        return literal, span

    def _maybe_split(
        self,
        literal: str,
        normalized: str,
        confidence: float,
        lexicon: dict[str, int],
        language: DocumentLanguage,
    ) -> tuple[str, ...] | None:
        """Decide whether a merged out-of-vocabulary token may be split, applying guards.

        Guards (findings P1 #6):
        - Never split mixed-case / camelCase tokens (e.g. ``iPhone``).
        - Never split a TitleCase proper noun (e.g. ``Thisbe``) unless the first piece is a
          high-frequency function word (``If`` in ``Ifyou``) and the second piece is also a
          common word of at least three characters, and the split is exactly two words.
        - Do not split a high-confidence token (``conf >= 0.92``) unless it is a clear
          lowercase merged-word pair whose whole form is absent from the lexicon and which
          is neither camelCase nor a proper noun.
        """
        # Mixed-case / camelCase (an internal capital, or a lowercase start with a later
        # capital like "iPhone"): never a clean merged-word pair.
        if _is_mixed_case(literal):
            return None

        split_words = self._split_merged_word(normalized, lexicon, language)
        if split_words is None:
            return None

        is_titlecase = literal[:1].isupper() and literal[1:].islower()
        if is_titlecase:
            if (
                len(split_words) != 2
                or split_words[0] not in _CAPITALIZED_SPLIT_STARTS
                or len(split_words[1]) < 3
                or lexicon.get(split_words[1], _MERGED_WORD_MAX_RANK + 1)
                > _MERGED_WORD_MAX_RANK
            ):
                return None

        # High-confidence tokens: only split a clear lowercase two-word merge.
        if confidence >= 0.92:
            if (
                not literal.islower()
                or len(split_words) != 2
                or normalized in lexicon
            ):
                return None

        return split_words

    @staticmethod
    def _split_merged_word(
        normalized: str,
        lexicon: dict[str, int],
        language: DocumentLanguage,
    ) -> tuple[str, ...] | None:
        """Split a merged English token only when common-word evidence is decisive."""
        if (
            len(normalized) < 5
            or language == "ro-RO"
            or normalized in lexicon
        ):
            return None

        @cache
        def best_paths(start: int, words_left: int) -> tuple[tuple[float, tuple[str, ...]], ...]:
            if words_left == 0:
                return ((0.0, ()),) if start == len(normalized) else ()

            paths: list[tuple[float, tuple[str, ...]]] = []
            for end in range(start + 1, len(normalized) + 1):
                word = normalized[start:end]
                rank = lexicon.get(word)
                if rank is None or rank > _MERGED_WORD_MAX_RANK:
                    continue
                if len(word) < 2 and word not in ("a", "i"):
                    continue
                for tail_score, tail_words in best_paths(end, words_left - 1):
                    paths.append((math.log(rank) + tail_score, (word, *tail_words)))
            return tuple(sorted(paths, key=lambda path: path[0])[:2])

        candidates: list[tuple[float, tuple[str, ...]]] = []
        boundary_penalty = math.log(10.0)
        for word_count in (2, 3):
            for score, words in best_paths(0, word_count):
                if word_count == 3 and lexicon[words[0]] > 100:
                    continue
                candidates.append((score + boundary_penalty * (word_count - 1), words))
        candidates.sort(key=lambda candidate: candidate[0])
        if not candidates or candidates[0][0] > _MERGED_WORD_MAX_SCORE:
            return None
        if (
            len(candidates) > 1
            and candidates[1][0] - candidates[0][0] < _MERGED_WORD_MIN_MARGIN
        ):
            return None
        return candidates[0][1]

    @staticmethod
    def _match_split_case(literal: str, words: tuple[str, ...]) -> str:
        if literal.isupper() and len(literal) > 1:
            return " ".join(word.upper() for word in words)
        if literal[:1].isupper():
            return " ".join(
                (words[0][:1].upper() + words[0][1:], *words[1:])
            )
        return " ".join(words)

    def _best_candidate(
        self,
        literal: str,
        normalized: str,
        in_vocab: bool,
        lexicon: dict[str, int],
        language: DocumentLanguage,
    ) -> tuple[str | None, CorrectionKind | None, float]:
        """Search the lexicon for the cheapest safe reconstruction candidate.

        Returns (candidate_word_or_None, correctionKind_or_None, confidence). The
        candidate is None when the token is already valid or nothing clears the margin.
        """
        if in_vocab:
            # Valid word: never substitute without disambiguating context (abstain).
            return None, None, 0.0

        best_word: str | None = None
        best_cost = _MAX_CANDIDATE_COST
        best_rank = 1 << 30

        for word, rank in lexicon.items():
            if abs(len(word) - len(normalized)) > 2:
                continue
            cost = _candidate_cost(normalized, word)
            if cost > best_cost:
                continue
            if cost < best_cost or (cost == best_cost and rank < best_rank):
                best_cost = cost
                best_word = word
                best_rank = rank

        if best_word is None:
            return None, None, 0.0

        kind = self._pick_kind(normalized, best_word, language)
        if kind is None:
            return None, None, 0.0
        confidence = _CORRECTION_CONFIDENCE.get(kind, 0.75)
        return best_word, kind, confidence

    def _pick_kind(
        self, observed: str, candidate: str, language: DocumentLanguage
    ) -> CorrectionKind | None:
        """Map an accepted observed->candidate pair to a wire correctionKind.

        Diacritic restoration is only valid for Romanian contexts.
        """
        kind = _classify_edit(observed, candidate)
        if kind == "DIACRITIC_RESTORATION" and language in ("en-US", "en-GB"):
            return None
        return kind

    @staticmethod
    def _match_case(literal: str, candidate: str) -> str:
        """Apply the literal token's capitalisation pattern to the candidate word."""
        if literal.isupper() and len(literal) > 1:
            return candidate.upper()
        if literal[:1].isupper():
            return candidate[:1].upper() + candidate[1:]
        return candidate
