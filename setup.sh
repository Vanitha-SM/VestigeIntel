#!/usr/bin/env bash
# One-time setup on Linux/macOS:  ./setup.sh     then:  .venv/bin/python run.py
set -euo pipefail
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install --with-deps chromium || echo "Chromium install failed: screenshots will be recorded as unavailable"
echo "Setup complete. Start with: .venv/bin/python run.py  then open http://127.0.0.1:8000"
