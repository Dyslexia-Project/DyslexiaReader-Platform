import cv2
import numpy as np
import onnxruntime
import pytest

from ml_core.models.crnn import (
    CHAR_TO_INDEX,
    CHARSET,
    CrnnBiLstm,
    CrnnOnnxRecognizer,
    ctc_greedy_decode,
    export_crnn_to_onnx,
    prepare_crnn_input,
)


@pytest.fixture(scope="module")
def torch_cpu():
    torch = pytest.importorskip("torch")
    threads = torch.get_num_threads()
    torch.set_num_threads(min(2, threads))
    yield torch
    torch.set_num_threads(threads)


def test_crnn_forward_has_time_major_logits(torch_cpu):
    logits = CrnnBiLstm()(torch_cpu.rand(2, 1, 32, 113))
    assert logits.shape == (113 // 4, 2, len(CHARSET))
    assert torch_cpu.isfinite(logits).all()


def test_ctc_loss_backpropagates_and_updates_weights(torch_cpu):
    model = CrnnBiLstm()
    optimizer = torch_cpu.optim.Adam(model.parameters(), lr=1e-3)
    images = torch_cpu.rand(2, 1, 32, 48)
    targets = torch_cpu.tensor([CHAR_TO_INDEX[ch] for ch in "bookțară"])
    logits = model(images)
    loss = torch_cpu.nn.CTCLoss()(
        logits.log_softmax(dim=-1), targets, torch_cpu.tensor([12, 12]), torch_cpu.tensor([4, 4])
    )
    loss.backward()
    assert torch_cpu.isfinite(loss)
    assert model.cnn[0][0].weight.grad.abs().sum() > 0
    assert model.lstm.weight_hh_l0.grad.abs().sum() > 0
    previous = model.head.weight.detach().clone()
    optimizer.step()
    assert not torch_cpu.equal(previous, model.head.weight)


def test_ctc_greedy_decode_handles_blank_repeat_and_romanian_confidence():
    emissions = ["ș", "ș", "", "i", " ", "ț", "", "a", "", "a"]
    logits = np.zeros((len(emissions), len(CHARSET)), dtype=np.float32)
    for timestep, char in enumerate(emissions):
        logits[timestep, CHAR_TO_INDEX.get(char, 0)] = 6.0 if timestep == 5 else 12.0
    text, tokens, confidence = ctc_greedy_decode(logits)
    assert text == "și țaa"
    assert [token.text for token in tokens] == ["și", "țaa"]
    assert 0.0 <= tokens[1].confidence < confidence < tokens[0].confidence <= 1.0
    text, tokens, confidence = ctc_greedy_decode(np.empty((0, len(CHARSET))))
    assert (text, tokens, confidence) == ("", [], 0.0)


def test_ctc_decode_separates_punctuation_from_word_confidence():
    logits = np.zeros((6, len(CHARSET)), dtype=np.float32)
    for timestep, char in enumerate('"fone"'):
        logits[timestep, CHAR_TO_INDEX[char]] = 10.0 if char.isalpha() else 1.0
    text, tokens, _ = ctc_greedy_decode(logits)
    assert text == '"fone"'
    assert [token.text for token in tokens] == ['"', "fone", '"']
    assert tokens[1].confidence > tokens[0].confidence


def test_onnx_export_matches_torch_for_dynamic_width_and_batch(torch_cpu, tmp_path):
    pytest.importorskip("onnx")
    torch_cpu.manual_seed(101)
    model = CrnnBiLstm().eval()
    output = export_crnn_to_onnx(model, tmp_path / "crnn_ctc.onnx")
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    session = onnxruntime.InferenceSession(
        str(output), sess_options=options, providers=["CPUExecutionProvider"]
    )
    for batch, width in ((1, 77), (2, 129), (1, 160)):
        images = torch_cpu.rand(batch, 1, 32, width)
        with torch_cpu.no_grad():
            expected = model(images).numpy()
        (actual,) = session.run(["logits"], {"images": images.numpy()})
        assert actual.shape == (width // 4, batch, len(CHARSET))
        np.testing.assert_allclose(actual, expected, rtol=2e-4, atol=1e-5)
    recognizer = CrnnOnnxRecognizer(tmp_path)
    assert recognizer.is_loaded
    line = np.full((32, 77), 255, dtype=np.uint8)
    (prediction,) = recognizer.recognize_lines([line])
    assert 0.0 <= prediction.confidence <= 1.0


def test_crnn_prepare_input_preserves_aspect_ratio_and_polarity():
    line = np.full((40, 100), 255, dtype=np.uint8)
    cv2.line(line, (8, 24), (90, 24), color=0, thickness=3)
    white = prepare_crnn_input(line)
    dark = prepare_crnn_input(255 - line)
    assert white.shape == (1, 32, 80)
    assert white.dtype == np.float32
    np.testing.assert_array_equal(white, dark)


def test_crnn_missing_weights_returns_one_empty_prediction_per_line(tmp_path):
    recognizer = CrnnOnnxRecognizer(tmp_path)
    assert not recognizer.is_loaded
    predictions = recognizer.recognize_lines([np.empty((32, 80), dtype=np.uint8)] * 2)
    assert len(predictions) == 2
    assert all((line.text, line.confidence, line.tokens) == ("", 0.0, []) for line in predictions)
