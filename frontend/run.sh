#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec npm run dev -- --hostname 127.0.0.1 --port 3001
