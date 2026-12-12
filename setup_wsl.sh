#!/usr/bin/env bash
# One-time setup inside WSL Ubuntu (or any Debian/Ubuntu Linux).  Usage: bash setup_wsl.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
CARDDEMO_COMMIT=0cdf1ab52ab1bfb3a6a270621f913cbb4655fa05
if ! command -v cobc >/dev/null; then
  echo "Installing GnuCOBOL 3.2 (needs sudo)..."
  sudo apt-get update -qq && sudo apt-get install -y -qq gnucobol3 python3-venv git
fi
cobc --info | grep -q 'indexed file handler *: BDB' || { echo "GnuCOBOL lacks Berkeley DB indexed files"; exit 1; }
if [ ! -d vendor/aisdlc-carddemo ]; then
  mkdir -p vendor
  git -c core.autocrlf=false clone -q https://github.com/V2-Digital/aisdlc-carddemo.git vendor/aisdlc-carddemo
fi
git -C vendor/aisdlc-carddemo -c core.autocrlf=false checkout -q "$CARDDEMO_COMMIT"
python3 -m venv "$HOME/.venvs/mutiny"
"$HOME/.venvs/mutiny/bin/pip" install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
bash mutiny.sh selftest
