"""Unit tests for the dyslexia-aware EN/RO contextual post-processor.

Covers all six ``correctionKind`` values, EN and RO (with ă â î ș ț), NFC normalization
(TX-10), ambiguous-word abstention (RO ``fata``), and the exact span offset invariant
``reconstructedText[start:end] == span.reconstructedText``.
"""

from __future__ import annotations

import unicodedata

import pytest

from ml_core.models.base import LinePrediction, TokenConfidence
from ml_core.postprocessor import DyslexiaPostProcessor, PostProcessResult


@pytest.fixture
def pp() -> DyslexiaPostProcessor:
    return DyslexiaPostProcessor()


def _run(pp: DyslexiaPostProcessor, text: str, language: str, confidence: float = 0.5):
    return pp.process_lines(
        [LinePrediction(text=text, confidence=confidence)], language=language
    )


def _assert_span_invariant(result: PostProcessResult) -> None:
    for span in result.word_spans:
        assert span.start <= span.end
        assert result.reconstructed_text[span.start : span.end] == span.reconstructedText


# --------------------------------------------------------------------------------------
# One test per correctionKind.
# --------------------------------------------------------------------------------------


def test_mirror_reversal_dird_to_bird(pp: DyslexiaPostProcessor) -> None:
    result = _run(pp, "dird", "en-US", confidence=0.5)
    assert result.reconstructed_text == "bird"
    assert len(result.word_spans) == 1
    span = result.word_spans[0]
    assert span.literalText == "dird"
    assert span.reconstructedText == "bird"
    assert span.correctionKind == "MIRROR_REVERSAL"
    _assert_span_invariant(result)


@pytest.mark.parametrize("literal", ["hte", "teh"])
def test_transposition_to_the(pp: DyslexiaPostProcessor, literal: str) -> None:
    result = _run(pp, literal, "en-US", confidence=0.5)
    assert result.reconstructed_text == "the"
    span = result.word_spans[0]
    assert span.correctionKind == "TRANSPOSITION"
    assert span.literalText == literal
    _assert_span_invariant(result)


@pytest.mark.parametrize(
    ("literal", "expected"),
    [("fone", "phone"), ("fysics", "physics"), ("frend", "friend")],
)
def test_phonetic_spelling(pp: DyslexiaPostProcessor, literal: str, expected: str) -> None:
    result = _run(pp, literal, "en-US", confidence=0.5)
    assert result.reconstructed_text == expected
    span = result.word_spans[0]
    assert span.correctionKind == "PHONETIC_SPELLING"
    _assert_span_invariant(result)


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("downits", "down its"),
        ("Ifyou", "If you"),
        ("willeathim", "will eat him"),
    ],
)
def test_merged_words_split_conservatively(
    pp: DyslexiaPostProcessor, literal: str, expected: str
) -> None:
    result = _run(pp, literal, "en-US", confidence=0.5)

    assert result.reconstructed_text == expected
    assert len(result.word_spans) == 1
    span = result.word_spans[0]
    assert span.literalText == literal
    assert span.reconstructedText == expected
    assert span.correctionKind == "PHONETIC_SPELLING"
    _assert_span_invariant(result)


@pytest.mark.parametrize(
    "literal", ["something", "Tasmanian", "Australia", "along"]
)
def test_valid_words_and_names_are_not_split(
    pp: DyslexiaPostProcessor, literal: str
) -> None:
    result = _run(pp, literal, "en-US", confidence=0.5)

    assert result.reconstructed_text == literal
    assert all(span.literalText == literal for span in result.word_spans)
    _assert_span_invariant(result)


def test_ambiguous_capitalized_token_is_not_split(pp: DyslexiaPostProcessor) -> None:
    result = _run(pp, "Meanman", "en-US", confidence=0.5)

    assert result.reconstructed_text == "Meanman"
    _assert_span_invariant(result)


def test_three_word_split_requires_a_very_common_first_word(
    pp: DyslexiaPostProcessor,
) -> None:
    result = _run(pp, "clawsared", "en-US", confidence=0.5)

    assert result.reconstructed_text == "clawsared"
    _assert_span_invariant(result)


@pytest.mark.parametrize(
    ("literal", "expected"),
    [("scoala", "școală"), ("romana", "română"), ("lectura", "lectură")],
)
def test_diacritic_restoration(pp: DyslexiaPostProcessor, literal: str, expected: str) -> None:
    result = _run(pp, literal, "ro-RO", confidence=0.5)
    assert result.reconstructed_text == expected
    span = result.word_spans[0]
    assert span.correctionKind == "DIACRITIC_RESTORATION"
    assert span.literalText == literal
    assert span.reconstructedText == expected
    _assert_span_invariant(result)


def test_low_confidence_unknown_word_abstains(pp: DyslexiaPostProcessor) -> None:
    result = _run(pp, "xqzptk", "en-US", confidence=0.4)
    assert result.reconstructed_text == "xqzptk"
    span = result.word_spans[0]
    assert span.correctionKind == "LOW_CONFIDENCE"
    # Safe abstention: literal and reconstructed text are identical.
    assert span.literalText == span.reconstructedText == "xqzptk"
    _assert_span_invariant(result)


def test_none_valid_high_confidence_word_unchanged(pp: DyslexiaPostProcessor) -> None:
    result = _run(pp, "the", "en-US", confidence=0.95)
    assert result.reconstructed_text == "the"
    # A valid, high-confidence word yields no annotation at all (effectively NONE).
    assert result.word_spans == []
    _assert_span_invariant(result)


# --------------------------------------------------------------------------------------
# Romanian diacritics coverage: ă â î ș ț.
# --------------------------------------------------------------------------------------


def test_romanian_diacritic_letters_preserved(pp: DyslexiaPostProcessor) -> None:
    text = "școală frumoasă în mână față"  # ș ă â î ț all present
    result = _run(pp, text, "ro-RO", confidence=0.95)
    assert result.reconstructed_text == text
    assert result.word_spans == []
    for ch in "ăâîșț":
        assert ch in result.reconstructed_text
    _assert_span_invariant(result)


def test_romanian_diacritic_restoration_with_comma_below(pp: DyslexiaPostProcessor) -> None:
    # ș and ț must be the comma-below forms (U+0219 / U+021B), not cedilla.
    result = _run(pp, "scoala", "ro-RO", confidence=0.5)
    assert "\u0219" in result.reconstructed_text  # ș comma-below
    _assert_span_invariant(result)


# --------------------------------------------------------------------------------------
# NFC normalization (TX-10): decomposed diacritics must NOT be flagged as corrections.
# --------------------------------------------------------------------------------------


def test_nfc_normalization_decomposed_not_flagged(pp: DyslexiaPostProcessor) -> None:
    composed = "școală"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed  # sanity: input is genuinely decomposed

    result = _run(pp, decomposed, "ro-RO", confidence=0.95)

    # Output is NFC-normalized and equal to the composed canonical form.
    assert unicodedata.is_normalized("NFC", result.reconstructed_text)
    assert result.reconstructed_text == composed
    # A pure encoding-equivalent change is NOT a spelling correction.
    assert result.word_spans == []
    _assert_span_invariant(result)


def test_nfc_raw_text_also_normalized(pp: DyslexiaPostProcessor) -> None:
    decomposed = unicodedata.normalize("NFD", "mână")
    result = _run(pp, decomposed, "ro-RO", confidence=0.95)
    assert result.raw_text == "mână"
    assert result.reconstructed_text == "mână"
    _assert_span_invariant(result)


# --------------------------------------------------------------------------------------
# Ambiguous-word abstention: RO "fata" is a valid word; never silently corrected.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("confidence", [0.95, 0.5])
def test_ambiguous_fata_not_overcorrected(pp: DyslexiaPostProcessor, confidence: float) -> None:
    result = _run(pp, "fata", "ro-RO", confidence=confidence)
    # "fata" ("the girl") must not be rewritten to "fată" without disambiguating context.
    assert result.reconstructed_text == "fata"
    assert all(s.reconstructedText == "fata" for s in result.word_spans)
    assert all(s.correctionKind != "DIACRITIC_RESTORATION" for s in result.word_spans)
    _assert_span_invariant(result)


# --------------------------------------------------------------------------------------
# Exact span offset invariant across richer, multi-token / multi-line inputs.
# --------------------------------------------------------------------------------------


def test_span_invariant_mixed_sentence(pp: DyslexiaPostProcessor) -> None:
    tokens = [
        TokenConfidence(text="dird", confidence=0.5),
        TokenConfidence(text="is", confidence=0.95),
        TokenConfidence(text="a", confidence=0.95),
        TokenConfidence(text="xqzptk", confidence=0.4),
    ]
    line = LinePrediction(text="dird is a xqzptk", confidence=0.6, tokens=tokens)
    result = pp.process_lines([line], language="en-US")

    assert "bird" in result.reconstructed_text
    _assert_span_invariant(result)
    kinds = {s.correctionKind for s in result.word_spans}
    assert "MIRROR_REVERSAL" in kinds
    assert "LOW_CONFIDENCE" in kinds


def test_span_invariant_multiline(pp: DyslexiaPostProcessor) -> None:
    lines = [
        LinePrediction(text="hte dog", confidence=0.5),
        LinePrediction(text="scoala mare", confidence=0.5),
    ]
    result = pp.process_lines(lines, language="bilingual-en-ro")
    assert "\n" in result.reconstructed_text
    _assert_span_invariant(result)


def test_punctuation_and_capitalization_preserved(pp: DyslexiaPostProcessor) -> None:
    result = _run(pp, "Dird, run!", "en-US", confidence=0.5)
    # Leading capital preserved on the correction, punctuation kept verbatim.
    assert result.reconstructed_text == "Bird, run!"
    span = result.word_spans[0]
    assert span.reconstructedText == "Bird"
    assert span.correctionKind == "MIRROR_REVERSAL"
    _assert_span_invariant(result)


def test_overall_confidence_in_range(pp: DyslexiaPostProcessor) -> None:
    result = _run(pp, "the bird", "en-US", confidence=0.9)
    assert 0.0 <= result.overall_confidence <= 1.0


def test_empty_predictions(pp: DyslexiaPostProcessor) -> None:
    result = pp.process_lines([], language="en-US")
    assert result.reconstructed_text == ""
    assert result.raw_text == ""
    assert result.word_spans == []
    assert result.overall_confidence == 0.0


# --------------------------------------------------------------------------------------
# Review P1 #6: confident correct text must not be rewritten; leading punctuation and
# decomposed combining marks must be handled cleanly.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("literal", ["cannot", "somewhere", "Thisbe", "iPhone"])
def test_high_confidence_tokens_unchanged(pp: DyslexiaPostProcessor, literal: str) -> None:
    # At 0.98 confidence, valid words, TitleCase proper nouns, and camelCase tokens are
    # all preserved verbatim (no over-splitting, no substitution).
    result = _run(pp, literal, "en-US", confidence=0.98)
    assert result.reconstructed_text == literal


def test_high_confidence_sentence_unchanged(pp: DyslexiaPostProcessor) -> None:
    result = _run(pp, "I cannot go somewhere.", "en-US", confidence=0.98)
    assert result.reconstructed_text == "I cannot go somewhere."
    _assert_span_invariant(result)


@pytest.mark.parametrize("literal", ["iPhone", "Thisbe"])
def test_camelcase_and_proper_nouns_not_split_even_at_low_confidence(
    pp: DyslexiaPostProcessor, literal: str
) -> None:
    result = _run(pp, literal, "en-US", confidence=0.5)
    assert result.reconstructed_text == literal
    _assert_span_invariant(result)


@pytest.mark.parametrize(
    ("literal", "expected"),
    [("downits", "down its"), ("Ifyou", "If you"), ("willeathim", "will eat him")],
)
def test_clear_merges_still_split(
    pp: DyslexiaPostProcessor, literal: str, expected: str
) -> None:
    result = _run(pp, literal, "en-US", confidence=0.5)
    assert result.reconstructed_text == expected
    _assert_span_invariant(result)


def test_leading_punctuation_preserved_no_token_path(pp: DyslexiaPostProcessor) -> None:
    line = '“Ifyou,” willeathim—downits.'
    result = _run(pp, line, "en-US", confidence=0.5)
    # The opening curly quote must never be dropped.
    assert result.reconstructed_text.startswith("“")
    assert result.reconstructed_text == "“If you,” will eat him—down its."
    # Raw text preserves the literal line verbatim (after NFC normalization).
    assert result.raw_text == line
    _assert_span_invariant(result)


def test_decomposed_combining_mark_tokens_normalize_without_duplication(
    pp: DyslexiaPostProcessor,
) -> None:
    # Recognizer emits decomposed școală as separate tokens, including bare combining marks.
    tokens = [
        TokenConfidence(text="s", confidence=0.9),
        TokenConfidence(text="\u0326", confidence=0.9),  # combining comma below
        TokenConfidence(text="coala", confidence=0.9),
        TokenConfidence(text="\u0306", confidence=0.9),  # combining breve
    ]
    line = LinePrediction(text="s\u0326coala\u0306", confidence=0.9, tokens=tokens)
    result = pp.process_lines([line], language="ro-RO")

    assert result.reconstructed_text == "școală"
    assert result.raw_text == "școală"
    assert unicodedata.is_normalized("NFC", result.reconstructed_text)
    assert unicodedata.is_normalized("NFC", result.raw_text)
    # Pure encoding normalization is not flagged as a spelling correction.
    assert result.word_spans == []
    _assert_span_invariant(result)
