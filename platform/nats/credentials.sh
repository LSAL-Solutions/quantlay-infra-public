#!/usr/bin/env bash
# NATS credentials: one random password per (account, user), stored in OpenBao as the source of
# truth, and the server's auth include rendered with bcrypt hashes (never the plaintext) into
# kv/platform/ops/nats/auth-conf, which External Secrets projects into infra as Secret nats-auth.
#
#   kv/platform/ops/nats/<ACCOUNT>-<user>   {user, password, account, url}   (platform admins)
#   kv/quantlay/prod/nats-<user>            copies for the prod namespace (live-writer, data, publisher, mirror)
#   kv/quantlay/lab/nats-<user>             copies for the lab namespace
#   kv/quantlay/sources/nats-<user>         copies for the sources namespace (ingest)
#   kv/datalake/sources/nats-ingest         the shared odds poller's login (apps/sources, namespace datalake)
#   kv/quantlay/{prod,lab}/nats-sources-reader  each env's odds worker, following the shared odds feed
#   kv/axis/{prod,lab}/nats-web             Axis Learning's web app (accounts AXIS, AXISLAB)
#   (HARNESS: the agent server's events; agent-harness reads platform/ops/nats/HARNESS-agent-server by exact path)
#
# Idempotent: existing passwords are kept (read back from OpenBao); only missing ones are made.
set -euo pipefail
INIT=$HOME/.env/openbao-init.json
K() { sudo -n k3s kubectl -n shared-services "$@"; }
j() { python3 -c "import json; d=json.load(open('$INIT')); print($1)"; }
as_root() { j "d['root_token']" | K exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
as_root_in() { { j "d['root_token']"; cat; } | K exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
URL="nats://nats.infra.svc.cluster.local:4222"

# account user [namespace tree for a copy]
USERS="SYS sys -
PROD live-writer quantlay/prod
PROD data quantlay/prod
PROD publisher quantlay/prod
PROD mirror quantlay/prod
LAB live-writer quantlay/lab
LAB data quantlay/lab
LAB publisher quantlay/lab
SOURCES ingest quantlay/sources
SOURCES reader quantlay/sources
AXIS web axis/prod
AXISLAB web axis/lab
HARNESS agent-server -"

declare -A PW
while read -r account user tree; do
  key="platform/ops/nats/${account}-${user}"
  existing=$(as_root kv get -mount=kv -field=password "$key" </dev/null 2>/dev/null || true)
  if [ -z "$existing" ]; then
    existing=$(openssl rand -base64 30 | tr -d '/+=' | cut -c1-32)
    printf '%s' "$existing" | as_root_in kv put -mount=kv "$key" user="${account,,}-${user}" account="$account" url="$URL" password=- >/dev/null
    echo "made $key"
  else
    echo "kept $key"
  fi
  PW["$account $user"]="$existing"
  if [ "$tree" != "-" ]; then
    printf '%s' "$existing" | as_root_in kv put -mount=kv "${tree}/nats-${user}" user="${account,,}-${user}" account="$account" url="$URL" password=- >/dev/null
  fi
done <<< "$USERS"

# bcrypt hashes → auth.conf (accounts, users, system account); plaintext never leaves this process
render() {
  # bcrypt lives in an ephemeral uv environment (no system package)
  $HOME/.local/bin/uv run --quiet --with bcrypt python - "$@" <<'PY'
import bcrypt, sys, collections
pairs = sys.argv[1:]
accounts = collections.OrderedDict()
for i in range(0, len(pairs), 3):
    account, user, pw = pairs[i], pairs[i+1], pairs[i+2]
    accounts.setdefault(account, []).append((f"{account.lower()}-{user}", bcrypt.hashpw(pw.encode(), bcrypt.gensalt(11)).decode()))
out = ["# rendered by platform/nats/credentials.sh — bcrypt hashes only", "accounts {"]
for account, users in accounts.items():
    js = "" if account == "SYS" else "    jetstream: enabled\n"
    out.append(f"  {account} {{\n{js}    users: [")
    out += [f'      {{ user: "{u}", password: "{h}" }},' for u, h in users]
    out.append("    ]\n  }")
out += ["}", "system_account: SYS", ""]
print("\n".join(out))
PY
}
args=()
while read -r account user tree; do args+=("$account" "$user" "${PW[$account $user]}"); done <<< "$USERS"
auth=$(render "${args[@]}")
printf '%s' "$auth" | as_root_in kv put -mount=kv platform/ops/nats/auth-conf auth.conf=- >/dev/null
echo "auth.conf rendered into kv/platform/ops/nats/auth-conf ($(printf '%s' "$auth" | grep -c 'user:') users)"

# The live engines run in ml beside producer-work (owner 2026-10-02: live, full move); ml's role reads only
# platform/ml, so each env's live-writer credentials are copied there too (re-run after any rotation).
for env in lab prod; do
  as_root kv get -format=json -mount=kv "quantlay/${env}/nats-live-writer" </dev/null \
    | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["data"]["data"]))' \
    | as_root_in kv put -mount=kv "platform/ml/nats-live-writer-${env}" - >/dev/null
  echo "copy platform/ml/nats-live-writer-${env}"
done

# The shared odds feed (owner 2026-10-14: one poller, one key, for lab and prod): the poller runs in datalake (its role
# reads datalake/sources) and each env's odds worker follows the stream as SOURCES' reader (re-run after a rotation).
as_root kv get -format=json -mount=kv "platform/ops/nats/SOURCES-ingest" </dev/null \
  | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["data"]["data"]))' \
  | as_root_in kv put -mount=kv "datalake/sources/nats-ingest" - >/dev/null
echo "copy datalake/sources/nats-ingest"
for env in lab prod; do
  as_root kv get -format=json -mount=kv "platform/ops/nats/SOURCES-reader" </dev/null \
    | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["data"]["data"]))' \
    | as_root_in kv put -mount=kv "quantlay/${env}/nats-sources-reader" - >/dev/null
  echo "copy quantlay/${env}/nats-sources-reader"
done
