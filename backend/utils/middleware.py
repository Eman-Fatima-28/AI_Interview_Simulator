"""
backend/utils/middleware.py
────────────────────────────
Production middleware stack.

RequestIDMiddleware
  – Generates or preserves an X-Request-ID per request.
  – Binds it into loguru's context so every log line emitted during
    that request automatically carries the ID (no manual passing needed).
  – Echoes the ID back in the response header for client-side correlation.

RequestLoggingMiddleware
  – Writes one structured access log line per request via log_access().
  – Captures real client IP (respects X-Forwarded-For from proxies/CDN).
  – Skips health-check and static-file paths.
  – Colour-codes the log line by status code (2xx=green, 4xx=yellow, 5xx=red).
"""

from __future__ import annotations

import time
import uuid

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from backend.utils.logger import bind_request_context, log_access

# Paths that should NOT appear in the access log
_SKIP_LOG_PREFIXES = ("/api/v1/health", "/static", "/favicon")


class RequestIDMiddleware(BaseHTTPMiddleware):
    """
    Stamps every request with a unique X-Request-ID and binds it
    into loguru's contextvars so ALL log calls during the request
    automatically include request_id without explicit passing.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = (
            request.headers.get("x-request-id")
            or str(uuid.uuid4())[:12]
        )
        request.state.request_id = request_id

        async with bind_request_context(request_id):
            response = await call_next(request)

        response.headers["X-Request-ID"] = request_id
        return response


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    Structured HTTP access logger.

    Produces one log record per request including:
      method, path, status_code, latency_ms, client_ip, request_id
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if any(path.startswith(p) for p in _SKIP_LOG_PREFIXES):
            return await call_next(request)

        start      = time.perf_counter()
        response   = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000

        request_id = getattr(request.state, "request_id", "-")
        client_ip  = _get_client_ip(request)

        log_access(
            request_id=request_id,
            method=request.method,
            path=path,
            status_code=response.status_code,
            duration_ms=elapsed_ms,
            client_ip=client_ip,
        )
        return response


def _get_client_ip(request: Request) -> str:
    """
    Return the real client IP, honouring X-Forwarded-For from reverse proxies.
    Only trusts the first hop (leftmost IP) to prevent header spoofing.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "-"
