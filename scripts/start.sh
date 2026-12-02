#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x ".venv/bin/python" ]; then
  python3 -m venv .venv
fi

PY=".venv/bin/python"
if ! "$PY" -c 'import fastapi, uvicorn, yt_dlp' >/dev/null 2>&1; then
  "$PY" -m pip install -r requirements.txt
fi

exec "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
