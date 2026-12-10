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
- `POST /ml/v1/handwriting/recognize` — Multipart image upload (`file`, `model=trocr|crnn|ppocrv6`, `language=en-US|en-GB|ro-RO|bilingual-en-ro`) returning `docs/contracts/document-extract-v1.schema.json`.

## PP-OCRv6 small ONNX (local setup)

Download the recognition ONNX model and its matching CTC character dictionary into
`models/ppocrv6/` with one command:

```bash
uv run python -m training.download_ppocrv6 --output-dir models/ppocrv6
```

The downloader uses Hugging Face resolve URLs via Python's standard-library
`urllib.request`; no `huggingface_hub` package is needed. To also download the optional
PP-OCRv6 small detector ONNX model, add `--with-detector`. The recognition service reads
`models/ppocrv6/inference.onnx` and `models/ppocrv6/dict.txt` when `MODEL_DIR=models`.

## Testing

```bash
uv run pytest -v
uv run ruff check .
```
