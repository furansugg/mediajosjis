#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "Starting MediaJosJis Backend (FastAPI) & Frontend (Vite/Bun)..."
(cd "$ROOT_DIR/backend" && uv run mediajosjis server --host 127.0.0.1 --port 8000 --reload) &
BACKEND_PID=$!

(cd "$ROOT_DIR/frontend" && bun run dev) &
FRONTEND_PID=$!

cleanup() {
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Backend API : http://127.0.0.1:8000"
echo "Web UI      : http://127.0.0.1:5173"
wait
