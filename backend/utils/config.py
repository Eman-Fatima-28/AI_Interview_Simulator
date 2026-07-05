"""
backend/utils/config.py
────────────────────────
Centralised configuration loaded from environment variables / .env file.
All modules import `settings` from here – never read os.environ directly.

Uses Pydantic v2 model_config (not deprecated class Config).
"""

from __future__ import annotations
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",          # silently ignore unknown env vars
    )

    # ── Application ───────────────────────────
    APP_NAME: str    = "AI Interview Simulator"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool      = False
    # In production, override via env; never commit a real secret.
    SECRET_KEY: str  = Field(default="dev-secret-key-change-in-production", min_length=16)
    GEMINI_API_KEY: str = ""
    # ── Groq ──────────────────────────────────
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.1-8b-instant"

    # ── Server ────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = Field(default=8000, ge=1, le=65535)

    # CORS: comma-separated origins, e.g. "http://localhost:3000,https://myapp.com"
    # Defaults to localhost only (NOT "*") for production safety.
    CORS_ORIGINS: str = "http://localhost:8000,http://127.0.0.1:8000"

    # ── Database ──────────────────────────────
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/interview_simulator.db"
    # SQLAlchemy pool settings (ignored by SQLite, used for PostgreSQL)
    DB_POOL_SIZE: int     = Field(default=10, ge=1)
    DB_MAX_OVERFLOW: int  = Field(default=20, ge=0)
    DB_POOL_TIMEOUT: int  = Field(default=30, ge=1)

    # ── LLM ───────────────────────────────────
    LLM_BACKEND: Literal["mock", "transformers", "llamacpp", "gemini", "groq"] = "mock"
    LLM_MODEL_NAME: str  = "mistralai/Mistral-7B-Instruct-v0.2"
    LLAMA_MODEL_PATH: str = "./models/mistral-7b-instruct-v0.2.Q4_K_M.gguf"
    LLM_MAX_TOKENS: int  = Field(default=1024, ge=64, le=4096)
    LLM_TIMEOUT_SECS: int = Field(default=120, ge=10)  # generation timeout
    LLM_MAX_RETRIES: int  = Field(default=2, ge=0)     # retry on parse failure

    # ── Whisper (Speech-to-Text) ──────────────
    WHISPER_MODEL_SIZE: Literal["tiny", "base", "small", "medium", "large"] = "base"
    WHISPER_DEVICE: Literal["cpu", "cuda", "auto"] = "cpu"

    # ── Audio uploads ─────────────────────────
    AUDIO_SAMPLE_RATE: int  = 16000
    AUDIO_UPLOAD_DIR: str   = "./data/uploads"
    AUDIO_MAX_SIZE_MB: float = Field(default=25.0, gt=0)  # reject files > 25 MB

    # ── Scoring weights ───────────────────────
    WEIGHT_TECHNICAL:   float = Field(default=0.40, ge=0.0, le=1.0)
    WEIGHT_CLARITY:     float = Field(default=0.20, ge=0.0, le=1.0)
    WEIGHT_CONFIDENCE:  float = Field(default=0.20, ge=0.0, le=1.0)
    WEIGHT_COMPLETENESS: float = Field(default=0.20, ge=0.0, le=1.0)

    # ── Logging ───────────────────────────────
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FILE: str = "./data/app.log"

    # ── Pagination ────────────────────────────
    PAGE_MAX_LIMIT: int = Field(default=100, ge=1)

    # ── Validators ────────────────────────────
    @field_validator("DATABASE_URL")
    @classmethod
    def normalise_sqlite_url(cls, v: str) -> str:
        """Ensure SQLite URLs use the async aiosqlite driver."""
        if v.startswith("sqlite:///") and "aiosqlite" not in v:
            return v.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
        return v

    @model_validator(mode="after")
    def validate_weight_sum(self) -> "Settings":
        """Scoring weights must sum to 1.0 (±2 %)."""
        total = (
            self.WEIGHT_TECHNICAL
            + self.WEIGHT_CLARITY
            + self.WEIGHT_CONFIDENCE
            + self.WEIGHT_COMPLETENESS
        )
        if abs(total - 1.0) > 0.02:
            raise ValueError(
                f"Scoring weights must sum to 1.0, got {total:.3f}. "
                "Check WEIGHT_* in .env."
            )
        return self

    # ── Derived helpers ───────────────────────
    @property
    def cors_origin_list(self) -> list[str]:
        """Split CORS_ORIGINS string into a list."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def audio_max_bytes(self) -> int:
        return int(self.AUDIO_MAX_SIZE_MB * 1024 * 1024)

    @property
    def is_sqlite(self) -> bool:
        return "sqlite" in self.DATABASE_URL


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached singleton of Settings. Cache is cleared in tests."""
    return Settings()


# Convenience module-level alias used throughout the codebase
settings: Settings = get_settings()

