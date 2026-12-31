"""Handwriting recognition orchestration service.

Wires together page preprocessing, a selected HTR recognizer, and the dyslexia-aware
post-processor into a single ``DocumentExtractResponse``. Heavy ML dependencies are
imported lazily so the service and its tests start without model weights present; stub
recognizers and a stub preprocessor can be injected through ``__init__``.

Privacy (Risk R-07): image bytes are processed strictly in memory and NEVER persisted;
logs carry only latency, model, line count, and status, never extracted text or tokens.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from app.config import Settings, get_settings
from app.schemas import (
    DocumentExtractResponse,
    DocumentLanguage,
    ExtractedPage,
    ExtractionEngine,
    RequestedModel,
    SourceType,
)
from ml_core.models.base import HandwritingRecognizer, LinePrediction
from ml_core.postprocessor import DyslexiaPostProcessor

if TYPE_CHECKING:
    import numpy as np

logger = logging.getLogger("ml_service")

# Map requested model -> wire extractionEngine name.
_ENGINE_BY_MODEL: dict[RequestedModel, ExtractionEngine] = {
    "trocr": "trocr-onnx",
    "crnn": "crnn-bilstm-ctc",
    "ppocrv6": "ppocrv6-onnx",
}

# Type of the page-preprocessing callable: raw image bytes -> ordered line crops.
PreprocessFn = Callable[[bytes], "Sequence[np.ndarray]"]
RecognizerFactory = Callable[[Settings], HandwritingRecognizer]


class EmptyImageError(ValueError):
    """Raised when the uploaded image is empty, corrupt, or yields no usable content."""


class ModelUnavailableError(RuntimeError):
    """Raised when the requested engine has no weights loaded and fallback is disabled."""


class HandwritingService:
    """Orchestrates preprocess -> recognize -> post-process for a single image."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        preprocess_fn: PreprocessFn | None = None,
        recognizer_factories: dict[RequestedModel, RecognizerFactory] | None = None,
        post_processor: DyslexiaPostProcessor | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._preprocess_fn = preprocess_fn
        self._recognizer_factories = recognizer_factories or {}
        self._recognizers: dict[RequestedModel, HandwritingRecognizer] = {}
        self._post_processor = post_processor or self._build_post_processor()

    def _build_post_processor(self) -> DyslexiaPostProcessor:
        """Build the post-processor, wiring the contextual reranker when enabled.

        The ONNX reranker is created lazily only when ``ENABLE_CONTEXTUAL_RERANKER`` is
        set; its constructor merely probes for weights and reports ``is_loaded=False`` if
        they are absent, so the post-processor safely falls back to the fast rule path.
        """
        reranker = None
        if self._settings.ENABLE_CONTEXTUAL_RERANKER:
            from ml_core.contextual_reranker import OnnxMaskedLmReranker  # noqa: PLC0415

            reranker = OnnxMaskedLmReranker(
                model_dir=self._settings.MODEL_DIR,
                intra_op_threads=self._settings.RERANKER_INTRA_OP_THREADS,
            )
        return DyslexiaPostProcessor(
            low_confidence_threshold=self._settings.LOW_CONFIDENCE_THRESHOLD,
            reranker=reranker,
            oov_margin=self._settings.RERANKER_OOV_MARGIN,
            realword_margin=self._settings.RERANKER_REALWORD_MARGIN,
        )

    # -- recognizer / preprocess resolution ----------------------------------------

    def _get_preprocess(self) -> PreprocessFn:
        if self._preprocess_fn is not None:
            return self._preprocess_fn
        # Lazy import so OpenCV-heavy preprocessing is only loaded when actually used.
        from ml_core.preprocessing import preprocess_page  # noqa: PLC0415

        self._preprocess_fn = preprocess_page
        return self._preprocess_fn

    def _get_recognizer(self, model: RequestedModel) -> HandwritingRecognizer:
        if model in self._recognizers:
            return self._recognizers[model]

        if model in self._recognizer_factories:
            recognizer = self._recognizer_factories[model](self._settings)
        else:
            recognizer = self._build_default_recognizer(model)

        self._recognizers[model] = recognizer
        return recognizer

    def _build_default_recognizer(self, model: RequestedModel) -> HandwritingRecognizer:
        # Lazy import: sibling-owned modules may load ONNX/transformers.
        if model == "crnn":
            from ml_core.models.crnn import CrnnOnnxRecognizer  # noqa: PLC0415

            return CrnnOnnxRecognizer(model_dir=self._settings.MODEL_DIR)
        if model == "ppocrv6":
            from ml_core.models.ppocr_v6_onnx import PpOcrV6OnnxRecognizer  # noqa: PLC0415

            return PpOcrV6OnnxRecognizer(model_dir=self._settings.MODEL_DIR)
        from ml_core.models.trocr_onnx import TrOcrOnnxRecognizer  # noqa: PLC0415

        return TrOcrOnnxRecognizer(model_dir=self._settings.MODEL_DIR)

    def available_models(self) -> list[RequestedModel]:
        return ["trocr", "crnn", "ppocrv6"]

    def execution_device(self) -> str:
        """Return the active inference device (all recognizers pin CPUExecutionProvider)."""
        return "cpu"

    def weights_loaded(self) -> dict[str, bool]:
        """Report weight-load status per model without forcing a heavy import."""
        status: dict[str, bool] = {}
        for model in self.available_models():
            try:
                recognizer = self._get_recognizer(model)
                status[model] = bool(recognizer.is_loaded)
            except Exception:  # noqa: BLE001 - absence of weights must not crash health.
                status[model] = False
        return status

    # -- main pipeline --------------------------------------------------------------

    def recognize(
        self,
        image_bytes: bytes,
        *,
        model: RequestedModel = "trocr",
        language: DocumentLanguage = "en-US",
        source_type: SourceType = "HANDWRITTEN_IMAGE",
    ) -> DocumentExtractResponse:
        if not image_bytes:
            raise EmptyImageError("empty image payload")

        started = time.perf_counter()
        status = "ok"
        line_count = 0
        try:
            preprocess = self._get_preprocess()
            raw_lines = list(preprocess(image_bytes))
            if not raw_lines:
                raise EmptyImageError("no handwriting lines detected")
            line_images = [
                item.image if hasattr(item, "image") else item
                for item in raw_lines
            ]
            line_count = len(line_images)

            recognizer = self._get_recognizer(model)
            if not recognizer.is_loaded and not self._settings.ALLOW_UNLOADED_FALLBACK:
                raise ModelUnavailableError(f"Model '{model}' weights are not loaded.")
            predictions: list[LinePrediction] = list(recognizer.recognize_lines(line_images))

            result = self._post_processor.process_lines(predictions, language=language)

            page = ExtractedPage(
                pageNumber=1,
                text=result.reconstructed_text,
                rawText=result.raw_text,
                confidence=result.overall_confidence,
            )
            return DocumentExtractResponse(
                sourceType=source_type,
                extractionEngine=_ENGINE_BY_MODEL[model],
                language=language,
                pageCount=1,
                rawText=result.raw_text,
                reconstructedText=result.reconstructed_text,
                overallConfidence=result.overall_confidence,
                pages=[page],
                wordSpans=result.word_spans,
            )
        except EmptyImageError:
            status = "empty"
            raise
        except ModelUnavailableError:
            status = "unavailable"
            raise
        except Exception:
            status = "error"
            raise
        finally:
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
            # R-07: log only operational metadata, never the extracted text or tokens.
            logger.info(
                "recognize model=%s lines=%d status=%s latency_ms=%s",
                model,
                line_count,
                status,
                elapsed_ms,
            )
