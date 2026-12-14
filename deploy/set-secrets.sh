#!/bin/bash
# Writes deploy/.env on the server. The Google client secret is typed in and never shown.
# Run on the server:   bash ~/NPS-Tracker/deploy/set-secrets.sh
# Values that aren't secret can be passed in to skip their question, e.g.
#   NPS_DOMAIN=x.duckdns.org GOOGLE_CLIENT_ID=... NPS_ADMIN_EMAILS=a@b.com bash deploy/set-secrets.sh
set -euo pipefail
cd "$(dirname "$0")"
ENV_FILE=.env
umask 077
[ -f "$ENV_FILE" ] || cp env.example "$ENV_FILE"
chmod 600 "$ENV_FILE"

current() { grep "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2-; }
# Value passed through the environment, not the command line, so it never shows in the process list.
setv() {
  K="$1" V="$2" python3 - "$ENV_FILE" <<'PY'
import os, sys
path, key, val = sys.argv[1], os.environ["K"], os.environ["V"]
lines = open(path).read().splitlines()
out, done = [], False
for line in lines:
    if line.startswith(key + "="):
        out.append(f"{key}={val}"); done = True
    else:
        out.append(line)
if not done:
    out.append(f"{key}={val}")
open(path, "w").write("\n".join(out) + "\n")
PY
}
ask() {  # ask KEY "question" [default]
  local key="$1" q="$2" def="${3:-}" given="${!1:-}" ans
  if [ -n "$given" ]; then setv "$key" "$given"; return; fi
  [ -n "$(current "$key")" ] && def="$(current "$key")"
  read -r -p "$q${def:+ [$def]}: " ans
  ans="${ans:-$def}"
  [ -n "$ans" ] || { echo "Needed: $key"; exit 1; }
  setv "$key" "$ans"
}

ask NPS_DOMAIN "Your DuckDNS address (without https://)" "nps-tracker.duckdns.org"
domain="$(current NPS_DOMAIN)"
setv NPS_PUBLIC_URL "https://$domain"
setv NPS_AUTH google
ask GOOGLE_CLIENT_ID "Google Client ID (ends in .apps.googleusercontent.com)"
ask NPS_ADMIN_EMAILS "Admin Google email(s), comma-separated"

if [ -n "$(current GOOGLE_CLIENT_SECRET)" ]; then
  read -r -s -p "Google Client secret (press Enter to keep the one already saved): " secret; echo
else
  secret=""
  while [ -z "$secret" ]; do read -r -s -p "Google Client secret (it won't show as you paste): " secret; echo; done
fi
[ -n "$secret" ] && setv GOOGLE_CLIENT_SECRET "$secret"
unset secret

[ -n "$(current NPS_SECRET_KEY)" ] || setv NPS_SECRET_KEY "$(openssl rand -hex 32)"

echo
echo "Saved $(pwd)/$ENV_FILE (only you can read it):"
sed -E 's/^(GOOGLE_CLIENT_SECRET|NPS_SECRET_KEY)=.+/\1=•••• (hidden)/' "$ENV_FILE" | grep -v '^#' | grep -v '^$'
