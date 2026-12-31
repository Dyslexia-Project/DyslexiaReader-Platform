"""Unit tests for the dyslexia-aware EN/RO contextual post-processor.

Covers all six ``correctionKind`` values, EN and RO (with ă â î ș ț), NFC normalization
(TX-10), ambiguous-word abstention (RO ``fata``), and the exact span offset invariant
``reconstructedText[start:end] == span.reconstructedText``.
"""

from __future__ import annotations

import unicodedata

import pytest

from ml_core.contextual_reranker import SlotCandidateRequest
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


# --------------------------------------------------------------------------------------
# Contextual reranker path (Issue #77 Wave 2). A deterministic stub stands in for the
# ONNX masked LM: it reads the masked slot's neighbouring words and assigns the
# context-appropriate candidate a decisively higher log-probability, so the acceptance
# guards are exercised without any real model weights.
# --------------------------------------------------------------------------------------


class _StubReranker:
    """Deterministic context-aware reranker for tests.

    For each slot it inspects the surrounding context words and, when a known contextual
    cue is present, boosts the intended candidate well above the literal (clearing the
    real-word margin). Otherwise it leaves the literal on top so nothing is replaced.
    """

    def __init__(self, *, loaded: bool = True) -> None:
        self._loaded = loaded

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def score_slots(
        self, requests: list[SlotCandidateRequest]
    ) -> dict[int, dict[str, float]]:
        results: dict[int, dict[str, float]] = {}
        for request in requests:
            context = f"{request.left_context} {request.right_context}".lower()
            # Map a contextual cue to the single word that should win this slot.
            preferred: str | None = None
            if "blond" in context or "blue eyes" in context:
                preferred = "hair"
            elif "creștinii" in context or "lumină" in context:
                preferred = "biserică"
            elif "citește" in context and "această" in context:
                preferred = "fată"

            scores: dict[str, float] = {}
            for candidate in request.candidates:
                if candidate == preferred:
                    scores[candidate] = -1.0  # decisively best
                elif candidate == request.candidates[0]:
                    scores[candidate] = -6.0  # the literal: modest baseline
                else:
                    scores[candidate] = -9.0  # other candidates: clearly worse
            results[request.slot_id] = scores
        return results


def _reranking_pp() -> DyslexiaPostProcessor:
    return DyslexiaPostProcessor(reranker=_StubReranker())


def _single_line(text: str, confidence: float = 0.9) -> LinePrediction:
    return LinePrediction(text=text, confidence=confidence)


def test_reranker_replaces_real_word_homophone_in_context() -> None:
    pp = _reranking_pp()
    result = pp.process_lines([_single_line("I have blond her, blue eyes.")], language="en-US")
    assert result.reconstructed_text == "I have blond hair, blue eyes."
    # Exactly one span, exactly over "hair", with the correct offsets.
    spans = result.word_spans
    assert len(spans) == 1
    span = spans[0]
    assert span.literalText == "her"
    assert span.reconstructedText == "hair"
    assert result.reconstructed_text[span.start : span.end] == "hair"
    assert result.reconstructed_text[span.start : span.end] == span.reconstructedText
    _assert_span_invariant(result)


def test_reranker_corrects_oov_romanian_word() -> None:
    pp = _reranking_pp()
    result = pp.process_lines(
        [_single_line("Creștinii merg la biserin pentru lumină.")], language="ro-RO"
    )
    assert "la biserică pentru" in result.reconstructed_text
    assert "biserin" not in result.reconstructed_text
    bridge = [s for s in result.word_spans if s.literalText == "biserin"]
    assert len(bridge) == 1
    assert bridge[0].reconstructedText == "biserică"
    _assert_span_invariant(result)


def test_reranker_restores_diacritic_in_context() -> None:
    pp = _reranking_pp()
    result = pp.process_lines(
        [_single_line("Această fata citește o carte.")], language="ro-RO"
    )
    assert result.reconstructed_text == "Această fată citește o carte."
    span = next(s for s in result.word_spans if s.literalText == "fata")
    assert span.reconstructedText == "fată"
    assert span.correctionKind == "DIACRITIC_RESTORATION"
    _assert_span_invariant(result)


def test_reranker_abstains_on_standalone_ambiguous_word() -> None:
    pp = _reranking_pp()
    # A one-word line has no surrounding context, so "fata" must never be replaced.
    result = pp.process_lines([_single_line("fata")], language="ro-RO")
    assert result.reconstructed_text == "fata"
    assert all(s.reconstructedText == "fata" for s in result.word_spans)
    _assert_span_invariant(result)


def test_reranker_keeps_correct_homophone_in_context() -> None:
    pp = _reranking_pp()
    # "her" is correct here; the stub offers no contextual cue for "hair", so it stays.
    result = pp.process_lines([_single_line("I told her about school.")], language="en-US")
    assert result.reconstructed_text == "I told her about school."
    _assert_span_invariant(result)


def test_reranker_leaves_correct_sentence_unchanged() -> None:
    pp = _reranking_pp()
    result = pp.process_lines([_single_line("I cannot go somewhere.")], language="en-US")
    assert result.reconstructed_text == "I cannot go somewhere."
    _assert_span_invariant(result)


@pytest.mark.parametrize("literal", ["Thisbe", "iPhone"])
def test_reranker_does_not_rewrite_proper_or_camelcase(literal: str) -> None:
    pp = _reranking_pp()
    result = pp.process_lines([_single_line(literal, confidence=0.98)], language="en-US")
    assert result.reconstructed_text == literal
    _assert_span_invariant(result)


def test_reranker_graceful_fallback_when_not_loaded() -> None:
    # When the reranker reports is_loaded == False, the fast rule path runs instead and
    # existing single-word behaviour (dird -> bird) is preserved unchanged.
    pp = DyslexiaPostProcessor(reranker=_StubReranker(loaded=False))
    result = pp.process_lines([_single_line("dird", confidence=0.5)], language="en-US")
    assert result.reconstructed_text == "bird"
    assert result.word_spans[0].correctionKind == "MIRROR_REVERSAL"
    _assert_span_invariant(result)


@pytest.mark.parametrize(
    ("text", "language", "preferred", "expected"),
    [
        ("for 3 months", "en-US", "a", "for 3 months"),
        ("We waited for A12 today.", "en-US", "a", "We waited for A12 today."),
        ("We saw Taras today.", "en-US", "tara", "We saw Taras today."),
        ("dird the", "en-US", "did", "bird the"),
        ("They found the habbitat outside.", "en-US", None, "They found the habbitat outside."),
        ("Ținem umbrela lângă ușă.", "ro-RO", "umbrele", "Ținem umbrela lângă ușă."),
    ],
)
def test_reranker_keeps_protected_literals(text, language, preferred, expected) -> None:
    class PreferenceReranker(_StubReranker):
        def score_slots(self, requests):
            scores = {}
            for slot in requests:
                slot_scores = dict.fromkeys(slot.candidates, -10.0)
                slot_scores[slot.candidates[0]] = -5.0
                if preferred in slot_scores:
                    slot_scores[preferred] = -1.0
                scores[slot.slot_id] = slot_scores
            return scores

    pp = DyslexiaPostProcessor(reranker=PreferenceReranker())
    result = pp.process_lines([_single_line(text, confidence=0.98)], language=language)
    assert result.reconstructed_text == expected
    _assert_span_invariant(result)


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("invatamant", "învățământ"),
        ("stiinta", "știință"),
        ("constiinta", "conștiința"),
        ("cunostinte", "cunoștințe"),
        ("ecuatie", "ecuație"),
        ("intelegere", "înțelegere"),
        ("şcoală", "școală"),
    ],
)
def test_romanian_oov_multi_diacritic_and_cedilla_restoration(literal: str, expected: str) -> None:
    pp = DyslexiaPostProcessor()
    result = pp.process_lines([_single_line(literal, confidence=0.65)], language="ro-RO")
    assert result.reconstructed_text == expected
    assert len(result.word_spans) == 1
    assert result.word_spans[0].correctionKind == "DIACRITIC_RESTORATION"
    assert result.word_spans[0].literalText == literal
    _assert_span_invariant(result)


def test_all_caps_merged_word_and_reranked_word_are_not_treated_as_mixed_case() -> None:
    pp = DyslexiaPostProcessor()
    split_result = _run(pp, "IFYOU", "en-US", confidence=0.5)
    assert split_result.reconstructed_text == "IF YOU"
    assert split_result.word_spans[0].correctionKind == "PHONETIC_SPELLING"
    _assert_span_invariant(split_result)

    class AllCapsReranker(_StubReranker):
        def score_slots(self, requests):
            scores = {}
            for slot in requests:
                slot_scores = dict.fromkeys(slot.candidates, -10.0)
                if "bird" in slot_scores:
                    slot_scores["bird"] = -1.0
                scores[slot.slot_id] = slot_scores
            return scores

    rerank_pp = DyslexiaPostProcessor(reranker=AllCapsReranker())
    rerank_result = rerank_pp.process_lines(
        [_single_line("THE DRID FLEW", confidence=0.6)], language="en-US"
    )
    assert rerank_result.reconstructed_text == "THE BIRD FLEW"
    _assert_span_invariant(rerank_result)
