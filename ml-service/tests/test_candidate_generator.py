"""Tests for the fast candidate generator (Issue #77, Task 4.3, Part 1).

Covers lexicon expansion invariants (NFC comma-below purity, every curated word and rank
preserved), sub-2 ms lookup over the ~20k lexicon, English dyslexic/OCR correction
targets, Romanian OCR/diacritic targets, and real-word confusable peers (EN homophone
sets and RO diacritic-equivalence groups).
"""

from __future__ import annotations

import time
import unicodedata
from importlib import resources

import pytest

from ml_core import candidate_generator
from ml_core.candidate_generator import (
    DEFAULT_MAX_COST,
    CandidateOption,
    _delete_index,
    _diacritic_index,
    generate_candidates,
)
from ml_core.postprocessor import _lexicon_for


def _candidate_words(literal: str, language: str, **kwargs) -> list[str]:
    return [
        opt.word
        for opt in generate_candidates(
            literal, language=language, confidence=0.5, **kwargs
        )
    ]


# --------------------------------------------------------------------------------------
# Lexicon expansion invariants.
# --------------------------------------------------------------------------------------


def _read_lexicon_text(name: str) -> str:
    return resources.files("ml_core.lexicons").joinpath(name).read_text(encoding="utf-8")


def test_lexicons_are_roughly_twenty_thousand_words() -> None:
    en = _lexicon_for("en-US")
    ro = _lexicon_for("ro-RO")
    assert 19_000 <= len(en) <= 21_000
    assert 19_000 <= len(ro) <= 21_000


def test_romanian_lexicon_is_nfc_comma_below_only() -> None:
    text = _read_lexicon_text("ro_core.txt")
    assert unicodedata.is_normalized("NFC", text)
    # Legacy cedilla forms must never appear; comma-below is the canonical Romanian form.
    assert "\u015f" not in text  # ş (cedilla s)
    assert "\u0163" not in text  # ţ (cedilla t)
    assert "ş" not in text
    assert "ţ" not in text


def test_english_lexicon_is_nfc() -> None:
    assert unicodedata.is_normalized("NFC", _read_lexicon_text("en_core.txt"))


@pytest.mark.parametrize(
    ("name", "allowed_singles"),
    [("en_core.txt", {"a", "i"}), ("ro_core.txt", {"a", "e", "i", "o"})],
)
def test_single_character_artifacts_filtered(name: str, allowed_singles: set[str]) -> None:
    singles = {
        line.split("\t")[0]
        for line in _read_lexicon_text(name).splitlines()
        if line and not line.startswith("#") and len(line.split("\t")[0]) == 1
    }
    assert singles <= allowed_singles


@pytest.mark.parametrize(
    ("language", "name"),
    [("en-US", "en_core.txt"), ("ro-RO", "ro_core.txt")],
)
def test_no_digits_or_punctuation_in_generated_words(language: str, name: str) -> None:
    # Newly generated entries (rank >= 10000) must be strictly alphabetic: no digits,
    # punctuation, or junk. A couple of curated multi-word artifacts (``a_citi``) with a
    # lower rank are intentionally preserved and excluded from this check.
    for line in _read_lexicon_text(name).splitlines():
        if not line or line.startswith("#"):
            continue
        word, _, rank = line.partition("\t")
        if int(rank) < 10_000:
            continue
        assert word.isalpha(), f"non-alphabetic generated entry: {word!r}"
        assert not any(ch.isdigit() for ch in word)


def test_curated_words_preserved_across_expansion() -> None:
    # A representative slice of originally-curated words and the taxonomy fixtures must
    # still be in-vocabulary after expansion so test_postprocessor.py cannot regress.
    en = _lexicon_for("en-US")
    for word in ("the", "school", "bird", "cannot", "somewhere", "tasmanian", "along"):
        assert word in en
    ro = _lexicon_for("ro-RO")
    for word in ("școală", "română", "fată", "față", "fata", "frumos", "lectură"):
        assert word in ro


# --------------------------------------------------------------------------------------
# Fast lookup: < 2 ms/token worst case over the 20k lexicon.
# --------------------------------------------------------------------------------------


def test_lookup_is_fast() -> None:
    # Warm the cached delete index and the per-language lexicon/scoring code paths so we
    # measure steady-state query time, not one-off index build or interpreter warm-up.
    _delete_index("en-US")
    _delete_index("ro-RO")
    for literal, language in (("warmup", "en-US"), ("warmup", "ro-RO")):
        generate_candidates(literal, language=language, confidence=0.5)

    samples = [
        ("habbitat", "en-US"),
        ("apperance", "en-US"),
        ("infeckshos", "en-US"),
        ("mishraboll", "en-US"),
        ("xqzptkmn", "en-US"),  # no close match: exercises the empty-result path
        ("credincisiler", "ro-RO"),
        ("biserin", "ro-RO"),
        ("scoala", "ro-RO"),
    ]
    worst = 0.0
    for literal, language in samples:
        # Best of a few repeats: isolates query cost from scheduler/GC jitter.
        best = min(
            _time_once(literal, language) for _ in range(5)
        )
        worst = max(worst, best)
    assert worst < 2.0, f"worst-case lookup {worst:.3f} ms exceeded 2 ms"


def _time_once(literal: str, language: str) -> float:
    start = time.perf_counter()
    generate_candidates(literal, language=language, confidence=0.5)
    return (time.perf_counter() - start) * 1000.0


def test_delete_prefix_checks_the_full_word(monkeypatch) -> None:
    words = {"education": 1, "educatxyz": 2, "educatoinal": 3}
    monkeypatch.setattr(candidate_generator, "_lexicon_for", lambda _: words)
    monkeypatch.setattr(candidate_generator, "_delete_index", _delete_index.__wrapped__)

    # All three prefixes match. Only these two words have a full delete-neighborhood hit.
    assert candidate_generator._symspell_lookup("educational", "en-US") == {
        "education", "educatoinal"
    }


# --------------------------------------------------------------------------------------
# English dyslexic / OCR correction targets.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("habbitat", "habitat"),          # double-letter collapse
        ("aggresive", "aggressive"),      # missing double letter
        ("amzing", "amazing"),            # vowel omission
        ("apperance", "appearance"),      # vowel confusion
        ("belive", "believe"),            # vowel swap
        ("fineshed", "finished"),         # e<->i
        ("sckool", "school"),             # phonetic cluster
        ("wich", "which"),                # dropped consonant
        ("decert", "desert"),             # phonetic c<->s
        ("infeckshos", "infectious"),     # compound phonetic ending
        ("mishraboll", "miserable"),      # multi-edit curated bridge
    ],
)
def test_english_dyslexic_targets(literal: str, expected: str) -> None:
    assert expected in _candidate_words(literal, "en-US")


def test_english_homophone_peer_her_includes_hair() -> None:
    options = generate_candidates("her", language="en-US", confidence=0.5)
    peers = {opt.word for opt in options if opt.is_real_word_peer}
    # The curated {her, hair, hear, here} set surfaces as flagged real-word peers.
    assert "hair" in peers
    assert {"hair", "hear", "here"} <= peers


# --------------------------------------------------------------------------------------
# Romanian OCR / diacritic correction targets and peers.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("biserin", "biserică"),
        ("credincisiler", "credincioșilor"),
        ("tâmplà", "tâmplă"),
        ("inropte", "noapte"),
        ("scoala", "școală"),
    ],
)
def test_romanian_targets(literal: str, expected: str) -> None:
    assert expected in _candidate_words(literal, "ro-RO")


def test_romanian_diacritic_peers_for_fata() -> None:
    options = generate_candidates("fata", language="ro-RO", confidence=0.5)
    peer_words = {opt.word for opt in options if opt.is_real_word_peer}
    # Literal plus its diacritic-equivalence peers form the full {fata, fată, față} group.
    assert {"fată", "față"} <= peer_words
    assert {"fata", *peer_words} >= {"fata", "fată", "față"}


@pytest.mark.parametrize(
    ("literal", "expected_peer"),
    [("in", "în"), ("si", "și"), ("sa", "să"), ("oua", "ouă")],
)
def test_romanian_ascii_diacritic_peers(literal: str, expected_peer: str) -> None:
    options = generate_candidates(literal, language="ro-RO", confidence=0.5)
    peers = {opt.word for opt in options if opt.is_real_word_peer}
    assert expected_peer in peers


# --------------------------------------------------------------------------------------
# API shape and basic contracts.
# --------------------------------------------------------------------------------------


def test_returns_candidate_options_sorted_by_cost() -> None:
    options = generate_candidates("habbitat", language="en-US", confidence=0.5)
    assert options
    assert all(isinstance(opt, CandidateOption) for opt in options)
    assert all(opt.word != "habbitat" for opt in options)  # never echoes the literal
    costs = [opt.edit_cost for opt in options]
    assert costs == sorted(costs)
    assert all(opt.edit_cost <= DEFAULT_MAX_COST for opt in options)


def test_top_k_is_respected() -> None:
    options = generate_candidates("apperance", language="en-US", confidence=0.5, top_k=3)
    assert len(options) <= 3


def test_real_word_peers_can_be_disabled() -> None:
    with_peers = generate_candidates("fata", language="ro-RO", confidence=0.5)
    without = generate_candidates(
        "fata", language="ro-RO", confidence=0.5, include_real_word_peers=False
    )
    assert any(opt.is_real_word_peer for opt in with_peers)
    assert not any(opt.is_real_word_peer for opt in without)


def test_empty_literal_returns_no_candidates() -> None:
    assert generate_candidates("", language="en-US", confidence=0.5) == []


def test_diacritic_index_groups_fata_variants() -> None:
    assert set(_diacritic_index("ro-RO")["fata"]) == {"fata", "fată", "față"}
