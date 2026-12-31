"""FastAPI entry point for the dyslexia handwriting recognition microservice."""

from __future__ import annotations

import logging
from io import BytesIO

from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError

from app.config import Settings, get_settings
from app.schemas import (
    DocumentExtractResponse,
    DocumentLanguage,
    HealthResponse,
    RequestedModel,
    SourceType,
)
from app.service import EmptyImageError, HandwritingService, ModelUnavailableError

_ALLOWED_MIME = {"image/png", "image/jpeg", "image/webp"}
# Decoded-format allowlist: a GIF/BMP disguised with an image/png header is rejected.
_ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
_READ_CHUNK_BYTES = 64 * 1024
_MULTIPART_OVERHEAD_BYTES = 256 * 1024

logging.basicConfig(level=getattr(logging, get_settings().LOG_LEVEL.upper(), logging.INFO))

# Risk R-07: keep all permitted uploads strictly in memory (never spool to /tmp).
UploadFile.spool_max_size = get_settings().MAX_UPLOAD_BYTES

app = FastAPI(
    title="Dyslexia Handwriting ML Service",
    version="1.0.0",
    description="Dyslexia-aware EN/RO handwriting recognition and contextual reconstruction.",
)


@app.middleware("http")
async def _enforce_upload_body_limit(request: Request, call_next):
    """Reject oversized bodies before Starlette parses or spools multipart uploads."""
    if request.method == "POST" and request.url.path == "/ml/v1/handwriting/recognize":
        settings_provider = app.dependency_overrides.get(get_settings, get_settings)
        max_bytes = settings_provider().MAX_UPLOAD_BYTES
        UploadFile.spool_max_size = max(UploadFile.spool_max_size, max_bytes)
        limit = max_bytes + _MULTIPART_OVERHEAD_BYTES
        declared = request.headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > limit:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": f"Upload exceeds {max_bytes} bytes."},
                    )
            except ValueError:
                pass
    return await call_next(request)

# Single long-lived service instance (recognizers are cached lazily inside it).
_service = HandwritingService()


def get_service() -> HandwritingService:
    return _service


@app.get("/ml/v1/health", response_model=HealthResponse)
def health(
    service: HandwritingService = Depends(get_service),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    weights = service.weights_loaded()
    status = "ok" if any(weights.values()) else "degraded"
    return HealthResponse(
        status=status,
        availableModels=service.available_models(),
        defaultModel=settings.DEFAULT_MODEL,
        device=service.execution_device(),
        weightsLoaded=weights,
    )


@app.post(
    "/ml/v1/handwriting/recognize",
    response_model=DocumentExtractResponse,
    response_model_exclude_none=True,
)
async def recognize(
    request: Request,
    file: UploadFile,
    model: RequestedModel = Form("trocr"),
    language: DocumentLanguage = Form("en-US"),
    source_type: SourceType = Form("HANDWRITTEN_IMAGE"),
    service: HandwritingService = Depends(get_service),
    settings: Settings = Depends(get_settings),
) -> DocumentExtractResponse:
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in _ALLOWED_MIME:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported media type '{content_type or 'unknown'}'. "
            f"Allowed: {sorted(_ALLOWED_MIME)}",
        )

    # Fast-fail on the declared body size before reading any payload bytes.
    declared_length = request.headers.get("content-length")
    if declared_length is not None:
        try:
            if int(declared_length) > settings.MAX_UPLOAD_BYTES + _MULTIPART_OVERHEAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"Upload exceeds {settings.MAX_UPLOAD_BYTES} bytes.",
                )
        except ValueError:
            pass  # Malformed header; fall back to the streamed byte count below.

    # Read in bounded chunks into memory, enforcing the cap as we go (never unbounded).
    buffer = bytearray()
    while chunk := await file.read(_READ_CHUNK_BYTES):
        buffer.extend(chunk)
        if len(buffer) > settings.MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Upload exceeds {settings.MAX_UPLOAD_BYTES} bytes.",
            )
    image_bytes = bytes(buffer)

    if not image_bytes:
        raise HTTPException(status_code=400, detail="Empty or unreadable image.")

    # Verify the *decoded* image format, not just the declared header.
    try:
        with Image.open(BytesIO(image_bytes)) as probe:
            image_format = probe.format
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=400, detail="Invalid or corrupt image.") from exc
    if image_format not in _ALLOWED_FORMATS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image format '{image_format or 'unknown'}'. "
            f"Allowed: {sorted(_ALLOWED_FORMATS)}",
        )

    try:
        # Run synchronous OpenCV/ONNX work off the event loop.
        return await run_in_threadpool(
            service.recognize,
            image_bytes,
            model=model,
            language=language,
            source_type=source_type,
        )
    except ModelUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Model '{model}' is unavailable (weights not loaded).",
        ) from exc
    except EmptyImageError as exc:
        raise HTTPException(status_code=400, detail="Empty or unreadable image.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid or corrupt image.") from exc


@app.exception_handler(ModelUnavailableError)
async def _model_unavailable_handler(_request, exc: ModelUnavailableError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "Model is unavailable."})


@app.exception_handler(EmptyImageError)
async def _empty_image_handler(_request, exc: EmptyImageError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": "Empty or unreadable image."})
