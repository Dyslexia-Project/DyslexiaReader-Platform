"""Canonical Pydantic v2 schemas matching docs/contracts/document-extract-v1.schema.json."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceType = Literal[
    "DIGITAL_PDF",
    "SCANNED_PDF",
    "DOCX",
    "PLAIN_TEXT",
    "PRINTED_IMAGE",
    "HANDWRITTEN_IMAGE",
]

ExtractionEngine = Literal[
    "pdfbox-native",
    "poi-docx",
    "utf8-plain",
    "tesseract-printed",
    "trocr-onnx",
    "crnn-bilstm-ctc",
    "ppocrv6-onnx",
    "mock-fallback",
]

DocumentLanguage = Literal[
    "en-US",
    "en-GB",
    "ro-RO",
    "bilingual-en-ro",
]

CorrectionKind = Literal[
    "NONE",
    "MIRROR_REVERSAL",
    "TRANSPOSITION",
    "PHONETIC_SPELLING",
    "DIACRITIC_RESTORATION",
    "LOW_CONFIDENCE",
]

RequestedModel = Literal["trocr", "crnn", "ppocrv6"]


class ExtractedPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pageNumber: int = Field(..., ge=1)
    text: str
    rawText: str | None = Field(
        default=None,
        description="Optional literal page text prior to dyslexia-aware post-correction.",
    )
    confidence: float = Field(..., ge=0.0, le=1.0)


class ReconstructedWordSpan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: int = Field(..., ge=0, description="Start UTF-16 code-unit offset in reconstructedText.")
    end: int = Field(
        ..., ge=0, description="Exclusive UTF-16 code-unit offset in reconstructedText."
    )
    literalText: str
    reconstructedText: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    correctionKind: CorrectionKind


class DocumentExtractResponse(BaseModel):
    """Exact v1 response contract for POST /ml/v1/handwriting/recognize."""

    model_config = ConfigDict(extra="forbid")

    schemaVersion: Literal[1] = 1
    sourceType: SourceType = "HANDWRITTEN_IMAGE"
    extractionEngine: ExtractionEngine
    language: DocumentLanguage = "en-US"
    pageCount: int = Field(..., ge=1, le=500)
    rawText: str
    reconstructedText: str
    overallConfidence: float = Field(..., ge=0.0, le=1.0)
    pages: list[ExtractedPage] = Field(..., min_length=1)
    wordSpans: list[ReconstructedWordSpan] = Field(default_factory=list)


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"] = "ok"
    service: str = "ml-service"
    availableModels: list[RequestedModel]
    defaultModel: RequestedModel = "trocr"
    device: str = "cpu"
    weightsLoaded: dict[str, bool]
