#!/usr/bin/env python3
"""Prepare, but never apply, the two-repository LSAL GitHub App migration.

The public installation ID comes from a successful, recent verification receipt.
This helper never reads credentials, calls GitHub/Kubernetes, or writes the source
checkout. Existing secret projections for other repositories remain unchanged.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess

import yaml

APP_ID = 5156936
OLD_INSTALLATION_ID = 167051035
ORG = "LSAL-Solutions"
REPOSITORIES = {f"{ORG}/quantlay-infra", f"{ORG}/quantmodel"}
SOURCE_PATHS = (
    "platform/flux/gotk-sync.yaml",
    "platform/flux/secrets.yaml",
    "platform/arc/secrets.yaml",
    "platform/arc/runner-quantmodel.values.yaml",
    "platform/arc/runner-quantlay-infra.values.yaml",
)
REMOTE_KEY = "platform/ops/arc-github-app"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verified_installation(receipt: dict, *, now: datetime | None = None) -> int:
    """Accept only the output contract of the scoped post-install verifier."""
    require(receipt.get("status") == "passed", "Installation verification has not passed")
    require(receipt.get("app_id") == APP_ID and receipt.get("organization") == ORG,
            "Verification belongs to a different App or organization")
    identity = receipt.get("installation_id")
    require(type(identity) is int and identity > 0 and identity != OLD_INSTALLATION_ID,
            "A verified new organization installation ID is required")
    require(receipt.get("installation_repository_selection") in {"selected", "all"},
            "Expected the observed organization installation repository selection")
    require(receipt.get("temporary_token_revoked") is True and receipt.get("token_values_persisted") is False,
            "Verification must confirm token revocation and no persisted credentials")
    require(receipt.get("access_changes") is False and receipt.get("flux_changed") is False,
            "Expected the read-only post-install verification receipt")
    require(receipt.get("token_permissions") == {"contents": "read", "metadata": "read"},
            "Expected a read-only verification token")
    repos = receipt.get("repositories")
    require(isinstance(repos, list) and len(repos) == 2
            and {row.get("full_name") for row in repos if isinstance(row, dict)} == REPOSITORIES,
            "Verification must cover exactly the two migrated repositories")
    for row in repos:
        require(type(row.get("id")) is int and row["id"] > 0, "Missing verified repository identity")
        require(isinstance(row.get("default_branch"), str) and bool(row["default_branch"]),
                "Missing verified default branch")
        require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", str(row.get("head", ""))) is not None,
                "Missing verified default-branch revision")
    try:
        observed = datetime.fromisoformat(receipt["recorded_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Verification needs a valid recorded_at timestamp") from error
    require(observed.tzinfo is not None, "Verification timestamp must include a timezone")
    current = now or datetime.now(timezone.utc)
    require(timedelta(minutes=-5) <= current - observed <= timedelta(hours=24),
            "Rerun verification: receipt must be no more than 24 hours old")
    return identity


def documents(text: str) -> list[dict]:
    return [doc for doc in yaml.safe_load_all(text) if doc is not None]


def named(docs: list[dict], kind: str, name: str) -> dict:
    matches = [doc for doc in docs if doc.get("kind") == kind and doc.get("metadata", {}).get("name") == name]
    require(len(matches) == 1, f"Expected exactly one {kind}/{name}")
    return matches[0]


def replace_once(text: str, old: str, new: str) -> str:
    if old not in text and text.count(new) == 1:
        return text
    require(text.count(old) == 1, "Source layout changed; review the patch generator before proceeding")
    return text.replace(old, new, 1)


def installation_template(key: str, identity: int) -> dict:
    return {"engineVersion": "v2", "mergePolicy": "Merge", "data": {key: str(identity)}}


def external_arc_secret(identity: int) -> dict:
    return {
        "apiVersion": "external-secrets.io/v1", "kind": "ExternalSecret",
        "metadata": {"name": "arc-github-app-lsal", "namespace": "arc-runners"},
        "spec": {
            "refreshInterval": "1h", "secretStoreRef": {"name": "openbao", "kind": "SecretStore"},
            "target": {"name": "arc-github-app-lsal", "creationPolicy": "Owner",
                       "template": installation_template("github_app_installation_id", identity)},
            "data": [
                {"secretKey": "github_app_id", "remoteRef": {"key": REMOTE_KEY, "property": "github_app_id"}},
                {"secretKey": "github_app_private_key", "remoteRef": {"key": REMOTE_KEY, "property": "github_app_private_key"}},
            ],
        },
    }


def render_sources(sources: dict[str, str], identity: int) -> dict[str, str]:
    """Return five candidate texts, with semantic checks against accidental drift."""
    require(type(identity) is int and identity > 0 and identity != OLD_INSTALLATION_ID,
            "A new numeric installation ID is required")
    require(set(sources) == set(SOURCE_PATHS), "Unexpected source file scope")
    output = dict(sources)

    path = "platform/flux/gotk-sync.yaml"
    before = documents(sources[path])
    expected = deepcopy(before)
    repository = named(expected, "GitRepository", "quantlay-infra")
    require(repository["spec"]["url"] in {"https://github.com/lcoleman0422/quantlay-infra", "https://github.com/LSAL-Solutions/quantlay-infra"},
            "Unexpected Flux repository")
    repository["spec"]["url"] = "https://github.com/LSAL-Solutions/quantlay-infra"
    output[path] = replace_once(sources[path], "  url: https://github.com/lcoleman0422/quantlay-infra\n",
                                "  url: https://github.com/LSAL-Solutions/quantlay-infra\n")
    require(documents(output[path]) == expected, "Flux patch changed unrelated settings")

    path = "platform/flux/secrets.yaml"
    before = documents(sources[path])
    expected = deepcopy(before)
    secret = named(expected, "ExternalSecret", "flux-github-app")
    desired_template = installation_template("githubAppInstallationID", identity)
    target = secret["spec"]["target"]
    if target.get("template"):
        require(target["template"] == desired_template, "Existing Flux installation template differs")
    else:
        require(target == {"name": "flux-github-app", "creationPolicy": "Owner"}, "Unexpected Flux target configuration")
        target["template"] = desired_template
        output[path] = replace_once(output[path], "  target: { name: flux-github-app, creationPolicy: Owner }\n",
            "  target:\n    name: flux-github-app\n    creationPolicy: Owner\n    template:\n"
            "      engineVersion: v2\n      mergePolicy: Merge\n      data:\n"
            f'        githubAppInstallationID: "{identity}"\n')
    data = secret["spec"]["data"]
    old_installation = {"secretKey": "githubAppInstallationID", "remoteRef": {"key": REMOTE_KEY, "property": "github_app_installation_id"}}
    if old_installation in data:
        data.remove(old_installation)
        output[path] = replace_once(output[path],
            "    - secretKey: githubAppInstallationID\n      remoteRef: { key: platform/ops/arc-github-app, property: github_app_installation_id }\n", "")
    require(data == [
        {"secretKey": "githubAppID", "remoteRef": {"key": REMOTE_KEY, "property": "github_app_id"}},
        {"secretKey": "githubAppPrivateKey", "remoteRef": {"key": REMOTE_KEY, "property": "github_app_private_key"}},
    ], "Flux must retain exactly the existing App ID and private-key remoteRefs")
    require(documents(output[path]) == expected, "Flux secret patch changed unrelated resources")

    path = "platform/arc/secrets.yaml"
    before = documents(sources[path])
    new_secret = external_arc_secret(identity)
    existing = [doc for doc in before if doc.get("kind") == "ExternalSecret" and doc.get("metadata", {}).get("name") == "arc-github-app-lsal"]
    if existing:
        require(existing == [new_secret], "Existing LSAL projection differs; refusing to overwrite it")
    else:
        output[path] += ("\n" if not output[path].endswith("\n") else "") + "---\n"
        output[path] += "# Separate organization installation; the existing App identity stays in OpenBao.\n"
        output[path] += yaml.safe_dump(new_secret, sort_keys=False)
        require(documents(output[path]) == before + [new_secret], "ARC patch changed an existing secret")

    for repo in ("quantmodel", "quantlay-infra"):
        path = f"platform/arc/runner-{repo}.values.yaml"
        before = yaml.safe_load(sources[path])
        expected = deepcopy(before)
        require(before["githubConfigUrl"] in {f"https://github.com/lcoleman0422/{repo}", f"https://github.com/{ORG}/{repo}"},
                "Unexpected ARC repository URL")
        require(before["githubConfigSecret"] in {"arc-github-app", "arc-github-app-lsal"}, "Unexpected ARC secret reference")
        expected["githubConfigUrl"] = f"https://github.com/{ORG}/{repo}"
        expected["githubConfigSecret"] = "arc-github-app-lsal"
        output[path] = replace_once(output[path], f"githubConfigUrl: https://github.com/lcoleman0422/{repo}\n",
                                    f"githubConfigUrl: https://github.com/{ORG}/{repo}\n")
        output[path] = replace_once(output[path], "githubConfigSecret: arc-github-app\n", "githubConfigSecret: arc-github-app-lsal\n")
        old_comment = (f"# Scale set '{repo}' for https://github.com/lcoleman0422/{repo} (a personal account has no org runners,\n"
                       "# so one set per repo; runner label = the set name). Runners build through the shared buildkitd\n")
        if old_comment in output[path]:
            output[path] = output[path].replace(old_comment,
                f"# Repo-scoped scale set '{repo}' for https://github.com/{ORG}/{repo}.\n"
                "# Runner label = the set name. Runners build through the shared buildkitd\n", 1)
        require(yaml.safe_load(output[path]) == expected, "ARC patch changed unrelated runner settings")
    return output


def prepare(repo_root: Path, verification_path: Path, output_dir: Path) -> dict:
    repo_root = repo_root.resolve(strict=True)
    output_dir = output_dir.resolve()
    require(not output_dir.is_relative_to(repo_root), "Review output must be outside the source checkout")
    require(not output_dir.exists(), "Choose a new review directory; existing evidence will not be overwritten")
    verification_bytes = verification_path.read_bytes()
    identity = verified_installation(json.loads(verification_bytes))
    sources = {}
    for relative in SOURCE_PATHS:
        path = repo_root / relative
        require(not path.is_symlink() and path.resolve().is_relative_to(repo_root), "Refusing a source symlink or path escape")
        sources[relative] = path.read_text()
    rendered = render_sources(sources, identity)
    patch = "".join("".join(difflib.unified_diff(sources[path].splitlines(keepends=True), rendered[path].splitlines(keepends=True),
        fromfile="a/" + path, tofile="b/" + path)) for path in SOURCE_PATHS)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True)
    output_dir.mkdir(parents=True)
    files = []
    for relative in SOURCE_PATHS:
        destination = output_dir / "files" / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered[relative])
        files.append({"path": relative, "before_sha256": sha(sources[relative].encode()),
                      "after_sha256": sha(rendered[relative].encode()), "changed": sources[relative] != rendered[relative]})
    (output_dir / "repair.patch").write_text(patch)
    plan = {"format_version": 1, "status": "prepared_unapplied", "organization": ORG, "app_id": APP_ID,
            "installation_id": identity, "repositories": sorted(REPOSITORIES), "source_root": str(repo_root),
            "source_git_head": head.stdout.strip() if head.returncode == 0 else None,
            "verification_receipt_sha256": sha(verification_bytes), "patch_sha256": sha(patch.encode()),
            "files": files, "source_files_modified": False, "cluster_changes": False,
            "shared_installation_id_modified": False, "private_key_values_read_or_copied": False,
            "openbao_changes": False, "generated_at": datetime.now(timezone.utc).isoformat()}
    (output_dir / "plan.json").write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n")
    return plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--verification-receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        plan = prepare(args.repo_root, args.verification_receipt, args.output)
    except (ValueError, OSError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps({"status": plan["status"], "installation_id": plan["installation_id"],
                      "changed_files": [f["path"] for f in plan["files"] if f["changed"]],
                      "patch": str(args.output / "repair.patch")}, indent=2))


if __name__ == "__main__":
    main()
