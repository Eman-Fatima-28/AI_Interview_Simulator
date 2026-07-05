"""
backend/api/feedback.py
────────────────────────
Feedback retrieval endpoints.

Routes:
  GET /feedback/answer/{answer_id}      – Full feedback for one answer
  GET /feedback/interview/{interview_id} – Aggregated feedback for session
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger
import json

from backend.database.session import get_db
from backend.database.models import Answer, Evaluation, BehavioralData, Interview
from backend.models.schemas import (
    FeedbackResponse, AnswerResponse, EvaluationResponse, BehavioralResponse
)
from backend.scoring.scorer import get_scorer

router = APIRouter()


# ──────────────────────────────────────────────
# GET /feedback/answer/{answer_id}
# ──────────────────────────────────────────────
@router.get("/feedback/answer/{answer_id}", response_model=FeedbackResponse)
async def get_answer_feedback(
    answer_id: int,
    db: AsyncSession = Depends(get_db),
):
    """
    Return complete feedback for a single answer, including:
      - The answer itself
      - LLM evaluation scores and comments
      - Behavioral analysis (filler words, WPM, etc.)
    """
    answer = await db.get(Answer, answer_id)
    if not answer:
        raise HTTPException(status_code=404, detail="Answer not found")

    # Load evaluation
    eval_row = await _load_evaluation(db, answer_id)
    beh_row  = await _load_behavioral(db, answer_id)

    return FeedbackResponse(
        answer=answer,
        evaluation=eval_row,
        behavioral=beh_row,
    )


# ──────────────────────────────────────────────
# GET /feedback/interview/{interview_id}
# ──────────────────────────────────────────────
@router.get("/feedback/interview/{interview_id}")
async def get_interview_feedback(
    interview_id: int,
    db: AsyncSession = Depends(get_db),
):
    """
    Return aggregated feedback for a complete interview session.

    Includes:
      - Per-answer scores
      - Overall session averages
      - Top strengths and weaknesses
      - Final grade with improvement roadmap
    """
    interview = await db.get(Interview, interview_id)
    if not interview:
        raise HTTPException(status_code=404, detail="Interview not found")

    # Get all answers with evaluations
    answers_result = await db.execute(
        select(Answer).where(Answer.interview_id == interview_id)
        .order_by(Answer.submitted_at)
    )
    answers = answers_result.scalars().all()
    if not answers:
        return {"interview_id": interview_id, "message": "No answers submitted yet"}

    # Build per-answer feedback
    answer_feedbacks = []
    all_scores       = []
    all_strengths    = []
    all_weaknesses   = []

    for ans in answers:
        eval_row = await _load_evaluation(db, ans.id)
        beh_row  = await _load_behavioral(db, ans.id)

        if eval_row:
            all_scores.append(eval_row.score)
            all_strengths.extend(eval_row.strengths)
            all_weaknesses.extend(eval_row.weaknesses)

        answer_feedbacks.append({
            "answer_id":    ans.id,
            "question_id":  ans.question_id,
            "answer_text":  ans.answer_text[:200] + "…" if len(ans.answer_text) > 200 else ans.answer_text,
            "score":        eval_row.score if eval_row else None,
            "grade":        eval_row.grade if eval_row else None,
            "filler_count": beh_row.filler_count if beh_row else None,
            "wpm":          beh_row.words_per_minute if beh_row else None,
        })

    # Aggregate
    avg_score = round(sum(all_scores) / len(all_scores), 2) if all_scores else 0.0

    # Deduplicate and count most common feedback points
    strength_freq:  dict[str, int] = {}
    weakness_freq:  dict[str, int] = {}
    for s in all_strengths:
        strength_freq[s] = strength_freq.get(s, 0) + 1
    for w in all_weaknesses:
        weakness_freq[w] = weakness_freq.get(w, 0) + 1

    top_strengths  = sorted(strength_freq,  key=strength_freq.get,  reverse=True)[:3]
    top_weaknesses = sorted(weakness_freq,  key=weakness_freq.get,  reverse=True)[:3]

    return {
        "interview_id":   interview_id,
        "title":          interview.title,
        "domain":         interview.domain,
        "status":         interview.status,
        "avg_score":      avg_score,
        "grade":          _score_to_grade(avg_score),
        "total_answers":  len(answers),
        "top_strengths":  top_strengths,
        "top_weaknesses": top_weaknesses,
        "answers":        answer_feedbacks,
    }


# ──────────────────────────────────────────────
# Private helpers
# ──────────────────────────────────────────────
async def _load_evaluation(db: AsyncSession, answer_id: int) -> EvaluationResponse | None:
    result = await db.execute(
        select(Evaluation).where(Evaluation.answer_id == answer_id)
    )
    row = result.scalar_one_or_none()
    if not row:
        return None
    return EvaluationResponse.model_validate(row)


async def _load_behavioral(db: AsyncSession, answer_id: int) -> BehavioralResponse | None:
    result = await db.execute(
        select(BehavioralData).where(BehavioralData.answer_id == answer_id)
    )
    row = result.scalar_one_or_none()
    if not row:
        return None
    return BehavioralResponse.model_validate(row)


def _score_to_grade(score: float) -> str:
    if score >= 9: return "A+"
    if score >= 8: return "A"
    if score >= 7: return "B"
    if score >= 6: return "C"
    if score >= 5: return "D"
    return "F"
