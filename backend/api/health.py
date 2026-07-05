"""
backend/api/health.py
──────────────────────
Health check endpoint.  Used by load balancers and monitoring.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from backend.utils.config import settings

router = APIRouter()


class HealthResponse(BaseModel):
    status:      str
    version:     str
    llm_backend: str


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Return service status and configuration summary."""
    return HealthResponse(
        status="ok",
        version=settings.APP_VERSION,
        llm_backend=settings.LLM_BACKEND,
    )
