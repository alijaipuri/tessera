#!/usr/bin/env bash
# One-time server setup (Ubuntu on Oracle Cloud): Docker, firewall, and start Tessera behind HTTPS.
#   bash deploy/server/setup.sh <domain>      e.g. 129-146-1-2.sslip.io
set -euo pipefail
DOMAIN="$1"
if ! command -v docker > /dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
# Oracle's Ubuntu images block everything but SSH in iptables: open HTTP and HTTPS
for p in 80 443; do
  sudo iptables -C INPUT -p tcp --dport $p -j ACCEPT 2> /dev/null || sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport $p -j ACCEPT
done
sudo sh -c 'command -v netfilter-persistent > /dev/null && netfilter-persistent save' || true
cd "$(dirname "$0")"
echo "TESSERA_DOMAIN=$DOMAIN" > .env
sudo docker compose up -d --build
echo "Tessera is starting at https://$DOMAIN (first start downloads history and trains: ~10 minutes)"
