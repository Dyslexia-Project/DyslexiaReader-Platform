# Dyslexia Reader — ML Handwriting Service (`ml-service`)

Containerized Python + PyTorch + ONNX Runtime + FastAPI microservice for Dyslexic Handwriting Recognition (`HTR`) — Issue `#64` (Task 4.2).

## Quick Start (uv + Python 3.12)

```bash
cd platform/ml-service
uv sync --python 3.12 --extra dev
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Endpoints

- `GET /ml/v1/health` — Readiness, loaded engines (`trocr-onnx`, `crnn-bilstm-ctc`), and device status.
- `POST /ml/v1/handwriting/recognize` — Multipart image upload (`file`, `model=trocr|crnn`, `language=en-US|en-GB|ro-RO|bilingual-en-ro`) returning `docs/contracts/document-extract-v1.schema.json`.

## Testing

```bash
uv run pytest -v
uv run ruff check .
```
