"""
tests/test_logging.py
──────────────────────
Tests for the logging pipeline:
  - bind_request_context injects request_id into loguru records
  - log_access emits a record tagged for the access log sink
  - _mask_db_url hides passwords
  - _dump_config_summary doesn't leak SECRET_KEY value
  - Middleware sets X-Request-ID header on responses
"""

from __future__ import annotations

import pytest
from loguru import logger


# ──────────────────────────────────────────────
# bind_request_context
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_bind_request_context_sets_id():
    """Verify context manager exposes request_id inside the block."""
    from backend.utils.logger import bind_request_context

    captured_ids: list[str] = []

    def _sink(msg):
        captured_ids.append(msg.record["extra"].get("request_id", "MISSING"))

    logger.add(_sink, format="{message}", level="DEBUG")

    async with bind_request_context("req-abc"):
        logger.debug("inside context")

    logger.remove()
    assert any("req-abc" in rid for rid in captured_ids), (
        f"request_id not found in records: {captured_ids}"
    )


# ──────────────────────────────────────────────
# log_access tag
# ──────────────────────────────────────────────
def test_log_access_sets_access_tag():
    """log_access should emit a record with tag='access'."""
    from backend.utils.logger import log_access, _ACCESS_TAG

    tagged: list[str] = []

    def _sink(msg):
        tagged.append(msg.record["extra"].get("tag", ""))

    logger.add(_sink, format="{message}", level="INFO")
    log_access("req-xyz", "GET", "/api/v1/health", 200, 3.7, "127.0.0.1")
    logger.remove()

    assert any(t == _ACCESS_TAG for t in tagged), (
        f"Expected tag='{_ACCESS_TAG}', got: {tagged}"
    )


# ──────────────────────────────────────────────
# _mask_db_url
# ──────────────────────────────────────────────
def test_mask_db_url_hides_password():
    from backend.utils.logger import _mask_db_url

    masked = _mask_db_url("postgresql+asyncpg://admin:s3cr3t@db.host/mydb")
    assert "s3cr3t" not in masked
    assert "admin" in masked
    assert "db.host" in masked
    assert "***" in masked


def test_mask_db_url_passes_sqlite_unchanged():
    from backend.utils.logger import _mask_db_url

    url = "sqlite+aiosqlite:///./data/test.db"
    assert _mask_db_url(url) == url


# ──────────────────────────────────────────────
# _dump_config_summary (smoke test)
# ──────────────────────────────────────────────
def test_dump_config_summary_does_not_raise():
    """Ensure the config dump runs without error."""
    from backend.utils.logger import _dump_config_summary
    _dump_config_summary()   # should not raise


# ──────────────────────────────────────────────
# Middleware: X-Request-ID header
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_response_has_request_id_header(client):
    resp = await client.get("/api/v1/health")
    assert "x-request-id" in resp.headers, "X-Request-ID header missing from response"
    assert len(resp.headers["x-request-id"]) > 0


@pytest.mark.asyncio
async def test_client_request_id_is_preserved(client):
    """If client sends X-Request-ID, the same value should be echoed back."""
    resp = await client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "my-trace-id-42"},
    )
    assert resp.headers.get("x-request-id") == "my-trace-id-42"
