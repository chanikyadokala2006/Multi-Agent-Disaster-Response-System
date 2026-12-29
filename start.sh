#!/usr/bin/env bash
# Starts the whole prototype on this computer. First run installs what it needs (a few minutes).
set -e
cd "$(dirname "$0")"

PY=""
for name in python3.14 python3.13 python3.12 python3.11 python3; do
  if command -v "$name" >/dev/null && "$name" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then PY="$name"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/ and run this again."
  exit 1
fi
if [ ! -f frontend/dist/index.html ]; then
  if ! command -v npm >/dev/null; then
    echo "The website is not built yet. Install Node.js from https://nodejs.org/ and run this again."
    exit 1
  fi
  echo "Building the website. This is only needed once."
  (cd frontend && npm ci --no-fund --no-audit && npm run build)
fi

[ -d backend/.venv ] || "$PY" -m venv backend/.venv
backend/.venv/bin/python -m pip install -q --disable-pip-version-check -r backend/requirements.txt

if [ "$1" = "key" ]; then exec backend/.venv/bin/python scripts/ai_key.py; fi

URL="http://localhost:${PORT:-8000}"
echo "Open $URL in your browser. Press Control+C here to stop."
cd backend
exec .venv/bin/python -m uvicorn app.main:app --port "${PORT:-8000}"
