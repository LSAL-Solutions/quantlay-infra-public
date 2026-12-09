> **Superseded 2026-10-01.** The link is now a Kubernetes object: `platform/nmstate/` (kubernetes-nmstate
> policies per node, NetworkManager-owned ports). These netplan files stay as the record of the
> original design and as a manual fallback; do not install them alongside the policies.

# Fabric triangle (plan Phase 4)

Today the fabric is a chain: spark1 (enp1s0f1np1, 10.10.12.1) — spark2 (10.10.12.2 / 10.10.13.1) — spark3
(enp1s0f0np0, 10.10.13.2). spark1's port 0 and spark3's port 1 are free 200 GbE QSFP ports.

When the owner's QSFP56 DAC is cabled spark1:enp1s0f0np0 ↔ spark3:enp1s0f1np1:
1. `spark1-51-cx7-triangle.yaml` → spark1 `/etc/netplan/51-cx7-triangle.yaml`;
   `spark3-51-cx7-triangle.yaml` → spark3. Raise the metric of the existing via-spark2 route in each
   node's `50-cx7-fabric.yaml` to 200. `sudo netplan generate && sudo netplan apply` (flannel's
   endpoints are the node IPs and do not change).
2. Verify: `ip route get 10.10.13.2 from 10.10.12.1` shows via 10.10.14.2; `ping -M do -s 8972 10.10.13.2`
   succeeds; `sudo k3s kubectl get --raw /readyz/etcd` is ok; a cell on spark1 can reach a cell on spark3
   (`wget -qO- http://<pod ip>:8080/healthz`).
3. No WiFi backup routes: node-to-node traffic is the CX7 fabric only (owner 2026-10-08; the WiFi failover script is gone).
4. Hub-loss test in an owner window: `sudo systemctl stop k3s` on spark2 → `kubectl get nodes` from spark1
   still works (2 of 3 etcd), DNS resolves, quantlay.world answers; then both fabric links down on spark2.
