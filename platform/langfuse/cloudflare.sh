#!/usr/bin/env bash
# langfuse.ctechgrp.com on the existing quantlay-platform tunnel (owner 2026-12-07: one tunnel, the ctechgrp domain),
# behind Cloudflare Access, owner only. Access first, then DNS, then the route, so the hostname is never reachable
# without the sign-in. Each step is skipped when its object already exists; the route is inserted before the catch-all
# 404 and every other route is kept as it is (checked after the write).
#
#   CF_TOKEN=<a token with Access: Apps and Policies edit, DNS edit on ctechgrp.com, Cloudflare Tunnel edit> \
#     platform/langfuse/cloudflare.sh
#
# Reads CF_ACCOUNT_ID (and CF_READ_TOKEN for reads, else CF_TOKEN) from ~/.env/cloudflare.env when they aren't set.
# The owner-only rule is copied from the ml.quantlay.world application's "Owner only" policy, so no email is typed here.
set -euo pipefail
[ -r "$HOME/.env/cloudflare.env" ] && { set -a; . "$HOME/.env/cloudflare.env"; set +a; }
: "${CF_TOKEN:?set CF_TOKEN to a token that can edit Access apps, DNS on ctechgrp.com and the tunnel}"
: "${CF_ACCOUNT_ID:?CF_ACCOUNT_ID is not set}"
export CF_TOKEN CF_ACCOUNT_ID CF_READ_TOKEN="${CF_READ_TOKEN:-$CF_TOKEN}"
exec python3 -I - <<'EOF'
import json, os, urllib.error, urllib.request

A, B = os.environ["CF_ACCOUNT_ID"], "https://api.cloudflare.com/client/v4"
R, W = os.environ["CF_READ_TOKEN"], os.environ["CF_TOKEN"]
HOST, SERVICE = "langfuse.ctechgrp.com", "http://langfuse-web.langfuse.svc.cluster.local:3000"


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


apps = call("GET", f"/accounts/{A}/access/apps?per_page=100", R)["result"]
if any(a.get("domain") == HOST for a in apps):
    print("Access application: already there")
else:
    ml = next(a for a in apps if a.get("domain") == "ml.quantlay.world")
    owner = next(p for p in ml["policies"] if p.get("name") == "Owner only")
    ok("Access application", call("POST", f"/accounts/{A}/access/apps", W, {
        "name": "Langfuse", "domain": HOST, "type": "self_hosted", "session_duration": "24h",
        "policies": [{"name": "Owner only", "decision": "allow", "include": owner["include"], "precedence": 1}]}))

tunnel = call("GET", f"/accounts/{A}/cfd_tunnel?name=quantlay-platform&is_deleted=false", R)["result"][0]["id"]
zone = call("GET", "/zones?name=ctechgrp.com", R)["result"][0]["id"]
if call("GET", f"/zones/{zone}/dns_records?name={HOST}", R)["result"]:
    print("DNS record: already there")
else:
    ok("DNS record", call("POST", f"/zones/{zone}/dns_records", W, {
        "type": "CNAME", "name": HOST, "content": f"{tunnel}.cfargotunnel.com", "proxied": True,
        "comment": "Langfuse (quantlay-infra platform/langfuse) on the quantlay-platform tunnel"}))

config = call("GET", f"/accounts/{A}/cfd_tunnel/{tunnel}/configurations", R)["result"]["config"]
ingress = config["ingress"]
if any(r.get("hostname") == HOST for r in ingress):
    print("Tunnel route: already there")
else:
    before = [r["hostname"] for r in ingress if r.get("hostname")]
    config["ingress"] = ingress[:-1] + [{"hostname": HOST, "service": SERVICE, "originRequest": {}}] + ingress[-1:]
    result = call("PUT", f"/accounts/{A}/cfd_tunnel/{tunnel}/configurations", W, {"config": config})
    ok("Tunnel route", result)
    after = [r["hostname"] for r in result["result"]["config"]["ingress"] if r.get("hostname")]
    if [h for h in after if h != HOST] != before:
        raise SystemExit(f"the tunnel's other routes changed: {before} -> {after}")
    print("routes:", ", ".join(after), "+ 404")
EOF
