#!/bin/bash
# ─────────────────────────────────────────────────────────────────
#  One-time setup — works on any system, any directory location.
#  Run once after cloning:  bash setup.sh
# ─────────────────────────────────────────────────────────────────

# Resolve project root (wherever this script lives)
PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$PROJECT_ROOT/.venv"
BACKEND_DIR="$PROJECT_ROOT/eventpulse-venue/backend"

echo "▶ Project root: $PROJECT_ROOT"

# ── 1. Create .venv relative to project root ─────────────────────
if [ -d "$VENV_DIR" ]; then
  echo "  .venv already exists — skipping creation."
else
  echo "▶ Creating Python virtual environment at .venv ..."
  python3 -m venv "$VENV_DIR"
  echo "  ✓ .venv created"
fi

# ── 2. Install Python dependencies ───────────────────────────────
echo "▶ Installing Python dependencies ..."
"$VENV_DIR/bin/pip" install --upgrade pip -q
"$VENV_DIR/bin/pip" install -r "$BACKEND_DIR/requirements.txt"
echo "  ✓ Python packages installed"

# ── 3. Install Node dependencies ─────────────────────────────────
FRONTEND_DIR="$PROJECT_ROOT/eventpulse-venue"
if [ -f "$FRONTEND_DIR/package.json" ]; then
  echo "▶ Installing Node dependencies ..."
  cd "$FRONTEND_DIR" && npm install
  echo "  ✓ Node packages installed"
fi

echo ""
echo "  ┌────────────────────────────────────────────────────┐"
echo "  │  Setup complete!                                   │"
echo "  │  To start dev servers:  cd eventpulse-venue        │"
echo "  │                         ./dev.sh                   │"
echo "  └────────────────────────────────────────────────────┘"
