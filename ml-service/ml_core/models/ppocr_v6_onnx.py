"""PP-OCRv6 small recognition using ONNX Runtime."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import cv2
import numpy as np

from ml_core.models.base import LinePrediction, TokenConfidence

logger = logging.getLogger(__name__)

IMAGE_HEIGHT = 48
MAX_IMAGE_WIDTH = 3200

# Romanian comma-below letters the recognizer must be able to emit for ro-RO /
# bilingual-en-ro handwriting (ă â î ș ț and their capitals).
ROMANIAN_REQUIRED_CHARS = frozenset("ăâîșțĂÂÎȘȚ")


def missing_romanian_chars(characters: tuple[str, ...] | list[str]) -> frozenset[str]:
    """Return the required Romanian characters absent from a recognition dictionary.

    An empty result means the dictionary covers the full Romanian comma-below charset.
    """
    return frozenset(ROMANIAN_REQUIRED_CHARS - set(characters))


def supports_romanian(characters: tuple[str, ...] | list[str]) -> bool:
    """True when the dictionary can emit every required Romanian comma-below glyph."""
    return not missing_romanian_chars(characters)


def prepare_ppocrv6_input(line_image: np.ndarray) -> np.ndarray:
    """Convert a grayscale/RGB line image to normalized CHW RGB with bounded width."""
    if line_image.size == 0:
        raise ValueError("line image must not be empty")
    if line_image.ndim == 2:
        gray = line_image
    elif line_image.ndim == 3 and line_image.shape[2] == 3:
        gray = cv2.cvtColor(line_image, cv2.COLOR_RGB2GRAY)
    elif line_image.ndim == 3 and line_image.shape[2] == 4:
        gray = cv2.cvtColor(line_image, cv2.COLOR_RGBA2GRAY)
    else:
        raise ValueError("line image must be grayscale, RGB, or RGBA")

    height, width = gray.shape
    if height <= 0 or width <= 0:
        raise ValueError("line image must have non-zero dimensions")
    resized_width = min(MAX_IMAGE_WIDTH, max(1, round(width * IMAGE_HEIGHT / height)))
    interpolation = cv2.INTER_AREA if height > IMAGE_HEIGHT else cv2.INTER_CUBIC
    resized = cv2.resize(gray, (resized_width, IMAGE_HEIGHT), interpolation=interpolation)
    rgb = cv2.cvtColor(resized, cv2.COLOR_GRAY2RGB)
    normalized = (rgb.astype(np.float32) / 255.0 - 0.5) / 0.5
    return normalized.transpose(2, 0, 1)


def ctc_greedy_decode(
    logits: np.ndarray, characters: tuple[str, ...] | list[str]
) -> tuple[str, list[TokenConfidence], float]:
    """Decode [time, classes] logits and average emitted softmax scores per word."""
    logits = np.asarray(logits, dtype=np.float64)
    if logits.ndim == 3 and logits.shape[0] == 1:
        logits = logits[0]
    elif logits.ndim == 3 and logits.shape[1] == 1:
        logits = logits[:, 0, :]
    if logits.ndim != 2 or logits.shape[1] != len(characters) + 1:
        raise ValueError(
            f"expected CTC logits with {len(characters) + 1} classes, got {logits.shape}"
        )
    if logits.shape[0] == 0:
        return "", [], 0.0

    if (
        np.all((logits >= 0.0) & (logits <= 1.0))
        and np.allclose(logits.sum(axis=-1), 1.0, rtol=1e-3, atol=1e-3)
    ):
        probabilities = logits
    else:
        shifted = logits - logits.max(axis=-1, keepdims=True)
        probabilities = np.exp(shifted)
        probabilities /= probabilities.sum(axis=-1, keepdims=True)
    peak_indices = logits.argmax(axis=-1)

    emitted: list[tuple[str, float]] = []
    previous = 0
    for index, score in zip(peak_indices, probabilities.max(axis=-1), strict=True):
        if index != 0 and index != previous:
            emitted.append((characters[index - 1], float(score)))
        previous = int(index)

    text = "".join(character for character, _ in emitted).strip()
    if not text:
        return "", [], 0.0

    first = next(index for index, (character, _) in enumerate(emitted) if not character.isspace())
    last = next(
        index for index, (character, _) in enumerate(reversed(emitted)) if not character.isspace()
    )
    emitted = emitted[first : len(emitted) - last]
    tokens = [
        TokenConfidence(
            text=match.group(),
            confidence=float(np.mean([score for _, score in emitted[match.start() : match.end()]])),
        )
        for match in re.finditer(r"\w+|[^\w\s]+", text)
    ]
    line_scores = [score for character, score in emitted if not character.isspace()]
    return text, tokens, float(np.mean(line_scores)) if line_scores else 0.0


class PpOcrV6OnnxRecognizer:
    """Run PP-OCRv6 small recognition with CPU-only ONNX Runtime."""

    engine_name = "ppocrv6-onnx"

    def __init__(self, model_dir: str | Path = "models") -> None:
        self._session = None
        self._characters: tuple[str, ...] = ()
        model_root = Path(model_dir) / "ppocrv6"
        model_path = next(
            (
                path
                for path in (model_root / "rec.onnx", model_root / "inference.onnx")
                if path.is_file()
            ),
            None,
        )
        dictionary_path = next(
            (
                path
                for path in (model_root / "ppocrv6_dict.txt", model_root / "dict.txt")
                if path.is_file()
            ),
            None,
        )
        if model_path is None or dictionary_path is None:
            return

        characters = tuple(
            line.rstrip("\r\n") for line in dictionary_path.read_text(encoding="utf-8").splitlines()
        )
        if not characters:
            return

        # Capability check: warn clearly if the loaded dictionary cannot emit the Romanian
        # comma-below glyphs, which silently degrades ro-RO / bilingual recognition (the
        # default Paddle dict ships Chinese+English and omits ăâîșțĂÂÎȘȚ).
        missing = missing_romanian_chars(characters)
        if missing:
            logger.warning(
                "PP-OCRv6 dictionary at %s is missing Romanian characters %s; "
                "ro-RO / bilingual-en-ro recognition will be degraded. Use the Latin "
                "recognition weights (see training/download_ppocrv6.py).",
                dictionary_path,
                "".join(sorted(missing)),
            )

        from onnxruntime import InferenceSession

        self._session = InferenceSession(
            str(model_path), providers=["CPUExecutionProvider"]
        )
        self._characters = characters
        output_shape = self._session.get_outputs()[0].shape
        if isinstance(output_shape[-1], int) and output_shape[-1] != len(characters) + 1:
            raise ValueError(
                f"PP-OCRv6 model has {output_shape[-1]} CTC classes but "
                f"dict.txt defines {len(characters)} characters"
            )

    @property
    def is_loaded(self) -> bool:
        return self._session is not None

    def recognize_lines(self, line_images: list[np.ndarray]) -> list[LinePrediction]:
        if self._session is None:
            return [LinePrediction(text="", confidence=0.0) for _ in line_images]

        input_name = self._session.get_inputs()[0].name
        predictions = []
        for line in line_images:
            image = prepare_ppocrv6_input(line)[None]
            logits = self._session.run(None, {input_name: image})[0]
            text, tokens, confidence = ctc_greedy_decode(logits, self._characters)
            predictions.append(LinePrediction(text=text, confidence=confidence, tokens=tokens))
        return predictions
