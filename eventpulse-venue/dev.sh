#!/bin/bash
# ─────────────────────────────────────────────
#  EventPulse — local dev startup
#  Usage:  ./dev.sh
#  Starts backend (port 8000) + frontend (port 3000)
# ─────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$SCRIPT_DIR/../.venv/bin/activate"

# ── 1. Kill anything already on these ports ──
fuser -k 8000/tcp 2>/dev/null || true
fuser -k 3000/tcp 2>/dev/null || true

# ── 2. Backend ───────────────────────────────
echo "▶ Starting backend on http://localhost:8000"
source "$VENV"
export $(grep -v '#' "$SCRIPT_DIR/.env" | xargs)
cd "$SCRIPT_DIR/backend"
uvicorn main:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!
echo "  Backend PID: $BACKEND_PID"

# ── 3. Wait for backend to be ready ──────────
sleep 2
curl -sf http://localhost:8000/api/health > /dev/null && echo "  ✓ Backend healthy" || echo "  ✗ Backend not responding"

# ── 4. Frontend ──────────────────────────────
echo "▶ Starting frontend on http://localhost:3000"
cd "$SCRIPT_DIR"
npm run dev &
FRONTEND_PID=$!
echo "  Frontend PID: $FRONTEND_PID"

echo ""
echo "  ┌──────────────────────────────────────────┐"
echo "  │  Dashboard →  http://localhost:3000       │"
echo "  │  API        →  http://localhost:8000      │"
echo "  │  Modal      →  already deployed ✓         │"
echo "  │                                           │"
echo "  │  Press Ctrl+C to stop both servers        │"
echo "  └──────────────────────────────────────────┘"

# ── 5. Wait and clean up on Ctrl+C ───────────
trap "echo ''; echo 'Stopping...'; kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit 0" INT
wait
