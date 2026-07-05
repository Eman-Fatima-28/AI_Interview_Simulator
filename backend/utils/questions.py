"""
backend/utils/questions.py
───────────────────────────
Utility functions for querying the question bank.
"""

import random
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import Question


async def get_questions_for_domain(
    db: AsyncSession,
    domain: str,
    count: int = 5,
) -> list[Question]:
    """
    Fetch random questions for a given domain.

    Falls back to general questions if domain has fewer than `count`.
    """
    # Try exact domain match first
    result = await db.execute(
        select(Question).where(Question.domain == domain)
    )
    questions = result.scalars().all()

    # Fall back to 'general' if not enough
    if len(questions) < count:
        result = await db.execute(select(Question))
        questions = result.scalars().all()

    if not questions:
        return []

    # Return a random subset
    return random.sample(questions, min(count, len(questions)))
