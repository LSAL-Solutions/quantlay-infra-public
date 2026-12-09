#!/usr/bin/env bash
# OpenBao bootstrap: initialise once, unseal, then configure the secrets manager from the files in
# this directory. Idempotent: safe to re-run after a pod restart (it only unseals) or after adding
# a policy file. Secrets never reach the terminal: the unseal keys and root token go to
# ~/.env/openbao-init.json (mode 600), the owner's UI password to ~/.env/openbao-admin.env.
#
#   bootstrap.sh            init if needed, unseal, configure
#   bootstrap.sh unseal     only unseal (after a restart)
#   bootstrap.sh policy NAME  apply one checked-in policy with the existing owner token
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
NS=shared-services; POD=openbao-0
INIT=$HOME/.env/openbao-init.json; ADMIN=$HOME/.env/openbao-admin.env
K() { sudo -n k3s kubectl -n "$NS" "$@"; }
j() { python3 -c "import json,sys; d=json.load(open('$INIT')); print($1)"; }
# run a bao command in the pod as the root token without the token in any argv: first stdin line is
# the token, the rest is the command's own stdin (policies, passwords).
as_root() { j "d['root_token']" | K exec -i "$POD" -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
# the same, forwarding this script's stdin after the token line (for `-` arguments: policies, passwords)
as_root_in() { { j "d['root_token']"; cat; } | K exec -i "$POD" -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }

case "${1:-}" in
  ""|unseal) ;;
  policy)
    policy_name=${2:-}
    if [ "$#" -ne 2 ] || [[ ! "$policy_name" =~ ^[a-z0-9-]+$ ]] || [ ! -f "$HERE/policies/$policy_name.hcl" ]; then
      echo "usage: bootstrap.sh policy NAME (an existing policies/NAME.hcl)" >&2
      exit 2
    fi
    if [ ! -r "$INIT" ]; then
      echo "Policy mode requires the existing OpenBao owner credentials" >&2
      exit 2
    fi
    ;;
  *) echo "usage: bootstrap.sh [unseal | policy NAME]" >&2; exit 2 ;;
esac

K wait pod/"$POD" --for=condition=initialized --timeout=300s >/dev/null
for _ in $(seq 1 30); do K exec "$POD" -- bao status -format=json >/dev/null 2>&1 && break; K exec "$POD" -- bao status >/dev/null 2>&1 && break; sleep 5; done
status() { K exec "$POD" -- bao status -format=json 2>/dev/null || true; }
initialized() { status | python3 -c 'import json,sys; s=sys.stdin.read(); print(json.loads(s).get("initialized", False) if s.strip() else False)'; }
sealed() { status | python3 -c 'import json,sys; s=sys.stdin.read(); print(json.loads(s).get("sealed", True) if s.strip() else True)'; }

if [ "$(initialized)" != "True" ]; then
  if [ "${1:-}" = "policy" ]; then
    echo "Policy mode requires an already initialized OpenBao" >&2
    exit 2
  fi
  umask 077; mkdir -p "$HOME/.env"
  K exec "$POD" -- bao operator init -key-shares=5 -key-threshold=3 -format=json > "$INIT"
  chmod 600 "$INIT"; echo "initialised: 5 unseal keys (threshold 3) and the root token are in $INIT — the owner's, never printed"
fi
if [ "$(sealed)" = "True" ]; then
  for i in 0 1 2; do j "d['unseal_keys_b64'][$i]" | K exec -i "$POD" -- sh -c 'read -r k; bao operator unseal "$k" >/dev/null'; done
  echo "unsealed"
fi
[ "${1:-}" = "unseal" ] && exit 0

# A policy repair does not need to reconfigure auth roles or the owner account.
if [ "${1:-}" = "policy" ]; then
  as_root_in policy write "$policy_name" - < "$HERE/policies/$policy_name.hcl" >/dev/null
  echo "policy $policy_name applied"
  exit 0
fi

# ---- audit, engines, auth methods (enable is idempotent: ignore 'already' errors) ----
# audit: declarative in the server config (openbao-values.yaml), not via the API (OpenBao 2.7 refuses that)
as_root secrets list -format=json | grep -q '"kv/"' || as_root secrets enable -path=kv -version=2 kv
as_root auth list -format=json | grep -q '"kubernetes/"' || as_root auth enable kubernetes
as_root write auth/kubernetes/config kubernetes_host=https://kubernetes.default.svc:443 >/dev/null
as_root auth list -format=json | grep -q '"userpass/"' || as_root auth enable userpass

# ---- policies: one per file ----
for f in "$HERE"/policies/*.hcl; do name=$(basename "$f" .hcl); as_root_in policy write "$name" - < "$f" >/dev/null; echo "policy $name"; done

# ---- Kubernetes auth roles: namespace → its secrets tree (the ServiceAccount is secrets-reader) ----
while read -r ns team env; do
  as_root write "auth/kubernetes/role/$ns" bound_service_account_names=secrets-reader bound_service_account_namespaces="$ns" policies="${team}-${env}-read" ttl=1h </dev/null >/dev/null
  echo "role $ns → ${team}/${env} (read)"
done <<'ROLES'
quantlay quantlay prod
quantlay-lab quantlay lab
quantlay-sources quantlay sources
quantlay-ops platform ops
llm models shared
infra platform ops
arc-runners platform ops
flux-system platform ops
ml platform ml
axis-learning axis prod
axis-learning-lab axis lab
personal personal prod
nemo-gym platform nemo-gym
ROLES
# the backup CronJob (40-snapshots.yaml): snapshot read only, short tokens
as_root write auth/kubernetes/role/openbao-snapshot bound_service_account_names=openbao-snapshot bound_service_account_namespaces=shared-services policies=raft-snapshot ttl=15m </dev/null >/dev/null
echo "role openbao-snapshot → raft-snapshot"
# the data lake (platform/datalake): its own secrets and the outside sources' credentials
as_root write auth/kubernetes/role/datalake bound_service_account_names=secrets-reader bound_service_account_namespaces=datalake policies=datalake-lake-read,datalake-sources-read ttl=1h </dev/null >/dev/null
echo "role datalake → datalake/lake + datalake/sources (read)"
# the agent harness's MCP servers read two platform/ops objects (policies/agent-harness-read.hcl: exact paths)
as_root write auth/kubernetes/role/agent-harness bound_service_account_names=secrets-reader bound_service_account_namespaces=agent-harness policies=agent-harness-read ttl=1h </dev/null >/dev/null
echo "role agent-harness → agent-harness-read (arc-github-app, cloudflare-token)"
# self-hosted Langfuse (platform/langfuse): its own platform/ops/langfuse tree by prefix (policies/langfuse-read.hcl)
as_root write auth/kubernetes/role/langfuse bound_service_account_names=secrets-reader bound_service_account_namespaces=langfuse policies=langfuse-read ttl=1h </dev/null >/dev/null
echo "role langfuse → langfuse-read (platform/ops/langfuse/*)"
# the agent server's caller keys, generated in agent-harness and pushed here (policies/agent-keys-write.hcl: one prefix)
as_root write auth/kubernetes/role/agent-harness-agent-keys bound_service_account_names=agent-keys-writer bound_service_account_namespaces=agent-harness policies=agent-keys-write ttl=15m </dev/null >/dev/null
echo "role agent-harness-agent-keys → agent-keys-write (platform/ops/agent-keys/*)"

# ---- identity groups (humans): policies attach to the group, people join groups ----
for spec in "platform-admins:platform-admin" "quantlay-prod-writers:quantlay-prod-write" "quantlay-prod-readers:quantlay-prod-read" "quantlay-lab-writers:quantlay-lab-write" "quantlay-sources-writers:quantlay-sources-write" "models-writers:models-shared-write" "social-writers:social-shared-write" "axis-prod-writers:axis-prod-write" "axis-lab-writers:axis-lab-write" "personal-prod-writers:personal-prod-write" do
  as_root write "identity/group" name="${spec%%:*}" type=internal policies="${spec##*:}" >/dev/null 2>&1 || as_root write "identity/group/name/${spec%%:*}" policies="${spec##*:}" >/dev/null
  echo "group ${spec%%:*}"
done

# ---- the owner: userpass user in platform-admins; password generated once into $ADMIN ----
if [ ! -f "$ADMIN" ]; then
  umask 077; printf 'OPENBAO_USER=owner\nOPENBAO_PASSWORD=%s\n' "$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-28)" > "$ADMIN"; chmod 600 "$ADMIN"
  echo "owner password written to $ADMIN (never printed)"
fi
# tr strips sed's trailing newline: `password=-` keeps stdin byte for byte (a newline in the
# stored password broke the owner's login twice, 2026-10-02)
sed -n 's/^OPENBAO_PASSWORD=//p' "$ADMIN" | tr -d '\n\r' | as_root_in write auth/userpass/users/owner password=- token_policies=platform-admin token_ttl=8h >/dev/null 2>&1 \
  || { pw=$(sed -n 's/^OPENBAO_PASSWORD=//p' "$ADMIN"); printf '%s' "$pw" | as_root_in write auth/userpass/users/owner password=- token_policies=platform-admin token_ttl=8h >/dev/null; }
accessor=$(as_root auth list -format=json </dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["userpass/"]["accessor"])')
entity=$(as_root write -format=json identity/entity name=owner policies=platform-admin </dev/null 2>/dev/null | python3 -c 'import json,sys; s=sys.stdin.read(); print(json.loads(s)["data"]["id"] if s.strip() else "")')
[ -z "$entity" ] && entity=$(as_root read -format=json identity/entity/name/owner </dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["id"])')
as_root write identity/entity-alias name=owner canonical_id="$entity" mount_accessor="$accessor" </dev/null >/dev/null 2>&1 || true
as_root write identity/group/name/platform-admins member_entity_ids="$entity" policies=platform-admin </dev/null >/dev/null
echo "owner → platform-admins"

# ---- a first secret, so the smoke test has something to project ----
printf '%s' "$(date -u +%FT%TZ)" | as_root_in kv put -mount=kv platform/ops/bootstrap stamp=- >/dev/null 2>&1 || as_root kv put -mount=kv platform/ops/bootstrap stamp="$(date -u +%FT%TZ)" </dev/null >/dev/null
echo "kv/platform/ops/bootstrap written"
echo "done. UI: http://<node>:31820 (user owner, password in $ADMIN). After a restart: bootstrap.sh unseal"
