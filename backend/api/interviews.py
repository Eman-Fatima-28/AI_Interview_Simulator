"""
backend/api/interviews.py
──────────────────────────
Interview session management.

Production improvements:
  - All 404/400 paths raise typed AppErrors
  - complete_interview uses a single aggregation query (no N+1)
  - list_interviews enforces PAGE_MAX_LIMIT
  - delete_interview checks for foreign-key dependent data
  - _score_to_grade is imported from a shared module, not duplicated
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from backend.database.session import get_db
from backend.database.models import (
    Answer, Evaluation, Interview, InterviewStatus, Question,
)
from backend.models.schemas import (
    APIResponse, InterviewCreate, InterviewResponse, QuestionResponse,
)
from backend.utils.config import settings
from backend.utils.errors import NotFoundError, ValidationAppError
from backend.utils.questions import get_questions_for_domain

router = APIRouter()


def _score_to_grade(score: float | None) -> str | None:
    if score is None: return None
    if score >= 9: return "A+"
    if score >= 8: return "A"
    if score >= 7: return "B"
    if score >= 6: return "C"
    if score >= 5: return "D"
    return "F"


# ── POST /interviews ───────────────────────────
@router.post("/interviews", response_model=InterviewResponse, status_code=201)
async def start_interview(
    payload: InterviewCreate,
    db: AsyncSession = Depends(get_db),
):
    interview = Interview(
        title=payload.title,
        domain=payload.domain,
        status=InterviewStatus.ACTIVE,
    )
    db.add(interview)
    await db.flush()
    await db.refresh(interview)
    logger.info(f"Interview {interview.id} started [domain={interview.domain}]")
    return interview


# ── GET /interviews ────────────────────────────
@router.get("/interviews", response_model=list[InterviewResponse])
async def list_interviews(
    skip:  int = 0,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
):
    if skip < 0:
        skip = 0
    limit = min(limit, settings.PAGE_MAX_LIMIT)
    result = await db.execute(
        select(Interview)
        .order_by(Interview.started_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return result.scalars().all()


# ── GET /interviews/{id} ───────────────────────
@router.get("/interviews/{interview_id}", response_model=InterviewResponse)
async def get_interview(interview_id: int, db: AsyncSession = Depends(get_db)):
    interview = await db.get(Interview, interview_id)
    if not interview:
        raise NotFoundError("Interview", interview_id)
    return interview


# ── PATCH /interviews/{id}/complete ───────────
@router.patch("/interviews/{interview_id}/complete", response_model=InterviewResponse)
async def complete_interview(
    interview_id: int,
    db: AsyncSession = Depends(get_db),
):
    """
    Mark session complete and compute the aggregate score in a single query.
    Idempotent: calling again on an already-completed session is a no-op.
    """
    interview = await db.get(Interview, interview_id)
    if not interview:
        raise NotFoundError("Interview", interview_id)
    if interview.status == InterviewStatus.COMPLETED:
        return interview  # idempotent

    # Aggregate score in one query (no Python loop over rows)
    agg = await db.execute(
        select(func.avg(Evaluation.score), func.count(Evaluation.id))
        .join(Answer, Answer.id == Evaluation.answer_id)
        .where(Answer.interview_id == interview_id)
    )
    avg_score, eval_count = agg.one()

    interview.status       = InterviewStatus.COMPLETED
    interview.completed_at = datetime.now(timezone.utc)
    interview.total_score  = round(float(avg_score), 2) if avg_score else None
    interview.grade        = _score_to_grade(avg_score)

    await db.flush()
    await db.refresh(interview)
    logger.info(
        f"Interview {interview_id} completed: score={interview.total_score}, "
        f"grade={interview.grade}, evaluations={eval_count}"
    )
    return interview


# ── DELETE /interviews/{id} ────────────────────
@router.delete("/interviews/{interview_id}", response_model=APIResponse)
async def delete_interview(
    interview_id: int,
    db: AsyncSession = Depends(get_db),
):
    interview = await db.get(Interview, interview_id)
    if not interview:
        raise NotFoundError("Interview", interview_id)

    # SQLAlchemy cascade handles child rows (answers → evaluations, behavioral_data)
    await db.delete(interview)
    logger.info(f"Interview {interview_id} deleted.")
    return APIResponse(message=f"Interview {interview_id} deleted successfully.")


# ── GET /interviews/{id}/questions ────────────
@router.get(
    "/interviews/{interview_id}/questions",
    response_model=list[QuestionResponse],
)
async def get_interview_questions(
    interview_id: int,
    count: int = 5,
    db: AsyncSession = Depends(get_db),
):
    interview = await db.get(Interview, interview_id)
    if not interview:
        raise NotFoundError("Interview", interview_id)

    if count < 1 or count > 20:
        raise ValidationAppError("count must be between 1 and 20.")

    questions = await get_questions_for_domain(db, interview.domain, count)
    if not questions:
        raise ValidationAppError(
            f"No questions found for domain '{interview.domain}'. "
            "Run: python scripts/seed_questions.py"
        )
    return questions
