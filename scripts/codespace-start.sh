#!/usr/bin/env bash
# Runs every time the codespace starts: fetch the newest shared database (if any), then start the app on port 8000.
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
uv run nps data pull || echo "Data not updated (offline, or nothing new published). Using the copy already here."
if curl -s -o /dev/null http://127.0.0.1:8000/api/meta; then
  echo "The app is already running on port 8000."
  exit 0
fi
# NPS_WEB_PREBUILT: the pages were built during setup; don't rebuild on every start.
NPS_WEB_PREBUILT=1 setsid nohup uv run nps serve --no-browser --host 0.0.0.0 --port 8000 > /tmp/nps-serve.log 2>&1 < /dev/null &
echo "Starting the app on port 8000 (log: /tmp/nps-serve.log). Open the Ports tab if the browser tab doesn't appear."
