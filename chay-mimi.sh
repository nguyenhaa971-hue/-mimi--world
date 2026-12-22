#!/bin/sh
# Chạy trên macOS hoặc Linux
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -q -r backend/requirements.txt
echo "MIMI WORLD: http://127.0.0.1:8000"
exec .venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
