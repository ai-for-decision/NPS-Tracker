#!/bin/bash
# Sends the committed code from this Mac to the server (nothing uncommitted, no secrets).
#   deploy/push-to-server.sh           # code only
#   deploy/push-to-server.sh --data    # first time only: also a consistent copy of data/nps.db and data/raw
# The server address comes from ~/.oci/nps-server.env (written by oracle-free-server.sh)
# or NPS_SERVER_IP; the login key is ~/.ssh/nps_oracle.
set -euo pipefail
cd "$(dirname "$0")/.."
IP="${NPS_SERVER_IP:-$(grep '^PUBLIC_IP=' "$HOME/.oci/nps-server.env" 2>/dev/null | cut -d= -f2)}"
[ -n "$IP" ] || { echo "No server address yet (NPS_SERVER_IP or ~/.oci/nps-server.env)"; exit 1; }
KEY="${NPS_SSH_KEY:-$HOME/.ssh/nps_oracle}"
SSH_OPTS=(-i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15)

echo "== code ($(git rev-parse --abbrev-ref HEAD) @ $(git rev-parse --short HEAD)) -> $IP"
git archive --format=tar HEAD | ssh "${SSH_OPTS[@]}" "ubuntu@$IP" \
  'mkdir -p ~/NPS-Tracker && tar -x -C ~/NPS-Tracker && mkdir -p ~/NPS-Tracker/data/raw ~/NPS-Tracker/inbox ~/NPS-Tracker/backups'

if [ "${1:-}" = "--data" ]; then
  if ssh "${SSH_OPTS[@]}" "ubuntu@$IP" 'test -s ~/NPS-Tracker/data/nps.db'; then
    echo "The server already has its own data/nps.db; not overwriting it."; exit 1
  fi
  tmp="$(mktemp -d)"
  echo "== consistent copy of data/nps.db"
  python3 -c 'import sqlite3, sys
src = sqlite3.connect("data/nps.db"); dst = sqlite3.connect(sys.argv[1])
src.backup(dst); dst.close(); src.close()' "$tmp/nps.db"
  echo "== uploading market data ($(du -sh "$tmp/nps.db" | cut -f1)) and raw files ($(du -sh data/raw | cut -f1))"
  rsync -az -e "ssh ${SSH_OPTS[*]}" "$tmp/nps.db" "ubuntu@$IP:NPS-Tracker/data/nps.db"
  rsync -az -e "ssh ${SSH_OPTS[*]}" data/raw/ "ubuntu@$IP:NPS-Tracker/data/raw/"
  rm -rf "$tmp"
fi
echo "== done"
