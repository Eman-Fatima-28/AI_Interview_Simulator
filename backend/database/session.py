"""
backend/database/session.py
────────────────────────────
Async SQLAlchemy engine, session factory, and FastAPI dependency.

Production improvements over v1:
  - Connection pool tuning (pool_size, max_overflow, pool_timeout, pool_pre_ping)
  - SQLite gets check_same_thread=False + WAL journal mode for concurrency
  - Session dependency rolls back on error and always closes the connection
  - init_db() is idempotent and safe to call on every startup
"""

from __future__ import annotations

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from loguru import logger

from backend.utils.config import settings


class Base(DeclarativeBase):
    pass


def _build_engine():
    url = settings.DATABASE_URL
    is_sqlite = "sqlite" in url

    engine_kwargs: dict = {"echo": settings.DEBUG, "future": True}

    if is_sqlite:
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs.update({
            "pool_size":     settings.DB_POOL_SIZE,
            "max_overflow":  settings.DB_MAX_OVERFLOW,
            "pool_timeout":  settings.DB_POOL_TIMEOUT,
            "pool_pre_ping": True,
            "pool_recycle":  1800,
        })

    return create_async_engine(url, **engine_kwargs)


engine = _build_engine()


# Enable SQLite pragmas (WAL mode, foreign keys) on every new connection
if settings.is_sqlite:
    from sqlalchemy import event as _sa_event

    @_sa_event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _record):
        c = dbapi_conn.cursor()
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=NORMAL")
        c.close()


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency: yield a session, commit on success, rollback on error.
    Always closes the session so the connection returns to the pool.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Create all tables (idempotent – safe on every startup)."""
    import backend.database.models  # noqa: F401 – registers ORM models
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables verified/created.")


async def drop_all_tables() -> None:
    """Drop every table. Used in the test suite only."""
    import backend.database.models  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
