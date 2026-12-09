#!/usr/bin/env python3
"""Create the GitHub App whose webhook feeds the agent server's events, from a manifest, in two clicks.

    python3 platform/agent-harness/github-app/create_app.py      # then open http://localhost:4987/

The page posts GitHub's App manifest: the App `quantlay-estate-events`, read-only (metadata, contents, pull requests,
issues, checks, actions, statuses), its webhook at https://hooks.quantlay.world/webhooks/github (JSON) with pull
requests, reviews and their comments, issues and their comments, check suites, workflow runs and pushes. You click
Create on GitHub; GitHub sends the browser back here with a one-time code, which this exchanges for the App's
credentials (POST /app-manifests/{code}/conversions) and writes to OpenBao, never to the terminal:

    kv/platform/ops/github-webhook      {secret}                                   the agent server's APS_WEBHOOK_GITHUB_SECRET
    kv/platform/ops/github-events-app   {app_id, slug, client_id, client_secret, private_key}

Then install the App on all repositories (the page links there), so a repository made later joins on its own.
Runs on a node (OpenBao through kubectl, the root token on stdin); the browser reaches it on localhost through VS
Code's port forwarding.
"""
from __future__ import annotations

import html
import json
import secrets
import subprocess
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 4987
NAME = "quantlay-estate-events"
HOOK = "https://hooks.quantlay.world/webhooks/github"
STATE = secrets.token_urlsafe(24)
MANIFEST = {
    "name": NAME,
    "url": "https://estate.quantlay.world",
    "description": "The estate's events: GitHub's webhooks into the agent server (JetStream), read-only.",
    "hook_attributes": {"url": HOOK, "active": True},
    "redirect_url": f"http://localhost:{PORT}/created",
    "public": False,
    "default_permissions": {"metadata": "read", "contents": "read", "pull_requests": "read", "issues": "read",
                            "checks": "read", "actions": "read", "statuses": "read"},
    "default_events": ["pull_request", "pull_request_review", "pull_request_review_comment", "issues",
                       "issue_comment", "check_suite", "workflow_run", "push"],
}


def bao_put(path: str, values: dict[str, str]) -> None:
    """kv put through the OpenBao pod: the root token and the JSON on stdin, never argv."""
    root = json.loads((Path.home() / ".env/openbao-init.json").read_text())["root_token"]
    script = f"read -r BAO_TOKEN; export BAO_TOKEN; bao kv put -mount=kv {path} - >/dev/null"
    done = subprocess.run(["sudo", "-n", "k3s", "kubectl", "-n", "shared-services", "exec", "-i", "openbao-0", "-c", "openbao",
                           "--", "sh", "-c", script], input=root + "\n" + json.dumps(values), text=True, capture_output=True)
    if done.returncode:
        raise RuntimeError(f"OpenBao write to kv/{path} failed: {done.stderr.strip()[:200]}")


def page(body: str) -> bytes:
    return f"""<!doctype html><meta charset="utf-8"><title>{NAME}</title>
<style>body{{font:16px/1.5 system-ui;max-width:640px;margin:48px auto;padding:0 16px}}button{{font:inherit;padding:10px 16px}}
code{{background:#f3f0ea;padding:1px 4px}}</style>{body}""".encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/":
            manifest = html.escape(json.dumps(MANIFEST), quote=True)
            self._send(200, page(f"""<h1>Create the events App</h1>
<p>GitHub will show the App <code>{NAME}</code>: read-only, its webhook at <code>{HOOK}</code>. Click
<b>Create GitHub App</b> there; GitHub brings you back here.</p>
<form method="post" action="https://github.com/settings/apps/new?state={STATE}">
<input type="hidden" name="manifest" value="{manifest}"><button type="submit">Continue to GitHub</button></form>"""))
            return
        if url.path == "/created":
            query = urllib.parse.parse_qs(url.query)
            if query.get("state", [""])[0] != STATE or not query.get("code"):
                self._send(400, page("<h1>That link isn't from this page</h1><p>Start again from the first page.</p>"))
                return
            request = urllib.request.Request(f"https://api.github.com/app-manifests/{query['code'][0]}/conversions",
                                             method="POST", headers={"Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (GitHub's API)
                app = json.load(response)
            bao_put("platform/ops/github-webhook", {"secret": app["webhook_secret"]})
            bao_put("platform/ops/github-events-app", {"app_id": str(app["id"]), "slug": app["slug"], "client_id": app["client_id"],
                                                       "client_secret": app["client_secret"], "private_key": app["pem"]})
            install = f"https://github.com/apps/{app['slug']}/installations/new"
            print(f"created {app['slug']} (id {app['id']}); secrets in OpenBao kv/platform/ops/github-webhook and "
                  f"github-events-app; install: {install}", flush=True)
            self._send(200, page(f"""<h1>Created {html.escape(app['slug'])}</h1>
<p>Its key and webhook secret are in OpenBao. Last step: <a href="{install}">install it</a> on
<b>All repositories</b>.</p>"""))
            self.server.done = True
            return
        self._send(404, page("<p>Nothing here.</p>"))


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    server.done = False
    print(f"open http://localhost:{PORT}/ (VS Code forwards it from this node)", flush=True)
    while not server.done:
        server.handle_request()
    sys.exit(0)
