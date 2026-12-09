#!/usr/bin/env python3
"""Validate the final input-owner switch without deploying it or touching Dagster state."""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

import yaml

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("bridge_check", Path(__file__).with_name("check.py"))
BRIDGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BRIDGE)
RETIRED = ("quantmodel", "quantlay-live", "quantlay-sealer")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def at_head(path):
    return subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True, check=True).stdout


def resource_key(obj):
    return (obj["kind"], obj["metadata"].get("namespace"), obj["metadata"]["name"])


def check_workspace(before, after):
    previous = next(d for d in before if d and d["kind"] == "HelmRelease")
    current = next(d for d in after if d and d["kind"] == "HelmRelease")
    previous = copy.deepcopy(previous)
    servers = previous["spec"]["values"]["dagsterWebserver"]["workspace"]["servers"]
    for server in servers:
        if server["name"] in ("quantmodel-lab", "quantmodel-prod"):
            server["name"] = server["name"].replace("quantmodel-", "nflverse-inputs-")
            server["host"] = server["host"].replace("quantmodel-", "nflverse-inputs-")
    assert current == previous, "Only the two input-owner workspace entries may change"
    assert servers == [
        {"host": "nflverse-inputs-lab", "port": 3030, "name": "nflverse-inputs-lab"},
        {"host": "nflverse-inputs-prod", "port": 3030, "name": "nflverse-inputs-prod"},
        {"host": "tensorlens-ml", "port": 3030, "name": "tensorlens-ml"},
    ]


def check_root(environment, before, after):
    expected = [r for r in before["resources"] if not any(r == f"../../apps/{name}/overlays/{environment}" for name in RETIRED)]
    expected.append(f"../../apps/nflverse-inputs/overlays/{environment}")
    assert set(after["resources"]) == set(expected), f"{environment}: independent roots must be retained"
    assert len(after["resources"]) == len(set(after["resources"])), "Duplicate root"


def check_runner(before, after):
    expected = copy.deepcopy(before)
    pod = expected["template"]["spec"]
    expressions = pod["affinity"]["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"]
    assert expressions in [
        [{"matchExpressions": [{"key": "kubernetes.io/hostname", "operator": "In", "values": hosts}]}]
        for hosts in (["spark1", "spark3"], ["spark1", "spark2"])
    ], "Unexpected repository runner selector"
    expressions[0]["matchExpressions"][0]["values"] = ["spark1", "spark2"]
    env = pod["containers"][0]["env"]
    [host] = [v for v in env if v["name"] == "BUILDKIT_HOST"]
    host["value"] = "tcp://tensorlens-buildkit.arc-runners.svc.cluster.local:1234"
    assert after == expected, "Only quantmodel placement and its builder may change"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--kustomize", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    checks = []
    renders = {}

    def build(path, name):
        command = [str(args.kustomize), "build"] if args.kustomize else ["kubectl", "kustomize"]
        result = subprocess.run([*command, str(ROOT / path)], capture_output=True, text=True, check=True)
        (args.output / f"{name}.yaml").write_text(result.stdout)
        (args.output / f"{name}.stderr.txt").write_text(result.stderr)
        renders[name] = sha(result.stdout.encode())
        return [d for d in yaml.safe_load_all(result.stdout) if d]

    removals = {}
    for environment in ("lab", "prod"):
        path = f"clusters/{environment}/kustomization.yaml"
        check_root(environment, yaml.safe_load(at_head(path)), yaml.safe_load((ROOT / path).read_text()))
        checks.append(f"{environment}_only_retired_roots_replaced")
        final = build(f"clusters/{environment}", f"cluster-{environment}")
        final_keys = {resource_key(o) for o in final}
        bridge = build(f"apps/nflverse-inputs/overlays/{environment}", f"inputs-{environment}")
        checks.extend(f"{environment}:{c}" for c in BRIDGE.validate(environment, bridge))
        assert {resource_key(o) for o in bridge} <= final_keys
        checks.append(f"{environment}_final_root_registers_bridge")
        removed = []
        for app in RETIRED:
            old = build(f"apps/{app}/overlays/{environment}", f"retired-{app}-{environment}")
            assert not ({resource_key(o) for o in old} & final_keys)
            removed.extend({"kind": o["kind"], "namespace": o["metadata"].get("namespace"), "name": o["metadata"]["name"]} for o in old)
        assert len(removed) == 5, removed
        assert not any(o["kind"] in ("PersistentVolumeClaim", "PersistentVolume", "Secret", "ExternalSecret") for o in removed)
        checks.append(f"{environment}_only_five_worker_objects_retired_no_data")
        removals[environment] = removed
        assert not any(o["kind"] == "CronJob" and o["spec"]["schedule"] == "*/2 * * * *" for o in final)
        checks.append(f"{environment}_no_replacement_forecast_cron")
    workspace_path = "platform/ml/40-dagster.yaml"
    before = list(yaml.safe_load_all(at_head(workspace_path)))
    after = list(yaml.safe_load_all((ROOT / workspace_path).read_text()))
    check_workspace(before, after)
    checks.append("workspace_only_changes_two_owners_preserves_tensorlens_launcher_queue")
    state_path = "platform/ml/45-producer-work.yaml"
    assert (ROOT / state_path).read_bytes() == at_head(state_path)
    claims = [o["metadata"]["name"] for o in yaml.safe_load_all((ROOT / state_path).read_text()) if o and o["kind"] == "PersistentVolumeClaim"]
    assert set(claims) == {"producer-work", "producer-work-prod", "producer-work-s2", "producer-work-prod-s2"}
    checks.append("all_four_original_claims_byte_unchanged")
    runner_path = "platform/arc/runner-quantmodel.values.yaml"
    old_runner = yaml.safe_load(at_head(runner_path))
    runner = yaml.safe_load((ROOT / runner_path).read_text())
    check_runner(old_runner, runner)
    checks.append("only_quantmodel_runner_restricted_to_spark1_spark2")
    for path in ("platform/arc/runner-quantlay.values.yaml", "platform/flux/gotk-sync.yaml"):
        assert (ROOT / path).read_bytes() == at_head(path)
        checks.append(f"unchanged:{path}")
    flux = [d for d in yaml.safe_load_all((ROOT / "platform/flux/gotk-sync.yaml").read_text()) if d and d.get("kind") == "Kustomization"]
    prune = {d["metadata"]["name"]: d["spec"]["prune"] for d in flux}
    assert prune["quantlay-lab"] is True and prune["quantlay-prod"] is False
    checks.append("production_prune_false_requires_exact_later_retirement")

    negative = []
    bad_workspace = copy.deepcopy(after)
    next(d for d in bad_workspace if d and d["kind"] == "HelmRelease")["spec"]["values"]["dagsterWebserver"]["workspace"]["servers"].pop()
    bad_runner = copy.deepcopy(runner)
    bad_runner["template"]["spec"]["affinity"]["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"][0]["matchExpressions"][0]["values"].append("spark3")
    for name, call in (("missing_tensorlens", lambda: check_workspace(before, bad_workspace)),
                       ("spark3_runner", lambda: check_runner(old_runner, bad_runner))):
        try:
            call()
        except AssertionError:
            negative.append(name)
        else:
            raise AssertionError(f"Unsafe handoff accepted: {name}")
    receipt = {"schema_version": 1, "status": "passed", "passed": len(checks), "checks": checks,
               "negative_cases_refused": negative, "retirement_objects": removals,
               "preserved_claims": claims, "render_sha256": renders,
               "git_head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip(),
               "new_acquisition_schedules_default": "STOPPED", "runtime_state_mutated": False,
               "kubernetes_api_called": False, "deployment_applied": False}
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": "passed", "checks": len(checks), "negative_cases_refused": negative,
                      "retirement_object_counts": {k: len(v) for k, v in removals.items()}}))


if __name__ == "__main__":
    main()
