#!/usr/bin/env python3
"""The deploy stage: a pull request that changes what the agent server runs waits here until the image main pins can
run it, and one labelled `deploy-when-ready` merges itself the moment it can.

Flux applies main as it lands, so main must never hold settings the server's pinned image can't start with
(ci/deploy_check.py says why that is an outage). Each open pull request that touches platform/agent-harness gets the
status `deploy/agent-server` on its head: the deploy check of main with the pull request merged in, so against the
image main pins now. The stage runs again on each push to main there (an image promotion is one) and every 15 minutes,
so a pull request that needs a newer image turns green when that image lands, and says until then what it waits for.

A pull request labelled `deploy-when-ready` is merged here once its deploy status is green on main as it is,
`validate` passed on its head, and GitHub says it merges cleanly: a person merges the code, labels the settings that
need it, and the settings deploy right after the image does. (The other half, an image that needs settings main doesn't
give yet, waits where it's promoted: agent-protocol's ci/fits_infra.py.)

    python3 ci/deploy_stage.py [--pr N]

GITHUB_TOKEN (contents and pull requests: write; statuses: write), GITHUB_REPOSITORY, GITHUB_SERVER_URL and
GITHUB_RUN_ID come from the workflow (.github/workflows/deploy.yml).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy_check  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
CONTEXT = "deploy/agent-server"
LABEL = "deploy-when-ready"
WATCHED = ("platform/agent-harness/",)


def api(method: str, path: str, body: dict | None = None):
    request = urllib.request.Request(
        f"{API}{path}", method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (GitHub's API)
        data = response.read()
    return json.loads(data) if data else {}


def paged(path: str):
    page = 1
    while True:
        items = api("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        yield from items
        if len(items) < 100:
            return
        page += 1


def git(*args: str, cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True)


def merged_tree(pr: dict, main: str, scratch: Path) -> Path | None:
    """main with the pull request merged in, in a worktree of its own; None when they conflict."""
    number = pr["number"]
    # not under refs/remotes/pull/: a pull request's checkout already has refs/remotes/pull/<n>/merge there
    git("fetch", "-q", "origin", f"+refs/pull/{number}/head:refs/deploy-stage/pull-{number}")
    tree = scratch / f"pull-{number}"
    git("worktree", "add", "-q", "--detach", str(tree), main)
    merged = git("-c", "user.name=deploy-stage", "-c", "user.email=deploy-stage@users.noreply.github.com",
                 "merge", "-q", "--no-edit", pr["head"]["sha"], cwd=tree, check=False)
    if merged.returncode != 0:
        git("merge", "--abort", cwd=tree, check=False)
        return None
    return tree


def status(repo: str, sha: str, state: str, description: str, url: str) -> None:
    """The pull request's deploy status, unless it already says the same."""
    current = next((s for s in api("GET", f"/repos/{repo}/commits/{sha}/status").get("statuses", ())
                    if s["context"] == CONTEXT), None)
    description = description if len(description) <= 140 else description[:139] + "…"
    if current and current["state"] == state and current["description"] == description:
        return
    api("POST", f"/repos/{repo}/statuses/{sha}",
        {"state": state, "context": CONTEXT, "description": description, "target_url": url})


def validated(repo: str, sha: str) -> bool:
    """Whether the latest `validate` on the head passed."""
    runs = api("GET", f"/repos/{repo}/commits/{sha}/check-runs?check_name=validate").get("check_runs", [])
    latest = max(runs, key=lambda r: r["id"], default=None)
    return bool(latest) and latest["status"] == "completed" and latest["conclusion"] == "success"


def merge(repo: str, pr: dict, main: str) -> str:
    """Merge a ready pull request, if nothing moved since it was checked: what happened."""
    if api("GET", f"/repos/{repo}/git/ref/heads/main")["object"]["sha"] != main:
        return "main moved since the check: the next pass checks it again"
    fresh = api("GET", f"/repos/{repo}/pulls/{pr['number']}")
    if fresh["state"] != "open" or fresh.get("draft") or fresh["head"]["sha"] != pr["head"]["sha"]:
        return "it changed since the check"
    if not validated(repo, pr["head"]["sha"]):
        return "validate hasn't passed on its head"
    if fresh.get("mergeable") is not True:
        return f"GitHub doesn't say it merges cleanly ({fresh.get('mergeable_state')})"
    try:
        api("PUT", f"/repos/{repo}/pulls/{pr['number']}/merge", {"merge_method": "merge", "sha": pr["head"]["sha"]})
    except urllib.error.HTTPError as exc:
        return f"GitHub refused the merge: {exc.code} {exc.read().decode()[:200]}"
    return "merged"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pr", type=int, help="this pull request only (its own event); otherwise every open one")
    args = parser.parse_args()
    repo = os.environ["GITHUB_REPOSITORY"]
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    url = f"{server}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    main_sha = git("rev-parse", "refs/remotes/origin/main").stdout.strip()
    if args.pr:
        pulls = [api("GET", f"/repos/{repo}/pulls/{args.pr}")]
    else:
        pulls = list(paged(f"/repos/{repo}/pulls?state=open"))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    with tempfile.TemporaryDirectory() as tmp:
        scratch, tools = Path(tmp), None
        for pr in pulls:
            if pr["state"] != "open" or pr["base"]["ref"] != "main":
                continue   # a stacked pull request merges into its base, not into what Flux applies
            head, number = pr["head"]["sha"], pr["number"]
            # a draft is checked like any other, and never merged
            labelled = LABEL in {label["name"] for label in pr.get("labels", ())} and not pr.get("draft")
            watched = any(f["filename"].startswith(WATCHED) for f in paged(f"/repos/{repo}/pulls/{number}/files"))
            if not watched:
                if args.pr or labelled:
                    status(repo, head, "success", "Doesn't change what the agent server runs", url)
                if labelled:
                    print(f"#{number}: {merge(repo, pr, main_sha)}")
                continue
            if summary:
                with open(summary, "a", encoding="utf-8") as out:
                    out.write(f"## #{number} {pr['title']}\n\n")
            tree = merged_tree(pr, main_sha, scratch)
            if tree is None:
                status(repo, head, "error", "Not checked: it conflicts with main", url)
                print(f"#{number}: conflicts with main")
                continue
            if tools is None:
                tools = ["--kustomize", deploy_check.tool("kustomize", None, ROOT, scratch),
                         "--buildctl", deploy_check.tool("buildctl", None, ROOT, scratch)]
            report_file = scratch / f"pull-{number}.json"
            done = subprocess.run([sys.executable, str(ROOT / "ci" / "deploy_check.py"), "--root", str(tree),
                                   "--json", str(report_file), *tools], capture_output=True, text=True)
            print(f"#{number}:\n{done.stdout}{done.stderr}")
            git("worktree", "remove", "--force", str(tree), check=False)
            report = json.loads(report_file.read_text()) if report_file.exists() else None
            if report is None:
                state, said = "error", "The deploy check couldn't run: see the run"
            else:
                state = "success" if report["ok"] else "failure" if report["ok"] is False else "error"
                said = deploy_check.summary(report)
            status(repo, head, state, said, url)
            if labelled and state == "success":
                print(f"#{number}: {merge(repo, pr, main_sha)}")
            elif labelled:
                print(f"#{number}: waits ({said})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
