#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
exec .venv/bin/uvicorn backend.main:app --host "${BIND_HOST:-127.0.0.1}" --port "${PORT:-3000}" --no-access-log
