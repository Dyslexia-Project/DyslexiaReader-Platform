import cv2
import numpy as np

from ml_core.models.ppocr_v6_onnx import (
    MAX_IMAGE_WIDTH,
    ROMANIAN_REQUIRED_CHARS,
    PpOcrV6OnnxRecognizer,
    ctc_greedy_decode,
    missing_romanian_chars,
    prepare_ppocrv6_input,
    supports_romanian,
)
from training.download_ppocrv6 import _parse_character_dict


def _logits_for(emissions: list[tuple[str, float]], characters: list[str]) -> np.ndarray:
    logits = np.full((len(emissions), len(characters) + 1), -5.0, dtype=np.float32)
    indices = {character: index + 1 for index, character in enumerate(characters)}
    for timestep, (character, score) in enumerate(emissions):
        logits[timestep, indices.get(character, 0)] = score
    return logits


def test_prepare_input_converts_gray_to_rgb_and_preserves_aspect_ratio():
    line = np.full((40, 100), 255, dtype=np.uint8)
    cv2.line(line, (8, 24), (90, 24), color=0, thickness=3)

    prepared = prepare_ppocrv6_input(line)

    assert prepared.shape == (3, 48, 120)
    assert prepared.dtype == np.float32
    np.testing.assert_array_equal(prepared[0], prepared[1])
    assert prepared.max() == 1.0
    assert prepared.min() == -1.0


def test_prepare_input_caps_width_and_accepts_rgb():
    rgb = np.full((20, 2000, 3), 127, dtype=np.uint8)
    prepared = prepare_ppocrv6_input(rgb)

    assert prepared.shape == (3, 48, MAX_IMAGE_WIDTH)
    np.testing.assert_array_equal(prepared[0], prepared[2])


def test_ctc_decode_handles_romanian_diacritics_and_word_confidences():
    characters = list("ăâîșț ")
    emissions = [
        ("ă", 8.0),
        ("â", 8.0),
        ("î", 8.0),
        (" ", 8.0),
        ("ș", 1.0),
        ("ț", 1.0),
    ]
    text, tokens, confidence = ctc_greedy_decode(_logits_for(emissions, characters), characters)

    assert text == "ăâî șț"
    assert [token.text for token in tokens] == ["ăâî", "șț"]
    assert tokens[0].confidence > tokens[1].confidence
    assert tokens[1].confidence < confidence < tokens[0].confidence


def test_ctc_decode_collapses_repeats_only_across_nonblank_timesteps():
    characters = ["ș", "a"]
    logits = _logits_for(
        [("ș", 8.0), ("ș", 8.0), ("", 8.0), ("ș", 8.0), ("a", 8.0)], characters
    )

    text, tokens, _ = ctc_greedy_decode(logits, characters)

    assert text == "șșa"
    assert [token.text for token in tokens] == ["șșa"]


def test_ctc_decode_uses_existing_softmax_probabilities():
    characters = ["ă"]
    probabilities = np.array([[0.1, 0.9], [0.8, 0.2]], dtype=np.float32)

    text, tokens, confidence = ctc_greedy_decode(probabilities, characters)

    assert text == "ă"
    assert np.isclose(tokens[0].confidence, 0.9)
    assert np.isclose(confidence, 0.9)


def test_missing_weights_reports_unloaded_and_returns_empty_predictions(tmp_path):
    recognizer = PpOcrV6OnnxRecognizer(tmp_path)

    assert not recognizer.is_loaded
    predictions = recognizer.recognize_lines([np.zeros((48, 80), dtype=np.uint8)])
    assert len(predictions) == 1
    assert (predictions[0].text, predictions[0].confidence, predictions[0].tokens) == (
        "",
        0.0,
        [],
    )


def test_dictionary_parser_preserves_quoted_and_unicode_characters():
    config = """PostProcess:
  character_dict:
  - 'a'
  - ''''
  - ' '
  - '\\'
  - ă
  use_space_char: false
"""

    assert _parse_character_dict(config) == ["a", "'", " ", "\\", "ă"]


def test_romanian_charset_capability_check():
    # A full Romanian comma-below dictionary passes; a dictionary missing some glyphs
    # reports exactly which required characters are absent.
    full = list("abcăâîșțĂÂÎȘȚ ")
    assert supports_romanian(full)
    assert missing_romanian_chars(full) == frozenset()

    partial = list("abcăâî ")  # missing ș ț and all capitals
    assert not supports_romanian(partial)
    assert missing_romanian_chars(partial) == frozenset(ROMANIAN_REQUIRED_CHARS - set(partial))
    assert {"ș", "ț", "Ș", "Ț"} <= missing_romanian_chars(partial)


def test_recognizer_warns_on_missing_romanian_charset(tmp_path, caplog):
    # A loaded dictionary without the Romanian glyphs logs a clear capability warning.
    import logging

    model_root = tmp_path / "ppocrv6"
    model_root.mkdir()
    # A minimal (non-RO) dictionary plus a stub model file so load is attempted.
    (model_root / "dict.txt").write_text("\n".join(list("abc ")) + "\n", encoding="utf-8")
    (model_root / "rec.onnx").write_bytes(b"not-a-real-model")
    with caplog.at_level(logging.WARNING):
        # Load will ultimately fail on the bogus ONNX, but the charset warning fires first.
        try:
            PpOcrV6OnnxRecognizer(tmp_path)
        except Exception:
            pass
    assert any("missing Romanian characters" in record.message for record in caplog.records)
