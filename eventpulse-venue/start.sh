#!/bin/bash
set -e

echo ""
echo "  EventPulse Venue Intelligence"
echo "  ─────────────────────────────"

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"
PROJECT_PARENT_DIR="$(cd "$ROOT_DIR/.." && pwd)"

if [ -f .env ]; then
  # shellcheck disable=SC2046
  export $(cat .env | grep -v '#' | xargs)
  echo "  ✓ Environment loaded"
else
  echo "  ✗ No .env file — copy .env.example and fill in tokens"
  exit 1
fi

if ! command -v python3 &> /dev/null; then
  echo "  ⚠ python3 not found — attempting to install..."
  if command -v apt-get &> /dev/null; then
    sudo apt-get update -qq && sudo apt-get install -y python3 python3-venv python3-pip
  else
    echo "  ✗ Cannot auto-install python3 (apt-get not available)."
    echo "    Please install Python 3 manually, then rerun."
    exit 1
  fi
fi
# Ensure python3-venv is available (needed for venv creation)
if ! python3 -c "import venv" &> /dev/null; then
  echo "  ⚠ python3-venv not found — attempting to install..."
  if command -v apt-get &> /dev/null; then
    sudo apt-get install -y python3-venv
  else
    echo "  ✗ python3-venv not available. Install it manually (e.g. python3-venv package)."
    exit 1
  fi
fi
echo "  ✓ Python found"

if ! command -v node &> /dev/null; then
  echo "  ⚠ Node.js not found — attempting to install..."
  if command -v apt-get &> /dev/null; then
    # Install NodeSource LTS (Node 20) via the official setup script
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs
  else
    echo "  ✗ Cannot auto-install Node.js (apt-get not available)."
    echo "    Please install Node.js manually from https://nodejs.org, then rerun."
    exit 1
  fi
fi
echo "  ✓ Node found"

NPM_BIN="$(command -v npm || true)"
VITE_BIN="$ROOT_DIR/node_modules/.bin/vite"
if [ -n "$NPM_BIN" ]; then
  echo "  ✓ npm found"
  FRONTEND_RUN_CMD=(npm run dev -- --host 0.0.0.0 --port 3000)
else
  # Some environments have Node but not npm (e.g. minimal CI images).
  # If node_modules already exists, we can still run Vite directly.
  if [ -x "$VITE_BIN" ]; then
    echo "  ⚠ npm not found — using local Vite binary"
    FRONTEND_RUN_CMD=("$VITE_BIN" --host 0.0.0.0 --port 3000)
  else
    echo "  ✗ npm not found and no local Vite binary at: $VITE_BIN"
    echo "    Install Node.js (includes npm), then rerun."
    exit 1
  fi
fi

VENV_DIR="${VENV_PATH:-$PROJECT_PARENT_DIR/.venv}"
if [ ! -x "$VENV_DIR/bin/python" ]; then
  echo "  ⚠ Virtualenv not found at: $VENV_DIR"
  echo "    Creating virtual environment..."
  python3 -m venv "$VENV_DIR"
  echo "  ✓ Virtual environment created"
fi
echo "  ✓ Using venv: $VENV_DIR"

PY="$VENV_DIR/bin/python"
MODAL="$VENV_DIR/bin/modal"
UVICORN="$VENV_DIR/bin/uvicorn"

echo "  Ensuring backend dependencies..."
"$VENV_DIR/bin/pip" install -r backend/requirements.txt --quiet
echo "  ✓ Backend dependencies ready"

if ! "$MODAL" --version &> /dev/null; then
  echo "  ✗ Modal CLI not available in venv. Try: pip install modal"
  exit 1
fi
echo "  ✓ Modal CLI found"

if [ -n "${MODAL_TOKEN_ID:-}" ] && [ -n "${MODAL_TOKEN_SECRET:-}" ]; then
  echo "  Syncing Modal credentials from .env..."
  # Single source of truth: edit .env only.
  # This writes credentials into Modal's local profile config.
  "$MODAL" token set \
    --token-id "$MODAL_TOKEN_ID" \
    --token-secret "$MODAL_TOKEN_SECRET" \
    --activate >/dev/null
  echo "  ✓ Modal credentials updated"
else
  echo "  ⚠ MODAL_TOKEN_ID / MODAL_TOKEN_SECRET not set in .env"
  echo "    If Modal isn't already authenticated, run: modal token new"
fi

if [ -z "${HF_TOKEN:-}" ]; then
  echo "  ⚠ HF_TOKEN is not set in .env"
  echo "    Lyra inference will fall back to the demo scene until you set it."
else
  echo "  Syncing Hugging Face token to Modal secret..."
  # Keep a single source of truth: edit .env only.
  # The Modal worker reads HF_TOKEN from the `huggingface` secret.
  "$MODAL" secret create huggingface --force \
    HF_TOKEN="$HF_TOKEN" \
    HUGGINGFACE_HUB_TOKEN="$HF_TOKEN" >/dev/null
  echo "  ✓ Modal secret updated: huggingface"
fi

if [ ! -f sample_scenes/concession_fallback.ply ]; then
  echo "  Generating fallback scene..."
  "$PY" scripts/generate_fallback_ply.py
fi
echo "  ✓ Fallback scene ready"

if [ ! -d node_modules ]; then
  if [ -z "$NPM_BIN" ]; then
    echo "  ✗ node_modules missing and npm is not available to install it"
    echo "    Install Node.js (includes npm), then rerun."
    exit 1
  fi
  echo "  Installing frontend dependencies..."
  npm install
fi
echo "  ✓ Frontend dependencies ready"

echo "  Deploying Lyra-2 endpoint to Modal..."
echo "  (First-time image build may take 20–40 min; subsequent deploys are fast)"
# Do not block startup on Modal deploy. If deploy/auth hangs, the demo should still load.
("$MODAL" deploy modal_app/lyra_endpoint.py) >/tmp/eventpulse_modal_deploy.log 2>&1 &
MODAL_DEPLOY_PID=$!

# Background watcher: shows deploy progress and announces completion
_monitor_deploy() {
  local pid=$1
  local log="/tmp/eventpulse_modal_deploy.log"
  local last_step=""
  local spinner=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠦' '⠧' '⠇' '⠏')
  local i=0

  while kill -0 "$pid" 2>/dev/null; do
    current_step=$(grep -oP '(=> Step \d+:.*|Built image.*|Created objects|App deployed.*)' "$log" 2>/dev/null | tail -1)
    if [ -n "$current_step" ] && [ "$current_step" != "$last_step" ]; then
      last_step="$current_step"
      printf "\r\033[K  ${spinner[$((i % 10))]} Modal: %s" "$last_step"
    else
      printf "\r\033[K  ${spinner[$((i % 10))]} Modal deploy in progress..."
    fi
    i=$((i + 1))
    sleep 1
  done

  # Process ended — determine outcome from the log file
  sleep 1  # allow final log flush
  if grep -q "App deployed" "$log" 2>/dev/null; then
    printf "\r\033[K  ✅ Modal deploy complete! Lyra-2 endpoint is live.\n"
  elif grep -q "no changes detected" "$log" 2>/dev/null || grep -q "Deployment skipped" "$log" 2>/dev/null; then
    printf "\r\033[K  ✅ Modal: already deployed (no changes). Lyra-2 endpoint is live.\n"
  elif grep -q "Created function" "$log" 2>/dev/null; then
    printf "\r\033[K  ✅ Modal deploy complete! Lyra-2 endpoint is live.\n"
  else
    printf "\r\033[K  ❌ Modal deploy failed. Check: /tmp/eventpulse_modal_deploy.log\n"
  fi
}
_monitor_deploy "$MODAL_DEPLOY_PID" &
MONITOR_PID=$!

echo ""
echo "  Starting backend (:8000) + frontend (:3000)..."

cleanup() {
  echo ""
  echo "  Shutting down..."
  if [ -n "${MONITOR_PID:-}" ]; then kill "$MONITOR_PID" 2>/dev/null || true; fi
  if [ -n "${BACKEND_PID:-}" ]; then kill "$BACKEND_PID" 2>/dev/null || true; fi
  if [ -n "${FRONTEND_PID:-}" ]; then kill "$FRONTEND_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT INT TERM

(cd backend && "$UVICORN" main:app --host 0.0.0.0 --port 8000) &
BACKEND_PID=$!

"${FRONTEND_RUN_CMD[@]}" &
FRONTEND_PID=$!

echo ""
echo "  ✓ Frontend: http://localhost:3000"
echo "  ✓ Backend:  http://localhost:8000"
echo ""
echo "  Press Ctrl+C to stop."

wait
