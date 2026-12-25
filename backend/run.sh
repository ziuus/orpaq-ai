#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ -n "${VIRTUAL_ENV:-}" ]]; then
  python_bin=python
elif [[ -x .venv/bin/python ]]; then
  python_bin=.venv/bin/python
elif [[ -x venv/bin/python ]]; then
  python_bin=venv/bin/python
else
  python_bin=python3
fi

exec "$python_bin" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
