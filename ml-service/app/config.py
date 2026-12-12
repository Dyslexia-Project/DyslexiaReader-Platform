"""Runtime configuration for the ml-service, loaded from the environment."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.schemas import RequestedModel


class Settings(BaseSettings):
    """Service settings. Values are read from the environment (and an optional .env)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    MODEL_DIR: str = "models"
    DEFAULT_MODEL: RequestedModel = "trocr"
    MAX_UPLOAD_BYTES: int = 15 * 1024 * 1024
    LOW_CONFIDENCE_THRESHOLD: float = 0.70
    LOG_LEVEL: str = "INFO"
    # When False, recognize() refuses a request whose engine has no weights loaded
    # (truthful HTTP 503) instead of returning empty text that looks like real OCR.
    ALLOW_UNLOADED_FALLBACK: bool = False


def get_settings() -> Settings:
    """Return a fresh Settings instance (FastAPI dependency / test override friendly)."""
    return Settings()
