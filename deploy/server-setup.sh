#!/bin/bash
# One-time setup of the Oracle Ubuntu 24.04 server for the hosted NPS Tracker.
# Run on the server (safe to run again):   bash ~/NPS-Tracker/deploy/server-setup.sh
set -euo pipefail

echo "== time zone: India"
sudo timedatectl set-timezone Asia/Kolkata

echo "== 2 GB swap (helps the one-time web build on a small server)"
if ! sudo swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== open web ports in the server's own firewall"
# Oracle's Ubuntu images reject everything except SSH before Oracle's network rules even apply.
# Done before Docker is installed, so the saved rules don't include Docker's own.
reject_at() { sudo iptables -L INPUT --line-numbers -n | awk '$2=="REJECT"{print $1; exit}'; }
for rule in "-p tcp --dport 80" "-p tcp --dport 443" "-p udp --dport 443"; do
  if ! sudo iptables -C INPUT $rule -m state --state NEW -j ACCEPT 2>/dev/null; then
    n="$(reject_at)"
    if [ -n "$n" ]; then sudo iptables -I INPUT "$n" $rule -m state --state NEW -j ACCEPT
    else sudo iptables -A INPUT $rule -m state --state NEW -j ACCEPT; fi
  fi
done
if command -v netfilter-persistent >/dev/null; then sudo netfilter-persistent save >/dev/null 2>&1; fi

echo "== Docker"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q docker.io docker-compose-v2 sqlite3 >/dev/null
sudo systemctl enable --now docker >/dev/null
sudo usermod -aG docker "$USER"

echo "== folders"
mkdir -p ~/NPS-Tracker/data ~/NPS-Tracker/inbox ~/NPS-Tracker/backups

echo "== done: $(docker --version 2>/dev/null || sudo docker --version), $(sudo docker compose version)"
