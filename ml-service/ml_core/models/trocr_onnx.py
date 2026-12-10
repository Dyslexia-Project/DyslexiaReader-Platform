"""Lazy TrOCR recognition using local Optimum ONNX models."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image

from ml_core.models.base import LinePrediction, TokenConfidence
from ml_core.preprocessing import normalize_polarity

logger = logging.getLogger(__name__)


def _decode_prediction(tokenizer, token_ids: list[int], scores: list[float]) -> LinePrediction:
    """Align the generated subword scores to words in the decoded line."""
    decode_options = {"skip_special_tokens": True, "clean_up_tokenization_spaces": False}
    text = tokenizer.decode(token_ids, **decode_options)
    words = list(re.finditer(r"\w+|[^\w\s]+", text))
    word_scores: list[list[float]] = [[] for _ in words]
    special_ids = set(tokenizer.all_special_ids)
    content = [
        (index, score)
        for index, (token_id, score) in enumerate(zip(token_ids, scores, strict=True), start=1)
        if token_id not in special_ids
    ]
    pending_scores: list[float] = []
    prefix_size = 0
    for index, score in content:
        pending_scores.append(score)
        prefix = tokenizer.decode(token_ids[:index], **decode_options)
        # An incomplete UTF-8 byte sequence can decode to a temporary replacement character.
        end = len(text) if index == content[-1][0] else len(prefix.rstrip("\ufffd"))
        if end <= prefix_size:
            continue
        for word, confidences in zip(words, word_scores, strict=True):
            if prefix_size < word.end() and end > word.start():
                confidences.extend(pending_scores)
        prefix_size = end
        pending_scores.clear()

    tokens = [
        TokenConfidence(word.group(), float(np.mean(confidences)) if confidences else 0.0)
        for word, confidences in zip(words, word_scores, strict=True)
    ]
    confidence = float(np.mean([token.confidence for token in tokens])) if tokens else 0.0
    return LinePrediction(text=text.strip(), confidence=confidence, tokens=tokens)


class TrOcrOnnxRecognizer:
    engine_name = "trocr-onnx"

    def __init__(self, model_dir: str | Path = "models", *, max_new_tokens: int = 128) -> None:
        root = Path(model_dir)
        self._weights_dir = root / "trocr" if (root / "trocr").is_dir() else root
        self._max_new_tokens = max_new_tokens
        self._load_lock = Lock()
        self._load_attempted = False
        self._model = None
        self._processor = None

    def _load(self) -> None:
        with self._load_lock:
            if self._load_attempted:
                return
            self._load_attempted = True
            if not any(self._weights_dir.glob("encoder*.onnx")):
                return
            use_merged = any(self._weights_dir.glob("decoder_model_merged*.onnx"))
            use_cache = use_merged or any(self._weights_dir.glob("decoder_with_past*.onnx"))
            try:
                from optimum.onnxruntime import ORTModelForVision2Seq
                from transformers import TrOCRProcessor

                processor = TrOCRProcessor.from_pretrained(
                    self._weights_dir, local_files_only=True, use_fast=False
                )
                model = ORTModelForVision2Seq.from_pretrained(
                    self._weights_dir,
                    provider="CPUExecutionProvider",
                    local_files_only=True,
                    use_merged=use_merged,
                    use_cache=use_cache,
                )
            except Exception as exc:
                # Optimum, transformers and ORT expose different model-load exception types.
                logger.warning("TrOCR ONNX load failed (%s)", type(exc).__name__)
                return
            self._processor, self._model = processor, model

    @property
    def is_loaded(self) -> bool:
        self._load()
        return self._model is not None

    def recognize_lines(self, line_images: list[np.ndarray]) -> list[LinePrediction]:
        if not self.is_loaded:
            return [LinePrediction(text="", confidence=0.0) for _ in line_images]

        predictions = []
        for line in line_images:
            if line.ndim == 2:
                line = normalize_polarity(line)
            image = Image.fromarray(line).convert("RGB")
            inputs = self._processor(images=image, return_tensors="pt")
            outputs = self._model.generate(
                pixel_values=inputs.pixel_values,
                max_new_tokens=self._max_new_tokens,
                do_sample=False,
                num_beams=1,
                return_dict_in_generate=True,
                output_scores=True,
            )
            if not outputs.scores:
                predictions.append(LinePrediction(text="", confidence=0.0))
                continue
            token_ids = outputs.sequences[0, -len(outputs.scores) :].tolist()
            scores = [
                float(logits[0].float().softmax(dim=-1)[token_id].item())
                for logits, token_id in zip(outputs.scores, token_ids, strict=True)
            ]
            predictions.append(_decode_prediction(self._processor.tokenizer, token_ids, scores))
        return predictions
