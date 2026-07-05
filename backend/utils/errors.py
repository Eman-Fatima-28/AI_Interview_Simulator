"""
backend/utils/errors.py
────────────────────────
Centralised exception hierarchy and FastAPI exception handlers.

Design goals:
  - Every expected failure has a typed exception with a stable HTTP status code.
  - Unhandled exceptions are caught globally, logged with a request-id, and
    returned as a generic 500 without leaking stack traces to the client.
  - All error responses share the same JSON envelope so clients can parse
    them uniformly.

Error envelope:
    {
        "error":      "InterviewNotFound",
        "detail":     "Interview 42 does not exist.",
        "request_id": "abc123",
        "status":     404
    }
"""

from __future__ import annotations

import traceback
import uuid

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import ValidationError


# ──────────────────────────────────────────────
# Custom exception hierarchy
# ──────────────────────────────────────────────

class AppError(Exception):
    """Base class for all application-level errors."""
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY

    error_code:  str = "InternalError"

    def __init__(self, detail: str = "An unexpected error occurred."):
        self.detail = detail
        super().__init__(detail)


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code  = "NotFound"

    def __init__(self, resource: str, resource_id: int | str | None = None):
        detail = f"{resource} not found."
        if resource_id is not None:
            detail = f"{resource} with id={resource_id} not found."
        super().__init__(detail)


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code  = "Conflict"


class ValidationAppError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code  = "ValidationError"


class InterviewNotActiveError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code  = "InterviewNotActive"

    def __init__(self, interview_id: int, current_status: str):
        super().__init__(
            f"Interview {interview_id} is '{current_status}', expected 'active'."
        )


class AudioTooLargeError(AppError):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    error_code  = "AudioTooLarge"

    def __init__(self, size_mb: float, max_mb: float):
        super().__init__(
            f"Audio file is {size_mb:.1f} MB, exceeds the {max_mb:.0f} MB limit."
        )


class AudioFormatError(AppError):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    error_code  = "UnsupportedAudioFormat"

    def __init__(self, ext: str):
        super().__init__(
            f"Audio format '{ext}' is not supported. "
            "Use WAV, MP3, OGG, WEBM, or FLAC."
        )


class TranscriptionError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code  = "TranscriptionFailed"


class LLMError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code  = "LLMUnavailable"


class LLMTimeoutError(LLMError):
    error_code = "LLMTimeout"

    def __init__(self, timeout_secs: int):
        super().__init__(f"LLM did not respond within {timeout_secs} seconds.")


class LLMParseError(AppError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code  = "LLMResponseParseError"


class PaginationError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code  = "PaginationError"


# ──────────────────────────────────────────────
# Error response builder
# ──────────────────────────────────────────────

def _error_response(
    status_code: int,
    error_code: str,
    detail: str,
    request_id: str,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error":      error_code,
            "detail":     detail,
            "request_id": request_id,
            "status":     status_code,
        },
    )


def _get_request_id(request: Request) -> str:
    """Return the request-id header if present, otherwise generate one."""
    return request.headers.get("x-request-id", str(uuid.uuid4())[:8])


# ──────────────────────────────────────────────
# Handler registration
# ──────────────────────────────────────────────

def register_exception_handlers(app: FastAPI) -> None:
    """
    Attach all exception handlers to the FastAPI app.
    Call this once in create_app().
    """

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        """Handle all typed application errors."""
        rid = _get_request_id(request)
        logger.warning(
            f"[{rid}] {exc.error_code}: {exc.detail} "
            f"| {request.method} {request.url.path}"
        )
        return _error_response(exc.status_code, exc.error_code, exc.detail, rid)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Handle Pydantic / FastAPI request validation errors (422)."""
        rid = _get_request_id(request)
        # Flatten errors into readable strings
        messages = "; ".join(
            f"{' → '.join(str(l) for l in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
        logger.warning(f"[{rid}] RequestValidationError: {messages}")
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "RequestValidationError",
            messages,
            rid,
        )

    @app.exception_handler(ValidationError)
    async def pydantic_error_handler(
        request: Request, exc: ValidationError
    ) -> JSONResponse:
        """Handle Pydantic model validation errors raised in business logic."""
        rid = _get_request_id(request)
        logger.warning(f"[{rid}] Pydantic ValidationError: {exc}")
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "SchemaValidationError",
            str(exc),
            rid,
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        """
        Catch-all for any unhandled exception.
        Logs the full traceback server-side; returns a generic message to the client
        so internal details are never leaked.
        """
        rid = _get_request_id(request)
        logger.error(
            f"[{rid}] Unhandled exception on {request.method} {request.url.path}\n"
            + traceback.format_exc()
        )
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "InternalServerError",
            "An internal error occurred. Please try again or contact support.",
            rid,
        )
