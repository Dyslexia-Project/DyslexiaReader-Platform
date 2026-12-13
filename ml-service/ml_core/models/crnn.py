"""CRNN training architecture and PyTorch-free ONNX inference."""

from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np

from ml_core.models.base import LinePrediction, TokenConfidence
from ml_core.preprocessing import normalize_polarity

try:
    import torch
    from torch import nn
except ModuleNotFoundError as exc:
    if exc.name != "torch":
        raise
    torch = None
    nn = None

# The empty slot is the CTC blank. The remaining indices are part of the ONNX interface.
CHARSET = ("", *[chr(code) for code in range(32, 127)], *"ăâîșțĂÂÎȘȚ")
CHAR_TO_INDEX = {character: index for index, character in enumerate(CHARSET) if character}
IMAGE_HEIGHT = 32
_Module = nn.Module if nn is not None else object


class CrnnBiLstm(_Module):
    """Five convolutional blocks and a two-layer bidirectional LSTM."""

    def __init__(self) -> None:
        if nn is None:
            raise ImportError("CRNN training requires the train extra with PyTorch")
        super().__init__()
        channels = (1, 32, 64, 128, 192, 256)
        self.cnn = nn.Sequential(
            *(
                nn.Sequential(
                    nn.Conv2d(in_channels, out_channels, 3, padding=1, bias=False),
                    nn.BatchNorm2d(out_channels),
                    nn.ReLU(inplace=True),
                    nn.MaxPool2d((2, 2 if index < 2 else 1)),
                )
                for index, (in_channels, out_channels) in enumerate(
                    zip(channels[:-1], channels[1:], strict=True)
                )
            )
        )
        self.lstm = nn.LSTM(
            channels[-1], hidden_size=256, num_layers=2, bidirectional=True, dropout=0.1
        )
        self.head = nn.Linear(512, len(CHARSET))

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        features = self.cnn(images).squeeze(2).permute(2, 0, 1)
        state = features.new_zeros((4, images.size(0), self.lstm.hidden_size))
        sequence, _ = self.lstm(features, (state, state))
        return self.head(sequence)


def prepare_crnn_input(line_image: np.ndarray) -> np.ndarray:
    """Normalize grayscale or RGB to a single-channel tensor with preserved aspect ratio."""
    gray = cv2.cvtColor(line_image, cv2.COLOR_RGB2GRAY) if line_image.ndim == 3 else line_image
    gray = normalize_polarity(gray)
    height, width = gray.shape
    resized_width = max(4, round(width * IMAGE_HEIGHT / height))
    interpolation = cv2.INTER_AREA if height > IMAGE_HEIGHT else cv2.INTER_CUBIC
    resized = cv2.resize(gray, (resized_width, IMAGE_HEIGHT), interpolation=interpolation)
    return resized[None].astype(np.float32) / 255.0


def ctc_greedy_decode(logits: np.ndarray) -> tuple[str, list[TokenConfidence], float]:
    """Decode a single line of [time, classes] logits and aggregate emitted probabilities."""
    logits = np.asarray(logits, dtype=np.float64)
    if logits.ndim == 3 and logits.shape[1] == 1:
        logits = logits[:, 0]
    if logits.ndim != 2 or logits.shape[1] != len(CHARSET):
        raise ValueError(f"expected a single line of CTC logits with {len(CHARSET)} classes")

    peak_indices = logits.argmax(axis=-1)
    probabilities = np.exp(logits - logits.max(axis=-1, keepdims=True))
    peak_scores = 1.0 / probabilities.sum(axis=-1)
    emitted = []
    previous = 0
    for index, score in zip(peak_indices, peak_scores, strict=True):
        if index != 0 and index != previous:
            emitted.append((CHARSET[index], float(score)))
        previous = index

    text = "".join(character for character, _ in emitted)
    scores = [score for _, score in emitted]
    tokens = [
        TokenConfidence(match.group(), float(np.mean(scores[match.start() : match.end()])))
        for match in re.finditer(r"\w+|[^\w\s]+", text)
    ]
    line_scores = [score for character, score in emitted if not character.isspace()]
    return text.strip(), tokens, float(np.mean(line_scores)) if line_scores else 0.0


def export_crnn_to_onnx(model: CrnnBiLstm, output_path: Path) -> Path:
    """Export a dynamic-batch, dynamic-width ONNX model usable by ONNX Runtime."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    example = next(model.parameters()).new_zeros((1, 1, IMAGE_HEIGHT, 160))
    was_training = model.training
    try:
        model.eval()
        with torch.no_grad():
            torch.onnx.export(
                model,
                example,
                str(output_path),
                input_names=["images"],
                output_names=["logits"],
                dynamic_axes={
                    "images": {0: "batch", 3: "width"},
                    "logits": {0: "time", 1: "batch"},
                },
                opset_version=17,
                dynamo=False,
            )
    finally:
        model.train(was_training)
    return output_path


class CrnnOnnxRecognizer:
    engine_name = "crnn-bilstm-ctc"

    def __init__(self, model_dir: str | Path = "models") -> None:
        self._session = None
        model_path = Path(model_dir) / "crnn_ctc.onnx"
        if model_path.is_file():
            from onnxruntime import InferenceSession

            self._session = InferenceSession(str(model_path), providers=["CPUExecutionProvider"])

    @property
    def is_loaded(self) -> bool:
        return self._session is not None

    def recognize_lines(self, line_images: list[np.ndarray]) -> list[LinePrediction]:
        if self._session is None:
            return [LinePrediction(text="", confidence=0.0) for _ in line_images]

        input_name = self._session.get_inputs()[0].name
        predictions = []
        for line in line_images:
            batch = prepare_crnn_input(line)[None]
            logits = self._session.run(None, {input_name: batch})[0]
            text, tokens, confidence = ctc_greedy_decode(logits)
            predictions.append(LinePrediction(text=text, confidence=confidence, tokens=tokens))
        return predictions
