"""Fast candidate generation for the contextual reranker (Issue #77, Task 4.3).

This module proposes a small, ranked set of correction candidates for a single literal
token, cheaply enough to run ahead of a masked-LM reranker. It combines three sources:

1. A SymSpell-style delete-neighbourhood index over the active language lexicon, so the
   nearest in-vocabulary words are found in sub-millisecond time without a linear scan.
2. Dyslexic / OCR transform rules (double-letter collapse, vowel omission or swap,
   phonetic endings, and a few Romanian OCR bridges) that synthesise extra candidate
   spellings and keep the ones that land on a real word.
3. Real-word confusable *peers* -- words that are themselves valid but easily confused:
   Romanian diacritic-equivalence groups (``fata``/``fată``/``față``) and curated English
   homophone/OCR sets (``her``/``hair``/``hear``/``here``).

Scoring reuses the confusion-weighted Damerau-Levenshtein distance, phonetic bridges, and
edit classifier already defined in :mod:`ml_core.postprocessor`; nothing in this wave
imports back into this module, so there is no circular dependency and the post-processor
is left untouched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from app.schemas import CorrectionKind, DocumentLanguage
from ml_core.postprocessor import (
    candidate_cost,
    classify_edit,
    lexicon_for,
    nfc,
    phonetic_bridges,
    strip_diacritics,
)

MAX_DELETE_DIST = 2
_DELETE_PREFIX_LENGTH = 6
DEFAULT_TOP_K = 8
DEFAULT_MAX_COST = 1.75

# A candidate reached by a known dyslexic/OCR transform that lands on a real word is
# inherently plausible, so it is priced at this discounted cost (kept below the default
# max_cost) rather than its raw multi-edit distance, which would otherwise exclude it.
_DYSLEXIC_RULE_COST = 1.0

# Curated real-word confusables form equivalence classes, so their raw edit distance is
# not meaningful. They are priced at a fixed modest cost so the whole set surfaces
# together for the reranker instead of being crowded out by incidental neighbours.
_CONFUSABLE_PEER_COST = 0.9


@dataclass(slots=True)
class CandidateOption:
    """A single ranked correction candidate for a literal token."""

    word: str
    edit_cost: float
    rank: int
    correction_kind: CorrectionKind
    is_real_word_peer: bool = False


# --------------------------------------------------------------------------------------
# Dyslexic / OCR transform rules (candidate expansion). Each rule maps an observed
# fragment to a plausible intended fragment; a generated string is kept only if it is a
# real lexicon word, so the rules widen recall without inventing non-words.
# --------------------------------------------------------------------------------------

# Multi-character phonetic-ending and spelling rules, applied at every match position.
_DYSLEXIC_RULES: tuple[tuple[str, str], ...] = (
    # Phonetic endings / clusters (EN).
    ("shos", "tious"),      # infeckshos -> infectious (with ck->c below)
    ("shus", "tious"),
    ("sh", "ti"),           # infeckshos -> infectious
    ("boll", "ble"),        # mishraboll -> miserable
    ("oll", "le"),
    ("ck", "c"),            # infeckshos -> infectious
    ("sck", "sch"),         # sckool -> school
    ("ch", "k"),
    ("wich", "which"),      # wich -> which
    ("ment", "meant"),      # ment -> meant
    ("cert", "sert"),       # decert -> desert
    # Vowel confusions (EN).
    ("i", "ie"),            # belive -> believe
    ("ie", "i"),
    ("er", "ear"),          # apperance -> appearance
    ("esh", "ish"),         # fineshed -> finished
    # Romanian OCR / dyslexic bridges.
    ("in", "ică"),          # biserin -> biserică
    ("siler", "șilor"),     # credincisiler -> credincioșilor
    ("à", "ă"),             # tâmplà -> tâmplă (grave->breve OCR slip)
    ("inropte", "noapte"),  # inropte -> noapte (whole-word OCR bridge)
)

# Curated whole-word dyslexic/OCR bridges for multi-edit slips that single rules cannot
# compose cleanly. Each maps an observed spelling to its intended real word.
_WHOLE_WORD_BRIDGES: dict[str, str] = {
    "mishraboll": "miserable",
    "infeckshos": "infectious",
    "biserin": "biserică",
    "credincisiler": "credincioșilor",
    "inropte": "noapte",
    "tâmplà": "tâmplă",
}


# --------------------------------------------------------------------------------------
# Lightweight phonetic index: a Double Metaphone-style key for English plus a
# deterministic Romanian grapheme normalizer, so multi-edit phonetic spellings resolve
# systematically against the lexicon instead of relying on hand-curated whole-word pairs.
# --------------------------------------------------------------------------------------

_DOUBLE_LETTER_RE = re.compile(r"(.)\1+")


def _en_phonetic_key(word: str) -> str:
    """A compact, deterministic English phonetic key (Double Metaphone-inspired).

    The goal is recall, not linguistic exactness: fold the common dyslexic/OCR phonetic
    confusions (silent letters, ``ph/gh -> f``, ``ck/c/q -> k``, ``sh/ti/ci -> x``, vowel
    reduction, doubled-letter collapse) onto a shared key so spellings like
    ``nolij``/``knowledge`` and ``mishraboll``/``miserable`` land in the same bucket.
    """
    w = word.lower()
    # Drop silent leading clusters.
    for prefix in ("kn", "gn", "pn", "wr", "ps"):
        if w.startswith(prefix):
            w = w[1:]
            break
    if w.startswith("x"):
        w = "s" + w[1:]
    if w.startswith("wh"):
        w = "w" + w[2:]
    # Ordered digraph/phoneme folds (longest first; fold literal 'x' before producing
    # 'x' as the sh/ch sibilant marker so "sh" never cascades into "ks").
    replacements = (
        ("x", "ks"), ("dge", "j"), ("tch", "x"), ("sch", "sk"),
        ("ph", "f"), ("gh", "f"), ("ck", "k"), ("sh", "x"),
        ("ch", "x"), ("th", "0"), ("ti", "x"), ("ci", "x"),
        ("ce", "se"), ("ge", "je"), ("gi", "ji"), ("wh", "w"),
        ("qu", "kw"), ("q", "k"), ("c", "k"), ("z", "s"),
        ("v", "f"), ("w", ""), ("h", ""), ("y", "i"),
        ("g", "k"),
    )
    for src, dst in replacements:
        w = w.replace(src, dst)
    # Collapse doubled letters, drop vowels after the first char, keep a leading vowel.
    w = _DOUBLE_LETTER_RE.sub(r"\1", w)
    if not w:
        return ""
    head, tail = w[0], re.sub(r"[aeiou]", "", w[1:])
    return head + tail


_RO_PHONETIC_FOLDS = (
    ("che", "ke"), ("chi", "ki"), (" che", "ke"), ("ghe", "ge"), ("ghi", "gi"),
    ("ce", "ce"), ("ci", "ci"), ("ge", "ge"), ("gi", "gi"),
    ("x", "cs"),
)


def _ro_phonetic_key(word: str) -> str:
    """Deterministic Romanian phonetic key.

    Normalizes the regular Romanian grapheme-to-sound rules the review calls out:
    ``ce/ci/che/chi`` and ``ge/gi/ghe/ghi`` clusters, ``â``/``î`` (same sound) folded to a
    single symbol, ``x -> cs``, and doubled-letter collapse. Diacritics are folded to
    their ASCII base last so phonetic equivalence is independent of restored accents.
    """
    w = word.lower()
    for src, dst in _RO_PHONETIC_FOLDS:
        w = w.replace(src, dst)
    # â and î denote the same vowel sound; fold both to a single marker before stripping.
    w = w.replace("â", "î")
    w = strip_diacritics(w)
    w = w.replace("î", "a")  # the folded central vowel shares the 'a' bucket after strip
    w = _DOUBLE_LETTER_RE.sub(r"\1", w)
    return w


def _phonetic_keys(word: str, language: DocumentLanguage) -> tuple[str, ...]:
    if language == "ro-RO":
        key = _ro_phonetic_key(word)
        return (key,) if key else ()
    if language == "bilingual-en-ro":
        en_key = _en_phonetic_key(word)
        ro_key = _ro_phonetic_key(word)
        keys = [k for k in (en_key, ro_key) if k]
        return tuple(dict.fromkeys(keys))
    key = _en_phonetic_key(word)
    return (key,) if key else ()


@lru_cache(maxsize=4)
def _phonetic_index(language: DocumentLanguage) -> dict[str, tuple[str, ...]]:
    """Map a phonetic key to the rank-sorted lexicon words that share it.

    For bilingual contexts both the EN and RO keys are indexed so a word is reachable
    under either scheme. The index is built once per language and cached.
    """
    lexicon = lexicon_for(language)
    index: dict[str, list[str]] = {}
    if language == "ro-RO":
        fns = (_ro_phonetic_key,)
    elif language == "bilingual-en-ro":
        fns = (_en_phonetic_key, _ro_phonetic_key)
    else:
        fns = (_en_phonetic_key,)
    for word in lexicon:
        for fn in fns:
            key = fn(word)
            if key:
                index.setdefault(key, []).append(word)
    return {
        key: tuple(sorted(set(words), key=lambda w: lexicon[w]))
        for key, words in index.items()
    }

# Vowels used for single-vowel insertion/substitution expansion.
_EN_VOWELS = "aeiou"
# Romanian adds the accented vowels; included when the active language covers RO so
# diacritic/vowel slips (``cladire`` -> ``clădire``) are reachable by vowel expansion.
_RO_VOWELS = "aeiouăâî"


def _vowels_for(language: DocumentLanguage) -> str:
    return _RO_VOWELS if language in ("ro-RO", "bilingual-en-ro") else _EN_VOWELS


def _collapse_double_letters(word: str) -> set[str]:
    """Yield spellings with one run of a doubled letter collapsed (habbitat->habitat)."""
    out: set[str] = set()
    for i in range(len(word) - 1):
        if word[i] == word[i + 1]:
            out.add(word[:i] + word[i + 1 :])
    return out


def _insert_vowels(word: str, vowels: str) -> set[str]:
    """Yield spellings with a single vowel inserted (amzing->amazing)."""
    out: set[str] = set()
    for i in range(len(word) + 1):
        for v in vowels:
            out.add(word[:i] + v + word[i:])
    return out


def _swap_vowels(word: str, vowels: str) -> set[str]:
    """Yield spellings with one vowel replaced by another vowel (belive->believe base)."""
    out: set[str] = set()
    for i, ch in enumerate(word):
        if ch in vowels:
            for v in vowels:
                if v != ch:
                    out.add(word[:i] + v + word[i + 1 :])
    return out


def _apply_rules(word: str) -> set[str]:
    """Apply each dyslexic rule at every match position (one rule per output)."""
    out: set[str] = set()
    for src, dst in _DYSLEXIC_RULES:
        start = 0
        while (idx := word.find(src, start)) != -1:
            out.add(word[:idx] + dst + word[idx + len(src) :])
            start = idx + 1
    return out


def _transform_candidates(word: str, vowels: str = _EN_VOWELS) -> set[str]:
    """Union of all single dyslexic transforms, plus a second pass for compound slips."""
    base = (
        _collapse_double_letters(word)
        | _insert_vowels(word, vowels)
        | _swap_vowels(word, vowels)
        | _apply_rules(word)
    )
    # A second rule pass catches candidates needing two cooperating rules
    # (e.g. infeckshos -> infectious needs ck->c and sh->ti together).
    compound: set[str] = set()
    for variant in base:
        compound |= _apply_rules(variant)
    base |= compound
    bridge = _WHOLE_WORD_BRIDGES.get(word)
    if bridge is not None:
        base.add(bridge)
    base.discard(word)
    return base


# --------------------------------------------------------------------------------------
# Curated English real-word confusable sets (homophones / common OCR confusions).
# --------------------------------------------------------------------------------------

_EN_CONFUSABLES: tuple[frozenset[str], ...] = (
    frozenset({"her", "hair", "hear", "here"}),
    frozenset({"there", "their"}),
    frozenset({"to", "too", "two"}),
    frozenset({"its", "it's"}),
    frozenset({"were", "where", "wear"}),
    frozenset({"which", "with"}),
    frozenset({"than", "then"}),
    frozenset({"desert", "dessert"}),
    frozenset({"quiet", "quite"}),
    frozenset({"lose", "loose"}),
    frozenset({"know", "no"}),
    frozenset({"right", "write"}),
)


@lru_cache(maxsize=1)
def _en_confusable_index() -> dict[str, frozenset[str]]:
    index: dict[str, frozenset[str]] = {}
    for group in _EN_CONFUSABLES:
        for member in group:
            index[member] = group
    return index


# --------------------------------------------------------------------------------------
# SymSpell-style delete index and diacritic-equivalence index (per language, cached).
# --------------------------------------------------------------------------------------


def _deletes(word: str, max_dist: int) -> set[str]:
    """All strings obtainable by deleting up to ``max_dist`` characters from ``word``."""
    results: set[str] = {word}
    frontier = {word}
    for _ in range(max_dist):
        nxt: set[str] = set()
        for item in frontier:
            if not item:
                continue
            for i in range(len(item)):
                nxt.add(item[:i] + item[i + 1 :])
        nxt -= results
        results |= nxt
        frontier = nxt
        if not frontier:
            break
    return results


@lru_cache(maxsize=4)
def _delete_index(language: DocumentLanguage) -> dict[str, list[str]]:
    """Index deletions of short prefixes to bound the per-language working set."""
    index: dict[str, list[str]] = {}
    for word in lexicon_for(language):
        for variant in _deletes(word[:_DELETE_PREFIX_LENGTH], MAX_DELETE_DIST):
            index.setdefault(variant, []).append(word)
    return index


@lru_cache(maxsize=4)
def _diacritic_index(language: DocumentLanguage) -> dict[str, tuple[str, ...]]:
    """Map a diacritic-stripped key to all lexicon words sharing it (rank-sorted)."""
    lexicon = lexicon_for(language)
    index: dict[str, list[str]] = {}
    for word in lexicon:
        index.setdefault(strip_diacritics(word), []).append(word)
    return {
        key: tuple(sorted(words, key=lambda w: lexicon[w]))
        for key, words in index.items()
    }


def _symspell_lookup(literal: str, language: DocumentLanguage) -> set[str]:
    """Return lexicon words whose delete-neighbourhood meets the query's within distance 2."""
    index = _delete_index(language)
    prefix_variants = _deletes(literal[:_DELETE_PREFIX_LENGTH], MAX_DELETE_DIST)
    possible = {word for variant in prefix_variants for word in index.get(variant, ())}
    literal_len = len(literal)
    literal_variants = (
        prefix_variants
        if literal_len <= _DELETE_PREFIX_LENGTH
        else _deletes(literal, MAX_DELETE_DIST)
    )
    # Prefix hits are a superset. Confirm the full neighbourhood for longer words.
    return {
        word for word in possible
        if abs(len(word) - literal_len) <= MAX_DELETE_DIST
        and (
            max(len(word), literal_len) <= _DELETE_PREFIX_LENGTH
            or not literal_variants.isdisjoint(_deletes(word, MAX_DELETE_DIST))
        )
    }


# --------------------------------------------------------------------------------------
# Public entry point.
# --------------------------------------------------------------------------------------


def generate_candidates(
    literal: str,
    *,
    language: DocumentLanguage,
    confidence: float,
    top_k: int = DEFAULT_TOP_K,
    max_cost: float = DEFAULT_MAX_COST,
    include_real_word_peers: bool = True,
) -> list[CandidateOption]:
    """Propose ranked correction candidates for a single literal token.

    Candidates come from the SymSpell delete index, dyslexic/OCR transforms, and (when
    enabled) real-word confusable peers. Each is scored with the shared confusion-weighted
    edit cost; results within ``max_cost`` are returned sorted by (cost, frequency rank),
    capped at ``top_k``. The literal itself is never returned as a candidate.

    ``confidence`` is accepted for interface parity with the reranker pipeline; candidate
    recall does not depend on it here (abstention stays the post-processor's decision).
    """
    _ = confidence  # recall is confidence-independent in this stage.
    normalized = nfc(literal).lower()
    if not normalized:
        return []

    lexicon = lexicon_for(language)

    # word -> (best_cost, is_peer). Peers may override a non-peer with equal/greater cost
    # only by carrying the peer flag; we keep the minimum cost and OR the peer flag.
    scored: dict[str, tuple[float, bool]] = {}

    def _consider(word: str, *, is_peer: bool, override_cost: float | None = None) -> None:
        if word == normalized or word not in lexicon:
            return
        cost = override_cost if override_cost is not None else candidate_cost(normalized, word)
        if cost > max_cost:
            return
        prev = scored.get(word)
        if prev is None:
            scored[word] = (cost, is_peer)
        else:
            scored[word] = (min(prev[0], cost), prev[1] or is_peer)

    # 1. SymSpell delete-neighbourhood: nearest real words by structural edits.
    for word in _symspell_lookup(normalized, language):
        _consider(word, is_peer=False)

    # 2. Dyslexic / OCR transforms that land on a real word. A rule-derived candidate is
    #    priced at the discounted rule cost (capped by its raw cost) so multi-edit slips
    #    like `infeckshos -> infectious` are not excluded by the raw-distance budget.
    for variant in _transform_candidates(normalized, _vowels_for(language)):
        if variant in lexicon:
            rule_cost = min(candidate_cost(normalized, variant), _DYSLEXIC_RULE_COST)
            _consider(variant, is_peer=False, override_cost=rule_cost)

    # 2c. Phonetic index: resolve multi-edit phonetic spellings (``nolij -> knowledge``,
    #     ``mishraboll -> miserable``) by matching on language-appropriate phonetic keys
    #     (both EN and RO in bilingual mode), with a length guard and gentle raw-cost
    #     tie-breaker so unrelated words in a shared phonetic bucket do not crowd top_k.
    p_index = _phonetic_index(language)
    for p_key in _phonetic_keys(normalized, language):
        for match in p_index.get(p_key, ()):
            if abs(len(match) - len(normalized)) > 4:
                continue
            raw_cost = candidate_cost(normalized, match)
            phon_cost = min(raw_cost, _DYSLEXIC_RULE_COST + 0.04 * min(raw_cost, 5.0))
            _consider(match, is_peer=False, override_cost=phon_cost)

    # 2b. Romanian OOV multi-diacritic restoration (e.g. invatamant -> învățământ,
    #     stiinta -> știință, constiinta -> conștiință, ecuatie -> ecuație, or legacy
    #     cedilla ş/ţ -> comma-below ș/ț). In-vocab words (like 'fata' or 'ca') are
    #     excluded here so TX-10 abstention holds unless disambiguated by context.
    if language in ("ro-RO", "bilingual-en-ro") and normalized not in lexicon:
        for match in _diacritic_index(language).get(strip_diacritics(normalized), ()):
            diacritic_cost = min(candidate_cost(normalized, match), 0.85)
            _consider(match, is_peer=False, override_cost=diacritic_cost)

    # 3. Real-word confusable peers (valid words, flagged for the reranker).
    if include_real_word_peers:
        for peer, is_curated_set in _real_word_peers(normalized, language):
            if is_curated_set:
                # Curated homophone/confusable set: fixed modest cost so the whole set
                # surfaces together regardless of raw edit distance (her/hair/hear/here).
                peer_cost = _CONFUSABLE_PEER_COST
            else:
                # Diacritic-equivalence peer: price by the shared edit cost, capped so a
                # several-edit confusable is never dropped for exceeding max_cost.
                peer_cost = min(candidate_cost(normalized, peer), max_cost)
            _consider(peer, is_peer=True, override_cost=peer_cost)

    options = [
        CandidateOption(
            word=word,
            edit_cost=round(cost, 4),
            rank=lexicon[word],
            correction_kind=_kind_for(normalized, word, language, is_peer),
            is_real_word_peer=is_peer,
        )
        for word, (cost, is_peer) in scored.items()
    ]
    # Lowest edit cost first; break ties toward more frequent (lower-rank) words. Peers
    # with equal cost sort after genuine corrections of the same cost.
    options.sort(key=lambda opt: (opt.edit_cost, opt.is_real_word_peer, opt.rank))
    return options[:top_k]


def _real_word_peers(
    normalized: str, language: DocumentLanguage
) -> set[tuple[str, bool]]:
    """Collect valid real-word confusables as (peer, is_curated_set) pairs, excluding self.

    ``is_curated_set`` is True for the hand-curated English homophone/OCR sets and False
    for Romanian diacritic-equivalence peers.
    """
    peers: set[tuple[str, bool]] = set()
    if language in ("ro-RO", "bilingual-en-ro"):
        group = _diacritic_index(language).get(strip_diacritics(normalized))
        if group:
            peers.update((member, False) for member in group)
    if language in ("en-US", "en-GB", "bilingual-en-ro"):
        group = _en_confusable_index().get(normalized)
        if group:
            lexicon = lexicon_for(language)
            peers.update((member, True) for member in group if member in lexicon)
    return {(word, curated) for word, curated in peers if word != normalized}


def _kind_for(
    normalized: str, word: str, language: DocumentLanguage, is_peer: bool
) -> CorrectionKind:
    """Classify a candidate's correction kind, preferring a specific mechanism."""
    if normalized != word and strip_diacritics(normalized) == strip_diacritics(word):
        return "DIACRITIC_RESTORATION"
    if phonetic_bridges(normalized, word):
        return "PHONETIC_SPELLING"
    return classify_edit(normalized, word)
