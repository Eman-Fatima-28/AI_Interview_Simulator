"""
backend/models/schemas.py
──────────────────────────
Pydantic v2 models used for:
  - API request validation
  - API response serialisation
  - Internal data transfer objects (DTOs)
"""

import json
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field, field_validator


# ──────────────────────────────────────────────
# Interview Schemas
# ──────────────────────────────────────────────
class InterviewCreate(BaseModel):
    title:  str = Field(default="Practice Interview", max_length=200)
    domain: str = Field(default="general", description="e.g. python, data-science, hr")


class InterviewResponse(BaseModel):
    id:           int
    title:        str
    domain:       str
    status:       str
    total_score:  float | None = None
    grade:        str | None   = None
    started_at:   datetime
    completed_at: datetime | None = None

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Question Schemas
# ──────────────────────────────────────────────
class QuestionResponse(BaseModel):
    id:         int
    text:       str
    category:   str
    difficulty: str
    domain:     str

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Answer Schemas
# ──────────────────────────────────────────────
class AnswerSubmit(BaseModel):
    interview_id: int
    question_id:  int
    answer_text:  str  = Field(min_length=5, description="The candidate's answer")
    input_mode:   str  = Field(default="text", pattern="^(text|voice)$")


class AnswerResponse(BaseModel):
    id:           int
    interview_id: int
    question_id:  int
    answer_text:  str
    input_mode:   str
    submitted_at: datetime

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Evaluation Schemas
# ──────────────────────────────────────────────
class EvaluationResult(BaseModel):
    """Structured output from the LLM evaluator."""
    score:              float = Field(ge=0, le=10)
    technical_accuracy: float = Field(ge=0, le=10)
    clarity:            float = Field(ge=0, le=10)
    depth:              float = Field(ge=0, le=10)
    completeness:       float = Field(ge=0, le=10)
    confidence_score:   float = Field(ge=0, le=10, default=5.0)
    strengths:          list[str] = []
    weaknesses:         list[str] = []
    improvement:        str = ""
    grade:              str = "C"


class EvaluationResponse(BaseModel):
    id:                 int
    answer_id:          int
    score:              float
    technical_accuracy: float
    clarity:            float
    depth:              float
    completeness:       float
    confidence_score:   float
    strengths:          list[str]
    weaknesses:         list[str]
    improvement:        str
    grade:              str
    evaluated_at:       datetime

    @field_validator("strengths", "weaknesses", mode="before")
    @classmethod
    def parse_json_list(cls, v: Any) -> list[str]:
        """Convert stored JSON string back to list."""
        if isinstance(v, str):
            return json.loads(v)
        return v

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Behavioral Analysis Schemas
# ──────────────────────────────────────────────
class BehavioralResult(BaseModel):
    word_count:        int   = 0
    words_per_minute:  float = 0.0
    filler_count:      int   = 0
    filler_words:      list[str] = []
    filler_ratio:      float = 0.0
    pause_count:       int   = 0
    avg_sentence_len:  float = 0.0
    readability_score: float = 0.0
    confidence_est:    float = 5.0


class BehavioralResponse(BaseModel):
    id:                int
    answer_id:         int
    word_count:        int
    words_per_minute:  float
    filler_count:      int
    filler_words:      list[str]
    filler_ratio:      float
    avg_sentence_len:  float
    readability_score: float
    confidence_est:    float
    analyzed_at:       datetime

    @field_validator("filler_words", mode="before")
    @classmethod
    def parse_json_list(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            return json.loads(v)
        return v

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Full Feedback Response (combined)
# ──────────────────────────────────────────────
class FeedbackResponse(BaseModel):
    answer:     AnswerResponse
    evaluation: EvaluationResponse | None = None
    behavioral: BehavioralResponse | None = None


# ──────────────────────────────────────────────
# History / Progress Schemas
# ──────────────────────────────────────────────
class InterviewHistoryItem(BaseModel):
    interview:   InterviewResponse
    answer_count: int
    avg_score:   float | None = None


class ProgressSummary(BaseModel):
    total_interviews:   int
    completed:          int
    avg_score:          float
    best_score:         float
    recent_grade:       str | None = None
    improvement_trend:  str        = "stable"   # improving | stable | declining


# ──────────────────────────────────────────────
# Speech-to-Text
# ──────────────────────────────────────────────
class TranscriptionResult(BaseModel):
    text:     str
    language: str = "en"
    duration: float = 0.0


# ──────────────────────────────────────────────
# Generic API Response Wrapper
# ──────────────────────────────────────────────
class APIResponse(BaseModel):
    success: bool = True
    message: str  = "OK"
    data:    Any  = None
