#!/usr/bin/env python3
"""Validate separate owners and both scoped live components without cluster calls."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile

import yaml


APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
ENGINE = "tensorlens-engine-ml"
NAMESPACES = {"lab": "quantlay-lab", "prod": "quantlay"}


def partition_validator():
    spec = importlib.util.spec_from_file_location("tensorlens_placement", ROOT / "ci/check_tensorlens.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check_overlay_partition


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def one(objects, kind, name):
    selected = [o for o in objects if o["kind"] == kind and o["metadata"]["name"] == name]
    assert len(selected) == 1, (kind, name, "Expected exactly one object")
    return selected[0]


def normalized(objects):
    result = copy.deepcopy(objects)
    for obj in result:
        if obj["kind"] == "Deployment":
            pod = obj["spec"]["template"]["spec"]
            for field in ("containers", "initContainers"):
                for container in pod.get(field, []):
                    if "env" in container:
                        container["env"].sort(key=lambda e: e["name"])
                if field in pod:
                    pod[field].sort(key=lambda c: c["name"])
    return {(o["apiVersion"], o["kind"], o["metadata"]["name"]): o for o in result}


def pod_labels(env):
    return {"app.kubernetes.io/name": ENGINE, "app.kubernetes.io/component": "tensorlens-engine",
            "quantlay.world/component": "tensorlens-db-publisher", "quantlay.world/env": env}


def expected_egress(env):
    return {"podSelector": {"matchLabels": pod_labels(env)}, "policyTypes": ["Egress"], "egress": [
        {"to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": NAMESPACES[env]}},
                 "podSelector": {"matchLabels": {"app.kubernetes.io/name": "quantlay-backend-db"}}}],
         "ports": [{"protocol": "TCP", "port": 5432}]}]}


def selector_matches(selector, labels):
    if any(labels.get(k) != v for k, v in selector.get("matchLabels", {}).items()):
        return False
    for exp in selector.get("matchExpressions", []):
        key, op, values = exp["key"], exp["operator"], exp.get("values", [])
        if op == "In" and labels.get(key) not in values:
            return False
        if op == "NotIn" and labels.get(key) in values:
            return False
        if op == "Exists" and key not in labels:
            return False
        if op == "DoesNotExist" and key in labels:
            return False
        assert op in ("In", "NotIn", "Exists", "DoesNotExist")
    return True


def validate(env, original, live, backend):
    checks = []

    def check(name, condition):
        assert condition, f"{env}: {name}"
        checks.append(name)

    before = one(original, "Deployment", ENGINE)
    after = one(live, "Deployment", ENGINE)
    oldpod, newpod = (d["spec"]["template"]["spec"] for d in (before, after))
    oldengine, engine = (next(c for c in p["containers"] if c["name"] == "engine") for p in (oldpod, newpod))
    envs = {e["name"]: e for e in engine["env"]}
    check("default_no_database_writer", all("secretRef" not in item for item in oldengine["envFrom"]))
    check("default_no_publisher_label", "quantlay.world/component" not in before["spec"]["template"]["metadata"]["labels"])
    check("default_not_live", all(e["name"] != "TENSORLENS_EXECUTION_MODE" for e in oldengine["env"]))
    check("explicit_live_mode", envs["TENSORLENS_EXECUTION_MODE"] == {"name": "TENSORLENS_EXECUTION_MODE", "value": "live"})
    check("explicit_environment", envs["QUANTLAY_ENV"] == {"name": "QUANTLAY_ENV", "value": env})
    check("explicit_worker", envs["TENSORLENS_WORKER"] == {"name": "TENSORLENS_WORKER", "value": "ml-live-" + env})
    for name, key in (("NATS_URL", "url"), ("NATS_USER", "user"), ("NATS_PASSWORD", "password")):
        check("scoped_" + name.lower(), envs[name] == {"name": name,
              "valueFrom": {"secretKeyRef": {"name": "nats-live-writer-" + env, "key": key}}})
    check("only_scoped_writer_secret", engine["envFrom"] == oldengine["envFrom"] + [{"secretRef": {"name": "tensorlens-db-writer-" + env}}])
    check("no_inline_dsn", not {"TENSORLENS_BACKEND_DSN", "TENSORLENS_REPORTS_DB_DSN"} & set(envs))
    labels = after["spec"]["template"]["metadata"]["labels"]
    check("explicit_publisher_labels", all(labels.get(k) == v for k, v in pod_labels(env).items()))
    service = one(live, "Service", ENGINE)
    check("service_selects_environment", service["spec"]["selector"] == {
        "app.kubernetes.io/name": ENGINE, "quantlay.world/env": env})
    check("service_matches_pod", selector_matches({"matchLabels": service["spec"]["selector"]}, labels))
    check("deployment_selector_immutable", after["spec"]["selector"] == before["spec"]["selector"])
    check("engine_component_has_no_code_location", not any(o["metadata"]["name"] == "tensorlens-ml" for o in live))
    check("stage_release_unchanged", newpod["initContainers"] == oldpod["initContainers"])
    check("resources_unchanged", engine["resources"] == oldengine["resources"])
    check("storage_unchanged", newpod["volumes"] == oldpod["volumes"] and engine["volumeMounts"] == oldengine["volumeMounts"])
    check("image_unchanged", engine["image"] == oldengine["image"] and "@sha256:" in engine["image"])
    check("spark1_spark2_only", newpod["affinity"] == oldpod["affinity"] and
          newpod["affinity"]["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"] == [
              {"matchExpressions": [{"key": "kubernetes.io/hostname", "operator": "In", "values": ["spark1", "spark2"]}]}])
    policy = one(live, "NetworkPolicy", "tensorlens-live-publication-" + env)
    check("matching_backend_database_egress_only", policy["spec"] == expected_egress(env))
    check("egress_in_ml", policy["metadata"]["namespace"] == "ml")
    check("egress_excludes_default_engine", not selector_matches(policy["spec"]["podSelector"], before["spec"]["template"]["metadata"]["labels"]))
    check("egress_excludes_code_location", not selector_matches(policy["spec"]["podSelector"], {
        "app.kubernetes.io/name": "tensorlens-ml", "app.kubernetes.io/component": "code-location",
        "app.kubernetes.io/part-of": "tensorlens", "quantlay.world/env": "lab"}))
    opposite = "prod" if env == "lab" else "lab"
    check("egress_excludes_other_environment", not selector_matches(policy["spec"]["podSelector"], pod_labels(opposite)))
    # the backend's database (apps/quantlay-backend) admits this environment's publishers from ml, and no others
    database = one(backend, "NetworkPolicy", "quantlay-backend-db")["spec"]
    dbpeer = next(peer for peer in database["ingress"][0]["from"]
                  if peer.get("namespaceSelector") == {"matchLabels": {"kubernetes.io/metadata.name": "ml"}})
    check("existing_database_ingress_admits_owner", selector_matches(dbpeer["podSelector"], labels) and
          database["ingress"][0]["ports"] == [{"protocol": "TCP", "port": 5432}])
    check("existing_database_ingress_rejects_cross_environment", not selector_matches(dbpeer["podSelector"], pod_labels(opposite)))
    expected = copy.deepcopy(original)
    dep = one(expected, "Deployment", ENGINE)
    dep["metadata"]["labels"]["quantlay.world/env"] = env
    dep["spec"]["template"]["metadata"]["labels"].update({"quantlay.world/env": env, "quantlay.world/component": "tensorlens-db-publisher"})
    target = dep["spec"]["template"]["spec"]["containers"][0]
    target["envFrom"].append({"secretRef": {"name": "tensorlens-db-writer-" + env}})
    wanted = {e["name"]: e for e in target["env"]}
    for name, value in (("TENSORLENS_EXECUTION_MODE", "live"), ("QUANTLAY_ENV", env),
                        ("TENSORLENS_WORKER", "ml-live-" + env)):
        wanted[name] = {"name": name, "value": value}
    for name, key in (("NATS_URL", "url"), ("NATS_USER", "user"), ("NATS_PASSWORD", "password")):
        wanted[name] = {"name": name, "valueFrom": {"secretKeyRef": {"name": "nats-live-writer-" + env, "key": key}}}
    target["env"] = list(wanted.values())
    svc = one(expected, "Service", ENGINE)
    svc["metadata"]["labels"]["quantlay.world/env"] = env
    svc["spec"]["selector"]["quantlay.world/env"] = env
    expected.append({"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
                     "metadata": {"name": "tensorlens-live-publication-" + env, "namespace": "ml"}, "spec": expected_egress(env)})
    check("all_other_objects_and_fields_unchanged", normalized(expected) == normalized(live))
    return checks


def rejection_checks(env, original, live, backend):
    def engine(objects):
        return one(objects, "Deployment", ENGINE)["spec"]["template"]["spec"]["containers"][0]
    mutations = {
        "wrong_writer_secret": lambda docs: engine(docs)["envFrom"][-1]["secretRef"].update(name="tensorlens-db-writer-other"),
        "different_worker": lambda docs: next(e for e in engine(docs)["env"] if e["name"] == "TENSORLENS_WORKER").update(value="ml-v1"),
        "database_namespace_widened": lambda docs: one(docs, "NetworkPolicy", "tensorlens-live-publication-" + env)["spec"]["egress"][0]["to"][0].update(namespaceSelector={}),
        "extra_database_port": lambda docs: one(docs, "NetworkPolicy", "tensorlens-live-publication-" + env)["spec"]["egress"][0]["ports"].append({"protocol": "TCP", "port": 443}),
        "second_engine_added": lambda docs: docs.append(copy.deepcopy(one(docs, "Deployment", ENGINE))),
        "deployment_selector_changed": lambda docs: one(docs, "Deployment", ENGINE)["spec"]["selector"]["matchLabels"].update({"quantlay.world/env": env}),
        "resources_increased": lambda docs: engine(docs)["resources"]["limits"].update(memory="48Gi"),
        "service_environment_lost": lambda docs: one(docs, "Service", ENGINE)["spec"]["selector"].pop("quantlay.world/env"),
    }
    for name, mutate in mutations.items():
        altered = copy.deepcopy(live)
        mutate(altered)
        try:
            validate(env, original, altered, backend)
        except AssertionError:
            continue
        raise AssertionError(f"{env}: unexpected mutation accepted: {name}")
    return list(mutations)


def partition_rejection_checks(lab, prod):
    def engine(docs):
        return one(docs, "Deployment", ENGINE)["spec"]["template"]["spec"]["containers"][0]

    def code(docs):
        return one(docs, "Deployment", "tensorlens-ml")["spec"]["template"]["spec"]["containers"][0]

    def release(docs):
        ref = engine(docs)["envFrom"][0]["configMapRef"]["name"]
        return one(docs, "ConfigMap", ref)["data"]

    def wrong_context(docs):
        env = next(e for e in code(docs)["env"] if e["name"] == "DAGSTER_CLI_API_GRPC_CONTAINER_CONTEXT")
        env["value"] = env["value"].replace("nats-live-writer-lab", "nats-live-writer-prod")

    mutations = {
        "engine_also_in_lab": lambda a, b: a.append(copy.deepcopy(one(b, "Deployment", ENGINE))),
        "prod_writer_in_lab": lambda a, b: code(a).setdefault("envFrom", []).append({"secretRef": {"name": "tensorlens-db-writer-prod"}}),
        "backend_dsn_in_lab": lambda a, b: code(a)["env"].append({"name": "TENSORLENS_BACKEND_DSN", "value": "postgresql://test.invalid/unused"}),
        "code_effective_environment_changed": lambda a, b: next(e for e in code(a)["env"] if e["name"] == "QUANTLAY_ENV").update(value="prod"),
        "prod_credentials_in_dagster_context": lambda a, b: wrong_context(a),
        "code_in_prod": lambda a, b: b.append(copy.deepcopy(one(a, "Deployment", "tensorlens-ml"))),
        "new_prod_storage": lambda a, b: b.append(copy.deepcopy(one(a, "PersistentVolumeClaim", "tensorlens-ml-state"))),
        "shared_journal_removed": lambda a, b: a.remove(one(a, "PersistentVolumeClaim", "tensorlens-ml-state")),
        "old_config_pruned_early": lambda a, b: a.remove(next(o for o in a if o["kind"] == "ConfigMap" and o["metadata"]["name"].startswith("tensorlens-ml-release-"))),
        "prune_guard_removed": lambda a, b: one(b, "Deployment", ENGINE)["metadata"]["annotations"].pop("kustomize.toolkit.fluxcd.io/prune"),
        "lab_secret_in_prod": lambda a, b: engine(b)["envFrom"][-1]["secretRef"].update(name="tensorlens-db-writer-lab"),
        "different_model_image": lambda a, b: engine(b).update(image="registry.local:5000/quantmodel/tensorlens@sha256:" + "0" * 64),
        "wrong_config_environment": lambda a, b: release(b).update(QUANTLAY_ENV="lab"),
        "inline_prod_dsn": lambda a, b: engine(b)["env"].append({"name": "TENSORLENS_BACKEND_DSN", "value": "postgresql://test.invalid/unused"}),
        "escaping_release_path": lambda a, b: release(b).update(TENSORLENS_RELEASE_PATH="../releases/other"),
        "literal_node_name": lambda a, b: next(e for e in engine(b)["env"] if e["name"] == "TENSORLENS_NODE_NAME").update(value="spark1"),
        "second_replica": lambda a, b: one(b, "Deployment", ENGINE)["spec"].update(replicas=2),
        "wrong_owner_selector": lambda a, b: one(b, "Deployment", ENGINE)["spec"]["selector"]["matchLabels"].update({"quantlay.world/env": "prod"}),
        "prod_service_routes_lab": lambda a, b: one(b, "Service", ENGINE)["spec"]["selector"].update({"quantlay.world/env": "lab"}),
        "prod_pod_label_lost": lambda a, b: one(b, "Deployment", ENGINE)["spec"]["template"]["metadata"]["labels"].pop("quantlay.world/env"),
        "prod_publication_policy_widened": lambda a, b: one(b, "NetworkPolicy", "tensorlens-live-publication-prod")["spec"]["egress"][0]["to"][0].update(namespaceSelector={}),
    }
    validate_partition = partition_validator()
    for name, mutate in mutations.items():
        a, b = copy.deepcopy(lab), copy.deepcopy(prod)
        mutate(a, b)
        try:
            validate_partition(a, b)
        except (AssertionError, KeyError):
            continue
        raise AssertionError("Unsafe ownership/environment mutation accepted: " + name)
    return list(mutations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kustomize")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    builder = [args.kustomize, "build"] if args.kustomize else ["kubectl", "kustomize"]
    result = {"schema_version": 1, "status": "passed", "cluster_mutated": False,
              "kubernetes_api_called": False, "checkpoint_live_qualification": "not_established_by_rendering",
              "environments": {}, "render_sha256": {}}

    def render(path, name):
        run = subprocess.run([*builder, str(path)], text=True, capture_output=True, check=True)
        result["render_sha256"][name] = sha(run.stdout.encode())
        if args.output:
            (args.output / (name + ".yaml")).write_text(run.stdout)
            (args.output / (name + ".stderr.txt")).write_text(run.stderr)
        return [obj for obj in yaml.safe_load_all(run.stdout) if obj]

    lab_config = yaml.safe_load((APP / "overlays/lab/kustomization.yaml").read_text())
    prod_config = yaml.safe_load((APP / "overlays/prod/kustomization.yaml").read_text())
    assert not lab_config.get("components"), "LAB code location cannot opt into production serving"
    assert prod_config["components"] == ["../../components/live-prod"]
    active_lab = render(APP / "overlays/lab", "active-lab")
    active_prod = render(APP / "overlays/prod", "active-prod")
    result["partition"] = {"checks": partition_validator()(active_lab, active_prod),
        "rejected_mutations": partition_rejection_checks(active_lab, active_prod)}
    with tempfile.TemporaryDirectory(prefix="tensorlens-live-component-") as temporary:
        scratch = Path(temporary)
        shutil.copytree(APP, scratch / "source", ignore=shutil.ignore_patterns("__pycache__"))
        baseline = scratch / "default"
        baseline.mkdir()
        config = copy.deepcopy(prod_config["configMapGenerator"])
        config[0]["literals"] = [s for s in config[0]["literals"] if not s.startswith(("QUANTLAY_ENV=", "TENSORLENS_WORKER="))]
        (baseline / "kustomization.yaml").write_text(yaml.safe_dump({
            "apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization", "namespace": "ml",
            "resources": ["../source/base"], "configMapGenerator": config, "images": prod_config["images"],
        }))
        original = render(baseline, "default-engine")
        for env in NAMESPACES:
            wrapper = scratch / env
            wrapper.mkdir()
            (wrapper / "kustomization.yaml").write_text(yaml.safe_dump({
                "apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
                "resources": ["../default"], "components": ["../source/components/live-" + env],
            }))
            live = render(wrapper, env + "-live")
            backend = render(ROOT / "apps/quantlay-backend/overlays" / env, env + "-backend")
            checks = validate(env, original, live, backend)
            rejections = rejection_checks(env, original, live, backend)
            result["environments"][env] = {"checks": checks, "rejected_mutations": rejections,
                "passed": len(checks) + len(rejections)}
    sources = [*APP.glob("components/**/*"), *APP.glob("base/**/*"), *APP.glob("overlays/**/*"), APP / "test/live_components.py",
               ROOT / "ci/check_tensorlens.py", ROOT / "clusters/prod/kustomization.yaml",
               ROOT / "apps/quantlay-backend/base/networkpolicies.yaml"]
    result["source_sha256"] = {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in sorted(sources) if p.is_file()}
    result["passed"] = sum(v["passed"] for v in result["environments"].values()) + sum(len(v) for v in result["partition"].values())
    if args.output:
        (args.output / "receipt.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": "passed", "checks": result["passed"], "cluster_mutated": False}))


if __name__ == "__main__":
    main()
