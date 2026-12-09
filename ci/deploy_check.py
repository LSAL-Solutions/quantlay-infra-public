#!/usr/bin/env python3
"""The deploy check: whether the agent server, in the image a tree pins, starts with the settings that tree gives it.

This repository holds both halves of what the agent server runs, and they change apart: the image (its digest in
platform/agent-harness/kustomization.yaml, which agent-protocol's CI promotes) and its settings (12-agent-server.yaml).
Either half can need the other: a setting that names what only a newer image has (an `APS_AGENTS` graph, say), or an
image that needs a setting main doesn't give yet. Flux applies whichever lands, and the server, which stops its old pod
before it starts the new one (`strategy: Recreate`), stops serving every agent until the other half lands too.

So this renders the tree's platform/agent-harness, takes the agent-server Deployment's container (its image; its
environment: the ConfigMaps it reads, its own values, and the names its Secrets hold, never their values; the files its
ConfigMap volumes mount, such as the Cedar policy), and runs the server's own check, `python -m ap_server --check`
(agent-protocol server/ap_server/check.py), inside that image through the shared buildkitd, so the image's own code
answers. Nothing is pushed or kept.

    python3 ci/deploy_check.py [--root .] [--image registry.local:5000/agent-harness/agent-server=sha256:…]
        [--kustomize PATH] [--buildctl PATH] [--json report.json]

`--image` checks another image in place of the one the tree pins: agent-protocol's CI asks, before it promotes a new
image (its ci/fits_infra.py), whether it starts with main's settings. kustomize and buildctl are taken from PATH, or
fetched at the versions and checksums the validate and images workflows pin (arm64, the runners').

Exits 0 when it starts (or the image predates the check: there is nothing to ask it), 1 when it would not (the report
says what), 2 when the check couldn't run. ci/deploy_stage.py holds a pull request on it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

import yaml

KUSTOMIZATION = "platform/agent-harness"
NAMESPACE, DEPLOYMENT = "agent-harness", "agent-server"
SERVER_IMAGE = "registry.local:5000/agent-harness/agent-server"
SETTINGS = "/tmp/deploy-check/deployment.json"   # in the check's image, not the pod's /tmp
ABSENT = "AP_CHECK_ABSENT"


def _workflow_env(root: Path, workflow: str) -> dict:
    return (yaml.safe_load((root / ".github" / "workflows" / workflow).read_text()) or {}).get("env") or {}


def _fetch(url: str, sha256: str, member: str, into: Path) -> Path:
    """`member` of the release archive at `url`, once its checksum matches the pinned one."""
    into.mkdir(parents=True, exist_ok=True)
    archive = into / url.rsplit("/", 1)[1]
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 (a pinned GitHub release)
        archive.write_bytes(response.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != sha256:
        sys.exit(f"{url}: checksum mismatch")
    with tarfile.open(archive) as tar:
        tar.extract(member, into, filter="data")
    return into / member


def tool(name: str, given: str | None, root: Path, scratch: Path) -> str:
    """The tool at `given`, else on PATH, else the release the repository's workflows pin (arm64 only)."""
    found = given or shutil.which(name)
    if found:
        return found
    if platform.machine() not in ("aarch64", "arm64"):
        sys.exit(f"{name} isn't on PATH, and the pinned release is arm64's: pass --{name}")
    if name == "kustomize":
        env = _workflow_env(root, "validate.yml")
        version = env["KUSTOMIZE"]
        url = (f"https://github.com/kubernetes-sigs/kustomize/releases/download/kustomize%2F{version}/"
               f"kustomize_{version}_linux_arm64.tar.gz")
        return str(_fetch(url, env["KUSTOMIZE_SHA256"], "kustomize", scratch / "kustomize"))
    env = _workflow_env(root, "images.yml")
    version = env["BUILDKIT"]
    url = f"https://github.com/moby/buildkit/releases/download/{version}/buildkit-{version}.linux-arm64.tar.gz"
    return str(_fetch(url, env["BUILDKIT_SHA256"], "bin/buildctl", scratch / "buildkit"))


def render(root: Path, kustomize: str) -> list[dict]:
    built = subprocess.run([kustomize, "build", str(root / KUSTOMIZATION)], check=True, capture_output=True, text=True)
    return [d for d in yaml.safe_load_all(built.stdout) if d]


def _find(docs: list[dict], kind: str, namespace: str, name: str) -> dict | None:
    return next((d for d in docs if d.get("kind") == kind and d["metadata"].get("name") == name
                 and d["metadata"].get("namespace", namespace) == namespace), None)


def secret_keys(docs: list[dict], namespace: str, name: str) -> tuple[set[str], bool]:
    """The keys the Secret `name` holds, from the Secret or the ExternalSecret that makes it, and whether that's all
    of them (an ExternalSecret's `dataFrom` brings keys the render can't name)."""
    found = _find(docs, "Secret", namespace, name)
    if found is not None:
        return set(found.get("data") or {}) | set(found.get("stringData") or {}), True
    for d in docs:
        if d.get("kind") != "ExternalSecret" or d["metadata"].get("namespace", namespace) != namespace:
            continue
        target = d["spec"].get("target") or {}
        if (target.get("name") or d["metadata"]["name"]) != name:
            continue
        template = target.get("template") or {}
        templated = set(template.get("data") or {})
        data = {x["secretKey"] for x in d["spec"].get("data") or () if x.get("secretKey")}
        if templated and template.get("mergePolicy") != "Merge":
            return templated, True
        return templated | data, not d["spec"].get("dataFrom")
    return set(), False


def server_inputs(docs: list[dict]) -> dict:
    """What the agent-server container starts with: its image, its settings, the names its Secrets hold, whether some
    couldn't be listed, and the files its ConfigMap volumes mount."""
    deployment = _find(docs, "Deployment", NAMESPACE, DEPLOYMENT)
    if deployment is None:
        raise LookupError(f"{KUSTOMIZATION} renders no Deployment {NAMESPACE}/{DEPLOYMENT}")
    pod = deployment["spec"]["template"]["spec"]
    container = next((c for c in pod["containers"] if c["image"].startswith(SERVER_IMAGE)), None)
    if container is None:
        raise LookupError(f"{DEPLOYMENT} runs no {SERVER_IMAGE} container")
    values: dict[str, str] = {}
    held: set[str] = set()
    unlisted = False

    def given(name, value):
        values[name] = value
        held.discard(name)

    def secret(name):
        held.add(name)
        values.pop(name, None)

    # Kubernetes' order: each envFrom source over the ones before it, then env over all of them.
    for source in container.get("envFrom") or ():
        prefix = source.get("prefix", "")
        if "configMapRef" in source:
            config = _find(docs, "ConfigMap", NAMESPACE, source["configMapRef"]["name"])
            if config is None:
                unlisted = True
                continue
            for key, value in (config.get("data") or {}).items():
                given(prefix + key, str(value))
        elif "secretRef" in source:
            keys, complete = secret_keys(docs, NAMESPACE, source["secretRef"]["name"])
            unlisted |= not complete
            for key in keys:
                secret(prefix + key)
    for entry in container.get("env") or ():
        name, source = entry["name"], entry.get("valueFrom")
        if source is None:
            given(name, str(entry.get("value", "")))
        elif "secretKeyRef" in source:
            secret(name)
        elif "configMapKeyRef" in source:
            ref = source["configMapKeyRef"]
            config = _find(docs, "ConfigMap", NAMESPACE, ref["name"]) or {}
            if ref["key"] in (config.get("data") or {}):
                given(name, str(config["data"][ref["key"]]))
            else:
                unlisted = True
        else:  # fieldRef, resourceFieldRef: the pod's own
            given(name, "deploy-check")

    files: dict[str, str] = {}
    volumes = {v["name"]: v for v in pod.get("volumes") or ()}
    for mount in container.get("volumeMounts") or ():
        volume = volumes.get(mount["name"]) or {}
        if "configMap" not in volume:
            continue
        data = (_find(docs, "ConfigMap", NAMESPACE, volume["configMap"]["name"]) or {}).get("data") or {}
        items = volume["configMap"].get("items")
        paths = {i["key"]: i["path"] for i in items} if items else {key: key for key in data}
        for key, path in paths.items():
            if key not in data:
                continue
            if mount.get("subPath"):
                if mount["subPath"] == path:
                    files[mount["mountPath"]] = data[key]
            else:
                files[f"{mount['mountPath'].rstrip('/')}/{path}"] = data[key]
    return {"image": container["image"], "env": values, "secrets": sorted(held), "unlisted": unlisted,
            "files": files}


DOCKERFILE = f"""FROM {{image}}
COPY root/ /
RUN if python -m ap_server --help 2>/dev/null | grep -q -- '--check'; then \\
      python -m ap_server --check --env {SETTINGS}; \\
    else echo {ABSENT}; fi
"""


def run_check(inputs: dict, buildctl: str, scratch: Path) -> dict:
    """The server's check, inside the image, through buildkitd: the report it prints (`ok` is None when it couldn't
    run)."""
    context = scratch / "context"
    root = context / "root"
    for path, text in {**inputs["files"], SETTINGS: json.dumps(
            {"env": inputs["env"], "secrets": inputs["secrets"], "unlisted": inputs["unlisted"]})}.items():
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    (context / "Dockerfile").write_text(DOCKERFILE.format(image=inputs["image"]))
    done = subprocess.run([buildctl, "build", "--frontend", "dockerfile.v0", "--local", f"context={context}",
                           "--local", f"dockerfile={context}", "--progress", "plain", "--no-cache"],
                          capture_output=True, text=True)
    lines = [m.group(1) for m in re.finditer(r"^#\d+ \d+\.\d+ (.*)$", done.stdout + done.stderr, re.M)]
    report = next((json.loads(line[len("AP_CHECK "):]) for line in lines if line.startswith("AP_CHECK ")), None)
    if report is not None:
        return {"ok": bool(report["ok"]), "findings": report["findings"], "absent": False}
    if ABSENT in lines:
        return {"ok": True, "findings": [{"level": "note", "setting": "image",
                                          "what": "this image predates `ap_server --check`: nothing to ask it"}],
                "absent": True}
    tail = "\n".join((done.stderr or done.stdout).strip().splitlines()[-15:])
    return {"ok": None, "findings": [], "absent": False, "error": f"buildctl exited {done.returncode}:\n{tail}"}


def summary(report: dict) -> str:
    """The report in a line or two: what a pull request's status says."""
    image = report["image"].rpartition("@")[2][7:19]
    if report.get("absent"):
        return f"agent-server@{image} predates `ap_server --check`: not checked"
    on = next((f["what"].rpartition(" on ")[2] for f in report.get("findings", ()) if f["setting"] == "image"), "")
    image = f"agent-server@{image}" + (f" ({on})" if on and not on.endswith("unknown") else "")
    if report["ok"] is None:
        return f"Couldn't check {image}: {report.get('error', '').splitlines()[0]}"
    if report["ok"]:
        return f"{image} starts with these settings"
    failed = [f"{f['setting']} {f['what']}" for f in report["findings"] if f["level"] == "error"]
    return f"{image} wouldn't start: " + "; ".join(failed)


def markdown(report: dict) -> str:
    out = [f"### Deploy check: {summary(report)}", ""]
    if report.get("error"):
        out += ["```", report["error"], "```"]
    if report.get("findings"):
        out += ["| | setting | what |", "| --- | --- | --- |"]
        out += [f"| {f['level']} | `{f['setting']}` | {f['what'].replace('|', '/')} |" for f in report["findings"]]
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--image", help=f"another image to check: {SERVER_IMAGE}=sha256:…")
    parser.add_argument("--kustomize")
    parser.add_argument("--buildctl")
    parser.add_argument("--json", help="write the report here too")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        try:
            inputs = server_inputs(render(root, tool("kustomize", args.kustomize, root, scratch)))
        except (subprocess.CalledProcessError, LookupError) as exc:
            print(f"deploy check: couldn't render {KUSTOMIZATION}: {getattr(exc, 'stderr', '') or exc}")
            return 2
        if args.image:
            name, _, digest = args.image.partition("=")
            if name != SERVER_IMAGE or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
                sys.exit(f"--image is {SERVER_IMAGE}=sha256:<digest>: {args.image!r}")
            inputs["image"] = f"{name}@{digest}"
        report = {"image": inputs["image"], **run_check(inputs, tool("buildctl", args.buildctl, root, scratch),
                                                        scratch)}
    for f in report["findings"]:
        print(f"{f['level']:<5} {f['setting']}: {f['what']}")
    print(summary(report))
    if report.get("error"):
        print(report["error"])
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(markdown(report))
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1))
    return 2 if report["ok"] is None else 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
