#!/usr/bin/env bash
# Let each etcd peer accept a CA-signed peer certificate from any of the node's
# addresses (spark2 reaches spark3 from 10.10.13.1; on the WiFi failover path
# nodes reach each other from 192.168.4.x): etcd's
# peer-skip-client-san-verification. The certificates are still verified
# against the cluster's etcd CA. One node at a time, so two of three members
# always hold quorum. Usage (from spark2): ./etcd_skip_san.sh spark3
set -euo pipefail
node=${1:?usage: etcd_skip_san.sh <node>}
run() { if [ "$node" = "$(hostname -s)" ]; then bash -c "$1"; else ssh -o BatchMode=yes "$node" "$1"; fi; }
kubectl() { sudo -n k3s kubectl "$@"; }

run "sudo -n grep -q peer-skip-client-san-verification /etc/rancher/k3s/config.yaml || sudo -n sed -i 's/^  - election-timeout=3000$/  - election-timeout=3000\n  - peer-skip-client-san-verification=true/' /etc/rancher/k3s/config.yaml"
run "sudo -n grep -c peer-skip-client-san-verification=true /etc/rancher/k3s/config.yaml" | grep -q '^1$'
echo "restarting k3s on $node at $(date -u +%TZ)"
run "sudo -n systemctl restart k3s"
for i in $(seq 1 60); do
  ready=$(kubectl get node "$node" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || true)
  etcd=$(kubectl get --raw '/readyz/etcd' 2>/dev/null || true)
  [ "$ready" = "True" ] && [ "$etcd" = "ok" ] && break
  sleep 5
done
run "sudo -n journalctl -u k3s --since '-2 min' --no-pager | grep -c 'rejected connection'" || true
[ "$ready" = "True" ] && [ "$etcd" = "ok" ] && echo "OK $node" || { echo "NOT OK $node (ready=$ready etcd=$etcd)"; exit 1; }
