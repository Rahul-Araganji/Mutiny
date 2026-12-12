#!/usr/bin/env bash
# Run Mutiny inside WSL:  bash mutiny.sh <command>   (from Windows: wsl -e bash mutiny.sh <command>)
cd "$(dirname "$(readlink -f "$0")")"
PY=${MUTINY_PYTHON:-$HOME/.venvs/mutiny/bin/python}
[ -x "$PY" ] || PY=python3
exec "$PY" -m mutiny "$@"
