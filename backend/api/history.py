"""
backend/api/history.py
───────────────────────
Interview history and progress tracking endpoints.

Routes:
  GET /history                – All past interviews with summary
  GET /history/progress       – Trend & improvement analysis
  GET /history/stats          – Aggregate statistics
"""

from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from backend.database.session import get_db
from backend.database.models import Interview, Answer, Evaluation, InterviewStatus

router = APIRouter()


# ──────────────────────────────────────────────
# GET /history
# ──────────────────────────────────────────────
@router.get("/history")
async def get_history(
    skip:  int = 0,
    limit: int = 20,
    db:    AsyncSession = Depends(get_db),
):
    """
    Return paginated interview history with per-session score summaries.
    Most recent sessions first.
    """
    result = await db.execute(
        select(Interview)
        .where(Interview.status == InterviewStatus.COMPLETED)
        .order_by(Interview.completed_at.desc())
        .offset(skip)
        .limit(limit)
    )
    interviews = result.scalars().all()

    history = []
    for iv in interviews:
        # Count answers and compute avg score for this session
        count_result = await db.execute(
            select(func.count(Answer.id)).where(Answer.interview_id == iv.id)
        )
        answer_count = count_result.scalar_one()

        history.append({
            "id":           iv.id,
            "title":        iv.title,
            "domain":       iv.domain,
            "status":       iv.status,
            "total_score":  iv.total_score,
            "grade":        iv.grade,
            "answer_count": answer_count,
            "started_at":   iv.started_at,
            "completed_at": iv.completed_at,
        })

    return {"interviews": history, "total": len(history)}


# ──────────────────────────────────────────────
# GET /history/progress
# ──────────────────────────────────────────────
@router.get("/history/progress")
async def get_progress(db: AsyncSession = Depends(get_db)):
    """
    Analyse score trend across sessions.

    Returns:
      - scores[]         : list of (date, score) for chart
      - trend            : 'improving' | 'stable' | 'declining'
      - best_score       : highest session score ever
      - avg_score        : all-time average
      - sessions_count   : total completed sessions
    """
    result = await db.execute(
        select(Interview.id, Interview.total_score, Interview.completed_at, Interview.domain)
        .where(
            Interview.status == InterviewStatus.COMPLETED,
            Interview.total_score.isnot(None),
        )
        .order_by(Interview.completed_at)
    )
    rows = result.all()

    if not rows:
        return {
            "trend": "no data",
            "scores": [],
            "best_score": None,
            "avg_score":  None,
            "sessions_count": 0,
        }

    scores_timeline = [
        {
            "interview_id": r.id,
            "score":  r.total_score,
            "date":   r.completed_at.isoformat() if r.completed_at else None,
            "domain": r.domain,
        }
        for r in rows
    ]

    all_scores  = [r.total_score for r in rows]
    avg_score   = round(sum(all_scores) / len(all_scores), 2)
    best_score  = round(max(all_scores), 2)

    # Trend: compare last 3 sessions vs previous 3
    trend = "stable"
    if len(all_scores) >= 6:
        recent   = sum(all_scores[-3:]) / 3
        previous = sum(all_scores[-6:-3]) / 3
        if recent > previous + 0.3:
            trend = "improving"
        elif recent < previous - 0.3:
            trend = "declining"

    return {
        "trend":           trend,
        "scores":          scores_timeline,
        "best_score":      best_score,
        "avg_score":       avg_score,
        "sessions_count":  len(rows),
    }


# ──────────────────────────────────────────────
# GET /history/stats
# ──────────────────────────────────────────────
@router.get("/history/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    """
    Return aggregate statistics across all interview sessions.

    Useful for dashboard overview cards.
    """
    # Total sessions
    total_result = await db.execute(select(func.count(Interview.id)))
    total        = total_result.scalar_one()

    completed_result = await db.execute(
        select(func.count(Interview.id))
        .where(Interview.status == InterviewStatus.COMPLETED)
    )
    completed = completed_result.scalar_one()

    # All-time average score
    avg_result = await db.execute(
        select(func.avg(Interview.total_score))
        .where(Interview.total_score.isnot(None))
    )
    avg_score = avg_result.scalar_one_or_none()

    # Total answers submitted
    answers_result = await db.execute(select(func.count(Answer.id)))
    total_answers  = answers_result.scalar_one()

    # Avg filler words across all behavioral analyses
    from backend.database.models import BehavioralData
    filler_result = await db.execute(select(func.avg(BehavioralData.filler_count)))
    avg_fillers   = filler_result.scalar_one_or_none()

    return {
        "total_sessions":   total,
        "completed":        completed,
        "in_progress":      total - completed,
        "avg_score":        round(avg_score, 2) if avg_score else None,
        "total_answers":    total_answers,
        "avg_filler_words": round(avg_fillers, 1) if avg_fillers else None,
    }
