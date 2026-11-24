#!/usr/bin/env bash
# One-time setup without Docker (macOS or Linux). Installs only into your user folder; no admin rights needed.
set -euo pipefail
cd "$(dirname "$0")/.."

say() { printf "\n\033[1m%s\033[0m\n" "$*"; }

if ! command -v uv >/dev/null 2>&1; then
  say "Installing uv (Python manager) into your user folder..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

if ! command -v node >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/node" ]; then
  say "Node.js 22 is needed once, to build the web pages."
  echo "Install it from https://nodejs.org (the LTS button), then run this script again."
  exit 1
fi

say "Installing Python 3.12 and the app's libraries..."
uv sync --frozen
uv tool install --editable . --force

say "Building the web pages..."
(cd web && npm ci --no-audit --no-fund && npm run build)

if [ ! -f data/nps.db ]; then
  say "No database yet. Either copy a checkpoint's nps.db into data/, or fetch everything fresh with:"
  echo "    nps run backfill"
fi

say "Done. Start the app with:   nps serve"
