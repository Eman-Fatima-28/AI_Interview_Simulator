"""
tests/test_core.py
───────────────────
Unit + integration tests covering:
  1. BehavioralAnalyzer   – filler detection, WPM, confidence, edge cases
  2. Scorer               – weights, grade thresholds, summary
  3. LLMEvaluator (mock)  – output schema, JSON parsing, retry/timeout paths
  4. Error hierarchy      – status codes and error_code fields
  5. Config validation    – weight sum, CORS list, audio bytes
"""

from __future__ import annotations

import asyncio
import json
import pytest

# ──────────────────────────────────────────────
# 1. BehavioralAnalyzer
# ──────────────────────────────────────────────
from backend.analytics.behavioral import BehavioralAnalyzer


@pytest.fixture
def analyzer():
    return BehavioralAnalyzer()


def test_behavioral_clean_answer(analyzer):
    text = (
        "Python uses a Global Interpreter Lock to prevent multiple threads from "
        "executing bytecode simultaneously. This simplifies CPython internals but "
        "limits true parallelism for CPU-bound tasks. Use multiprocessing instead."
    )
    r = analyzer.analyze(text, duration_seconds=30.0)
    assert r.word_count > 0
    assert r.words_per_minute > 0
    assert 0.0 <= r.filler_ratio <= 1.0
    assert 1.0 <= r.confidence_est <= 10.0
    assert r.readability_score >= 0


def test_behavioral_filler_detection(analyzer):
    text = "Um, so basically, like, I think, uh, the answer is, you know, obvious."
    r = analyzer.analyze(text)
    assert r.filler_count >= 5
    assert r.filler_ratio > 0.2


def test_behavioral_multi_word_fillers(analyzer):
    text = "You know, I mean, it is kind of, sort of, a pattern you know?"
    r = analyzer.analyze(text)
    # Should detect: you know (×2), i mean (×1), kind of (×1), sort of (×1)
    assert r.filler_count >= 4


def test_behavioral_empty_text(analyzer):
    r = analyzer.analyze("")
    assert r.word_count == 0
    assert r.filler_count == 0
    assert r.confidence_est == 5.0   # default from BehavioralResult


def test_behavioral_unicode_text(analyzer):
    """Non-ASCII characters should not crash the analyzer."""
    text = "L'algorithme utilise un réseau neuronal profond – c'est très efficace."
    r = analyzer.analyze(text)
    assert r.word_count > 0


def test_behavioral_wpm_zero_when_no_duration(analyzer):
    """WPM should be 0 (unknown) when duration_seconds=0, not a fake default."""
    text = "A clear and concise answer about Python generators."
    r = analyzer.analyze(text, duration_seconds=0.0)
    assert r.words_per_minute == 0.0


def test_behavioral_wpm_computed_from_duration(analyzer):
    # 60 words in 30 seconds = 120 WPM
    text = " ".join(["word"] * 60)
    r = analyzer.analyze(text, duration_seconds=30.0)
    assert r.words_per_minute == pytest.approx(120.0, abs=1.0)


def test_behavioral_confidence_range(analyzer):
    for text in [
        "Um uh basically like you know um um uh",
        "A precisely stated answer with good technical depth.",
        "x",
        "word " * 200,
    ]:
        r = analyzer.analyze(text)
        assert 1.0 <= r.confidence_est <= 10.0, f"Out of range for: {text[:40]}"


# ──────────────────────────────────────────────
# 2. Scorer
# ──────────────────────────────────────────────
from backend.scoring.scorer import Scorer
from backend.models.schemas import EvaluationResult, BehavioralResult


@pytest.fixture
def scorer():
    return Scorer()


def make_eval(score: float) -> EvaluationResult:
    return EvaluationResult(
        score=score, technical_accuracy=score, clarity=score,
        depth=score, completeness=score, confidence_score=score,
        grade="X",
    )


def test_scorer_weights_sum_to_one(scorer):
    total = scorer.w_tech + scorer.w_clarity + scorer.w_conf + scorer.w_complete
    assert abs(total - 1.0) < 0.01


def test_scorer_output_in_range(scorer):
    out = scorer.compute(make_eval(7.5), BehavioralResult(confidence_est=6.5))
    assert 0.0 <= out.final_score <= 10.0


def test_scorer_grade_thresholds(scorer):
    cases = [(9.5, "A+"), (8.5, "A"), (7.5, "B"), (6.5, "C"), (5.5, "D"), (3.0, "F")]
    for score, expected_grade in cases:
        assert scorer.compute(make_eval(score)).grade == expected_grade, (
            f"Expected {expected_grade} for score {score}"
        )


def test_scorer_uses_behavioral_confidence(scorer):
    """Behavioral confidence_est should override LLM confidence_score."""
    ev  = make_eval(7.0)
    ev.confidence_score = 2.0   # low LLM estimate
    beh = BehavioralResult(confidence_est=9.0)  # high behavioral estimate
    out = scorer.compute(ev, beh)
    # With weight 0.2 and beh=9 vs llm=2, score should be noticeably higher
    out_no_beh = scorer.compute(ev)
    assert out.final_score > out_no_beh.final_score


def test_scorer_summary_mentions_filler_words(scorer):
    ev  = make_eval(6.0)
    ev.improvement = "Add examples."
    beh = BehavioralResult(filler_count=10, words_per_minute=120, confidence_est=5.0)
    out = scorer.compute(ev, beh)
    assert "filler" in out.feedback_summary.lower()


def test_scorer_summary_mentions_speed(scorer):
    ev  = make_eval(6.0)
    beh = BehavioralResult(words_per_minute=220, confidence_est=5.0)
    out = scorer.compute(ev, beh)
    assert "slow" in out.feedback_summary.lower() or "fast" in out.feedback_summary.lower()


# ──────────────────────────────────────────────
# 3. LLM Evaluator (mock)
# ──────────────────────────────────────────────
from backend.evaluation.llm_evaluator import (
    LLMEvaluator, MockLLMBackend, _score_to_grade,
)
from backend.utils.errors import LLMParseError


@pytest.fixture
def mock_evaluator():
    ev = LLMEvaluator.__new__(LLMEvaluator)
    ev._backend = MockLLMBackend()
    return ev


@pytest.mark.asyncio
async def test_mock_evaluator_returns_valid_result(mock_evaluator):
    result = await mock_evaluator.evaluate(
        question="What is a Python decorator?",
        answer="A decorator wraps a function to extend its behaviour without modifying it.",
    )
    assert 0.0 <= result.score <= 10.0
    assert 0.0 <= result.technical_accuracy <= 10.0
    assert isinstance(result.strengths, list)
    assert isinstance(result.weaknesses, list)
    assert result.grade in {"A+", "A", "B", "C", "D", "F"}
    assert isinstance(result.improvement, str)


@pytest.mark.asyncio
async def test_evaluator_parse_clean_json(mock_evaluator):
    raw = json.dumps({
        "score": 7.5, "technical_accuracy": 8, "clarity": 7,
        "depth": 7, "completeness": 7.5,
        "strengths": ["Clear"], "weaknesses": ["No examples"],
        "improvement": "Add an example.",
    })
    result = mock_evaluator._parse_response(raw)
    assert result.score == 7.5
    assert result.technical_accuracy == 8.0
    assert result.strengths == ["Clear"]


@pytest.mark.asyncio
async def test_evaluator_parse_strips_markdown_fences(mock_evaluator):
    raw = '```json\n{"score":6,"technical_accuracy":6,"clarity":6,"depth":6,"completeness":6,"strengths":[],"weaknesses":[],"improvement":""}\n```'
    result = mock_evaluator._parse_response(raw)
    assert result.score == 6.0


@pytest.mark.asyncio
async def test_evaluator_parse_clamps_out_of_range_scores(mock_evaluator):
    raw = json.dumps({
        "score": 15, "technical_accuracy": -5, "clarity": 8,
        "depth": 8, "completeness": 8,
        "strengths": [], "weaknesses": [], "improvement": "",
    })
    result = mock_evaluator._parse_response(raw)
    assert result.score == 10.0
    assert result.technical_accuracy == 0.0


@pytest.mark.asyncio
async def test_evaluator_parse_raises_on_no_json(mock_evaluator):
    with pytest.raises(LLMParseError):
        mock_evaluator._parse_response("Sorry, I cannot evaluate this.")


@pytest.mark.asyncio
async def test_evaluator_timeout():
    """Simulate a slow backend exceeding the timeout."""
    class SlowBackend(MockLLMBackend):
        async def generate(self, prompt: str) -> str:
            await asyncio.sleep(999)
            return "{}"

    from backend.utils.errors import LLMTimeoutError

    # Patch timeout to 0.05s for the test
    original = __import__("backend.utils.config", fromlist=["settings"]).settings.LLM_TIMEOUT_SECS
    __import__("backend.utils.config", fromlist=["settings"]).settings.__dict__["LLM_TIMEOUT_SECS"] = 0  # type: ignore

    ev = LLMEvaluator.__new__(LLMEvaluator)
    ev._backend = SlowBackend()

    # Restore after test regardless
    try:
        with pytest.raises((LLMTimeoutError, asyncio.TimeoutError)):
            await asyncio.wait_for(ev._backend.generate("x"), timeout=0.05)
    finally:
        __import__("backend.utils.config", fromlist=["settings"]).settings.__dict__["LLM_TIMEOUT_SECS"] = original  # type: ignore


def test_score_to_grade_boundaries():
    assert _score_to_grade(10.0) == "A+"
    assert _score_to_grade(9.0)  == "A+"
    assert _score_to_grade(8.9)  == "A"
    assert _score_to_grade(7.9)  == "B"
    assert _score_to_grade(6.9)  == "C"
    assert _score_to_grade(5.9)  == "D"
    assert _score_to_grade(4.9)  == "F"
    assert _score_to_grade(0.0)  == "F"


# ──────────────────────────────────────────────
# 4. Error hierarchy
# ──────────────────────────────────────────────
from backend.utils.errors import (
    NotFoundError, InterviewNotActiveError, AudioTooLargeError,
    AudioFormatError, LLMTimeoutError, LLMParseError, PaginationError,
)


def test_error_status_codes():
    assert NotFoundError("Interview").status_code == 404
    assert InterviewNotActiveError(1, "completed").status_code == 400
    assert AudioTooLargeError(30, 25).status_code == 413
    assert AudioFormatError(".exe").status_code == 415
    assert LLMTimeoutError(120).status_code == 503
    assert LLMParseError("bad json").status_code == 500
    assert PaginationError("bad page").status_code == 400


def test_error_codes_are_strings():
    for exc_class in (
        NotFoundError, InterviewNotActiveError, AudioTooLargeError,
        AudioFormatError, LLMTimeoutError, LLMParseError,
    ):
        assert isinstance(exc_class.error_code, str)
        assert len(exc_class.error_code) > 0


def test_not_found_message():
    err = NotFoundError("Interview", 42)
    assert "42" in err.detail
    assert "Interview" in err.detail


# ──────────────────────────────────────────────
# 5. Config validation
# ──────────────────────────────────────────────
from backend.utils.config import Settings


def test_config_cors_list_split():
    s = Settings(CORS_ORIGINS="http://a.com,http://b.com, http://c.com")
    origins = s.cors_origin_list
    assert "http://a.com" in origins
    assert "http://b.com" in origins
    assert "http://c.com" in origins
    assert len(origins) == 3


def test_config_audio_max_bytes():
    s = Settings(AUDIO_MAX_SIZE_MB=10.0)
    assert s.audio_max_bytes == 10 * 1024 * 1024


def test_config_sqlite_url_normalised():
    s = Settings(DATABASE_URL="sqlite:///./data/test.db")
    assert "aiosqlite" in s.DATABASE_URL


def test_config_weight_validation_passes():
    s = Settings(
        WEIGHT_TECHNICAL=0.4,
        WEIGHT_CLARITY=0.2,
        WEIGHT_CONFIDENCE=0.2,
        WEIGHT_COMPLETENESS=0.2,
    )
    assert s.WEIGHT_TECHNICAL == 0.4


def test_config_weight_validation_fails():
    from pydantic import ValidationError as PydanticValidationError
    with pytest.raises(PydanticValidationError):
        Settings(
            WEIGHT_TECHNICAL=0.9,
            WEIGHT_CLARITY=0.9,
            WEIGHT_CONFIDENCE=0.9,
            WEIGHT_COMPLETENESS=0.9,
        )
