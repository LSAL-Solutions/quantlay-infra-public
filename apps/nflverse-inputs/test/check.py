#!/usr/bin/env python3
"""Render and check the input-only bridge. No Kubernetes API calls or deployments."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess

import yaml


APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
EXPECTED = {
    "lab": {
        "digest": "sha256:5d464d4f1af091b18053f7dfbf7235b00caf9e8edffd8bef40149ef9b7650a6c",
        "claim": "producer-work-s2",
    },
    "prod": {
        "digest": "sha256:a2c8cdd8e06bc836523fb005fee9dc762d2575023f5bf4a06d75649a43b0b1b4",
        "claim": "producer-work-prod-s2",
    },
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def assignments(tree: ast.Module) -> dict[str, ast.expr]:
    return {node.targets[0].id: node.value for node in tree.body
            if isinstance(node, ast.Assign) and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)}


def validate(env: str, objects: list[dict]) -> list[str]:
    checks = []

    def check(name: str, ok: bool) -> None:
        if not ok:
            raise AssertionError(f"{env}: {name}")
        checks.append(name)

    check("exact_resource_set", sorted(o["kind"] for o in objects) == ["ConfigMap", "Deployment", "Service"])
    by_kind = {o["kind"]: o for o in objects}
    cm, dep, svc = (by_kind[k] for k in ("ConfigMap", "Deployment", "Service"))
    name, config_name = f"nflverse-inputs-{env}", f"nflverse-inputs-definitions-v1-{env}"
    check("resource_names", dep["metadata"]["name"] == svc["metadata"]["name"] == name
          and cm["metadata"]["name"] == config_name)
    check("namespace_and_environment", all(o["metadata"]["namespace"] == "ml"
          and o["metadata"]["labels"]["quantlay.world/env"] == env for o in objects))
    check("immutable_definitions", cm.get("immutable") is True and set(cm["data"]) == {"inputs.py"})
    code = cm["data"]["inputs.py"]
    tree = ast.parse(code, filename=f"{config_name}/inputs.py")
    compile(tree, filename=f"{config_name}/inputs.py", mode="exec")
    check("valid_python_definitions", True)
    imports = [(n.module, [a.name for a in n.names]) for n in tree.body if isinstance(n, ast.ImportFrom)]
    check("pinned_ingest_import", imports == [("src.orchestration", ["nflverse"])])
    values = assignments(tree)
    check("only_schedule_and_definitions", set(values) == {"ingest_schedule", "defs"})
    schedule = values["ingest_schedule"]
    check("schedule_factory", isinstance(schedule, ast.Call) and ast.unparse(schedule.func) == "dg.ScheduleDefinition")
    schedule_args = {k.arg: ast.unparse(k.value) for k in schedule.keywords}
    check("same_ingest_schedule_stopped", schedule_args == {
        "name": "'nflverse_ingest_on_update_times'", "job": "nflverse.ingest_job",
        "cron_schedule": "nflverse.UTC_TIMES", "execution_timezone": "'UTC'",
        "default_status": "dg.DefaultScheduleStatus.STOPPED",
    })
    definitions = values["defs"]
    check("definitions_factory", isinstance(definitions, ast.Call) and ast.unparse(definitions.func) == "dg.Definitions")
    defs_args = {k.arg: ast.unparse(k.value) for k in definitions.keywords}
    check("input_only_registration", defs_args == {
        "assets": "[*nflverse.releases, nflverse.nflverse_snapshot]",
        "asset_checks": "[nflverse.snapshot_holds_current_releases]",
        "jobs": "[nflverse.ingest_job]", "schedules": "[ingest_schedule]", "sensors": "[]",
    })
    spec = dep["spec"]
    pod = spec["template"]["spec"]
    labels = spec["template"]["metadata"]["labels"]
    selector = {"app.kubernetes.io/name": name}
    check("service_selects_only_its_pods", svc["spec"]["selector"] == spec["selector"]["matchLabels"] == selector
          and all(labels[k] == v for k, v in selector.items()))
    check("existing_policy_labels", labels["app.kubernetes.io/component"] == "code-location"
          and labels["app.kubernetes.io/part-of"] == "dagster")
    check("grpc_service", svc["spec"]["ports"] == [{"name": "grpc", "port": 3030, "targetPort": "grpc"}])
    check("single_recreate_code_pod", spec["replicas"] == 1 and spec["strategy"] == {"type": "Recreate"}
          and len(pod["containers"]) == 1)
    allowed = [{"matchExpressions": [{"key": "kubernetes.io/hostname", "operator": "In", "values": ["spark1", "spark2"]}]}]
    check("code_placement_spark1_spark2_only", pod["affinity"]["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"] == allowed)
    check("no_code_service_account_token", pod["automountServiceAccountToken"] is False)
    check("nonroot_runtime_default", pod["securityContext"] == {"runAsNonRoot": True, "runAsUser": 1000,
          "runAsGroup": 1000, "fsGroup": 1000, "seccompProfile": {"type": "RuntimeDefault"}})
    container = pod["containers"][0]
    image = "registry.local:5000/quantmodel/quantmodel@" + EXPECTED[env]["digest"]
    check("existing_image_pinned", container["image"] == image)
    check("readonly_code_container", container["securityContext"] == {"allowPrivilegeEscalation": False,
          "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}})
    check("python_file_code_origin", container["command"] == ["dagster", "api", "grpc", "-h", "0.0.0.0", "-p", "3030", "-f", "/opt/nflverse-inputs/inputs.py"])
    check("grpc_readiness", container["readinessProbe"]["exec"]["command"] == ["dagster", "api", "grpc-health-check", "-p", "3030"])
    envs = {v["name"]: v for v in container["env"]}
    check("run_image_matches_code_image", envs["DAGSTER_CURRENT_IMAGE"]["value"] == image)
    check("code_environment", envs["QUANTLAY_ENV"]["value"] == env)
    check("only_control_database_secret", set(envs) == {"QUANTLAY_ENV", "DAGSTER_CURRENT_IMAGE", "DAGSTER_PG_PASSWORD", "DAGSTER_CLI_API_GRPC_CONTAINER_CONTEXT"}
          and envs["DAGSTER_PG_PASSWORD"]["valueFrom"] == {"secretKeyRef": {"name": "dagster-postgres", "key": "postgresql-password"}}
          and container["envFrom"] == [{"configMapRef": {"name": "dagster-pipeline-env"}}])
    check("code_definition_mount_without_data", pod["volumes"] == [
        {"name": "definitions", "configMap": {"name": config_name}}, {"name": "tmp", "emptyDir": {"sizeLimit": "1Gi"}},
    ] and container["volumeMounts"] == [
        {"name": "definitions", "mountPath": "/opt/nflverse-inputs", "readOnly": True}, {"name": "tmp", "mountPath": "/tmp"},
    ])
    context = json.loads(envs["DAGSTER_CLI_API_GRPC_CONTAINER_CONTEXT"]["value"])
    check("one_kubernetes_context", set(context) == {"k8s"})
    context = context["k8s"]
    check("run_namespace_and_account", context["namespace"] == "ml" and context["service_account_name"] == "dagster")
    check("no_source_or_publisher_secrets", context["env_secrets"] == ["dagster-postgres"]
          and context["env_config_maps"] == ["dagster-pipeline-env"])
    run = context["run_k8s_config"]
    run_pod, run_container = run["pod_spec_config"], run["container_config"]
    allowed_run = [{"match_expressions": [{"key": "kubernetes.io/hostname", "operator": "In", "values": ["spark1", "spark2"]}]}]
    check("run_placement_spark1_spark2_only", run_pod["affinity"]["node_affinity"]["required_during_scheduling_ignored_during_execution"]["node_selector_terms"] == allowed_run)
    check("isolated_retained_claim_and_definitions", run_pod["volumes"] == [
        {"name": "work", "persistent_volume_claim": {"claim_name": EXPECTED[env]["claim"]}},
        {"name": "definitions", "config_map": {"name": config_name}},
    ])
    check("run_environment", run_container["env"] == [{"name": "QUANTLAY_ENV", "value": env}])
    check("run_mounts_saved_code_origin_and_raw_paths", run_container["volume_mounts"] == [
        {"name": "work", "mount_path": "/home/leoc619/quantmodel-data", "sub_path": "quantmodel-data"},
        {"name": "work", "mount_path": "/home/leoc619/quantmodel/output", "sub_path": "output"},
        {"name": "definitions", "mount_path": "/opt/nflverse-inputs", "read_only": True},
    ])
    return checks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write renders and a JSON receipt into a new evidence directory")
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    result = {"schema_version": 1, "validation": "static_render_only", "kubernetes_api_called": False,
              "cluster_mutated": False, "environments": {}}
    for env in EXPECTED:
        command = ["kubectl", "kustomize", str(APP / "overlays" / env)]
        render = subprocess.run(command, check=True, capture_output=True, text=True)
        objects = list(yaml.safe_load_all(render.stdout))
        checks = validate(env, objects)
        result["environments"][env] = {"checks": checks, "passed": len(checks),
            "render_sha256": sha(render.stdout.encode()), "image": EXPECTED[env]["digest"], "claim": EXPECTED[env]["claim"]}
        if args.output:
            (args.output / f"{env}.yaml").write_text(render.stdout)
            (args.output / f"{env}.stderr.txt").write_text(render.stderr)
    result["source_sha256"] = {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in sorted(APP.rglob("*"))
                               if p.is_file() and "__pycache__" not in p.parts}
    result["passed"] = sum(e["passed"] for e in result["environments"].values())
    if args.output:
        (args.output / "receipt.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": "passed", "checks": result["passed"], "validation": result["validation"]}))


if __name__ == "__main__":
    main()
