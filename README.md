---
title: AI Interview Simulator
emoji: 🎤
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---
# 🤖 AI Multimodal Interview Simulator & Skill Analyzer

> A fully autonomous, production-grade AI system that simulates real interview environments and evaluates your performance using a real LLM — no paid subscriptions, no cloud lock-in.

---

## ✨ Features

- **Real AI Evaluation** — Powered by Groq API (Llama 3.1 8B) with structured JSON scoring
- **Voice Input** — Offline speech-to-text via faster-whisper (no cloud STT needed)
- **Text Input** — Type answers directly in the browser
- **Behavioral Analysis** — Detects filler words (um, uh, like), measures WPM, estimates confidence
- **Structured Feedback** — Technical accuracy, clarity, depth, completeness scores + letter grade
- **Progress Tracking** — Score trends across sessions with Chart.js visualization
- **Interview History** — All sessions stored in SQLite with full feedback
- **Optional Facial Analysis** — Eye contact and expression detection via MediaPipe (OpenCV)
- **Production Architecture** — Request ID tracing, structured JSON logs, typed error responses, async SQLAlchemy

---

## 🏗️ Architecture

```
AI_Interview_Simulator/
│
├── backend/
│   ├── main.py                  # FastAPI app factory + lifespan
│   ├── api/
│   │   ├── interviews.py        # Start / list / complete sessions
│   │   ├── answers.py           # Submit text & voice answers
│   │   ├── feedback.py          # Evaluation results
│   │   └── history.py           # Progress tracking
│   │
│   ├── evaluation/
│   │   ├── llm_evaluator.py     # LLM backend router
│   │   └── groq_backend.py      # Groq API (Llama 3.1)
│   │
│   ├── speech/
│   │   └── transcriber.py       # faster-whisper offline STT
│   │
│   ├── analytics/
│   │   ├── behavioral.py        # Filler words, WPM, confidence
│   │   └── facial.py            # OpenCV + MediaPipe (optional)
│   │
│   ├── scoring/
│   │   └── scorer.py            # Weighted scoring → A+/A/B/C/D/F
│   │
│   ├── database/
│   │   ├── session.py           # Async SQLAlchemy (SQLite/PostgreSQL)
│   │   └── models.py            # ORM: interviews, answers, evaluations
│   │
│   └── utils/
│       ├── config.py            # Pydantic settings from .env
│       ├── errors.py            # Typed exception hierarchy
│       ├── logger.py            # Loguru + request-ID context binding
│       └── middleware.py        # RequestID + access logging
│
├── frontend/
│   ├── templates/index.html     # Single-page app
│   └── static/
│       ├── css/style.css        # Dark theme
│       └── js/app.js            # Interview flow, voice recording, charts
│
├── scripts/
│   └── seed_questions.py        # Populate question bank (run once)
│
├── tests/
│   ├── conftest.py              # Async fixtures, in-memory DB
│   ├── test_core.py             # Unit tests (29 tests)
│   ├── test_api.py              # Integration tests (19 tests)
│   └── test_logging.py          # Logging pipeline tests (7 tests)
│
├── .env.example                 # Configuration reference
├── .env.development             # Dev defaults
├── .env.test                    # Test defaults
├── requirements.txt
└── README.md
```

---

## 🚀 Quick Start

### 1. Clone the repository

```bash
git clone https://github.com/your-username/AI_Interview_Simulator.git
cd AI_Interview_Simulator
```

### 2. Create a virtual environment

```bash
python -m venv venv

# macOS/Linux
source venv/bin/activate

# Windows
venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment

```bash
cp .env.example .env
```

Open `.env` and set your Groq API key:

```env
LLM_BACKEND=groq
GROQ_API_KEY=gsk_your_key_here
GROQ_MODEL=llama-3.1-8b-instant
```

> Get a free Groq API key at [console.groq.com](https://console.groq.com) — 14,400 free requests/day, no credit card required.

### 5. Seed the question bank

```bash
python scripts/seed_questions.py
```

### 6. Start the server

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

### 7. Open in browser

```
http://localhost:8000
```

---

## ⚙️ Configuration

All settings live in `.env`. Key options:

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_BACKEND` | `groq` | `groq` / `llamacpp` / `transformers` / `mock` |
| `GROQ_API_KEY` | — | Your Groq API key |
| `GROQ_MODEL` | `llama-3.1-8b-instant` | Groq model to use |
| `WHISPER_MODEL_SIZE` | `base` | `tiny` / `base` / `small` / `medium` / `large` |
| `WHISPER_DEVICE` | `cpu` | `cpu` / `cuda` / `auto` |
| `DATABASE_URL` | SQLite | Switch to PostgreSQL for production |
| `DEBUG` | `true` | Set `false` in production (hides API docs) |
| `AUDIO_MAX_SIZE_MB` | `25.0` | Max voice recording size |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

### Scoring weights (must sum to 1.0)

```env
WEIGHT_TECHNICAL=0.40
WEIGHT_CLARITY=0.20
WEIGHT_CONFIDENCE=0.20
WEIGHT_COMPLETENESS=0.20
```

---

## 🧠 LLM Backends

### Groq (recommended — free)

```env
LLM_BACKEND=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.1-8b-instant   # or llama-3.3-70b-versatile for higher quality
```

### Ollama (fully local — free forever)

```bash
# Install from https://ollama.com, then:
ollama pull llama3.2
```

```env
LLM_BACKEND=ollama
OLLAMA_MODEL=llama3.2
```

### llama.cpp (GGUF — CPU friendly)

```env
LLM_BACKEND=llamacpp
LLAMA_MODEL_PATH=./models/mistral-7b-instruct-v0.2.Q4_K_M.gguf
```

Download GGUF models from [TheBloke on HuggingFace](https://huggingface.co/TheBloke).

### Mock (development / testing)

```env
LLM_BACKEND=mock
```

Instant fake scores — no API key or model needed.

---

## 📊 API Endpoints

All endpoints are prefixed with `/api/v1`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Service status |
| `POST` | `/interviews` | Start new session |
| `GET` | `/interviews` | List all sessions |
| `GET` | `/interviews/{id}` | Session details |
| `PATCH` | `/interviews/{id}/complete` | Mark complete + calculate score |
| `DELETE` | `/interviews/{id}` | Delete session |
| `GET` | `/interviews/{id}/questions` | Get questions for session |
| `POST` | `/answers` | Submit text answer |
| `POST` | `/answers/voice` | Submit voice recording |
| `GET` | `/feedback/answer/{id}` | Per-answer feedback |
| `GET` | `/feedback/interview/{id}` | Full session feedback |
| `GET` | `/history` | Past completed interviews |
| `GET` | `/history/progress` | Score trend over time |
| `GET` | `/history/stats` | Aggregate statistics |

Interactive docs (when `DEBUG=true`): **http://localhost:8000/docs**

### Example: Submit an answer

```bash
curl -X POST http://localhost:8000/api/v1/answers \
  -H "Content-Type: application/json" \
  -d '{
    "interview_id": 1,
    "question_id": 3,
    "answer_text": "A decorator is a function that wraps another function to extend its behaviour without modifying the original."
  }'
```

### Example response (feedback)

```json
{
  "score": 7.8,
  "technical_accuracy": 8.5,
  "clarity": 7.5,
  "depth": 7.0,
  "completeness": 8.0,
  "grade": "B",
  "strengths": [
    "Accurate definition of the core concept",
    "Clear and concise explanation"
  ],
  "weaknesses": [
    "No code example provided",
    "Did not mention use cases like @property or @staticmethod"
  ],
  "improvement": "Add a short code snippet showing a decorator in action to demonstrate practical understanding."
}
```

---

## 🎤 Voice Input

Voice answers are transcribed offline using [faster-whisper](https://github.com/SYSTRAN/faster-whisper).

**On first use**, the model downloads automatically (~142 MB for `base`).

| Model | Size | Speed | Accuracy |
|-------|------|-------|----------|
| `tiny` | 74 MB | Fastest | Basic |
| `base` | 142 MB | Fast | Good ✅ |
| `small` | 466 MB | Medium | Better |
| `medium` | 1.5 GB | Slow | Best for CPU |

**Windows note:** If you see `OMP: Error #15`, add this to your `.env`:
```env
KMP_DUPLICATE_LIB_OK=TRUE
```

---

## 🧪 Running Tests

```bash
pytest tests/ -v
```

Expected output: **55 tests passing**

```
tests/test_core.py        29 passed  (unit tests)
tests/test_api.py         19 passed  (integration tests)
tests/test_logging.py      7 passed  (logging pipeline)
```

---

## 🗄️ Database

Uses **SQLite by default** — zero setup, single file at `data/interview_simulator.db`.

To switch to **PostgreSQL** for production:

```env
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/interview_db
```

Then install the async driver:
```bash
pip install asyncpg
```

### Schema overview

```
users ──────────────── interviews
                            │
                         answers
                         /     \
                  evaluations  behavioral_data
```

---

## 📁 Question Domains

The seeded question bank covers 6 domains (26 questions total):

| Domain | Pass to `--domain` |
|--------|-------------------|
| General (behavioral, HR) | `general` |
| Python | `python` |
| Data Science / ML | `data-science` |
| Web Development | `web` |
| System Design | `system-design` |
| Software Engineering | `general` |

---

## 🪵 Logs

Two log files are created in `data/logs/`:

| File | Content | Rotation |
|------|---------|----------|
| `app.log` | All application events (JSON) | 20 MB / 30 days |
| `access.log` | HTTP request lines (JSON) | 50 MB / 90 days |

Every log line includes a `request_id` for end-to-end tracing.

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend framework | FastAPI + Uvicorn |
| Database ORM | SQLAlchemy 2.0 (async) |
| Database | SQLite (dev) / PostgreSQL (prod) |
| LLM | Groq API — Llama 3.1 8B |
| Speech-to-Text | faster-whisper (offline) |
| Facial Analysis | MediaPipe + OpenCV (optional) |
| Logging | Loguru |
| Validation | Pydantic v2 |
| Testing | pytest + httpx |
| Frontend | Vanilla JS + Chart.js |

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Make your changes and add tests
4. Run the test suite: `pytest tests/ -v`
5. Commit: `git commit -m "Add your feature"`
6. Push and open a Pull Request

---

## 📄 License

MIT — free to use, modify, and distribute.

---

## 👩‍💻 Author

Built by **Eman Fatima** — BS Artificial Intelligence, COMSATS University Islamabad

