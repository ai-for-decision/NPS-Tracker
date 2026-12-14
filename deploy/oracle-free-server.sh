#!/bin/bash
# Makes the free Oracle Cloud server for the hosted NPS Tracker.
#
# Oracle's free Arm servers in India are often "Out of capacity". This script keeps
# asking (once every 90 seconds) until one is free, then stops and notifies you.
#
#   deploy/oracle-free-server.sh network   # one time: network with ports 22, 80, 443 open
#   deploy/oracle-free-server.sh launch    # ask for the server until it is made
#   deploy/oracle-free-server.sh status    # what exists now
#
# Needs: the Oracle CLI (`uv tool install oci-cli`) and ~/.oci/config with an API key.
# Oracle IDs found or created here are kept in ~/.oci/nps-server.env, outside the repository.
# Everything it creates is in Oracle's Always Free allowance.

set -u
export SUPPRESS_LABEL_WARNING=True PYTHONWARNINGS=ignore

HERE="$(cd "$(dirname "$0")" && pwd)"
OCI="${OCI:-$(command -v oci || echo "$HOME/.local/bin/oci")}"
STATE="${NPS_SERVER_ENV:-$HOME/.oci/nps-server.env}"
NAME="${NPS_SERVER_NAME:-nps-tracker}"
NET_NAME="${NPS_NETWORK_NAME:-nps-network}"
SSH_PUB="${NPS_SSH_PUB:-$HOME/.ssh/nps_oracle.pub}"
SHAPE="VM.Standard.A1.Flex"
SIZES="${NPS_SIZES:-2:12 1:6}"           # cores:GB, one per round, taking turns
RETRY_SECONDS="${RETRY_SECONDS:-90}"     # pause between rounds; Oracle answers "slow down" if too often
MAX_ATTEMPTS="${MAX_ATTEMPTS:-0}"         # 0 = keep going until it works
LOG="${NPS_RETRY_LOG:-$HERE/../reports/oracle_retry.log}"

mkdir -p "$(dirname "$LOG")"
touch "$STATE" && chmod 600 "$STATE"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
die() { log "STOPPED: $*"; notify "Stopped: $*"; exit 2; }
notify() { osascript -e "display notification \"$1\" with title \"NPS server\"" >/dev/null 2>&1 || true; }
get() { grep "^$1=" "$STATE" 2>/dev/null | tail -1 | cut -d= -f2-; }
save() { grep -v "^$1=" "$STATE" > "$STATE.tmp" 2>/dev/null; echo "$1=$2" >> "$STATE.tmp"; mv "$STATE.tmp" "$STATE"; chmod 600 "$STATE"; }
oci_() { "$OCI" "$@" 2>&1; }

TENANCY="$(awk -F= '/^tenancy=/{print $2}' "$HOME/.oci/config" 2>/dev/null)"
[ -n "$TENANCY" ] || die "no tenancy in ~/.oci/config"
[ -x "$OCI" ] || die "Oracle CLI not found (uv tool install oci-cli)"

network() {
  local vcn igw rt sl subnet
  vcn="$(oci_ network vcn list --compartment-id "$TENANCY" --display-name "$NET_NAME" \
          --lifecycle-state AVAILABLE --query 'data[0].id' --raw-output)"
  if [ -z "$vcn" ] || [ "$vcn" = "null" ] || [[ "$vcn" != ocid1.* ]]; then
    log "creating network $NET_NAME"
    vcn="$(oci_ network vcn create --compartment-id "$TENANCY" --display-name "$NET_NAME" \
            --cidr-blocks '["10.0.0.0/16"]' --dns-label npsnet \
            --wait-for-state AVAILABLE --query 'data.id' --raw-output | grep '^ocid1' )"
    [ -n "$vcn" ] || die "could not create the network"
  fi
  save VCN_ID "$vcn"

  igw="$(oci_ network internet-gateway list --compartment-id "$TENANCY" --vcn-id "$vcn" \
          --query 'data[0].id' --raw-output | grep '^ocid1')"
  if [ -z "$igw" ]; then
    log "creating internet gateway"
    igw="$(oci_ network internet-gateway create --compartment-id "$TENANCY" --vcn-id "$vcn" \
            --is-enabled true --display-name "$NET_NAME-gateway" \
            --wait-for-state AVAILABLE --query 'data.id' --raw-output | grep '^ocid1')"
    [ -n "$igw" ] || die "could not create the internet gateway"
  fi

  rt="$(oci_ network vcn get --vcn-id "$vcn" --query 'data."default-route-table-id"' --raw-output | grep '^ocid1')"
  oci_ network route-table update --rt-id "$rt" --force --route-rules \
    "[{\"destination\":\"0.0.0.0/0\",\"destinationType\":\"CIDR_BLOCK\",\"networkEntityId\":\"$igw\"}]" >/dev/null \
    || die "could not set the route to the internet"

  # Open only: SSH (key login only), HTTP (redirects to HTTPS, certificate checks), HTTPS, HTTP/3.
  sl="$(oci_ network vcn get --vcn-id "$vcn" --query 'data."default-security-list-id"' --raw-output | grep '^ocid1')"
  local any='"source":"0.0.0.0/0","sourceType":"CIDR_BLOCK","isStateless":false'
  oci_ network security-list update --security-list-id "$sl" --force \
    --ingress-security-rules "[
      {\"protocol\":\"6\",$any,\"description\":\"SSH, key login only\",\"tcpOptions\":{\"destinationPortRange\":{\"min\":22,\"max\":22}}},
      {\"protocol\":\"6\",$any,\"description\":\"HTTP, redirects to HTTPS\",\"tcpOptions\":{\"destinationPortRange\":{\"min\":80,\"max\":80}}},
      {\"protocol\":\"6\",$any,\"description\":\"HTTPS\",\"tcpOptions\":{\"destinationPortRange\":{\"min\":443,\"max\":443}}},
      {\"protocol\":\"17\",$any,\"description\":\"HTTP/3\",\"udpOptions\":{\"destinationPortRange\":{\"min\":443,\"max\":443}}},
      {\"protocol\":\"1\",$any,\"icmpOptions\":{\"type\":3,\"code\":4}},
      {\"protocol\":\"1\",\"source\":\"10.0.0.0/16\",\"sourceType\":\"CIDR_BLOCK\",\"isStateless\":false,\"icmpOptions\":{\"type\":3}}
    ]" \
    --egress-security-rules '[{"protocol":"all","destination":"0.0.0.0/0","destinationType":"CIDR_BLOCK","isStateless":false}]' >/dev/null \
    || die "could not open ports 22, 80 and 443"

  subnet="$(oci_ network subnet list --compartment-id "$TENANCY" --vcn-id "$vcn" \
             --display-name "$NET_NAME-public" --query 'data[0].id' --raw-output | grep '^ocid1')"
  if [ -z "$subnet" ]; then
    log "creating public subnet"
    subnet="$(oci_ network subnet create --compartment-id "$TENANCY" --vcn-id "$vcn" \
               --display-name "$NET_NAME-public" --cidr-block 10.0.0.0/24 --dns-label pub \
               --prohibit-public-ip-on-vnic false \
               --wait-for-state AVAILABLE --query 'data.id' --raw-output | grep '^ocid1')"
    [ -n "$subnet" ] || die "could not create the public subnet"
  fi
  save SUBNET_ID "$subnet"
  log "network ready: $NET_NAME, ports 22, 80, 443 open"
}

existing_instance() {
  oci_ compute instance list --compartment-id "$TENANCY" --display-name "$NAME" \
    --query 'data[?"lifecycle-state"!=`TERMINATED` && "lifecycle-state"!=`TERMINATING`] | [0].id' \
    --raw-output | grep '^ocid1'
}

finish() {
  local id="$1" ip
  log "server created: $id; waiting for it to start"
  oci_ compute instance get --instance-id "$id" --wait-for-state RUNNING --max-wait-seconds 900 >/dev/null
  ip="$(oci_ compute instance list-vnics --instance-id "$id" --query 'data[0]."public-ip"' --raw-output \
        | grep -E '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$')"
  save INSTANCE_ID "$id"
  [ -n "$ip" ] && save PUBLIC_IP "$ip"
  log "SERVER READY: $NAME public address ${ip:-unknown}"
  notify "Your free server is ready (${ip:-address pending})"
  exit 0
}

launch() {
  local subnet image ad id out attempt=0 cores gb size
  subnet="$(get SUBNET_ID)"
  [ -n "$subnet" ] || die "run 'network' first"
  [ -f "$SSH_PUB" ] || die "missing SSH key $SSH_PUB"

  id="$(existing_instance)"
  [ -n "$id" ] && { log "server $NAME already exists"; finish "$id"; }

  ad="$(oci_ iam availability-domain list --compartment-id "$TENANCY" --query 'data[0].name' --raw-output | grep -v ' ')"
  image="$(oci_ compute image list --compartment-id "$TENANCY" --operating-system "Canonical Ubuntu" \
            --operating-system-version "24.04" --shape "$SHAPE" --sort-by TIMECREATED --sort-order DESC \
            --query 'data[0].id' --raw-output | grep '^ocid1')"
  [ -n "$ad" ] && [ -n "$image" ] || die "could not find the zone or the Ubuntu 24.04 image"
  log "asking Oracle for $NAME every ${RETRY_SECONDS}s (sizes: $SIZES)"

  local sizes=($SIZES) wait_s
  while :; do
    attempt=$((attempt + 1))
    # One request per round (Oracle answers "slow down" to more), taking turns between the sizes.
    size="${sizes[$(( (attempt - 1) % ${#sizes[@]} ))]}"
    cores="${size%%:*}"; gb="${size##*:}"
    wait_s="$RETRY_SECONDS"
    # --no-retry: one request per try (the CLI would otherwise retry for ~90 s on its own).
    out="$(oci_ compute instance launch --no-retry --compartment-id "$TENANCY" --availability-domain "$ad" \
            --display-name "$NAME" --shape "$SHAPE" \
            --shape-config "{\"ocpus\":$cores,\"memoryInGBs\":$gb}" \
            --image-id "$image" --subnet-id "$subnet" --assign-public-ip true \
            --ssh-authorized-keys-file "$SSH_PUB" --query 'data.id' --raw-output)"
    id="$(echo "$out" | grep '^ocid1' | head -1)"
    [ -n "$id" ] && { log "attempt $attempt: got $cores core / $gb GB"; finish "$id"; }
    case "$out" in
      *"ut of host capacity"*|*OutOfCapacity*|*"ut of capacity"*)
        log "attempt $attempt: $cores core / $gb GB out of capacity" ;;
      *TooManyRequests*|*'"status": 429'*)
        log "attempt $attempt: Oracle asked us to slow down; waiting 5 minutes"; wait_s=300 ;;
      *InternalError*|*'"status": 5'*|*"RequestException"*|*"timed out"*|*"Connection"*)
        log "attempt $attempt: temporary Oracle/network error; will retry" ;;
      *LimitExceeded*)
        log "attempt $attempt: $cores core / $gb GB is over the account limit" ;;
      *)
        die "$(echo "$out" | grep -E '"(code|message)"' | tr -s ' ' | tr '\n' ' ')" ;;
    esac
    # Someone may have created it by hand meanwhile (checked every 10 rounds).
    if [ $((attempt % 10)) -eq 0 ]; then id="$(existing_instance)"; [ -n "$id" ] && finish "$id"; fi
    [ "$MAX_ATTEMPTS" -gt 0 ] && [ "$attempt" -ge "$MAX_ATTEMPTS" ] && { log "stopping after $attempt attempts"; exit 1; }
    sleep "$wait_s"
  done
}

status() {
  echo "Saved IDs ($STATE):"; sed 's/=.*ocid1\.\([a-z]*\)\..*/= \1 …/' "$STATE"
  echo "Server: $(existing_instance || true)"
  tail -5 "$LOG" 2>/dev/null
}

case "${1:-}" in
  network) network ;;
  launch)  launch ;;
  status)  status ;;
  *) sed -n '2,12p' "$0"; exit 64 ;;
esac
