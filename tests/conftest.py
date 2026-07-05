"""
tests/conftest.py
──────────────────
pytest configuration and shared async fixtures.

Responsibilities:
  1. Load .env.test before any settings are read.
  2. Create an in-memory SQLite database per test session.
  3. Expose an async HTTP client (httpx.AsyncClient) pointing at the FastAPI app.
  4. Provide a clean database session fixture for direct DB assertions.
  5. Reset the lru_cache-backed settings singleton between tests that mutate it.
"""

from __future__ import annotations

import os

# ── 1. Point settings at the test env file BEFORE any import reads .env ──────
os.environ.setdefault("ENV_FILE", ".env.test")

import asyncio
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession

# Now safe to import app modules (they'll read .env.test via ENV_FILE)
from backend.main import create_app
from backend.database.session import init_db, drop_all_tables, AsyncSessionLocal
from backend.utils.logger import setup_logging


# ── 2. Session-scoped event loop (required for session-scoped async fixtures) ─
@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ── 3. Create tables once per session, drop them after ───────────────────────
@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database():
    setup_logging()   # suppress startup noise in tests per LOG_LEVEL=WARNING
    await init_db()
    yield
    await drop_all_tables()


# ── 4. Async HTTP client fixture (function-scoped) ────────────────────────────
@pytest_asyncio.fixture
async def client() -> AsyncClient:
    """
    Provide an httpx AsyncClient wired to the FastAPI test app.
    Each test function gets a fresh client; the app itself is shared.
    """
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as ac:
        yield ac


# ── 5. Direct DB session fixture ──────────────────────────────────────────────
@pytest_asyncio.fixture
async def db() -> AsyncSession:
    """
    Yield a raw AsyncSession for direct DB assertions in tests.
    Rolls back after each test to keep tests isolated.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
            await session.close()


# ── 6. Seed a minimal question for API tests that need one ───────────────────
@pytest_asyncio.fixture
async def seeded_question(db: AsyncSession):
    """Insert one question and return its id."""
    from backend.database.models import Question, QuestionCategory, DifficultyLevel
    q = Question(
        text="What is a Python decorator?",
        category=QuestionCategory.TECHNICAL,
        difficulty=DifficultyLevel.MEDIUM,
        domain="python",
    )
    db.add(q)
    await db.commit()
    await db.refresh(q)
    return q
