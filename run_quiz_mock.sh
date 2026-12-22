#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export ZOMI_MOCK=1
exec python -m uvicorn server.app:app --host 127.0.0.1 --port 8789
