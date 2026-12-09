#!/usr/bin/env python3
"""Data lake bootstrap: peer the two Garage nodes, assign the layout (one zone per node), create the
buckets and keys with their grants, and put every key into OpenBao for the consumers' ExternalSecrets.

Idempotent: run from spark2 after the Garage pods start, and again after adding a bucket or a key.
Secrets never reach the terminal or argv: keys go from the garage CLI's output straight into OpenBao
(root token from ~/.env/openbao-init.json on stdin), and the keys used on spark2 into mode-600 env
files: the host pipeline's transitional key (~/.env/datalake-host.env) and local development's
read-only key (~/.env/datalake-dev.env).

  python3 platform/datalake/bootstrap.py          everything
  python3 platform/datalake/bootstrap.py --peers  only print the bootstrap_peers line for garage.toml
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

NS = "datalake"
PODS = ["garage-0", "garage-1"]
# Garage's layout capacity per node (SI: 500G = 465.7 GiB). local-path does not enforce a volume's
# size, so the data PVC's 50 Gi is only its label: the bound is the node's disk (about 2 TiB free
# on each). Raised from 50G for the training datasets (owner 2026-10-05: "you can increase garage").
CAPACITY = "500G"
BUCKETS = ["bronze", "silver-lab", "silver-prod", "gold-lab", "gold-prod", "datasets-raw", "datasets",
           "axis-pictures-lab", "axis-pictures-prod", "langfuse"]
# Buckets the console's reader never gets (its admin token still lists a bucket and its size, never an object):
# langfuse holds the agent harness's raw trace events (prompts, tool outputs) and media, Langfuse's own (platform/langfuse), read
# only by its key `langfuse`.
NOT_FOR_THE_CONSOLE = {"langfuse"}
# key -> [(bucket, read, write)]. Garage grants per bucket: lab and prod curated data live in separate
# buckets so a lab run can never write prod's; bronze (raw drops) is shared and written only by pollers.
# Training data has its own pair, apart from the apps' data: datasets-raw holds each dataset exactly as
# fetched (written only by the fetch job's key), datasets holds the curated versions a run trains on.
GRANTS = {
    "sources-poller": [("bronze", True, True)],
    "ml-pipeline": [("bronze", True, True)],   # the producer pipeline (quantlay apps/quantlay-pipeline): the books' reads, both envs
    "ml-lab": [("bronze", True, False), ("silver-lab", True, True), ("gold-lab", True, True)],
    "ml-prod": [("bronze", True, False), ("silver-prod", True, True), ("gold-prod", True, True)],
    "host-transitional": [("bronze", True, False)],   # retires with the host pipeline
    "dev-reader": [("bronze", True, False), ("silver-lab", True, False), ("gold-lab", True, False)],   # local development on spark2: read-only, lab data
    "console-reader": [(b, True, False) for b in BUCKETS if b not in NOT_FOR_THE_CONSOLE],
    "nemo-gym": [("bronze", True, False), ("silver-lab", True, False), ("silver-prod", True, False), ("gold-prod", True, True),
                 ("datasets-raw", True, False), ("datasets", True, True)],   # training: data in, curated versions and adapters out (gold-prod/models/)
    "dataset-fetch": [("datasets-raw", True, True)],   # nemo-gym's fetch job: datasets as published, nothing else
    "axis-lab": [("axis-pictures-lab", True, True)],   # Axis Learning's server: guides' pictures (sealed before they come)
    "axis-prod": [("axis-pictures-prod", True, True)],
    "langfuse": [("langfuse", True, True)],   # self-hosted Langfuse (platform/langfuse): raw trace events and media; presigned media URLs name the in-cluster endpoint
}
IN_CLUSTER = "http://s3.datalake.svc.cluster.local"
LAN = ["http://10.10.12.1:31900", "http://10.10.13.2:31900"]   # spark1 / spark3 over the fabric (transitional)
REGION = "garage"
VAULT = {   # key -> (OpenBao path under kv/, extra fields)
    "sources-poller": ("datalake/lake/s3-sources-poller", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET": "bronze"}),
    "ml-pipeline": ("platform/ml/s3-pipeline", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET_BRONZE": "bronze"}),
    "ml-lab": ("platform/ml/s3-lab", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET_BRONZE": "bronze", "S3_BUCKET_SILVER": "silver-lab", "S3_BUCKET_GOLD": "gold-lab"}),
    "ml-prod": ("platform/ml/s3-prod", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET_BRONZE": "bronze", "S3_BUCKET_SILVER": "silver-prod", "S3_BUCKET_GOLD": "gold-prod"}),
    "host-transitional": ("datalake/lake/s3-host-transitional", {"S3_ENDPOINT": LAN[0], "S3_ENDPOINT_ALT": LAN[1], "S3_BUCKET": "bronze"}),
    "console-reader": ("platform/ops/s3-console-reader", {"S3_ENDPOINT": IN_CLUSTER}),
    "nemo-gym": ("platform/nemo-gym/s3-training", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET_BRONZE": "bronze", "S3_BUCKET_SILVER": "silver-prod", "S3_BUCKET_GOLD": "gold-prod",
                                                   "S3_BUCKET_DATASETS": "datasets", "S3_BUCKET_DATASETS_RAW": "datasets-raw"}),
    "dataset-fetch": ("platform/nemo-gym/s3-dataset-fetch", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET": "datasets-raw"}),
    "axis-lab": ("axis/lab/s3", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET": "axis-pictures-lab"}),
    "axis-prod": ("axis/prod/s3", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET": "axis-pictures-prod"}),
    "langfuse": ("platform/ops/langfuse/s3", {"S3_ENDPOINT": IN_CLUSTER, "S3_BUCKET": "langfuse"}),   # read by the langfuse namespace (role langfuse: policies/langfuse-read.hcl)
    "dev-reader": ("datalake/lake/s3-dev-reader", {"S3_ENDPOINT": LAN[0], "S3_ENDPOINT_ALT": LAN[1], "S3_BUCKET_BRONZE": "bronze", "S3_BUCKET_SILVER": "silver-lab", "S3_BUCKET_GOLD": "gold-lab"}),
}
ADMIN_TOKEN_NAME = "console-reader"
ADMIN_SCOPE = "ListBuckets,GetBucketInfo,GetClusterHealth,GetClusterStatus"
ADMIN_VAULT = "platform/ops/garage-admin-reader"
HOST_FILES = {   # keys that also land in a mode-600 env file on spark2 (the LAN endpoint)
    "host-transitional": Path.home() / ".env" / "datalake-host.env",
    "dev-reader": Path.home() / ".env" / "datalake-dev.env",
}


def kubectl(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["sudo", "-n", "k3s", "kubectl", *args], input=stdin, capture_output=True, text=True)


def garage(*args: str, pod: str = PODS[0]) -> subprocess.CompletedProcess:
    return kubectl("-n", NS, "exec", pod, "--", "/garage", *args)


def bao(*args: str, stdin: str = "") -> subprocess.CompletedProcess:
    token = json.loads((Path.home() / ".env" / "openbao-init.json").read_text())["root_token"]
    return kubectl("-n", "shared-services", "exec", "-i", "openbao-0", "--", "sh", "-c",
                   'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"', "--", *args, stdin=token + "\n" + stdin)


def _bytes(size: str) -> float:
    """'500G' (SI, as Garage takes it), '46.6 GiB' or '465.7GiB' (as it prints) in bytes."""
    m = re.fullmatch(r"\s*([\d.]+)\s*([KMGT])(i?)B?\s*", size)
    if not m:
        raise ValueError(f"not a size: {size!r}")
    return float(m.group(1)) * (1024 if m.group(3) else 1000) ** "KMGT".index(m.group(2)) * (1024 if m.group(3) else 1000)


def must(r: subprocess.CompletedProcess, what: str) -> str:
    if r.returncode != 0:
        sys.exit(f"{what}: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def node_ids() -> dict[str, str]:
    ids = {}
    for pod in PODS:
        out = must(garage("node", "id", "-q", pod=pod), f"node id {pod}")
        m = re.search(r"\b([0-9a-f]{64})\b", out)
        if not m:
            sys.exit(f"node id {pod}: no id in the output")
        ids[pod] = m.group(1)
    return ids


def wait_running() -> None:
    for _ in range(60):
        phases = [kubectl("-n", NS, "get", "pod", p, "-o", "jsonpath={.status.phase}").stdout for p in PODS]
        if all(ph == "Running" for ph in phases):
            return
        time.sleep(5)
    sys.exit(f"garage pods not Running: {phases}")


def main() -> None:
    wait_running()
    ids = node_ids()
    peers = ", ".join(f'"{ids[p]}@{p}.garage.{NS}.svc.cluster.local:3901"' for p in PODS)
    if "--peers" in sys.argv:
        print(f"bootstrap_peers = [{peers}]")
        return

    # 1. peering (both directions are learnt from one connect)
    r = garage("node", "connect", f"{ids[PODS[1]]}@{PODS[1]}.garage.{NS}.svc.cluster.local:3901")
    print("connect:", "ok" if r.returncode == 0 else (r.stderr or r.stdout).strip()[:160])

    # 2. layout: one zone per node, named after the node
    show = must(garage("layout", "show"), "layout show")
    m = re.search(r"layout version:\s*(\d+)", show, re.I)
    version = int(m.group(1)) if m else 0
    if version == 0:
        for pod in PODS:
            node = kubectl("-n", NS, "get", "pod", pod, "-o", "jsonpath={.spec.nodeName}").stdout.strip()
            must(garage("layout", "assign", "-z", node, "-c", CAPACITY, ids[pod][:16]), f"layout assign {pod}")
        must(garage("layout", "apply", "--version", "1"), "layout apply")
        print("layout: applied version 1 (zones", ", ".join(kubectl("-n", NS, "get", "pod", p, "-o", "jsonpath={.spec.nodeName}").stdout for p in PODS) + ")")
    else:
        # the capacity is reconciled: a node assigned another one is reassigned, then the next version
        # applied (with replication 2 on two nodes every node holds everything, so nothing moves)
        want = _bytes(CAPACITY)
        roles = re.findall(r"^([0-9a-f]{16})\s+\S+\s+(\S+)\s+([\d.]+)\s*([KMGT]i?B)\b", show, re.M)
        stale = [(nid, zone) for nid, zone, num, unit in roles if abs(_bytes(num + unit) - want) > 0.01 * want]
        if stale:
            for nid, zone in stale:
                must(garage("layout", "assign", "-z", zone, "-c", CAPACITY, nid), f"layout assign {nid}")
            must(garage("layout", "apply", "--version", str(version + 1)), "layout apply")
            print(f"layout: capacity {CAPACITY} per node, applied version {version + 1}")
        else:
            print(f"layout: version {version} already applied, {CAPACITY} per node")

    # 3. buckets
    for b in BUCKETS:
        if garage("bucket", "info", b).returncode != 0:
            must(garage("bucket", "create", b), f"bucket create {b}")
            print("bucket created:", b)

    # 4. keys, grants, OpenBao
    for key, grants in GRANTS.items():
        if garage("key", "info", key).returncode != 0:
            must(garage("key", "create", key), f"key create {key}")
            print("key created:", key)
        for bucket, read, write in grants:
            must(garage("bucket", "allow", *(["--read"] if read else []), *(["--write"] if write else []), bucket, "--key", key), f"allow {key} on {bucket}")
        info = must(garage("key", "info", "--show-secret", key), f"key info {key}")
        kid = re.search(r"Key ID:\s*(GK[0-9a-f]+)", info)
        sec = re.search(r"Secret key:\s*([0-9a-f]{64})", info)
        if not kid or not sec:
            sys.exit(f"key info {key}: could not read the key id and secret from the CLI output")
        path, extra = VAULT[key]
        payload = {"AWS_ACCESS_KEY_ID": kid.group(1), "AWS_SECRET_ACCESS_KEY": sec.group(1), "S3_REGION": REGION, **extra}
        must(bao("kv", "put", "-mount=kv", path, "-", stdin=json.dumps(payload)), f"vault {path}")
        if key in HOST_FILES:
            env_file = HOST_FILES[key]
            env_file.parent.mkdir(mode=0o700, exist_ok=True)
            env_file.touch(mode=0o600, exist_ok=True)
            env_file.chmod(0o600)
            env_file.write_text("".join(f"{k}={v}\n" for k, v in payload.items()))
        print(f"key {key}: grants {[(b, ('rw' if w else 'r')) for b, _, w in grants]} -> kv/{path}")

    # 5. a scoped admin token for the console (bucket sizes, cluster health): read-only calls only
    have = bao("kv", "get", "-mount=kv", "-field=GARAGE_ADMIN_TOKEN", ADMIN_VAULT)
    if have.returncode != 0 or not have.stdout.strip():
        garage("admin-token", "delete", ADMIN_TOKEN_NAME)        # an earlier token whose secret was never stored
        out = must(garage("admin-token", "create", "--scope", ADMIN_SCOPE, ADMIN_TOKEN_NAME), "admin-token create")
        m = re.search(r"bearer token[^\n]*\n\s*(\S+)", out)
        if not m:
            sys.exit("admin-token create: no token in the output")
        payload = {"GARAGE_ADMIN_URL": "http://garage-admin.datalake.svc.cluster.local:3903", "GARAGE_ADMIN_TOKEN": m.group(1)}
        must(bao("kv", "put", "-mount=kv", ADMIN_VAULT, "-", stdin=json.dumps(payload)), f"vault {ADMIN_VAULT}")
        print(f"admin token {ADMIN_TOKEN_NAME}: scope {ADMIN_SCOPE} -> kv/{ADMIN_VAULT}")
    else:
        print(f"admin token {ADMIN_TOKEN_NAME}: already in kv/{ADMIN_VAULT}")

    status = must(garage("status"), "status")
    print("\n".join(line for line in status.splitlines() if line.strip())[:1200])
    print(f"\nbootstrap_peers = [{peers}]")


if __name__ == "__main__":
    main()
