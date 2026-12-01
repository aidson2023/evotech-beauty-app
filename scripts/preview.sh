#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
export BIND_HOST=0.0.0.0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --host) export BIND_HOST="$2"; shift 2 ;;
    --port) export PORT="$2"; shift 2 ;;
    --strictPort) shift ;;
    *) printf 'Argumento de prévia inválido: %s\n' "$1" >&2; exit 2 ;;
  esac
done
exec ./scripts/start.sh
