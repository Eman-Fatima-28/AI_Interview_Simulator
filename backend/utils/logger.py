"""
backend/utils/logger.py
────────────────────────
Production-grade logging setup.

What this module does:
  1. Removes loguru's default handler.
  2. Adds a console sink with colour (dev) or plain JSON (production).
  3. Adds a rotating structured-JSON application log file.
  4. Adds a separate rotating access log file (HTTP request lines only).
  5. Intercepts uvicorn's stdlib `logging` so everything ends up in loguru.
  6. Silences noisy third-party loggers (SQLAlchemy, transformers, httpx).
  7. Provides `bind_request_context()` so request-id flows into every log
     record emitted during a request.
  8. Dumps the active configuration summary at startup.

Usage:
    from backend.utils.logger import setup_logging, bind_request_context
    setup_logging()                         # call once in lifespan()
    bind_request_context("abc123")          # call in RequestIDMiddleware
"""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from loguru import logger

from backend.utils.config import settings

# ──────────────────────────────────────────────
# Noisy loggers to silence (set to WARNING+)
# ──────────────────────────────────────────────
_SILENCE = [
    "sqlalchemy.engine",
    "sqlalchemy.pool",
    "sqlalchemy.dialects",
    "transformers",
    "torch",
    "httpx",
    "httpcore",
    "multipart",
    "python_multipart",
    "watchfiles",
]

# Log format strings
_CONSOLE_FORMAT_DEV = (
    "<green>{time:HH:mm:ss}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{extra[request_id]}</cyan> | "
    "<cyan>{name}</cyan>:<cyan>{line}</cyan> — "
    "<level>{message}</level>"
)
_CONSOLE_FORMAT_PROD = "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {extra[request_id]} | {name}:{line} — {message}"

# Access log marker — messages tagged with this key go to the access log sink
_ACCESS_TAG = "access"


# ──────────────────────────────────────────────
# Stdlib → loguru bridge
# ──────────────────────────────────────────────
class _InterceptHandler(logging.Handler):
    """
    Route stdlib logging records (uvicorn, FastAPI, etc.) into loguru.
    This gives us a single log stream with consistent formatting.
    """

    def emit(self, record: logging.LogRecord) -> None:
        # Map stdlib level name → loguru level
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = str(record.levelno)

        # Walk up the call stack to find the real caller (skip logging internals)
        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back  # type: ignore[assignment]
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(
            level, record.getMessage()
        )


# ──────────────────────────────────────────────
# Request-ID context binding
# ──────────────────────────────────────────────
@asynccontextmanager
async def bind_request_context(request_id: str) -> AsyncGenerator[None, None]:
    """
    Async context manager that binds `request_id` into every loguru record
    emitted inside the `async with` block.

    Usage (in middleware):
        async with bind_request_context(request_id):
            response = await call_next(request)
    """
    with logger.contextualize(request_id=request_id):
        yield


# ──────────────────────────────────────────────
# Sink filters
# ──────────────────────────────────────────────
def _is_access_log(record: dict) -> bool:
    """Only pass records tagged as access logs."""
    return record["extra"].get("tag") == _ACCESS_TAG


def _is_not_access_log(record: dict) -> bool:
    """Pass everything that is NOT an access log."""
    return record["extra"].get("tag") != _ACCESS_TAG


# ──────────────────────────────────────────────
# Main setup function
# ──────────────────────────────────────────────
def setup_logging() -> None:
    """
    Configure the full logging pipeline. Call exactly once at startup.

    Sinks added:
      • stdout         – human-readable (dev) or plain text (prod)
      • app log file   – JSON, rotated at 20 MB, kept 30 days
      • access log file – JSON, request lines only, rotated at 50 MB, kept 90 days
    """
    logger.remove()  # clear any existing handlers

    # Default extra fields so format strings never KeyError
    logger.configure(extra={"request_id": "-", "tag": ""})

    # ── Determine log directories ──────────────
    log_file   = Path(settings.LOG_FILE)
    log_dir    = log_file.parent
    access_log = log_dir / "access.log"
    log_dir.mkdir(parents=True, exist_ok=True)

    # ── Console sink ───────────────────────────
    console_fmt = _CONSOLE_FORMAT_DEV if settings.DEBUG else _CONSOLE_FORMAT_PROD
    logger.add(
        sys.stdout,
        level=settings.LOG_LEVEL,
        format=console_fmt,
        colorize=settings.DEBUG,
        filter=_is_not_access_log,   # keep access lines out of console
        backtrace=settings.DEBUG,
        diagnose=settings.DEBUG,
    )

    # ── Application log (JSON) ─────────────────
    logger.add(
        str(log_file),
        level=settings.LOG_LEVEL,
        rotation="20 MB",
        retention="30 days",
        compression="gz",
        serialize=True,             # write as JSON for log aggregators
        enqueue=True,               # async, non-blocking
        filter=_is_not_access_log,
        backtrace=True,
        diagnose=False,             # never include local variable values in prod
    )

    # ── Access log (JSON, separate file) ───────
    logger.add(
        str(access_log),
        level="INFO",
        rotation="50 MB",
        retention="90 days",
        compression="gz",
        serialize=True,
        enqueue=True,
        filter=_is_access_log,
    )

    # ── Intercept uvicorn / stdlib logging ─────
    intercept = _InterceptHandler()
    intercept.setLevel(0)  # pass everything; loguru filters by level

    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi"):
        log = logging.getLogger(name)
        log.handlers = [intercept]
        log.propagate = False

    # Root logger also intercepted (catches anything not named above)
    logging.basicConfig(handlers=[intercept], level=0, force=True)

    # ── Silence noisy third-party loggers ──────
    for name in _SILENCE:
        logging.getLogger(name).setLevel(logging.WARNING)

    logger.info("Logging configured.")
    _dump_config_summary()


# ──────────────────────────────────────────────
# Startup config dump
# ──────────────────────────────────────────────
def _dump_config_summary() -> None:
    """
    Log a sanitised view of active settings at startup.
    Secret values are masked so they never appear in log files.
    """
    safe = {
        "app":         f"{settings.APP_NAME} v{settings.APP_VERSION}",
        "debug":       settings.DEBUG,
        "host":        f"{settings.HOST}:{settings.PORT}",
        "database":    _mask_db_url(settings.DATABASE_URL),
        "llm_backend": settings.LLM_BACKEND,
        "whisper":     f"{settings.WHISPER_MODEL_SIZE} on {settings.WHISPER_DEVICE}",
        "log_level":   settings.LOG_LEVEL,
        "log_file":    settings.LOG_FILE,
        "cors_origins": settings.cors_origin_list,
        "audio_max_mb": settings.AUDIO_MAX_SIZE_MB,
        "scoring_weights": {
            "technical":    settings.WEIGHT_TECHNICAL,
            "clarity":      settings.WEIGHT_CLARITY,
            "confidence":   settings.WEIGHT_CONFIDENCE,
            "completeness": settings.WEIGHT_COMPLETENESS,
        },
    }

    # Mask the secret key
    if settings.SECRET_KEY and settings.SECRET_KEY != "dev-secret-key-change-in-production":
        safe["secret_key"] = "***set***"
    else:
        safe["secret_key"] = "⚠️  DEFAULT (change SECRET_KEY in .env!)"

    lines = ["─── Active Configuration ──────────────────"]
    for k, v in safe.items():
        lines.append(f"  {k:20s}: {v}")
    lines.append("───────────────────────────────────────────")
    logger.info("\n".join(lines))


def _mask_db_url(url: str) -> str:
    """Hide password in database URLs: postgresql://user:PASS@host/db → user:***@host/db"""
    import re
    return re.sub(r"(://[^:]+:)[^@]+(@)", r"\1***\2", url)


# ──────────────────────────────────────────────
# Access log helper (used by RequestLoggingMiddleware)
# ──────────────────────────────────────────────
def log_access(
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
    client_ip: str = "-",
) -> None:
    """
    Emit a structured access log record.
    Goes to the access log file; filtered OUT of the app log.
    """
    logger.bind(tag=_ACCESS_TAG).info(
        f"{client_ip} {method} {path} {status_code} {duration_ms:.1f}ms",
        request_id=request_id,
        method=method,
        path=path,
        status_code=status_code,
        duration_ms=round(duration_ms, 2),
        client_ip=client_ip,
    )
