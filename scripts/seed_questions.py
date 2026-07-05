"""
scripts/seed_questions.py
──────────────────────────
Seed the database with interview questions across multiple domains.

Usage:
    python scripts/seed_questions.py

Run this once after starting the application for the first time.
"""

import asyncio
import sys
import os

# Allow imports from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.database.session import AsyncSessionLocal, init_db
from backend.database.models import Question, QuestionCategory, DifficultyLevel

# ──────────────────────────────────────────────
# Question bank
# ──────────────────────────────────────────────
QUESTIONS = [

    # ── Python ────────────────────────────────
    {
        "text": "Explain the difference between a list and a tuple in Python. When would you use each?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "python",
        "ideal_answer": (
            "Lists are mutable sequences; tuples are immutable. "
            "Use tuples for fixed data (coordinates, RGB values) and lists when items change."
        ),
    },
    {
        "text": "What is a Python decorator and how do you create one? Give an example.",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "python",
    },
    {
        "text": "Explain Python's GIL (Global Interpreter Lock). How does it affect multi-threading?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.HARD,
        "domain": "python",
    },
    {
        "text": "What are Python generators and how do they differ from regular functions?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "python",
    },
    {
        "text": "What is the difference between `deepcopy` and `copy` in Python?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "python",
    },

    # ── Data Science ──────────────────────────
    {
        "text": "Explain the bias-variance tradeoff and how it affects model selection.",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "data-science",
    },
    {
        "text": "What is gradient descent and how does it work? Explain learning rate.",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "data-science",
    },
    {
        "text": "How do you handle missing data in a machine learning dataset?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "data-science",
    },
    {
        "text": "Explain precision, recall, and F1-score. When would you prioritize each?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "data-science",
    },
    {
        "text": "What is overfitting and what techniques can you use to prevent it?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "data-science",
    },

    # ── Web Development ───────────────────────
    {
        "text": "What is REST and what principles make an API RESTful?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "web",
    },
    {
        "text": "Explain the difference between SQL and NoSQL databases. When would you use each?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "web",
    },
    {
        "text": "What is CORS and why is it important? How do you configure it?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "web",
    },

    # ── General Technical ─────────────────────
    {
        "text": "What is Big O notation? Explain O(n), O(n log n), and O(n²) with examples.",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "general",
    },
    {
        "text": "Explain the concept of recursion. What are its advantages and pitfalls?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "general",
    },
    {
        "text": "What is the difference between a stack and a queue? Give real-world examples.",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "general",
    },
    {
        "text": "Explain SOLID principles. Give an example of applying one in code.",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.HARD,
        "domain": "general",
    },

    # ── Behavioral ────────────────────────────
    {
        "text": "Tell me about a time you had to deal with a difficult team member. What did you do?",
        "category": QuestionCategory.BEHAVIORAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "general",
    },
    {
        "text": "Describe a project you are most proud of. What was your specific contribution?",
        "category": QuestionCategory.BEHAVIORAL,
        "difficulty": DifficultyLevel.EASY,
        "domain": "general",
    },
    {
        "text": "Tell me about a time you failed. How did you handle it and what did you learn?",
        "category": QuestionCategory.BEHAVIORAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "general",
    },
    {
        "text": "Describe a situation where you had to learn something very quickly under pressure.",
        "category": QuestionCategory.BEHAVIORAL,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "general",
    },

    # ── HR ────────────────────────────────────
    {
        "text": "Where do you see yourself in 5 years?",
        "category": QuestionCategory.HR,
        "difficulty": DifficultyLevel.EASY,
        "domain": "general",
    },
    {
        "text": "What are your greatest strengths and weaknesses?",
        "category": QuestionCategory.HR,
        "difficulty": DifficultyLevel.EASY,
        "domain": "general",
    },
    {
        "text": "Why do you want to work at this company? What do you know about us?",
        "category": QuestionCategory.HR,
        "difficulty": DifficultyLevel.EASY,
        "domain": "general",
    },
    {
        "text": "How do you handle conflict in the workplace?",
        "category": QuestionCategory.HR,
        "difficulty": DifficultyLevel.MEDIUM,
        "domain": "general",
    },

    # ── System Design ─────────────────────────
    {
        "text": "How would you design a URL shortener like bit.ly? Walk me through the architecture.",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.HARD,
        "domain": "system-design",
    },
    {
        "text": "How would you design a notification system that handles millions of users?",
        "category": QuestionCategory.TECHNICAL,
        "difficulty": DifficultyLevel.HARD,
        "domain": "system-design",
    },
]


# ──────────────────────────────────────────────
# Seed runner
# ──────────────────────────────────────────────
async def seed():
    print("Initialising database…")
    await init_db()

    async with AsyncSessionLocal() as session:
        # Skip if already seeded
        from sqlalchemy import select, func
        count_result = await session.execute(select(func.count(Question.id)))
        existing = count_result.scalar_one()

        if existing > 0:
            print(f"Database already has {existing} questions – skipping seed.")
            return

        print(f"Inserting {len(QUESTIONS)} questions…")
        for q in QUESTIONS:
            question = Question(**q)
            session.add(question)

        await session.commit()
        print(f"✅  Seeded {len(QUESTIONS)} questions successfully.")


if __name__ == "__main__":
    asyncio.run(seed())
