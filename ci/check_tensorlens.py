"""Keep TensorLens compute off Spark3, including Dagster-created run pods."""
import json
import argparse
from pathlib import Path
import subprocess
import re

import yaml

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {"spark1", "spark2"}
ENGINE = "tensorlens-engine-ml"


def one(objects, kind, name):
    selected = [o for o in objects if o["kind"] == kind and o["metadata"]["name"] == name]
    assert len(selected) == 1, f"Expected one {kind}/{name}"
    return selected[0]


def check_overlay_partition(lab, prod):
    """Check final owners, effective environment and single-worker/storage bounds."""
    checks = []

    def check(name, condition):
        assert condition, name
        checks.append(name)

    check("lab_only_code_location", {o["metadata"]["name"] for o in lab if o["kind"] == "Deployment"} == {"tensorlens-ml"})
    check("prod_only_existing_engine", {o["metadata"]["name"] for o in prod if o["kind"] == "Deployment"} == {ENGINE})
    check("engine_service_absent_from_lab", not any(o["kind"] == "Service" and o["metadata"]["name"] == ENGINE for o in lab))
    check("prod_has_no_code_service", not any(o["kind"] == "Service" and o["metadata"]["name"] == "tensorlens-ml" for o in prod))
    identities = lambda docs: {(o["apiVersion"], o["kind"], o["metadata"].get("namespace"), o["metadata"]["name"]) for o in docs}
    check("separate_resource_inventories", not identities(lab).intersection(identities(prod)))
    # Include the serialized Dagster run context, not just the code-server env.
    check("no_prod_credentials_in_lab", all(s not in json.dumps(lab) for s in ("nats-live-writer-prod", "tensorlens-db-writer-prod")))
    check("no_writer_dsn_in_lab", all(s not in json.dumps(lab) for s in ("TENSORLENS_BACKEND_DSN", "TENSORLENS_REPORTS_DB_DSN")))
    check("no_lab_credentials_in_prod", all(s not in json.dumps(prod) for s in ("nats-live-writer-lab", "tensorlens-db-writer-lab")))
    claims = {o["metadata"]["name"] for o in lab if o["kind"] == "PersistentVolumeClaim"}
    check("existing_shared_claims_stay_lab_owned", claims == {"tensorlens-ml-sources", "tensorlens-ml-artifacts", "tensorlens-ml-state"})
    check("prod_creates_no_storage", not any(o["kind"] in {"PersistentVolume", "PersistentVolumeClaim"} for o in prod))
    deployment = one(prod, "Deployment", ENGINE)
    service = one(prod, "Service", ENGINE)
    pod = deployment["spec"]["template"]["spec"]
    engine = next(c for c in pod["containers"] if c["name"] == "engine")
    stage = next(c for c in pod["initContainers"] if c["name"] == "stage-release")
    code = one(lab, "Deployment", "tensorlens-ml")["spec"]["template"]["spec"]["containers"][0]
    code_env = {e["name"]: e for e in code["env"]}
    context = json.loads(code_env["DAGSTER_CLI_API_GRPC_CONTAINER_CONTEXT"]["value"])
    run_env = {e["name"]: e for e in context["k8s"]["run_k8s_config"]["container_config"]["env"]}
    check("code_and_generated_jobs_stay_lab", code_env["QUANTLAY_ENV"].get("value") == "lab" and run_env["QUANTLAY_ENV"].get("value") == "lab")
    check("all_tensorlens_namespaced_objects_remain_ml", all(o["metadata"].get("namespace") == "ml" for o in lab + prod if o["kind"] != "PersistentVolume"))
    check("immutable_deployment_selector", deployment["spec"]["selector"] == {"matchLabels": {"app.kubernetes.io/name": ENGINE}})
    labels = deployment["spec"]["template"]["metadata"]["labels"]
    publisher_labels = {"app.kubernetes.io/name": ENGINE, "app.kubernetes.io/component": "tensorlens-engine", "quantlay.world/component": "tensorlens-db-publisher", "quantlay.world/env": "prod"}
    check("prod_engine_labels", all(labels.get(k) == v for k, v in publisher_labels.items()))
    check("service_routes_only_prod_engine", service["spec"]["selector"] == {"app.kubernetes.io/name": ENGINE, "quantlay.world/env": "prod"})
    policy = one(prod, "NetworkPolicy", "tensorlens-live-publication-prod")["spec"]
    check("prod_publication_policy_exact_scope", policy == {
        "podSelector": {"matchLabels": publisher_labels}, "policyTypes": ["Egress"], "egress": [
            {"to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "quantlay"}}, "podSelector": {"matchLabels": {"app.kubernetes.io/name": "quantlay-backend-db"}}}],
             "ports": [{"protocol": "TCP", "port": 5432}]}]})
    # At most one worker (0 while paused), replaced, never rolled alongside another.
    check("single_recreate_worker", deployment["spec"]["replicas"] in (0, 1) and deployment["spec"]["strategy"] == {"type": "Recreate"})
    for obj in (deployment, service):
        check("handoff_prune_protection_" + obj["kind"].lower(), obj["metadata"].get("annotations", {}).get("kustomize.toolkit.fluxcd.io/prune") == "disabled")
    check("code_engine_stage_image_match", code["image"] == engine["image"] == stage["image"] and bool(re.fullmatch(r"registry\.local:5000/quantmodel/tensorlens@sha256:[0-9a-f]{64}", engine["image"])))
    config_ref = engine["envFrom"][0]["configMapRef"]["name"]
    config = one(prod, "ConfigMap", config_ref)["data"]
    old_configs = [o for o in lab if o["kind"] == "ConfigMap" and o["metadata"]["name"].startswith("tensorlens-ml-release-")]
    check("old_lab_config_preserved_during_handoff", len(old_configs) == 1 and old_configs[0]["data"]["QUANTLAY_ENV"] == "lab" and old_configs[0]["metadata"]["name"] != config_ref)
    env = {e["name"]: e for e in engine["env"]}
    check("prod_config_environment", config["QUANTLAY_ENV"] == "prod" and config["TENSORLENS_WORKER"] == "ml-live-prod")
    check("prod_effective_environment", env["QUANTLAY_ENV"].get("value") == "prod" and env["TENSORLENS_WORKER"].get("value") == "ml-live-prod")
    check("prod_explicit_live_mode", env["TENSORLENS_EXECUTION_MODE"].get("value") == "live")
    check("actual_node_from_downward_api", env["TENSORLENS_NODE_NAME"] == {"name": "TENSORLENS_NODE_NAME", "valueFrom": {"fieldRef": {"fieldPath": "spec.nodeName"}}})
    check("only_scoped_prod_writer", engine["envFrom"] == [{"configMapRef": {"name": config_ref}}, {"secretRef": {"name": "tensorlens-db-writer-prod"}}])
    check("no_inline_prod_dsn", all(s not in env and s not in config for s in ("TENSORLENS_BACKEND_DSN", "TENSORLENS_REPORTS_DB_DSN")))
    for name, key in (("NATS_URL", "url"), ("NATS_USER", "user"), ("NATS_PASSWORD", "password")):
        check("prod_scoped_" + name.lower(), env[name] == {"name": name, "valueFrom": {"secretKeyRef": {"name": "nats-live-writer-prod", "key": key}}})
    check("staging_uses_same_release_config", stage["envFrom"] == [{"configMapRef": {"name": config_ref}}])
    args = dict(zip(stage["args"][::2], stage["args"][1::2]))
    check("staging_exact_release_binding", args["--release-path"] == "$(TENSORLENS_RELEASE_PATH)" and args["--expected-release-id"] == "$(TENSORLENS_RELEASE_ID)" and bool(re.fullmatch(r"tl-[0-9a-f]{64}", config["TENSORLENS_RELEASE_ID"])))
    check("staging_path_confined", bool(re.fullmatch(r"releases/[A-Za-z0-9_-]+", config["TENSORLENS_RELEASE_PATH"])))
    check("staging_existing_bounds", args["--max-bytes"] == "805306368" and args["--destination"] == "/staged/release" and args["--artifacts-root"] == "/artifacts")
    mounts = {v["name"]: v for v in pod["volumes"]}
    check("existing_artifact_state_claims_reused", mounts["artifacts"]["persistentVolumeClaim"]["claimName"] == "tensorlens-ml-artifacts" and mounts["state"]["persistentVolumeClaim"]["claimName"] == "tensorlens-ml-state")
    check("stage_artifacts_read_only_without_nfs_subpath", next(v for v in stage["volumeMounts"] if v["name"] == "artifacts") == {"name": "artifacts", "mountPath": "/artifacts", "readOnly": True})
    check_affinity(pod)
    checks.append("engine_spark1_spark2_only")
    return checks


def check_affinity(spec, snake=False):
    keys = (("node_affinity", "required_during_scheduling_ignored_during_execution", "node_selector_terms", "match_expressions")
            if snake else ("nodeAffinity", "requiredDuringSchedulingIgnoredDuringExecution", "nodeSelectorTerms", "matchExpressions"))
    terms = spec["affinity"][keys[0]][keys[1]][keys[2]]
    assert terms and "nodeName" not in spec and "node_name" not in spec
    for term in terms:  # terms are OR-ed, so every one must enforce this bound
        hosts = [e for e in term[keys[3]] if e["key"] == "kubernetes.io/hostname" and e["operator"] == "In"]
        assert hosts and set(hosts[0]["values"]) == ALLOWED, "TensorLens placement must allow exactly Spark1/Spark2"
    assert not (spec.get("nodeSelector") or spec.get("node_selector")), "Do not silently pin TensorLens to one host"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kustomize")
    args = parser.parse_args()
    builder = [args.kustomize, "build"] if args.kustomize else ["kubectl", "kustomize"]
    rendered = {env: [o for o in yaml.safe_load_all(subprocess.check_output(
        builder + [str(ROOT / "apps/tensorlens/overlays" / env)], text=True)) if o]
        for env in ("lab", "prod")}
    partition_checks = check_overlay_partition(rendered["lab"], rendered["prod"])
    for env in ("lab", "prod"):
        root = yaml.safe_load((ROOT / "clusters" / env / "kustomization.yaml").read_text())
        assert f"../../apps/tensorlens/overlays/{env}" in root["resources"]
        assert f"../../apps/tensorlens/overlays/{'prod' if env == 'lab' else 'lab'}" not in root["resources"]
    objects = rendered["lab"] + rendered["prod"]
    deployments = [o for o in objects if o["kind"] == "Deployment"]
    builder_objects = list(yaml.safe_load_all((ROOT / "platform/arc/tensorlens-buildkit.yaml").read_text()))
    builder = next(o for o in builder_objects if o["kind"] == "Deployment")
    assert builder["metadata"]["name"] == "tensorlens-buildkit"
    assert builder["metadata"]["namespace"] == "arc-runners"
    deployments.append(builder)
    for deployment in deployments:
        spec = deployment["spec"]["template"]["spec"]
        check_affinity(spec)
        assert "@sha256:" in spec["containers"][0]["image"]
        if deployment["metadata"]["name"] == "tensorlens-ml":
            env = {e["name"]:e.get("value") for e in spec["containers"][0]["env"]}
            assert env["DAGSTER_CURRENT_IMAGE"] == spec["containers"][0]["image"]
            context = json.loads(env["DAGSTER_CLI_API_GRPC_CONTAINER_CONTEXT"])
            check_affinity(context["k8s"]["run_k8s_config"]["pod_spec_config"], snake=True)
    helm = next(o for o in yaml.safe_load_all((ROOT / "platform/ml/40-dagster.yaml").read_text()) if o["kind"] == "HelmRelease")
    check_affinity(helm["spec"]["values"]["runLauncher"]["config"]["k8sRunLauncher"]["runK8sConfig"]["podSpecConfig"])
    servers = helm["spec"]["values"]["dagsterWebserver"]["workspace"]["servers"]
    assert any(s["host"] == "tensorlens-ml" for s in servers)
    claims = [o for o in objects if o["kind"] == "PersistentVolumeClaim"]
    assert all(o["spec"].get("storageClassName") != "local-path" for o in claims)
    print(f"TensorLens: {len(partition_checks)} owner/environment/staging checks; LAB code + PROD single engine, Spark1/Spark2 only, matching image pins, existing storage and Helm affinity verified")


if __name__ == "__main__": main()
