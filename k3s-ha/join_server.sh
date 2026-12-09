#!/usr/bin/env bash
# Turn a k3s agent into a k3s server that joins the embedded etcd cluster
# (owner 2026-09-29: "make all three servers so if spark2 is lost cluster
# stays up"). Run on spark2 (the first server) as: ./join_server.sh spark3
#
# In place: the agent's data dir (/var/lib/rancher/k3s, which holds the node's
# containers and its local-path volumes: the registry, MinIO) is kept. The
# uninstall script is NEVER run: it deletes that dir. Running containers
# survive the switch (k3s stops with KillMode=process).
set -euo pipefail
node=${1:?usage: join_server.sh <spark1|spark3>}
case "$node" in
  spark1) ip=10.10.12.1; iface=enp1s0f1np1 ;;
  spark3) ip=10.10.13.2; iface=enp1s0f0np0 ;;
  *) echo "unknown node $node" >&2; exit 2 ;;
esac
first=10.10.12.2
kubectl() { sudo -n k3s kubectl "$@"; }

# The node's config: this cluster's own settings (spark2's k3s.service
# arguments) and the etcd timings for the WiFi failover path.
token=$(sudo -n cat /var/lib/rancher/k3s/server/token)
config=$(cat <<EOF
# HA control plane (owner 2026-09-29): this node is a k3s server in the embedded etcd cluster.
server: https://${first}:6443
token: ${token}
node-name: ${node}
node-ip: ${ip}
flannel-iface: ${iface}
cluster-cidr: 10.42.0.0/16
service-cidr: 10.43.0.0/16
write-kubeconfig-mode: "644"
disable:
  - traefik
etcd-arg:
  - heartbeat-interval=300
  - election-timeout=3000
EOF
)
unit=$(sed -e "/^ExecStart=/,\$d" /etc/systemd/system/k3s.service; printf 'ExecStart=/usr/local/bin/k3s server\n')

ssh -o BatchMode=yes "$node" "sudo -n test -f /var/lib/rancher/k3s/agent/etc/containerd/config.toml && systemctl is-active k3s-agent" >/dev/null
printf '%s\n' "$config" | ssh -o BatchMode=yes "$node" 'sudo -n install -d -m 755 /etc/rancher/k3s && sudo -n tee /etc/rancher/k3s/config.yaml >/dev/null && sudo -n chmod 600 /etc/rancher/k3s/config.yaml'
printf '%s\n' "$unit" | ssh -o BatchMode=yes "$node" 'sudo -n tee /etc/systemd/system/k3s.service >/dev/null && sudo -n touch /etc/systemd/system/k3s.service.env && sudo -n chmod 600 /etc/systemd/system/k3s.service.env'
echo "switching $node from agent to server at $(date -u +%TZ)"
ssh -o BatchMode=yes "$node" 'sudo -n systemctl daemon-reload && sudo -n systemctl disable --now k3s-agent && sudo -n systemctl enable --now k3s'

for i in $(seq 1 60); do
  roles=$(kubectl get node "$node" -o jsonpath='{.metadata.labels.node-role\.kubernetes\.io/etcd}' 2>/dev/null || true)
  ready=$(kubectl get node "$node" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || true)
  [ "$roles" = "true" ] && [ "$ready" = "True" ] && break
  sleep 5
done
kubectl get nodes -o wide | cut -c1-100
[ "$roles" = "true" ] && [ "$ready" = "True" ] && echo "JOINED $node" || { echo "NOT JOINED $node (roles=$roles ready=$ready)"; exit 1; }
