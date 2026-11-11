#!/usr/bin/env bash
set -euo pipefail

cd /home/site/wwwroot
export DOCUMIND_DATA_DIR="${DOCUMIND_DATA_DIR:-/home/data}"
mkdir -p "$DOCUMIND_DATA_DIR/storage" "$DOCUMIND_DATA_DIR/workspaces"

exec python -m uvicorn app.main:app \
  --app-dir backend \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --proxy-headers