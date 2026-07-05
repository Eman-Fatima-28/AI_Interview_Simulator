"""
backend/database/models.py
───────────────────────────
SQLAlchemy ORM models.

Tables:
  - users            : registered users (optional auth)
  - interviews       : interview sessions
  - questions        : question bank
  - answers          : user answers per session
  - evaluations      : LLM evaluation results
  - behavioral_data  : speech/body language analysis
"""

import enum
from datetime import datetime
from sqlalchemy import (
    Boolean, DateTime, Enum, Float, ForeignKey,
    Integer, String, Text, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.session import Base


# ──────────────────────────────────────────────
# Enumerations
# ──────────────────────────────────────────────
class InterviewStatus(str, enum.Enum):
    PENDING   = "pending"
    ACTIVE    = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class QuestionCategory(str, enum.Enum):
    TECHNICAL   = "technical"
    BEHAVIORAL  = "behavioral"
    HR          = "hr"
    SITUATIONAL = "situational"


class DifficultyLevel(str, enum.Enum):
    EASY   = "easy"
    MEDIUM = "medium"
    HARD   = "hard"


# ──────────────────────────────────────────────
# User
# ──────────────────────────────────────────────
class User(Base):
    __tablename__ = "users"

    id:         Mapped[int]      = mapped_column(Integer, primary_key=True)
    username:   Mapped[str]      = mapped_column(String(100), unique=True, nullable=False)
    email:      Mapped[str]      = mapped_column(String(255), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    is_active:  Mapped[bool]     = mapped_column(Boolean, default=True)

    # Relationships
    interviews: Mapped[list["Interview"]] = relationship(back_populates="user")


# ──────────────────────────────────────────────
# Question Bank
# ──────────────────────────────────────────────
class Question(Base):
    __tablename__ = "questions"

    id:           Mapped[int]              = mapped_column(Integer, primary_key=True)
    text:         Mapped[str]              = mapped_column(Text, nullable=False)
    category:     Mapped[QuestionCategory] = mapped_column(Enum(QuestionCategory))
    difficulty:   Mapped[DifficultyLevel]  = mapped_column(Enum(DifficultyLevel))
    domain:       Mapped[str]              = mapped_column(String(100), default="general")
    ideal_answer: Mapped[str | None]       = mapped_column(Text, nullable=True)
    created_at:   Mapped[datetime]         = mapped_column(DateTime, default=func.now())

    # Relationships
    answers: Mapped[list["Answer"]] = relationship(back_populates="question")


# ──────────────────────────────────────────────
# Interview Session
# ──────────────────────────────────────────────
class Interview(Base):
    __tablename__ = "interviews"

    id:           Mapped[int]             = mapped_column(Integer, primary_key=True)
    user_id:      Mapped[int | None]      = mapped_column(ForeignKey("users.id"), nullable=True)
    title:        Mapped[str]             = mapped_column(String(200), default="Interview Session")
    domain:       Mapped[str]             = mapped_column(String(100), default="general")
    status:       Mapped[InterviewStatus] = mapped_column(Enum(InterviewStatus), default=InterviewStatus.PENDING)
    total_score:  Mapped[float | None]    = mapped_column(Float, nullable=True)
    grade:        Mapped[str | None]      = mapped_column(String(5), nullable=True)
    started_at:   Mapped[datetime]        = mapped_column(DateTime, default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    user:    Mapped["User | None"]  = relationship(back_populates="interviews")
    answers: Mapped[list["Answer"]] = relationship(back_populates="interview", cascade="all, delete-orphan")


# ──────────────────────────────────────────────
# User Answer
# ──────────────────────────────────────────────
class Answer(Base):
    __tablename__ = "answers"

    id:           Mapped[int]          = mapped_column(Integer, primary_key=True)
    interview_id: Mapped[int]          = mapped_column(ForeignKey("interviews.id"), nullable=False)
    question_id:  Mapped[int]          = mapped_column(ForeignKey("questions.id"), nullable=False)
    answer_text:  Mapped[str]          = mapped_column(Text, nullable=False)
    input_mode:   Mapped[str]          = mapped_column(String(20), default="text")  # "text" | "voice"
    audio_path:   Mapped[str | None]   = mapped_column(String(500), nullable=True)
    submitted_at: Mapped[datetime]     = mapped_column(DateTime, default=func.now())

    # Relationships
    interview:      Mapped["Interview"]             = relationship(back_populates="answers")
    question:       Mapped["Question"]              = relationship(back_populates="answers")
    evaluation:     Mapped["Evaluation | None"]     = relationship(back_populates="answer", uselist=False, cascade="all, delete-orphan")
    behavioral_data: Mapped["BehavioralData | None"] = relationship(back_populates="answer", uselist=False, cascade="all, delete-orphan")


# ──────────────────────────────────────────────
# LLM Evaluation Result
# ──────────────────────────────────────────────
class Evaluation(Base):
    __tablename__ = "evaluations"

    id:                Mapped[int]        = mapped_column(Integer, primary_key=True)
    answer_id:         Mapped[int]        = mapped_column(ForeignKey("answers.id"), unique=True)
    score:             Mapped[float]      = mapped_column(Float)
    technical_accuracy: Mapped[float]    = mapped_column(Float)
    clarity:           Mapped[float]      = mapped_column(Float)
    depth:             Mapped[float]      = mapped_column(Float)
    completeness:      Mapped[float]      = mapped_column(Float)
    confidence_score:  Mapped[float]      = mapped_column(Float, default=5.0)
    strengths:         Mapped[str]        = mapped_column(Text, default="[]")  # JSON list
    weaknesses:        Mapped[str]        = mapped_column(Text, default="[]")  # JSON list
    improvement:       Mapped[str]        = mapped_column(Text, default="")
    grade:             Mapped[str]        = mapped_column(String(5))
    raw_llm_response:  Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at:      Mapped[datetime]   = mapped_column(DateTime, default=func.now())

    # Relationships
    answer: Mapped["Answer"] = relationship(back_populates="evaluation")


# ──────────────────────────────────────────────
# Behavioral / Speech Analysis Data
# ──────────────────────────────────────────────
class BehavioralData(Base):
    __tablename__ = "behavioral_data"

    id:               Mapped[int]        = mapped_column(Integer, primary_key=True)
    answer_id:        Mapped[int]        = mapped_column(ForeignKey("answers.id"), unique=True)
    word_count:       Mapped[int]        = mapped_column(Integer, default=0)
    words_per_minute: Mapped[float]      = mapped_column(Float, default=0.0)
    filler_count:     Mapped[int]        = mapped_column(Integer, default=0)
    filler_words:     Mapped[str]        = mapped_column(Text, default="[]")   # JSON list
    filler_ratio:     Mapped[float]      = mapped_column(Float, default=0.0)
    pause_count:      Mapped[int]        = mapped_column(Integer, default=0)
    avg_sentence_len: Mapped[float]      = mapped_column(Float, default=0.0)
    readability_score: Mapped[float]     = mapped_column(Float, default=0.0)
    confidence_est:   Mapped[float]      = mapped_column(Float, default=5.0)   # 1-10
    analyzed_at:      Mapped[datetime]   = mapped_column(DateTime, default=func.now())

    # Relationships
    answer: Mapped["Answer"] = relationship(back_populates="behavioral_data")
