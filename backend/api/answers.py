"""
backend/api/answers.py
───────────────────────
Answer submission endpoints.

Production improvements over v1:
  - File type validation (whitelist of audio extensions)
  - File size enforcement (AUDIO_MAX_SIZE_MB from config)
  - Audio read in streaming chunks, not fully in memory at once
  - Validation shared via _validate_interview_and_question()
  - Typed exceptions (not bare HTTPException) for all error paths
  - Evaluation/analysis run concurrently with asyncio.gather
  - Audio cleanup on transcription failure
  - Pagination validation on list endpoint
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from backend.database.session import get_db
from backend.database.models import (
    Answer, BehavioralData, Evaluation, Interview, InterviewStatus, Question,
)
from backend.models.schemas import AnswerResponse, AnswerSubmit
from backend.evaluation.llm_evaluator import get_evaluator
from backend.analytics.behavioral import get_analyzer
from backend.speech.transcriber import get_transcriber
from backend.utils.config import settings
from backend.utils.errors import (
    AudioFormatError, AudioTooLargeError, InterviewNotActiveError,
    NotFoundError, TranscriptionError, ValidationAppError,
)

router = APIRouter()

# Allowed audio MIME types / extensions
_ALLOWED_AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".webm", ".flac", ".m4a", ".aac"}


# ──────────────────────────────────────────────
# Shared validation helper
# ──────────────────────────────────────────────
async def _validate_interview_and_question(
    db: AsyncSession,
    interview_id: int,
    question_id: int,
) -> tuple[Interview, Question]:
    """
    Load and validate the interview + question.
    Raises typed AppErrors instead of raw HTTPExceptions.
    """
    interview = await db.get(Interview, interview_id)
    if not interview:
        raise NotFoundError("Interview", interview_id)
    if interview.status != InterviewStatus.ACTIVE:
        raise InterviewNotActiveError(interview_id, interview.status.value)

    question = await db.get(Question, question_id)
    if not question:
        raise NotFoundError("Question", question_id)

    return interview, question


# ──────────────────────────────────────────────
# POST /answers  – Text answer
# ──────────────────────────────────────────────
@router.post("/answers", response_model=AnswerResponse, status_code=201)
async def submit_text_answer(
    payload: AnswerSubmit,
    db: AsyncSession = Depends(get_db),
):
    """
    Submit a typed text answer. Evaluation and behavioral analysis run
    concurrently to minimise latency.
    """
    _, question = await _validate_interview_and_question(
        db, payload.interview_id, payload.question_id
    )

    answer = Answer(
        interview_id=payload.interview_id,
        question_id=payload.question_id,
        answer_text=payload.answer_text,
        input_mode="text",
    )
    db.add(answer)
    await db.flush()
    await db.refresh(answer)

    await _evaluate_and_save(db, answer, question.text, payload.answer_text, 0.0)

    logger.info(
        f"Text answer {answer.id} submitted "
        f"[interview={payload.interview_id}, question={payload.question_id}]"
    )
    return answer


# ──────────────────────────────────────────────
# POST /answers/voice  – Voice answer
# ──────────────────────────────────────────────
@router.post("/answers/voice", response_model=AnswerResponse, status_code=201)
async def submit_voice_answer(
    interview_id: int       = Form(...),
    question_id:  int       = Form(...),
    audio_file:   UploadFile = File(..., description="WAV/MP3/OGG/WEBM audio"),
    db:           AsyncSession = Depends(get_db),
):
    """
    Submit a voice recording. The file is:
      1. Validated for type and size
      2. Saved to disk
      3. Transcribed (faster-whisper)
      4. Evaluated and analysed (concurrent)
    """
    _, question = await _validate_interview_and_question(db, interview_id, question_id)

    # ── File type validation ───────────────────
    original_name = audio_file.filename or "audio"
    ext = Path(original_name).suffix.lower()
    if ext not in _ALLOWED_AUDIO_EXTS:
        raise AudioFormatError(ext or "(no extension)")

    # ── Size check (read with limit) ──────────
    upload_dir = Path(settings.AUDIO_UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)

    filename   = f"{uuid.uuid4()}{ext}"
    audio_path = upload_dir / filename
    max_bytes  = settings.audio_max_bytes
    total_read = 0

    try:
        with audio_path.open("wb") as out_file:
            while True:
                chunk = await audio_file.read(65_536)   # 64 KB chunks
                if not chunk:
                    break
                total_read += len(chunk)
                if total_read > max_bytes:
                    # Clean up partial file before raising
                    out_file.close()
                    audio_path.unlink(missing_ok=True)
                    raise AudioTooLargeError(
                        total_read / 1024 / 1024,
                        settings.AUDIO_MAX_SIZE_MB,
                    )
                out_file.write(chunk)
    except (AudioFormatError, AudioTooLargeError):
        raise
    except OSError as exc:
        raise ValidationAppError(f"Could not save audio file: {exc}") from exc

    # ── Transcribe ────────────────────────────
    answer_text = ""
    duration    = 0.0
    try:
        transcriber   = get_transcriber()
        transcription = await transcriber.transcribe_file(str(audio_path))
        answer_text   = transcription.text.strip()
        duration      = transcription.duration
    except Exception as exc:
        logger.error(f"Transcription failed for {audio_path}: {exc}")
        audio_path.unlink(missing_ok=True)
        raise TranscriptionError(
            "Speech-to-text failed. Check the audio quality and try again."
        ) from exc

    if not answer_text:
        audio_path.unlink(missing_ok=True)
        raise TranscriptionError(
            "No speech detected in the audio file. "
            "Ensure the microphone is working and speak clearly."
        )

    # ── Save answer ───────────────────────────
    answer = Answer(
        interview_id=interview_id,
        question_id=question_id,
        answer_text=answer_text,
        input_mode="voice",
        audio_path=str(audio_path),
    )
    db.add(answer)
    await db.flush()
    await db.refresh(answer)

    await _evaluate_and_save(db, answer, question.text, answer_text, duration)

    logger.info(
        f"Voice answer {answer.id} submitted "
        f"({len(answer_text)} chars, {duration:.1f}s, {total_read/1024:.0f} KB)"
    )
    return answer


# ──────────────────────────────────────────────
# GET /answers/{id}
# ──────────────────────────────────────────────
@router.get("/answers/{answer_id}", response_model=AnswerResponse)
async def get_answer(answer_id: int, db: AsyncSession = Depends(get_db)):
    answer = await db.get(Answer, answer_id)
    if not answer:
        raise NotFoundError("Answer", answer_id)
    return answer


# ──────────────────────────────────────────────
# GET /interviews/{id}/answers
# ──────────────────────────────────────────────
@router.get("/interviews/{interview_id}/answers", response_model=list[AnswerResponse])
async def get_interview_answers(
    interview_id: int,
    skip:  int = 0,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """Return paginated answers for an interview."""
    if limit > settings.PAGE_MAX_LIMIT:
        limit = settings.PAGE_MAX_LIMIT
    if skip < 0:
        skip = 0

    interview = await db.get(Interview, interview_id)
    if not interview:
        raise NotFoundError("Interview", interview_id)

    result = await db.execute(
        select(Answer)
        .where(Answer.interview_id == interview_id)
        .order_by(Answer.submitted_at)
        .offset(skip)
        .limit(limit)
    )
    return result.scalars().all()


# ──────────────────────────────────────────────
# Shared: evaluate + behavioural, concurrently
# ──────────────────────────────────────────────
async def _evaluate_and_save(
    db: AsyncSession,
    answer: Answer,
    question_text: str,
    answer_text: str,
    duration_seconds: float,
) -> None:
    """
    Run LLM evaluation and behavioural analysis concurrently, then persist.
    Each sub-task is isolated – a failure in one does NOT abort the other.
    """

    async def _llm_task():
        try:
            evaluator   = get_evaluator()
            eval_result = await evaluator.evaluate(question_text, answer_text)
            evaluation  = Evaluation(
                answer_id=answer.id,
                score=eval_result.score,
                technical_accuracy=eval_result.technical_accuracy,
                clarity=eval_result.clarity,
                depth=eval_result.depth,
                completeness=eval_result.completeness,
                confidence_score=eval_result.confidence_score,
                strengths=json.dumps(eval_result.strengths),
                weaknesses=json.dumps(eval_result.weaknesses),
                improvement=eval_result.improvement,
                grade=eval_result.grade,
            )
            db.add(evaluation)
            logger.debug(f"LLM evaluation saved for answer {answer.id}")
        except Exception as exc:
            # Log but don't propagate – behavioral analysis should still run
            logger.error(f"LLM evaluation failed for answer {answer.id}: {exc}")

    async def _beh_task():
        try:
            analyzer   = get_analyzer()
            beh_result = analyzer.analyze(answer_text, duration_seconds)
            beh = BehavioralData(
                answer_id=answer.id,
                word_count=beh_result.word_count,
                words_per_minute=beh_result.words_per_minute,
                filler_count=beh_result.filler_count,
                filler_words=json.dumps(beh_result.filler_words),
                filler_ratio=beh_result.filler_ratio,
                pause_count=beh_result.pause_count,
                avg_sentence_len=beh_result.avg_sentence_len,
                readability_score=beh_result.readability_score,
                confidence_est=beh_result.confidence_est,
            )
            db.add(beh)
            logger.debug(f"Behavioral analysis saved for answer {answer.id}")
        except Exception as exc:
            logger.error(f"Behavioral analysis failed for answer {answer.id}: {exc}")

    # Run both concurrently
    await asyncio.gather(_llm_task(), _beh_task())
    await db.flush()
