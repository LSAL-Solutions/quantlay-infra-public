#!/usr/bin/env python3
"""Validate quantlay-infra the way Flux will apply it (CI on every pull request, .github/workflows/validate.yml).

For every Flux Kustomization declared in platform/flux/gotk-sync.yaml, plus platform/flux itself:
  1. `kustomize build <path>` must succeed;
  2. kubeconform checks every object against the Kubernetes schemas, and CRDs against the CRDs catalog
     (a CRD with no published schema is listed, not failed);
  3. every namespaced object must land in a namespace: its own metadata.namespace, or the Flux
     Kustomization's targetNamespace. `platform` sets none, so one object without a namespace there fails
     the whole apply (lan-dns did, 2026-10-03, holding back everything else in platform/).
Every failure is reported before the exit status says so. Usage: ci/validate.py [--kustomize BIN] [--kubeconform BIN]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CRD_CATALOG = "https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
# Kinds that live outside any namespace; every other kind (CRDs included) is treated as namespaced.
CLUSTER_SCOPED = {
    "Namespace", "Node", "PersistentVolume", "StorageClass", "CSIDriver", "CSINode", "VolumeAttachment", "PriorityClass",
    "RuntimeClass", "IngressClass", "ClusterRole", "ClusterRoleBinding", "CustomResourceDefinition", "APIService",
    "MutatingWebhookConfiguration", "ValidatingWebhookConfiguration", "ValidatingAdmissionPolicy",
    "ValidatingAdmissionPolicyBinding", "CertificateSigningRequest", "FlowSchema", "PriorityLevelConfiguration",
    "ClusterIssuer", "ClusterSecretStore", "ClusterExternalSecret", "NodeNetworkConfigurationPolicy",
    "NodeNetworkConfigurationEnactment", "NodeNetworkState", "GatewayClass",
}


def flux_targets() -> list[tuple[str, str, str | None]]:
    """(name, path, targetNamespace) for each Flux Kustomization in gotk-sync.yaml."""
    out = [("flux-system", "platform/flux", None)]
    for doc in yaml.safe_load_all((ROOT / "platform/flux/gotk-sync.yaml").read_text()):
        if not doc or doc.get("kind") != "Kustomization" or not str(doc.get("apiVersion", "")).startswith("kustomize.toolkit.fluxcd.io"):
            continue
        spec = doc.get("spec") or {}
        path = str(spec.get("path", "")).removeprefix("./")
        if path and path != "platform/flux":
            out.append((doc["metadata"]["name"], path, spec.get("targetNamespace")))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kustomize", default="kustomize")
    parser.add_argument("--kubeconform", default="kubeconform")
    args = parser.parse_args()
    failures: list[str] = []
    for name, path, target_ns in flux_targets():
        built = subprocess.run([args.kustomize, "build", str(ROOT / path)], capture_output=True, text=True)
        if built.returncode != 0:
            failures.append(f"{name} ({path}): kustomize build failed: {built.stderr.strip()[:600]}")
            continue
        docs = [d for d in yaml.safe_load_all(built.stdout) if d]
        unplaced = [f"{d.get('kind')}/{(d.get('metadata') or {}).get('name')}" for d in docs
                    if d.get("kind") not in CLUSTER_SCOPED and not (d.get("metadata") or {}).get("namespace") and not target_ns]
        if unplaced:
            failures.append(f"{name} ({path}): namespaced objects with no namespace and no targetNamespace: {', '.join(unplaced)}")
        checked = subprocess.run([args.kubeconform, "-strict", "-summary", "-ignore-missing-schemas", "-output", "text",
                                  "-schema-location", "default", "-schema-location", CRD_CATALOG, "-"],
                                 input=built.stdout, capture_output=True, text=True)
        summary = (checked.stdout.strip().splitlines() or ["(no output)"])[-1]
        if checked.returncode != 0:
            bad = [line for line in checked.stdout.splitlines() if " is invalid" in line or "error" in line.lower()]
            failures.append(f"{name} ({path}): kubeconform: " + "; ".join(bad[:8]) + (f" (+{len(bad) - 8} more)" if len(bad) > 8 else ""))
        # kustomize rewrites a Role's resourceNames when a generated ConfigMap or Secret shares the name; an
        # impersonation grant must still name an account this build creates (estate-visitor, 2026-10-06).
        accounts = {(d['metadata'].get('namespace'), d['metadata']['name']) for d in docs if d.get('kind') == 'ServiceAccount'}
        for d in docs:
            if d.get('kind') != 'Role':
                continue
            for rule in d.get('rules') or []:
                if 'impersonate' in (rule.get('verbs') or []) and 'serviceaccounts' in (rule.get('resources') or []):
                    lost = [n for n in rule.get('resourceNames') or [] if (d['metadata'].get('namespace'), n) not in accounts]
                    if lost:
                        failures.append(f"{name} ({path}): Role/{d['metadata']['name']} impersonates accounts this build does not create: {', '.join(lost)}")
        print(f"{name:16} {path:40} {len(docs):4} objects  {summary}")
    for failure in failures:
        print("FAIL " + failure, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
