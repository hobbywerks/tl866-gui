#!/usr/bin/env bash
# Start tl866-gui with the project's own Python venv (made by install.sh).
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PY="$DIR/.venv/bin/python"
[ -x "$PY" ] || { echo "No venv yet: run  bash $DIR/install.sh  first"; exit 1; }
cd "$DIR" && exec "$PY" -m tl866gui "$@"
