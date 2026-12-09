#!/usr/bin/env bash
# A public trace opens for anyone with its link (owner 2026-12-08: "public traces", then "A": a Cloudflare Access bypass
# for the public trace pages only). langfuse.ctechgrp.com stays behind the owner-only Access application cloudflare.sh
# made; this adds a second, path-scoped Access application, "Langfuse public traces", whose Bypass policy lets through
# only what a trace's page needs, so a visitor to the résumé who follows "Trace of this answer", or an engineer who opens
# an eval run, sees the trace without the Access sign-in:
#
#   langfuse.ctechgrp.com/project/agent-harness/traces/*   a trace's page: an empty shell, its data comes over tRPC
#   langfuse.ctechgrp.com/project/agent-harness/sessions/* a session's page, the same: Langfuse answers its data only when
#                                                           the session is public (public-sessions.sh flags eval runs')
#   langfuse.ctechgrp.com/_next/*                           the build's scripts, styles and fonts: the same for everyone
#   langfuse.ctechgrp.com/api/trpc/*                        the page's data calls: Langfuse answers a public trace's
#                                                           (and its observations and scores) and refuses every other
#                                                           call without its own sign-in (401 UNAUTHORIZED)
#   langfuse.ctechgrp.com/api/auth/session                  next-auth's session probe: {} without a Langfuse cookie
#   /icon.svg, /icon256.png, /apple-touch-icon.png, /favicon.ico
#
# Still behind the owner-only application: everything else, so the sign-in page and its endpoints (/auth/*,
# /api/auth/signin, /api/auth/callback/*, /api/auth/csrf), the key-authenticated API (/api/public/*, which the agent
# server and the evals reach in-cluster anyway), every other page of the project and every other project. Nobody can sign
# in to Langfuse from outside Access, so the only session the tRPC routes can see is the owner's.
#
# A trace is public only when its run says so: the agent server marks the runs of the agents APS_LANGFUSE_PUBLIC_AGENTS
# lists (resume-ask, a visitor's own answer), and agent-harness's langfuse_push.py --public marks a dev eval run's traces.
# Held-out eval runs never are. Bypass is not logged by Access (Cloudflare's docs); Langfuse's own logs still see the calls.
#
#   CF_TOKEN=<a token with Access: Apps and Policies edit> platform/langfuse/public-traces.sh
#   platform/langfuse/public-traces.sh --remove      # take the bypass away: the trace links go back to the Access sign-in
#
# Reads CF_ACCOUNT_ID (and CF_READ_TOKEN for reads, else CF_TOKEN) from ~/.env/cloudflare.env when they aren't set. Each run
# leaves the application with exactly the paths below (an existing one is updated, not duplicated).
set -euo pipefail
[ -r "$HOME/.env/cloudflare.env" ] && { set -a; . "$HOME/.env/cloudflare.env"; set +a; }
: "${CF_TOKEN:?set CF_TOKEN to a token that can edit Access applications and policies}"
: "${CF_ACCOUNT_ID:?CF_ACCOUNT_ID is not set}"
export CF_TOKEN CF_ACCOUNT_ID CF_READ_TOKEN="${CF_READ_TOKEN:-$CF_TOKEN}" REMOVE="${1:-}"
exec python3 -I - <<'EOF'
import json, os, urllib.error, urllib.request

A, B = os.environ["CF_ACCOUNT_ID"], "https://api.cloudflare.com/client/v4"
R, W = os.environ["CF_READ_TOKEN"], os.environ["CF_TOKEN"]
HOST, PROJECT, NAME = "langfuse.ctechgrp.com", "agent-harness", "Langfuse public traces"
PATHS = [f"{HOST}/project/{PROJECT}/traces/*", f"{HOST}/project/{PROJECT}/sessions/*", f"{HOST}/_next/*", f"{HOST}/api/trpc/*", f"{HOST}/api/auth/session",
         f"{HOST}/icon.svg", f"{HOST}/icon256.png", f"{HOST}/apple-touch-icon.png", f"{HOST}/favicon.ico"]


def call(method, path, token, body=None):
    req = urllib.request.Request(B + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.load(e)


def ok(step, r):
    if not r.get("success"):
        raise SystemExit(f"{step}: failed {r.get('errors')}")
    print(f"{step}: done")
    return r["result"]


apps = call("GET", f"/accounts/{A}/access/apps?per_page=100", R)["result"]
if not any(a.get("domain") == HOST for a in apps):
    raise SystemExit(f"no owner-only Access application for {HOST}: run cloudflare.sh first, so the rest of the host stays behind it")
mine = next((a for a in apps if a.get("name") == NAME), None)

if os.environ.get("REMOVE") == "--remove":
    if mine:
        ok("Access application removed", call("DELETE", f"/accounts/{A}/access/apps/{mine['id']}", W))
    else:
        print("Access application: not there")
    raise SystemExit(0)

app = {"name": NAME, "type": "self_hosted", "domain": PATHS[0],
       "destinations": [{"type": "public", "uri": p} for p in PATHS],
       "app_launcher_visible": False, "session_duration": "24h",
       "policies": [{"name": "Public traces", "decision": "bypass", "include": [{"everyone": {}}], "precedence": 1}]}
if mine is None:
    made = ok("Access application", call("POST", f"/accounts/{A}/access/apps", W, app))
else:
    made = ok("Access application updated", call("PUT", f"/accounts/{A}/access/apps/{mine['id']}", W, app))
got = sorted(d.get("uri") for d in made.get("destinations") or [])
if got != sorted(PATHS):
    raise SystemExit(f"the application's paths are not the ones asked for: {got}")
print("bypassed:", ", ".join(p.removeprefix(HOST) for p in PATHS))
print("policies:", [(p.get("name"), p.get("decision")) for p in made.get("policies") or []])
EOF
