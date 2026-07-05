"""
backend/main.py
───────────────
FastAPI application factory.

Production improvements over v1:
  - CORS origins loaded from config (not hardcoded "*")
  - RequestIDMiddleware + RequestLoggingMiddleware added
  - Global exception handlers registered via errors.register_exception_handlers
  - Templates moved to module scope (not inside factory function)
  - Lifespan creates required directories
  - OpenAPI docs disabled in production (DEBUG=False)
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from loguru import logger

from backend.database.session import init_db
from backend.api import answers, feedback, health, history, interviews
from backend.utils.config import settings
from backend.utils.errors import register_exception_handlers
from backend.utils.logger import setup_logging
from backend.utils.middleware import RequestIDMiddleware, RequestLoggingMiddleware


# Module-level templates (not inside factory – avoids repeated filesystem lookups)
templates = Jinja2Templates(directory="frontend/templates")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup → yield (server running) → shutdown."""
    setup_logging()
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")

    # Ensure required directories exist
    for directory in ["data", "data/logs", "data/uploads", "models"]:
        Path(directory).mkdir(parents=True, exist_ok=True)

    await init_db()
    logger.info("Database ready.")

    yield

    logger.info("Server shutting down.")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="AI-powered interview simulation & skill analysis platform.",
        lifespan=lifespan,
        # Disable interactive docs in production to reduce attack surface
        docs_url="/docs" if settings.DEBUG else None,
        redoc_url="/redoc" if settings.DEBUG else None,
        openapi_url="/openapi.json" if settings.DEBUG else None,
    )

    # ── Middleware (order matters – outermost = first to run) ──
    # RequestID must be before logging so the log can read the ID
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,  # from config, NOT "*"
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )

    # ── Exception handlers ─────────────────────
    register_exception_handlers(app)

    # ── Static files ───────────────────────────
    app.mount("/static", StaticFiles(directory="frontend/static"), name="static")

    # ── API routers ────────────────────────────
    prefix = "/api/v1"
    app.include_router(health.router,      prefix=prefix, tags=["Health"])
    app.include_router(interviews.router,  prefix=prefix, tags=["Interviews"])
    app.include_router(answers.router,     prefix=prefix, tags=["Answers"])
    app.include_router(feedback.router,    prefix=prefix, tags=["Feedback"])
    app.include_router(history.router,     prefix=prefix, tags=["History"])

    # ── Frontend SPA ───────────────────────────
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def root(request: Request):
        return templates.TemplateResponse(request, "index.html")

    @app.get("/{full_path:path}", response_class=HTMLResponse, include_in_schema=False)
    async def spa_fallback(request: Request, full_path: str):
        # Don't intercept API or static paths
        if full_path.startswith(("api/", "static/")):
            from fastapi import Response
            return Response(status_code=404)
        return templates.TemplateResponse(request, "index.html")

    return app


app = create_app()
