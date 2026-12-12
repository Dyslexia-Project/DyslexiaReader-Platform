"""Shared recognizer protocol and prediction data structures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from app.schemas import ExtractionEngine


@dataclass(slots=True)
class TokenConfidence:
    """Single word/token emitted by an HTR recognizer with its mean confidence."""

    text: str
    confidence: float


@dataclass(slots=True)
class LinePrediction:
    """Literal transcription of a single segmented handwriting line."""

    text: str
    confidence: float
    tokens: list[TokenConfidence] = field(default_factory=list)


class HandwritingRecognizer(Protocol):
    """Interface implemented by both CRNN+CTC and TrOCR ONNX engines."""

    engine_name: ExtractionEngine

    @property
    def is_loaded(self) -> bool:
        """Return True if real model weights are loaded."""
        ...

    def recognize_lines(self, line_images: list[np.ndarray]) -> list[LinePrediction]:
        """Transcribe ordered grayscale/RGB line crops into literal predictions."""
        ...
