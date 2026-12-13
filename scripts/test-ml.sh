#!/usr/bin/env bash
set -euo pipefail

# The service's lockfile includes CUDA packages for the TrOCR extra. CI tests
# execute on CPU, so install equivalent CPU PyTorch and ONNX versions instead.
python -m pip install uv==0.9.21
cd ml-service
uv sync --frozen --extra dev
torch_version=$(python -c 'import tomllib; print(next(p["version"] for p in tomllib.load(open("uv.lock", "rb"))["package"] if p["name"] == "torch"))')
onnx_version=$(python -c 'import tomllib; print(next(p["version"] for p in tomllib.load(open("uv.lock", "rb"))["package"] if p["name"] == "onnx"))')
uv pip install --python "${UV_PROJECT_ENVIRONMENT:-.venv}/bin/python" \
  --index https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match \
  "torch==${torch_version}+cpu" "onnx==${onnx_version}"
uv run --no-sync pytest
