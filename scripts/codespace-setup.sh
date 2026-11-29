#!/usr/bin/env bash
# Runs once when a codespace is created: install the app, build the web pages, download the shared database.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { printf "\n\033[1m%s\033[0m\n" "$*"; }

say "Installing uv (Python manager)..."
python3 -m pip install --user --quiet uv
export PATH="$HOME/.local/bin:$PATH"

say "Installing the app's Python libraries..."
uv sync --frozen
uv tool install --editable . --force   # makes the plain `nps` command available in the terminal

say "Building the web pages..."
(cd web && npm ci --no-audit --no-fund && npm run build)

say "Downloading the shared database (the repo's data branch)..."
uv run nps data pull || echo "Could not download the database yet; the app will start empty. Try: nps data pull"

say "Setup done. The app starts by itself; or run:  nps serve --host 0.0.0.0 --no-browser"
