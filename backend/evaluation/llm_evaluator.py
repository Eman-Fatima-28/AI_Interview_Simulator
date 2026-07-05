"""
backend/evaluation/llm_evaluator.py
─────────────────────────────────────
Local LLM-based answer evaluator.

Production improvements over v1:
  - Thread-safe lazy singleton load (threading.Lock)
  - Generation timeout (asyncio.wait_for)
  - Retry with exponential backoff on JSON parse failure
  - Detailed parse error logging with raw response snippet
  - Separate LLMTimeoutError / LLMParseError exception types
  - Score clamping and strict field validation before returning
"""

from __future__ import annotations

import asyncio
import json
import re
import random
import threading
from abc import ABC, abstractmethod

from loguru import logger

from backend.utils.config import settings
from backend.utils.errors import LLMTimeoutError, LLMParseError, LLMError
from backend.models.schemas import EvaluationResult


# ──────────────────────────────────────────────
# Prompt Template
# ──────────────────────────────────────────────
EVALUATION_PROMPT = """You are an expert technical interviewer with 10+ years of experience.
Evaluate the candidate's answer to the interview question below.

## Interview Question:
{question}

## Candidate's Answer:
{answer}

## Scoring Dimensions (0–10):
- technical_accuracy : factual correctness and technical soundness
- clarity            : how clearly and concisely the answer is expressed
- depth              : depth of explanation and insight shown
- completeness       : how fully the question was addressed

## Instructions:
- Base score on actual answer quality, not length alone.
- Identify 2–3 concrete strengths and 2–3 concrete weaknesses.
- Provide one specific, actionable improvement suggestion.
- Return ONLY a valid JSON object — no markdown fences, no extra text.

## Required JSON format:
{{
  "score": <float 0-10>,
  "technical_accuracy": <float 0-10>,
  "clarity": <float 0-10>,
  "depth": <float 0-10>,
  "completeness": <float 0-10>,
  "strengths": ["<string>", "<string>"],
  "weaknesses": ["<string>", "<string>"],
  "improvement": "<string>"
}}

JSON only:"""


# ──────────────────────────────────────────────
# Abstract backend
# ──────────────────────────────────────────────
class BaseLLMBackend(ABC):
    @abstractmethod
    async def generate(self, prompt: str) -> str:
        """Return raw text for the prompt."""


# ──────────────────────────────────────────────
# Mock backend (development / CI)
# ──────────────────────────────────────────────
class MockLLMBackend(BaseLLMBackend):
    """Deterministic-ish fake evaluations. No model needed."""

    async def generate(self, prompt: str) -> str:
        # Loosely correlate score with answer length
        ans_match = re.search(r"Candidate's Answer:\n(.+?)##", prompt, re.DOTALL)
        ans_len = len(ans_match.group(1).strip()) if ans_match else 50

        base = min(9.0, 4.0 + (ans_len / 200))

        def jitter():
            return round(random.uniform(-0.8, 0.8), 1)

        tech  = round(min(10, max(1, base + jitter())), 1)
        clar  = round(min(10, max(1, base + jitter())), 1)
        depth = round(min(10, max(1, base - 0.5 + jitter())), 1)
        comp  = round(min(10, max(1, base + jitter())), 1)
        score = round((tech * 0.4 + clar * 0.2 + depth * 0.2 + comp * 0.2), 1)

        return json.dumps({
            "score":              score,
            "technical_accuracy": tech,
            "clarity":            clar,
            "depth":              depth,
            "completeness":       comp,
            "strengths": [
                "Demonstrates understanding of the core concept",
                "Answer is logically structured",
            ],
            "weaknesses": [
                "Could include concrete code examples",
                "Edge cases not addressed",
            ],
            "improvement": (
                "Add a real-world example and discuss at least one "
                "edge case or limitation to strengthen your answer."
            ),
        })


# ──────────────────────────────────────────────
# HuggingFace Transformers backend
# ──────────────────────────────────────────────
class TransformersLLMBackend(BaseLLMBackend):
    def __init__(self):
        self._pipe = None
        self._lock = threading.Lock()

    def _load(self):
        """Thread-safe lazy model load."""
        if self._pipe is not None:
            return
        with self._lock:
            if self._pipe is not None:
                return   # double-checked locking
            import torch
            from transformers import pipeline, AutoTokenizer, AutoModelForCausalLM

            logger.info(f"Loading HuggingFace model: {settings.LLM_MODEL_NAME}")
            tokenizer = AutoTokenizer.from_pretrained(settings.LLM_MODEL_NAME)
            model = AutoModelForCausalLM.from_pretrained(
                settings.LLM_MODEL_NAME,
                torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                device_map="auto",
                load_in_4bit=True,
            )
            self._pipe = pipeline(
                "text-generation",
                model=model,
                tokenizer=tokenizer,
                max_new_tokens=settings.LLM_MAX_TOKENS,
                temperature=0.1,
                do_sample=True,
                return_full_text=False,
            )
            logger.info("Transformers model loaded successfully.")

    async def generate(self, prompt: str) -> str:
        loop = asyncio.get_event_loop()
        # Run blocking inference in a thread pool so we don't block the event loop
        def _run():
            self._load()
            outputs = self._pipe(prompt)
            return outputs[0]["generated_text"].strip()

        return await loop.run_in_executor(None, _run)


# ──────────────────────────────────────────────
# llama.cpp backend
# ──────────────────────────────────────────────
class LlamaCppBackend(BaseLLMBackend):
    def __init__(self):
        self._llm  = None
        self._lock = threading.Lock()

    def _load(self):
        if self._llm is not None:
            return
        with self._lock:
            if self._llm is not None:
                return
            import os
            from llama_cpp import Llama

            model_path = settings.LLAMA_MODEL_PATH
            if not os.path.exists(model_path):
                raise LLMError(
                    f"GGUF model not found at '{model_path}'. "
                    "Download from https://huggingface.co/TheBloke and set "
                    "LLAMA_MODEL_PATH in .env."
                )
            logger.info(f"Loading GGUF model: {model_path}")
            self._llm = Llama(
                model_path=model_path,
                n_ctx=4096,
                n_threads=8,
                n_gpu_layers=0,
                verbose=False,
            )
            logger.info("GGUF model loaded.")

    async def generate(self, prompt: str) -> str:
        loop = asyncio.get_event_loop()

        def _run():
            self._load()
            out = self._llm(
                prompt,
                max_tokens=settings.LLM_MAX_TOKENS,
                temperature=0.1,
                stop=["##", "Question:", "Answer:"],
            )
            return out["choices"][0]["text"].strip()

        return await loop.run_in_executor(None, _run)


# ──────────────────────────────────────────────
# Main evaluator
# ──────────────────────────────────────────────
class LLMEvaluator:
    """
    Evaluates interview answers using a local LLM backend.

    Features:
      - asyncio timeout wrapper (raises LLMTimeoutError)
      - Retry on JSON parse failure (up to LLM_MAX_RETRIES)
      - Structured error types so callers can handle them specifically
      - Score clamping so DB constraints are never violated
    """

    def __init__(self):
        self._backend = self._create_backend()

    def _create_backend(self) -> BaseLLMBackend:
        name = settings.LLM_BACKEND
        logger.info(f"LLM backend: {name}")
        if name == "transformers":
            return TransformersLLMBackend()
        if name == "llamacpp":
            return LlamaCppBackend()
        if name == "gemini":
            from backend.evaluation.gemini_backend import GeminiLLMBackend
            return GeminiLLMBackend()
        if name == "groq":                          # ← ADD THIS
            from backend.evaluation.groq_backend import GroqLLMBackend
            return GroqLLMBackend()
        if name != "mock":
            logger.warning(f"Unknown LLM backend '{name}' – falling back to mock.")
            return MockLLMBackend()

    async def evaluate(self, question: str, answer: str) -> EvaluationResult:
        """
        Evaluate a candidate's answer.

        Raises:
            LLMTimeoutError  if generation exceeds LLM_TIMEOUT_SECS
            LLMParseError    if JSON cannot be parsed after all retries
            LLMError         for other backend failures
        """
        prompt = EVALUATION_PROMPT.format(
            question=question.strip(),
            answer=answer.strip(),
        )

        last_exc: Exception | None = None
        for attempt in range(1, settings.LLM_MAX_RETRIES + 2):  # +2: initial + retries
            try:
                raw = await asyncio.wait_for(
                    self._backend.generate(prompt),
                    timeout=settings.LLM_TIMEOUT_SECS,
                )
                result = self._parse_response(raw)
                logger.info(
                    f"Evaluation OK (attempt {attempt}): "
                    f"score={result.score}, grade={result.grade}"
                )
                return result

            except asyncio.TimeoutError:
                raise LLMTimeoutError(settings.LLM_TIMEOUT_SECS)

            except LLMParseError as exc:
                last_exc = exc
                if attempt <= settings.LLM_MAX_RETRIES:
                    wait = 2 ** attempt
                    logger.warning(
                        f"LLM parse failed (attempt {attempt}), retrying in {wait}s…"
                    )
                    await asyncio.sleep(wait)
                continue

            except Exception as exc:
                logger.error(f"LLM backend error: {exc}")
                raise LLMError(f"LLM generation failed: {exc}") from exc

        raise last_exc  # type: ignore[misc]

    def _parse_response(self, raw: str) -> EvaluationResult:
        """
        Extract and validate JSON from LLM output.

        Handles:
          - Markdown code fences (```json … ```)
          - Extra text before/after the JSON object
          - Missing optional fields (filled with defaults)
          - Scores outside [0, 10] (clamped)
        """
        # Strip code fences
        cleaned = re.sub(r"```(?:json)?\s*", "", raw).strip()

        # Find first JSON object
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            snippet = raw[:200].replace("\n", " ")
            raise LLMParseError(
                f"No JSON object found in LLM response. Preview: '{snippet}'"
            )

        try:
            data = json.loads(match.group())
        except json.JSONDecodeError as exc:
            snippet = match.group()[:200].replace("\n", " ")
            raise LLMParseError(
                f"JSON decode error: {exc}. Preview: '{snippet}'"
            ) from exc

        def clamp(key: str, default: float = 5.0) -> float:
            try:
                return round(max(0.0, min(10.0, float(data.get(key, default)))), 2)
            except (TypeError, ValueError):
                logger.warning(f"LLM returned non-numeric value for '{key}', using {default}")
                return default

        score = clamp("score")
        tech  = clamp("technical_accuracy", score)
        clar  = clamp("clarity", score)
        depth = clamp("depth", score)
        comp  = clamp("completeness", score)

        def safe_list(key: str) -> list[str]:
            val = data.get(key, [])
            if not isinstance(val, list):
                return []
            return [str(item) for item in val if item]

        return EvaluationResult(
            score=score,
            technical_accuracy=tech,
            clarity=clar,
            depth=depth,
            completeness=comp,
            strengths=safe_list("strengths"),
            weaknesses=safe_list("weaknesses"),
            improvement=str(data.get("improvement", "")).strip(),
            grade=_score_to_grade(score),
        )


def _score_to_grade(score: float) -> str:
    if score >= 9.0: return "A+"
    if score >= 8.0: return "A"
    if score >= 7.0: return "B"
    if score >= 6.0: return "C"
    if score >= 5.0: return "D"
    return "F"


# ── Thread-safe module-level singleton ────────
_evaluator: LLMEvaluator | None = None
_evaluator_lock = threading.Lock()


def get_evaluator() -> LLMEvaluator:
    global _evaluator
    if _evaluator is None:
        with _evaluator_lock:
            if _evaluator is None:
                _evaluator = LLMEvaluator()
    return _evaluator
