#!/usr/bin/env bash
# Render estate.nft.in with Cloudflare's current ranges and load it on this node (idempotent).
# Usage: sudo ./install.sh [--dry-run]. Persists as /etc/nftables.d/estate.nft, included from
# /etc/nftables.conf, and enables nftables.service. ufw stays inactive.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
v4=$(curl -fsSL -m 15 https://www.cloudflare.com/ips-v4 | tr '\n' ',' | sed 's/,$//')
v6=$(curl -fsSL -m 15 https://www.cloudflare.com/ips-v6 | tr '\n' ',' | sed 's/,$//')
[ -n "$v4" ] && [ -n "$v6" ] || { echo "could not fetch Cloudflare ranges"; exit 2; }
rendered=$(mktemp)
sed -e "s#@CLOUDFLARE_V4@#$v4#" -e "s#@CLOUDFLARE_V6@#$v6#" "$here/estate.nft.in" > "$rendered"
nft -c -f "$rendered"
if [ "${1:-}" = "--dry-run" ]; then echo "syntax ok:"; cat "$rendered"; exit 0; fi
install -d -m 755 /etc/nftables.d
install -m 644 "$rendered" /etc/nftables.d/estate.nft
# The service file must never flush the ruleset: k3s, flannel and docker live in other tables.
printf '#!/usr/sbin/nft -f\n# The estate firewall only; each included file replaces its own table.\ninclude "/etc/nftables.d/*.nft"\n' > /etc/nftables.conf
nft -f /etc/nftables.d/estate.nft
systemctl enable nftables.service >/dev/null 2>&1
nft list table inet estate_fw | head -5
echo "estate_fw loaded on $(hostname)"
