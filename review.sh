#!/usr/bin/env bash
# Start the review screen inside WSL, then open http://localhost:8501 in Windows.
cd "$(dirname "$(readlink -f "$0")")"
exec "$HOME/.venvs/mutiny/bin/streamlit" run app.py --server.headless true --server.port "${PORT:-8501}" --browser.gatherUsageStats false --client.toolbarMode minimal
