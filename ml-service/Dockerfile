# syntax=docker/dockerfile:1

# --- Builder stage: resolve and install runtime dependencies with uv -----------------
FROM python:3.12-slim AS builder

# uv provides fast, reproducible installs from pyproject.toml + uv.lock.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Default slim builds install only runtime deps. Pass --build-arg INSTALL_TROCR=true to
# also install the `trocr` extra (Optimum/Transformers/Torch) for full TrOCR ONNX serving.
ARG INSTALL_TROCR=false

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Install only runtime dependencies (no dev/train/trocr extras) into a local .venv.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$INSTALL_TROCR" = "true" ]; then \
        uv sync --frozen --no-install-project --no-dev --extra trocr; \
    else \
        uv sync --frozen --no-install-project --no-dev; \
    fi

# --- Runtime stage: slim image with OpenCV system libraries --------------------------
FROM python:3.12-slim AS runtime

# libgl1 + libglib2.0-0 are required by opencv-python-headless at import time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Non-root runtime user (least privilege).
RUN useradd --create-home --uid 10001 appuser

WORKDIR /app

# Bring the resolved virtual environment from the builder.
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 \
    MODEL_DIR=/app/models

# Application source.
COPY app ./app
COPY ml_core ./ml_core
COPY training ./training

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Honour $PORT for Docker Compose and Google Cloud Run (defaults to 8000).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT:-8000}/ml/v1/health" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
