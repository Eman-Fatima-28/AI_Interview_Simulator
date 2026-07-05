"""
tests/test_api.py
──────────────────
Integration tests for the API endpoints using a real (in-memory) database.
All tests run against the full FastAPI app via httpx.AsyncClient.
"""

from __future__ import annotations

import pytest


# ──────────────────────────────────────────────
# Health
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_health_returns_ok(client):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "version" in body
    assert "llm_backend" in body


# ──────────────────────────────────────────────
# Interviews
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_start_interview(client):
    resp = await client.post(
        "/api/v1/interviews",
        json={"title": "Test Session", "domain": "python"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["id"] > 0
    assert body["status"] == "active"
    assert body["domain"] == "python"


@pytest.mark.asyncio
async def test_get_interview(client):
    create = await client.post(
        "/api/v1/interviews",
        json={"title": "Get Test", "domain": "general"},
    )
    iv_id = create.json()["id"]

    resp = await client.get(f"/api/v1/interviews/{iv_id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == iv_id


@pytest.mark.asyncio
async def test_get_interview_not_found(client):
    resp = await client.get("/api/v1/interviews/999999")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"] == "NotFound"
    assert "request_id" in body


@pytest.mark.asyncio
async def test_list_interviews(client):
    resp = await client.get("/api/v1/interviews?skip=0&limit=5")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_complete_interview(client):
    create = await client.post(
        "/api/v1/interviews",
        json={"title": "Complete Test", "domain": "general"},
    )
    iv_id = create.json()["id"]

    resp = await client.patch(f"/api/v1/interviews/{iv_id}/complete")
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"


@pytest.mark.asyncio
async def test_complete_interview_idempotent(client):
    """Completing an already-completed interview should be a no-op (200)."""
    create = await client.post("/api/v1/interviews", json={"title": "Idempotent"})
    iv_id = create.json()["id"]

    await client.patch(f"/api/v1/interviews/{iv_id}/complete")
    resp = await client.patch(f"/api/v1/interviews/{iv_id}/complete")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_delete_interview(client):
    create = await client.post("/api/v1/interviews", json={"title": "Delete Me"})
    iv_id = create.json()["id"]

    resp = await client.delete(f"/api/v1/interviews/{iv_id}")
    assert resp.status_code == 200

    get_resp = await client.get(f"/api/v1/interviews/{iv_id}")
    assert get_resp.status_code == 404


# ──────────────────────────────────────────────
# Answers
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_submit_text_answer(client, seeded_question):
    iv = await client.post("/api/v1/interviews", json={"title": "Answer Test"})
    iv_id = iv.json()["id"]

    resp = await client.post(
        "/api/v1/answers",
        json={
            "interview_id": iv_id,
            "question_id":  seeded_question.id,
            "answer_text":  "A decorator is a function that wraps another function.",
            "input_mode":   "text",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["interview_id"] == iv_id
    assert body["input_mode"] == "text"


@pytest.mark.asyncio
async def test_submit_answer_to_inactive_interview(client, seeded_question):
    iv = await client.post("/api/v1/interviews", json={"title": "Inactive"})
    iv_id = iv.json()["id"]
    await client.patch(f"/api/v1/interviews/{iv_id}/complete")

    resp = await client.post(
        "/api/v1/answers",
        json={
            "interview_id": iv_id,
            "question_id":  seeded_question.id,
            "answer_text":  "This should fail.",
        },
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "InterviewNotActive"


@pytest.mark.asyncio
async def test_submit_answer_unknown_interview(client, seeded_question):
    resp = await client.post(
        "/api/v1/answers",
        json={
            "interview_id": 999999,
            "question_id":  seeded_question.id,
            "answer_text":  "Some answer.",
        },
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_interview_answers(client, seeded_question):
    iv = await client.post("/api/v1/interviews", json={"title": "Answers List"})
    iv_id = iv.json()["id"]

    for text in ["First answer.", "Second answer about Python."]:
        await client.post(
            "/api/v1/answers",
            json={
                "interview_id": iv_id,
                "question_id":  seeded_question.id,
                "answer_text":  text,
            },
        )

    resp = await client.get(f"/api/v1/interviews/{iv_id}/answers")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


# ──────────────────────────────────────────────
# Feedback
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_get_answer_feedback(client, seeded_question):
    iv = await client.post("/api/v1/interviews", json={"title": "Feedback Test"})
    iv_id = iv.json()["id"]

    ans = await client.post(
        "/api/v1/answers",
        json={
            "interview_id": iv_id,
            "question_id":  seeded_question.id,
            "answer_text":  "Decorators wrap functions to add behaviour without modifying them.",
        },
    )
    ans_id = ans.json()["id"]

    resp = await client.get(f"/api/v1/feedback/answer/{ans_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert "answer" in body
    # Evaluation and behavioral may be present (mock backend runs fast)
    assert body["answer"]["id"] == ans_id


@pytest.mark.asyncio
async def test_get_interview_feedback(client, seeded_question):
    iv = await client.post("/api/v1/interviews", json={"title": "Session Feedback"})
    iv_id = iv.json()["id"]

    await client.post(
        "/api/v1/answers",
        json={
            "interview_id": iv_id,
            "question_id":  seeded_question.id,
            "answer_text":  "Python decorators modify function behaviour at definition time.",
        },
    )
    await client.patch(f"/api/v1/interviews/{iv_id}/complete")

    resp = await client.get(f"/api/v1/feedback/interview/{iv_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["interview_id"] == iv_id
    assert body["total_answers"] == 1


# ──────────────────────────────────────────────
# History & Stats
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_history_returns_list(client):
    resp = await client.get("/api/v1/history")
    assert resp.status_code == 200
    assert "interviews" in resp.json()


@pytest.mark.asyncio
async def test_progress_returns_structure(client):
    resp = await client.get("/api/v1/history/progress")
    assert resp.status_code == 200
    body = resp.json()
    assert "trend" in body
    assert "scores" in body


@pytest.mark.asyncio
async def test_stats_returns_structure(client):
    resp = await client.get("/api/v1/history/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert "total_sessions" in body
    assert "completed" in body


# ──────────────────────────────────────────────
# Error envelope shape
# ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_error_envelope_has_required_fields(client):
    """Every 4xx/5xx must return the standard error envelope."""
    resp = await client.get("/api/v1/interviews/999999")
    assert resp.status_code == 404
    body = resp.json()
    for field in ("error", "detail", "request_id", "status"):
        assert field in body, f"Missing field '{field}' in error envelope: {body}"


@pytest.mark.asyncio
async def test_validation_error_envelope(client):
    """Submitting a missing required field should return 422 with envelope."""
    resp = await client.post("/api/v1/answers", json={"answer_text": "no ids"})
    assert resp.status_code == 422
    body = resp.json()
    assert "error" in body
