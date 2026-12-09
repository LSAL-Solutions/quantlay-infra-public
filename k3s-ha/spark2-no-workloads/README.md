> **Superseded 2026-10-07.** Owner: spark2 "can have workloads now". Remove the taint:
> `sudo -n k3s kubectl taint nodes spark2 quantlay.world/no-workloads-`. The tolerations that remain for it
> (node-exporter, the page-cache janitor, vllm-qwen, NATS, Longhorn) are harmless once it is gone.

# spark2 runs nothing but the control plane

Owner ruling 2026-10-01 ~22:10Z (after spark2's second hard reset of the day): "it should not be
deploying to spark 2 at all anyway". spark2 keeps its k3s server / etcd seat (quorum needs three)
and stays the dev box; no pod of any application or platform service runs there.

## What is on spark2 today (2026-10-01 22:20Z)

kube-system: coredns (1 of 3), local-path-provisioner, metrics-server, rdma-shared-dp-ds (DaemonSet, by hand)
linkerd: one replica each of destination, identity, proxy-injector (HA, required anti-affinity)
quantlay-ops: kube-state-metrics, node-exporter (DaemonSet)

## The change (owner runs the taint; it does not evict anything)

```
sudo -n k3s kubectl taint nodes spark2 quantlay.world/no-workloads=true:NoSchedule
```

NoSchedule only: nothing new lands on spark2; what runs there moves at its next roll. Before or
right after the taint:

1. CoreDNS (`platform/kube-system/coredns.yaml`, owner applies): the hostname spread constraint is
   `DoNotSchedule` with `nodeTaintsPolicy` unset (= Ignore), so a tainted spark2 still counts as a
   domain and the third replica would stay Pending. The managed manifest now sets
   `nodeTaintsPolicy: Honor` on that constraint: two nodes, skew 1, all three replicas schedule.
2. Linkerd HA (helm, owner): required anti-affinity on hostname with 3 replicas needs 3 nodes.
   `helm upgrade linkerd-control-plane … --set controllerReplicas=2 --reuse-values` (or leave the
   third replica Pending; the plane works with two).
3. node-exporter (`platform/quantlay-ops/52-node-exporter.yaml`): tolerates the taint on purpose —
   watching spark2's memory from Prometheus is monitoring the node, not deploying to it (the
   console's "< 40 GB" alert for spark2 comes from it).
4. Move what is there now, one roll each (owner for kube-system, the platform agent for its own):
   `kubectl -n kube-system rollout restart deploy/local-path-provisioner deploy/metrics-server deploy/coredns`,
   `kubectl -n linkerd rollout restart deploy`, `kubectl -n quantlay-ops rollout restart deploy/kube-state-metrics`.
5. rdma-shared-dp-ds (not in quantlay-infra): no toleration → it leaves spark2 at its next restart.

Undo: `sudo -n k3s kubectl taint nodes spark2 quantlay.world/no-workloads-`.

## Status 2026-10-01 ~22:35Z — done (owner's go, run by the app session)

Taint applied. CoreDNS re-applied with `nodeTaintsPolicy: Honor` (3/3 on spark1 + spark3). Linkerd
scaled to 2 of each by hand — CLI install, no Helm release; see `platform/linkerd/README.md` for the
upgrade flag that must carry it. local-path-provisioner, metrics-server and kube-state-metrics
restarted off spark2. Left there on purpose: node-exporter; rdma-shared-dp-ds goes at its next
restart. `dig @10.43.0.10` and `kubectl top` verified afterwards.

Follow-on: spark1's only fabric route to spark3 runs through spark2 (10.10.12.2), so a spark2 reset
partitions spark1 from spark3 — the spark1↔spark3 DAC (netplan staged in `k3s-ha/netplan/`) is the
hardware item that removes spark2 from every path.
