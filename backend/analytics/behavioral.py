"""
backend/analytics/behavioral.py
─────────────────────────────────
Behavioral & speech quality analysis.

Production improvements over v1:
  - Non-ASCII / unicode text handled safely (normalize before analysis)
  - WPM=0 when duration is unknown (not hardcoded 130) with `wpm_estimated` flag
  - Multi-word filler detection uses compiled regex (not repeated re.findall)
  - Confidence estimator uses a named dataclass for transparency
  - All arithmetic guarded against ZeroDivisionError explicitly
  - Module-level singleton uses threading.Lock for safety
"""

from __future__ import annotations

import re
import threading
import unicodedata
from dataclasses import dataclass

from loguru import logger

from backend.models.schemas import BehavioralResult


# ──────────────────────────────────────────────
# Filler word dictionary
# ──────────────────────────────────────────────
_SINGLE_FILLERS = frozenset({
    "um", "uh", "er", "ah", "hmm",
    "like", "basically", "literally", "actually", "honestly",
    "right", "okay", "so", "well",
})

_MULTI_FILLERS: list[tuple[str, re.Pattern]] = [
    (phrase, re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE))
    for phrase in (
        "you know", "i mean", "kind of", "sort of",
        "you see", "at the end of the day",
    )
]


def _normalize(text: str) -> str:
    """Normalize unicode to ASCII-compatible form and lowercase."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


@dataclass
class _ConfidenceFactors:
    base: float = 7.0
    filler_penalty: float = 0.0
    speed_penalty:  float = 0.0
    structure_bonus: float = 0.0

    @property
    def total(self) -> float:
        return round(
            max(1.0, min(10.0,
                self.base
                - self.filler_penalty
                - self.speed_penalty
                + self.structure_bonus
            )),
            1,
        )


class BehavioralAnalyzer:
    """
    Text-based behavioral analysis for interview answers.

    Computes: filler word rate, WPM, sentence stats, readability, confidence.
    """

    def analyze(self, text: str, duration_seconds: float = 0.0) -> BehavioralResult:
        if not text or not text.strip():
            return BehavioralResult()

        clean   = text.strip()
        normed  = _normalize(clean)
        words   = re.findall(r"\b\w+\b", normed)
        word_count = len(words)
        if word_count == 0:
            return BehavioralResult()

        # Sentences (split on terminal punctuation)
        sentences = [s.strip() for s in re.split(r"[.!?]+", clean) if s.strip()]
        sentence_count = max(1, len(sentences))

        # Filler words
        filler_count, filler_list = self._detect_fillers(normed, words)

        # WPM – only meaningful when we have real duration
        wpm = 0.0
        if duration_seconds > 0:
            wpm = round((word_count / duration_seconds) * 60, 1)
        # Note: we deliberately do NOT substitute a fake default.
        # The UI shows "–" when wpm=0.

        avg_len     = round(word_count / sentence_count, 1)
        readability = self._flesch_kincaid_grade(clean, word_count, sentence_count)
        pause_count = clean.count("...") + clean.count("–") + clean.count(",")

        confidence = self._estimate_confidence(
            filler_ratio=filler_count / word_count,
            wpm=wpm,
            avg_sentence_len=avg_len,
        )

        logger.debug(
            f"Behavioral: words={word_count}, wpm={wpm}, "
            f"fillers={filler_count} ({filler_list}), conf={confidence}"
        )

        return BehavioralResult(
            word_count=word_count,
            words_per_minute=wpm,
            filler_count=filler_count,
            filler_words=filler_list,
            filler_ratio=round(filler_count / word_count, 4),
            pause_count=pause_count,
            avg_sentence_len=avg_len,
            readability_score=readability,
            confidence_est=confidence,
        )

    # ─────────────────────────────────────────
    def _detect_fillers(self, normed: str, words: list[str]) -> tuple[int, list[str]]:
        count = 0
        found: list[str] = []

        for word in words:
            if word in _SINGLE_FILLERS:
                count += 1
                if word not in found:
                    found.append(word)

        for phrase, pattern in _MULTI_FILLERS:
            hits = len(pattern.findall(normed))
            if hits:
                count += hits
                if phrase not in found:
                    found.append(phrase)

        return count, found

    @staticmethod
    def _flesch_kincaid_grade(text: str, word_count: int, sentence_count: int) -> float:
        syllables = sum(
            max(1, len(re.findall(r"[aeiouy]+", w)))
            for w in re.findall(r"\b[a-z]+\b", text.lower())
        )
        try:
            fk = (
                0.39 * (word_count / sentence_count)
                + 11.8 * (syllables / word_count)
                - 15.59
            )
            return round(max(0.0, min(20.0, fk)), 1)
        except ZeroDivisionError:
            return 0.0

    @staticmethod
    def _estimate_confidence(
        filler_ratio: float,
        wpm: float,
        avg_sentence_len: float,
    ) -> float:
        f = _ConfidenceFactors()

        filler_pct = filler_ratio * 100
        if filler_pct > 5:
            f.filler_penalty = min(3.0, (filler_pct - 5) * 0.5)

        if wpm > 0:  # only penalise if we actually have speed data
            if wpm > 200:
                f.speed_penalty = 1.0
            elif wpm < 80:
                f.speed_penalty = 1.5

        if 12 <= avg_sentence_len <= 25:
            f.structure_bonus = 0.5

        return f.total


# ── Thread-safe singleton ─────────────────────
_analyzer: BehavioralAnalyzer | None = None
_analyzer_lock = threading.Lock()


def get_analyzer() -> BehavioralAnalyzer:
    global _analyzer
    if _analyzer is None:
        with _analyzer_lock:
            if _analyzer is None:
                _analyzer = BehavioralAnalyzer()
    return _analyzer
