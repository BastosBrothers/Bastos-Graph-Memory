#!/usr/bin/env sh
set -eu
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR/.."
if command -v python3 >/dev/null 2>&1; then
  exec python3 -m grafo "$@"
elif command -v python >/dev/null 2>&1; then
  exec python -m grafo "$@"
else
  echo "Error: Python 3.12+ no encontrado en PATH (python3 o python)." >&2
  exit 1
fi
