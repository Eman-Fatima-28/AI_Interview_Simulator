"""
backend/evaluation/groq_backend.py
------------------------------------
Groq API backend for LLM evaluation.
Free tier: 14,400 requests/day.
Get your key at: https://console.groq.com
"""

import re
from groq import AsyncGroq
from backend.utils.config import settings
from backend.utils.logger import logger


class GroqLLMBackend:
    def __init__(self):
        if not settings.GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is not set in your .env file.")
        self._client = AsyncGroq(api_key=settings.GROQ_API_KEY)
        logger.info(f"Groq backend initialised ({settings.GROQ_MODEL})")

    async def generate(self, prompt: str) -> str:
        response = await self._client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=1000,
            temperature=0.1,
        )
        text = response.choices[0].message.content.strip()

        # Strip markdown code fences if Groq wraps response in ```json ... ```
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

        logger.debug(f"Groq raw response: {text[:200]}")
        return text.strip()