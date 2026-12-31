"""Contract tests for the FastAPI handwriting recognition endpoints.

Validates GET /ml/v1/health and POST /ml/v1/handwriting/recognize for all models, the
415 (unsupported MIME) and 413 (oversized upload) error paths, and that every 200
response strictly conforms to docs/contracts/document-extract-v1.schema.json.

Recognizers and preprocessing are stubbed via dependency injection so the suite runs
without model weights or OpenCV image decoding.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from jsonschema import validate

from app.config import Settings
from app.main import app, get_service, get_settings
from app.schemas import ExtractionEngine
from app.service import HandwritingService
from ml_core.models.base import LinePrediction, TokenConfidence

_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "docs" / "contracts" / "document-extract-v1.schema.json"
)


@pytest.fixture(scope="module")
def contract_schema() -> dict:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


class _StubRecognizer:
    """Deterministic recognizer that mimics dyslexia-relevant HTR output."""

    def __init__(self, engine_name: ExtractionEngine, loaded: bool = True) -> None:
        self.engine_name = engine_name
        self._loaded = loaded

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def recognize_lines(self, line_images: list[np.ndarray]) -> list[LinePrediction]:
        # One canned line with a mirror-reversal token and a confident valid token.
        return [
            LinePrediction(
                text="dird the",
                confidence=0.6,
                tokens=[
                    TokenConfidence(text="dird", confidence=0.5),
                    TokenConfidence(text="the", confidence=0.95),
                ],
            )
        ]


def _stub_preprocess(image_bytes: bytes) -> list[np.ndarray]:
    if not image_bytes:
        return []
    # Return one dummy grayscale line crop; stub recognizer ignores pixel content.
    return [np.zeros((32, 128), dtype=np.uint8)]


def _build_test_service(max_upload_bytes: int = 15 * 1024 * 1024) -> HandwritingService:
    settings = Settings(MAX_UPLOAD_BYTES=max_upload_bytes, ENABLE_CONTEXTUAL_RERANKER=False)
    return HandwritingService(
        settings,
        preprocess_fn=_stub_preprocess,
        recognizer_factories={
            "trocr": lambda _s: _StubRecognizer("trocr-onnx"),
            "crnn": lambda _s: _StubRecognizer("crnn-bilstm-ctc"),
            "ppocrv6": lambda _s: _StubRecognizer("crnn-bilstm-ctc"),
        },
    )


@pytest.fixture
def client() -> TestClient:
    service = _build_test_service()
    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[get_settings] = lambda: service._settings
    # Keep the module-level exception handler pointed at the injected service too.
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _png_bytes() -> bytes:
    # Minimal but valid 1x1 PNG.
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _gif_bytes() -> bytes:
    # A real GIF; used to confirm format sniffing rejects it under an image/png header.
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (255, 255, 255)).save(buf, format="GIF")
    return buf.getvalue()


# --------------------------------------------------------------------------------------
# Health.
# --------------------------------------------------------------------------------------


def test_health_ok(client: TestClient) -> None:
    resp = client.get("/ml/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["service"] == "ml-service"
    assert set(body["availableModels"]) == {"trocr", "crnn", "ppocrv6"}
    assert body["defaultModel"] == "trocr"
    assert body["status"] in {"ok", "degraded"}
    assert body["weightsLoaded"] == {"trocr": True, "crnn": True, "ppocrv6": True}


# --------------------------------------------------------------------------------------
# Recognize happy paths for both models, validated against the JSON Schema contract.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "expected_engine"),
    [("trocr", "trocr-onnx"), ("crnn", "crnn-bilstm-ctc")],
)
def test_recognize_conforms_to_contract(
    client: TestClient, contract_schema: dict, model: str, expected_engine: str
) -> None:
    resp = client.post(
        "/ml/v1/handwriting/recognize",
        files={"file": ("sample.png", _png_bytes(), "image/png")},
        data={"model": model, "language": "en-US", "source_type": "HANDWRITTEN_IMAGE"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    # Strict schema conformance (raises on any violation).
    validate(instance=body, schema=contract_schema)

    assert body["schemaVersion"] == 1
    assert body["extractionEngine"] == expected_engine
    assert body["pageCount"] == 1
    assert body["pages"][0]["pageNumber"] == 1
    # Stub emits a mirror reversal "dird" -> "bird".
    assert "bird" in body["reconstructedText"]
    assert "dird" in body["rawText"]
    for span in body["wordSpans"]:
        start, end = span["start"], span["end"]
        assert body["reconstructedText"][start:end] == span["reconstructedText"]


def test_recognize_romanian_conforms(client: TestClient, contract_schema: dict) -> None:
    resp = client.post(
        "/ml/v1/handwriting/recognize",
        files={"file": ("sample.jpg", _png_bytes(), "image/jpeg")},
        data={"model": "trocr", "language": "ro-RO"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    validate(instance=body, schema=contract_schema)
    assert body["language"] == "ro-RO"


def test_ppocrv6_romanian_conforms_to_contract(client: TestClient, contract_schema: dict) -> None:
    resp = client.post(
        "/ml/v1/handwriting/recognize",
        files={"file": ("sample.png", _png_bytes(), "image/png")},
        data={"model": "ppocrv6", "language": "ro-RO"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    validate(instance=body, schema=contract_schema)
    assert body["language"] == "ro-RO"
    assert body["extractionEngine"] == "crnn-bilstm-ctc"


# --------------------------------------------------------------------------------------
# Error paths.
# --------------------------------------------------------------------------------------


def test_unsupported_mime_returns_415(client: TestClient) -> None:
    resp = client.post(
        "/ml/v1/handwriting/recognize",
        files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
        data={"model": "trocr"},
    )
    assert resp.status_code == 415


def test_oversized_upload_returns_413() -> None:
    small_service = _build_test_service(max_upload_bytes=16)
    app.dependency_overrides[get_service] = lambda: small_service
    app.dependency_overrides[get_settings] = lambda: small_service._settings
    try:
        with TestClient(app) as test_client:
            resp = test_client.post(
                "/ml/v1/handwriting/recognize",
                files={"file": ("big.png", b"x" * 1024, "image/png")},
                data={"model": "trocr"},
            )
        assert resp.status_code == 413
    finally:
        app.dependency_overrides.clear()


def test_upload_within_max_bytes_with_multipart_overhead_succeeds() -> None:
    png = _png_bytes()
    exact_service = _build_test_service(max_upload_bytes=len(png))
    app.dependency_overrides[get_service] = lambda: exact_service
    app.dependency_overrides[get_settings] = lambda: exact_service._settings
    try:
        with TestClient(app) as test_client:
            resp = test_client.post(
                "/ml/v1/handwriting/recognize",
                files={"file": ("exact.png", png, "image/png")},
                data={"model": "trocr"},
            )
        assert resp.status_code == 200, resp.text
    finally:
        app.dependency_overrides.clear()


def test_empty_image_returns_400() -> None:
    service = _build_test_service()
    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[get_settings] = lambda: service._settings
    try:
        with TestClient(app) as test_client:
            resp = test_client.post(
                "/ml/v1/handwriting/recognize",
                files={"file": ("empty.png", b"", "image/png")},
                data={"model": "trocr"},
            )
        assert resp.status_code == 400
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("model", ["trocr", "crnn", "ppocrv6"])
def test_real_pipeline_without_weights_returns_503(model: str, tmp_path: Path) -> None:
    """Real preprocess_page + real recognizer with no weights on disk must fail truthfully."""
    empty_settings = Settings(MODEL_DIR=str(tmp_path / "empty_models"))
    empty_service = HandwritingService(settings=empty_settings)
    app.dependency_overrides[get_service] = lambda: empty_service
    app.dependency_overrides[get_settings] = lambda: empty_settings
    try:
        with TestClient(app) as test_client:
            resp = test_client.post(
                "/ml/v1/handwriting/recognize",
                files={"file": ("notebook.png", _png_bytes(), "image/png")},
                data={"model": model, "language": "en-US"},
            )
        assert resp.status_code == 503, resp.text
    finally:
        app.dependency_overrides.clear()


def test_real_pipeline_corrupt_image_returns_400() -> None:
    app.dependency_overrides.clear()
    with TestClient(app) as test_client:
        resp = test_client.post(
            "/ml/v1/handwriting/recognize",
            files={"file": ("corrupt.png", b"not-a-valid-png", "image/png")},
            data={"model": "trocr"},
        )
    assert resp.status_code == 400


# --------------------------------------------------------------------------------------
# Review findings: disguised media, truthful 503 when weights are absent, real CRNN 200.
# --------------------------------------------------------------------------------------


def test_disguised_gif_as_png_returns_415(client: TestClient) -> None:
    # A real GIF uploaded with an image/png header must be rejected after format sniffing.
    resp = client.post(
        "/ml/v1/handwriting/recognize",
        files={"file": ("fake.png", _gif_bytes(), "image/png")},
        data={"model": "trocr"},
    )
    assert resp.status_code == 415


@pytest.mark.parametrize("model", ["crnn", "ppocrv6"])
def test_real_service_without_weights_returns_503(tmp_path, model: str) -> None:
    # Real HandwritingService pointed at an empty model dir: no weights load, so a
    # recognize request must fail truthfully with 503 rather than return empty OCR.
    from app.config import Settings as RealSettings

    settings = RealSettings(MODEL_DIR=str(tmp_path), ALLOW_UNLOADED_FALLBACK=False)
    service = HandwritingService(settings)
    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as test_client:
            resp = test_client.post(
                "/ml/v1/handwriting/recognize",
                files={"file": ("page.png", _png_bytes(), "image/png")},
                data={"model": model, "language": "ro-RO"},
            )
        assert resp.status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_real_service_with_exported_crnn_returns_200(tmp_path, contract_schema: dict) -> None:
    # Export a randomly initialized one-step CRNN to ONNX, then confirm the real service
    # loads it and returns a 200 response conforming to the shared JSON Schema.
    torch = pytest.importorskip("torch")
    from ml_core.models.crnn import CrnnBiLstm, export_crnn_to_onnx

    torch.manual_seed(0)
    model = CrnnBiLstm()
    export_crnn_to_onnx(model, tmp_path / "crnn_ctc.onnx")
    assert (tmp_path / "crnn_ctc.onnx").is_file()

    from app.config import Settings as RealSettings

    settings = RealSettings(MODEL_DIR=str(tmp_path))
    service = HandwritingService(settings)
    assert service.weights_loaded()["crnn"] is True

    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as test_client:
            resp = test_client.post(
                "/ml/v1/handwriting/recognize",
                files={"file": ("page.png", _png_bytes(), "image/png")},
                data={"model": "crnn", "language": "en-US"},
            )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        validate(instance=body, schema=contract_schema)
        assert body["extractionEngine"] == "crnn-bilstm-ctc"
    finally:
        app.dependency_overrides.clear()
