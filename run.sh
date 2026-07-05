#!/usr/bin/env bash
# ─────────────────────────────────────────────
# run.sh  –  Start the AI Interview Simulator
# ─────────────────────────────────────────────
# Usage:  chmod +x run.sh && ./run.sh
# ─────────────────────────────────────────────

set -e

echo ""
echo "╔══════════════════════════════════════════╗"
echo "║   AI Interview Simulator  v1.0.0          ║"
echo "╚══════════════════════════════════════════╝"
echo ""

# ── 1. Copy .env if missing ───────────────────
if [ ! -f .env ]; then
  echo "→ Creating .env from example…"
  cp .env.example .env
fi

# ── 2. Create data directories ────────────────
mkdir -p data/uploads models

# ── 3. Install dependencies ───────────────────
echo "→ Installing Python dependencies…"
pip install -r requirements.txt --quiet

# ── 4. Seed the database ─────────────────────
echo "→ Seeding question bank…"
python scripts/seed_questions.py

# ── 5. Start server ───────────────────────────
echo ""
echo "→ Starting FastAPI server on http://localhost:8000"
echo "→ Press Ctrl+C to stop"
echo ""
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
