"""
backend/scoring/scorer.py
──────────────────────────
Scoring engine that converts raw LLM evaluation metrics into
a final weighted score, letter grade, and summary label.

Formula (configurable via .env):
  Final = 0.40 * technical_accuracy
        + 0.20 * clarity
        + 0.20 * confidence
        + 0.20 * completeness
"""

from dataclasses import dataclass
from loguru import logger

from backend.utils.config import settings
from backend.models.schemas import EvaluationResult, BehavioralResult


@dataclass
class ScoringOutput:
    """Final scored result combining LLM eval + behavioral data."""
    final_score:       float
    grade:             str
    label:             str       # e.g. "Excellent", "Needs Improvement"
    technical_score:   float
    clarity_score:     float
    confidence_score:  float
    completeness_score: float
    feedback_summary:  str


class Scorer:
    """
    Computes a final weighted score from evaluation + behavioral data.

    Weights are loaded from .env so they can be tuned without code changes.
    """

    def __init__(self):
        self.w_tech     = settings.WEIGHT_TECHNICAL
        self.w_clarity  = settings.WEIGHT_CLARITY
        self.w_conf     = settings.WEIGHT_CONFIDENCE
        self.w_complete = settings.WEIGHT_COMPLETENESS

        # Validate weights sum to ~1.0
        total = self.w_tech + self.w_clarity + self.w_conf + self.w_complete
        if abs(total - 1.0) > 0.01:
            logger.warning(f"Scoring weights sum to {total:.2f}, not 1.0 – normalising")
            self.w_tech     /= total
            self.w_clarity  /= total
            self.w_conf     /= total
            self.w_complete /= total

    def compute(
        self,
        evaluation: EvaluationResult,
        behavioral: BehavioralResult | None = None,
    ) -> ScoringOutput:
        """
        Compute the final score.

        Args:
            evaluation : LLM evaluation result
            behavioral : Speech/behavioral analysis (optional)

        Returns:
            ScoringOutput with final_score, grade, label, and summary
        """
        # Use behavioral confidence if available, else LLM estimate
        confidence = (
            behavioral.confidence_est
            if behavioral is not None
            else evaluation.confidence_score
        )

        final = (
            self.w_tech     * evaluation.technical_accuracy
            + self.w_clarity  * evaluation.clarity
            + self.w_conf     * confidence
            + self.w_complete * evaluation.completeness
        )
        final = round(min(10.0, max(0.0, final)), 2)

        grade = self._to_grade(final)
        label = self._to_label(final)
        summary = self._build_summary(evaluation, behavioral, final, grade)

        logger.debug(f"Score computed: {final} ({grade})")
        return ScoringOutput(
            final_score=final,
            grade=grade,
            label=label,
            technical_score=evaluation.technical_accuracy,
            clarity_score=evaluation.clarity,
            confidence_score=confidence,
            completeness_score=evaluation.completeness,
            feedback_summary=summary,
        )

    # ─────────────────────────────────────────
    # Private helpers
    # ─────────────────────────────────────────
    @staticmethod
    def _to_grade(score: float) -> str:
        if score >= 9.0: return "A+"
        if score >= 8.0: return "A"
        if score >= 7.0: return "B"
        if score >= 6.0: return "C"
        if score >= 5.0: return "D"
        return "F"

    @staticmethod
    def _to_label(score: float) -> str:
        if score >= 9.0: return "Outstanding"
        if score >= 8.0: return "Excellent"
        if score >= 7.0: return "Good"
        if score >= 6.0: return "Satisfactory"
        if score >= 5.0: return "Needs Improvement"
        return "Unsatisfactory"

    @staticmethod
    def _build_summary(
        eval: EvaluationResult,
        beh: BehavioralResult | None,
        score: float,
        grade: str,
    ) -> str:
        parts = [f"Overall grade: {grade} ({score}/10)."]

        if eval.strengths:
            parts.append("Strengths: " + "; ".join(eval.strengths[:2]) + ".")

        if eval.weaknesses:
            parts.append("Areas to improve: " + "; ".join(eval.weaknesses[:2]) + ".")

        if beh and beh.filler_count > 5:
            parts.append(
                f"Speech tip: Reduce filler words ({beh.filler_count} detected). "
                "Pause confidently instead."
            )

        if beh and beh.words_per_minute > 180:
            parts.append("Speech tip: Slow down – you spoke faster than 180 WPM.")
        elif beh and beh.words_per_minute > 0 and beh.words_per_minute < 80:
            parts.append("Speech tip: Try to speak a bit faster – aim for 120–160 WPM.")

        if eval.improvement:
            parts.append(f"Next step: {eval.improvement}")

        return " ".join(parts)


# ──────────────────────────────────────────────
# Module-level singleton
# ──────────────────────────────────────────────
_scorer: Scorer | None = None


def get_scorer() -> Scorer:
    global _scorer
    if _scorer is None:
        _scorer = Scorer()
    return _scorer
