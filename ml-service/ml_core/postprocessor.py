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
from typing import TYPE_CHECKING

from app.schemas import CorrectionKind, DocumentLanguage, ReconstructedWordSpan
from ml_core.models.base import LinePrediction

if TYPE_CHECKING:
    from ml_core.contextual_reranker import ContextualReranker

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
_SENTENCE_END_RE = re.compile(r"[.!?…]")


@dataclass(slots=True)
class PostProcessResult:
    """Outcome of post-processing one or more HTR line predictions."""

    raw_text: str
    reconstructed_text: str
    word_spans: list[ReconstructedWordSpan] = field(default_factory=list)
    overall_confidence: float = 0.0


@dataclass(slots=True)
class _SlotDecision:
    """A committed per-token decision produced by the contextual reranker pass.

    ``reconstructed`` is the exact text to emit for the token. ``span_fields`` carries the
    span payload (literalText, reconstructedText, confidence, correctionKind) when the
    token should be annotated, or None when it is kept unchanged without a span.
    """

    literal: str
    reconstructed: str
    span_fields: tuple[str, str, float, CorrectionKind] | None


@dataclass(slots=True)
class _FlatToken:
    """A single word token flattened across the page for context building."""

    line_idx: int
    tok_idx: int
    literal: str
    normalized: str
    confidence: float
    sentence_start: bool


@dataclass(slots=True)
class _SlotMeta:
    """Reranker slot bookkeeping: the token, its vocab status, and its candidate list."""

    token: _FlatToken
    in_vocab: bool
    candidates: list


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
        "ş": "s",
        "ţ": "t",
        "Ă": "A",
        "Â": "A",
        "Î": "I",
        "Ș": "S",
        "Ț": "T",
        "Ş": "S",
        "Ţ": "T",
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
    return not token.isupper() and any(ch.isupper() for ch in token[1:])


class DyslexiaPostProcessor:
    """Conservative EN/RO contextual reconstruction over HTR line predictions."""

    def __init__(
        self,
        low_confidence_threshold: float = _KEEP_CONFIDENCE,
        *,
        reranker: ContextualReranker | None = None,
        oov_margin: float = 0.8,
        realword_margin: float = 2.5,
    ) -> None:
        self._low_confidence_threshold = low_confidence_threshold
        self._reranker = reranker
        self._oov_margin = oov_margin
        self._realword_margin = realword_margin

    # -- public API ---------------------------------------------------------------

    def process_lines(
        self,
        predictions: list[LinePrediction],
        language: DocumentLanguage = "en-US",
    ) -> PostProcessResult:
        """Reconstruct literal predictions into clean text with provenance spans.

        Fast path (no reranker or unloaded): each word is corrected independently via the
        SymSpell-backed rule candidates. The contextual path scores eligible slots in
        batches before committing decisions.
        """
        lexicon = _lexicon_for(language)
        tokenized = [self._tokens_for_line(line) for line in predictions]

        decisions: dict[tuple[int, int], _SlotDecision] = {}
        if self._reranker is not None and self._reranker.is_loaded:
            decisions = self._rerank_page(tokenized, lexicon, language)

        return self._assemble(tokenized, lexicon, language, decisions)

    def _assemble(
        self,
        tokenized: list[list[tuple[str, float, str]]],
        lexicon: dict[str, int],
        language: DocumentLanguage,
        decisions: dict[tuple[int, int], _SlotDecision],
    ) -> PostProcessResult:
        """Emit raw/reconstructed text and spans, applying any precomputed slot decisions."""
        raw_parts: list[str] = []
        recon_parts: list[str] = []
        spans: list[ReconstructedWordSpan] = []
        confidences: list[float] = []
        cursor = 0  # running offset in the (joined) reconstructed text

        for line_idx, tokens in enumerate(tokenized):
            if line_idx > 0:
                # Newline separates lines in both raw and reconstructed text.
                raw_parts.append("\n")
                recon_parts.append("\n")
                cursor += 1

            line_raw_segments: list[str] = []
            line_recon_segments: list[str] = []

            for tok_idx, (literal, confidence, leading_ws) in enumerate(tokens):
                # Emit leading whitespace/punctuation verbatim, including before the first
                # token (e.g. an opening quote in `"Ifyou,"`), so nothing is dropped.
                sep = leading_ws
                if sep:
                    line_raw_segments.append(sep)
                    line_recon_segments.append(sep)
                    cursor += len(sep)

                decision = decisions.get((line_idx, tok_idx))
                if decision is not None:
                    reconstructed, span = self._apply_decision(decision, cursor)
                else:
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

    @staticmethod
    def _apply_decision(
        decision: _SlotDecision, start: int
    ) -> tuple[str, ReconstructedWordSpan | None]:
        """Materialize a committed reranker decision into (text, optional span)."""
        reconstructed = decision.reconstructed
        if decision.span_fields is None:
            return reconstructed, None
        literal_text, recon_text, confidence, kind = decision.span_fields
        span = ReconstructedWordSpan(
            start=start,
            end=start + len(reconstructed),
            literalText=literal_text,
            reconstructedText=recon_text,
            confidence=round(confidence, 4),
            correctionKind=kind,
        )
        return reconstructed, span

    # -- contextual reranker path ---------------------------------------------------

    def _rerank_page(
        self,
        tokenized: list[list[tuple[str, float, str]]],
        lexicon: dict[str, int],
        language: DocumentLanguage,
    ) -> dict[tuple[int, int], _SlotDecision]:
        """Two-pass contextual reconstruction over the whole page.

        Pass 1 collects one :class:`SlotCandidateRequest` per eligible token (OOV tokens,
        or in-vocab tokens with real-word confusable peers that sit in a line with at least
        two other word tokens). Pass 2 scores every slot with a single reranker call and
        commits a decision per token, applying the OOV and real-word acceptance guards.
        """
        from ml_core.contextual_reranker import (  # noqa: PLC0415
            MAX_CONTEXT_WORDS,
            SlotCandidateRequest,
        )

        # Track sentence boundaries across line breaks while keeping the original case.
        flat: list[_FlatToken] = []
        line_word_counts: list[int] = []
        sentence_start = True
        for line_idx, tokens in enumerate(tokenized):
            count = 0
            for tok_idx, (literal, confidence, separator) in enumerate(tokens):
                if _SENTENCE_END_RE.search(separator):
                    sentence_start = True
                literal_nfc = _nfc(literal)
                if not _WORD_RE.fullmatch(literal_nfc):
                    if _SENTENCE_END_RE.search(literal_nfc):
                        sentence_start = True
                    continue
                flat.append(
                    _FlatToken(
                        line_idx=line_idx,
                        tok_idx=tok_idx,
                        literal=literal_nfc,
                        normalized=literal_nfc.lower(),
                        confidence=confidence,
                        sentence_start=sentence_start,
                    )
                )
                sentence_start = False
                count += 1
            line_word_counts.append(count)

        requests: list[SlotCandidateRequest] = []
        slot_meta: dict[int, _SlotMeta] = {}
        for position, token in enumerate(flat):
            in_vocab = token.normalized in lexicon
            candidates = self._slot_candidates(
                token, in_vocab, line_word_counts[token.line_idx], language
            )
            if candidates is None:
                continue
            left = flat[max(0, position - MAX_CONTEXT_WORDS) : position]
            right = flat[position + 1 : position + 1 + MAX_CONTEXT_WORDS]
            slot_id = len(requests)
            requests.append(
                SlotCandidateRequest(
                    slot_id=slot_id,
                    left_context=" ".join(token.literal for token in left),
                    right_context=" ".join(token.literal for token in right),
                    candidates=[token.normalized, *[c.word for c in candidates]],
                )
            )
            slot_meta[slot_id] = _SlotMeta(
                token=token, in_vocab=in_vocab, candidates=candidates
            )

        if not requests:
            return {}

        scores = self._reranker.score_slots(requests)

        decisions: dict[tuple[int, int], _SlotDecision] = {}
        for slot_id, meta in slot_meta.items():
            slot_scores = scores.get(slot_id, {})
            decision = self._commit_slot(meta, slot_scores, lexicon, language)
            if decision is not None:
                decisions[(meta.token.line_idx, meta.token.tok_idx)] = decision
        return decisions

    def _slot_candidates(
        self,
        token: _FlatToken,
        in_vocab: bool,
        line_words: int,
        language: DocumentLanguage,
    ) -> list | None:
        """Return the candidate options for an eligible slot, or None to skip reranking."""
        from ml_core.candidate_generator import (  # noqa: PLC0415
            _real_word_peers,
            generate_candidates,
        )

        if any(ch.isdigit() for ch in token.literal) or _is_mixed_case(token.literal):
            return None

        title_case = token.literal.istitle()
        if not in_vocab:
            # With little context, keep the conservative rule decision for this slot.
            protected_name = title_case and not token.sentence_start
            if line_words < 3 or len(token.literal) <= 2 or protected_name:
                return None
            # OOV token: structural/phonetic candidates, no real-word peers.
            options = generate_candidates(
                token.literal,
                language=language,
                confidence=token.confidence,
                top_k=8,
                max_cost=1.75,
                include_real_word_peers=False,
            )
            return options or None

        # In-vocab real-word replacement is only considered with enough surrounding
        # context: at least two OTHER word tokens on the line (so a standalone "fata"
        # always abstains). Only explicit confusable peers are eligible.
        if line_words < 3 or (title_case and token.confidence >= 0.92):
            return None
        if not _real_word_peers(token.normalized, language):
            return None
        options = generate_candidates(
            token.literal,
            language=language,
            confidence=token.confidence,
            top_k=8,
            max_cost=1.75,
            include_real_word_peers=True,
        )
        peers = [opt for opt in options if opt.is_real_word_peer]
        return peers or None

    def _commit_slot(
        self,
        meta: _SlotMeta,
        slot_scores: dict[str, float],
        lexicon: dict[str, int],
        language: DocumentLanguage,
    ) -> _SlotDecision | None:
        """Decide a token's reconstruction from reranker scores, applying the guards.

        Returns a committed decision, or None to defer to the default per-token path
        (which handles conservative split / LOW_CONFIDENCE / keep-literal fallback).
        """
        token = meta.token
        normalized = token.normalized
        literal_logprob = slot_scores.get(normalized)

        def combined(word: str, edit_cost: float, rank: int) -> float | None:
            logprob = slot_scores.get(word)
            if logprob is None or not math.isfinite(logprob):
                return None
            return logprob - 1.35 * edit_cost - 0.12 * math.log(max(1, rank))

        literal_rank = lexicon.get(normalized, 25000)
        literal_combined = combined(normalized, 0.0, literal_rank)

        # Rank scored candidates (those the reranker actually scored) by combined score.
        scored_candidates = [
            (opt, combined(opt.word, opt.edit_cost, opt.rank))
            for opt in meta.candidates
            if slot_scores.get(opt.word) is not None
        ]
        scored_candidates = [(opt, score) for opt, score in scored_candidates if score is not None]
        scored_candidates.sort(key=lambda item: item[1], reverse=True)

        if meta.in_vocab:
            return self._commit_realword(
                meta, scored_candidates, slot_scores, literal_logprob, literal_combined, language
            )
        return self._commit_oov(
            meta, scored_candidates, literal_combined, lexicon, language
        )

    def _commit_realword(
        self,
        meta: _SlotMeta,
        scored_candidates: list,
        slot_scores: dict[str, float],
        literal_logprob: float | None,
        literal_combined: float | None,
        language: DocumentLanguage,
    ) -> _SlotDecision | None:
        """Real-word replacement guard: only replace on a decisive MLM margin."""
        if not scored_candidates or literal_logprob is None or literal_combined is None:
            return None
        best, best_combined = scored_candidates[0]
        best_logprob = slot_scores.get(best.word)
        if best_logprob is None:
            return None
        if best_logprob - literal_logprob < self._realword_margin:
            return None
        if best_combined <= literal_combined:
            return None
        kind = self._pick_kind(meta.token.normalized, best.word, language)
        if kind is None:
            return None
        reconstructed = self._match_case(meta.token.literal, best.word)
        confidence = _CORRECTION_CONFIDENCE.get(kind, 0.75)
        return _SlotDecision(
            literal=meta.token.literal,
            reconstructed=reconstructed,
            span_fields=(meta.token.literal, reconstructed, confidence, kind),
        )

    def _commit_oov(
        self,
        meta: _SlotMeta,
        scored_candidates: list,
        literal_combined: float | None,
        lexicon: dict[str, int],
        language: DocumentLanguage,
    ) -> _SlotDecision | None:
        """OOV replacement guard, then conservative split / LOW_CONFIDENCE fallback."""
        token = meta.token
        accepted: str | None = None
        kind: CorrectionKind | None = None
        if scored_candidates:
            best, best_combined = scored_candidates[0]
            candidate_kind = self._pick_kind(token.normalized, best.word, language)
            if candidate_kind is not None:
                second_combined = scored_candidates[1][1] if len(scored_candidates) > 1 else None
                beats_literal = literal_combined is None or best_combined > literal_combined
                margin_ok = (
                    len(scored_candidates) == 1
                    or (
                        second_combined is not None
                        and best_combined - second_combined >= self._oov_margin
                    )
                    or best.edit_cost <= 0.95
                )
                if beats_literal and margin_ok:
                    accepted = best.word
                    kind = candidate_kind

        if accepted is not None and kind is not None:
            reconstructed = self._match_case(token.literal, accepted)
            confidence = _CORRECTION_CONFIDENCE.get(kind, 0.75)
            return _SlotDecision(
                literal=token.literal,
                reconstructed=reconstructed,
                span_fields=(token.literal, reconstructed, confidence, kind),
            )

        # No candidate cleared the margin: conservative split, else LOW_CONFIDENCE.
        split_words = self._maybe_split(
            token.literal, token.normalized, token.confidence, lexicon, language
        )
        if split_words is not None:
            reconstructed = self._match_split_case(token.literal, split_words)
            return _SlotDecision(
                literal=token.literal,
                reconstructed=reconstructed,
                span_fields=(
                    token.literal,
                    reconstructed,
                    _CORRECTION_CONFIDENCE["PHONETIC_SPELLING"],
                    "PHONETIC_SPELLING",
                ),
            )
        low_conf = round(min(token.confidence, self._low_confidence_threshold), 4)
        return _SlotDecision(
            literal=token.literal,
            reconstructed=token.literal,
            span_fields=(token.literal, token.literal, low_conf, "LOW_CONFIDENCE"),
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

        # Punctuation and numeric tokens are emitted verbatim.
        if not _WORD_RE.fullmatch(literal) or any(ch.isdigit() for ch in literal):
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
        """Find the cheapest safe reconstruction candidate for the fast (rule-only) path.

        Uses the SymSpell-backed :func:`generate_candidates` with a tight ``max_cost`` and
        real-word peers disabled, which is far faster than the former linear scan over the
        whole 20k lexicon while selecting the identical candidate (lowest cost, then lowest
        frequency rank). Returns (candidate_or_None, correctionKind_or_None, confidence);
        the candidate is None when the token is already valid or nothing clears the margin.
        """
        if in_vocab:
            # Valid word: never substitute without disambiguating context (abstain).
            return None, None, 0.0

        # Local import avoids a module-level cycle (candidate_generator imports helpers
        # from this module); the import is cached after first use.
        from ml_core.candidate_generator import generate_candidates  # noqa: PLC0415

        options = generate_candidates(
            literal,
            language=language,
            confidence=0.0,
            top_k=8,
            max_cost=_MAX_CANDIDATE_COST,
            include_real_word_peers=False,
        )
        if not options:
            return None, None, 0.0
        # Match the former single-best selection: the lowest (cost, rank) candidate only.
        best = options[0]
        kind = self._pick_kind(normalized, best.word, language)
        if kind is None:
            return None, None, 0.0
        confidence = _CORRECTION_CONFIDENCE.get(kind, 0.75)
        return best.word, kind, confidence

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


# Documented public helpers shared with ml_core.candidate_generator.
nfc = _nfc
lexicon_for = _lexicon_for
candidate_cost = _candidate_cost
classify_edit = _classify_edit
strip_diacritics = _strip_diacritics
phonetic_bridges = _phonetic_bridges

__all__ = [
    "DyslexiaPostProcessor",
    "PostProcessResult",
    "candidate_cost",
    "classify_edit",
    "lexicon_for",
    "nfc",
    "phonetic_bridges",
    "strip_diacritics",
]
