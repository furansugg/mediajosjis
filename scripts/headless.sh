#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR/backend"

if [ "$#" -eq 0 ]; then
  exec uv run mediajosjis --help
else
  exec uv run mediajosjis "$@"
fi
