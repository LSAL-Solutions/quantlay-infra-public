#!/usr/bin/env bash
# Langfuse's secrets in OpenBao (the source of truth; 20-secrets.yaml projects them into the langfuse namespace, and the
# project's two API keys into agent-harness). Every value is made here at random and goes from this process straight to
# OpenBao on stdin: nothing is typed, printed or kept in a file. Runs where the owner runs the other credential scripts
# (sudo k3s kubectl, the root token in ~/.env/openbao-init.json, which never reaches an argument list).
#
#   ./credentials.sh all OWNER_EMAIL [OWNER_NAME]   every step below, in order; what exists is kept
#   ./credentials.sh s3                             the Garage bucket `langfuse` and its key: runs platform/datalake/bootstrap.py
#                                                   (idempotent; skipped when the key is already in OpenBao), which writes
#                                                   kv/platform/ops/langfuse/s3 {AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, S3_*}
#   ./credentials.sh app                            kv/platform/ops/langfuse/app {NEXTAUTH_SECRET, SALT, ENCRYPTION_KEY}
#                                                   (ENCRYPTION_KEY is 64 hex = 256 bits; losing SALT or ENCRYPTION_KEY is
#                                                   unrecoverable: hashed API keys, encrypted LLM keys)
#   ./credentials.sh databases                      kv/platform/ops/langfuse/postgres {admin_password, password},
#                                                   .../clickhouse {password}, .../redis {password}
#   ./credentials.sh init OWNER_EMAIL [OWNER_NAME]  kv/platform/ops/langfuse/init: the headless org, the project `agent-harness`,
#                                                   its API keys (pk-lf-… / sk-lf-…) and the owner's first login (a random
#                                                   password: read it in the OpenBao UI as `owner`, path
#                                                   kv/platform/ops/langfuse/init, field LANGFUSE_INIT_USER_PASSWORD); then `copy`
#   ./credentials.sh copy                           kv/platform/ops/langfuse/agent-harness {LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY}:
#                                                   the project's two keys, copied from init for the agent-harness namespace
#                                                   (replaces the copy; run it after the init keys ever change)
#
# The org and project names are defaults, overridable once, before `init` first runs, in the environment:
# LANGFUSE_INIT_ORG_ID (quantlay), LANGFUSE_INIT_ORG_NAME (Quantlay), LANGFUSE_INIT_PROJECT_ID (agent-harness),
# LANGFUSE_INIT_PROJECT_NAME (agent-harness). Langfuse creates them at its first start and never changes them from these
# variables afterwards. Idempotent: an existing object is never replaced (rotate = delete the object in OpenBao, run this,
# then restart the pods; a changed database password also needs the database's own ALTER USER, and a new SALT or
# ENCRYPTION_KEY invalidates what they protected).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
INIT=$HOME/.env/openbao-init.json
K() { sudo -n k3s kubectl "$@"; }
j() { python3 -c "import json; d=json.load(open('$INIT')); print($1)"; }
as_root() { j "d['root_token']" | K -n shared-services exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
as_root_in() { { j "d['root_token']"; cat; } | K -n shared-services exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
kept() { as_root kv get -mount=kv "$1" </dev/null >/dev/null 2>&1; }
alnum() { openssl rand -base64 $(( $1 * 2 )) | tr -d '/+=\n' | cut -c1-"$1"; }
usage() {
  echo "usage: $0 all OWNER_EMAIL [OWNER_NAME]" >&2
  echo "       $0 s3 | app | databases | init OWNER_EMAIL [OWNER_NAME] | copy" >&2
  exit 64
}
[ -r "$INIT" ] || { echo "$INIT not found: the OpenBao root token is the owner's, on the machine that runs bootstrap.sh" >&2; exit 1; }

s3() {
  local key=platform/ops/langfuse/s3
  if kept "$key"; then echo "kept $key"; return; fi
  # the datalake's own script: peering, layout, buckets, keys, grants, and one OpenBao object per key (idempotent)
  python3 "$HERE/../datalake/bootstrap.py"
  kept "$key" || { echo "platform/datalake/bootstrap.py did not write $key: is the langfuse bucket and key in it?" >&2; exit 1; }
  echo "made $key"
}

app() {
  local key=platform/ops/langfuse/app
  if kept "$key"; then echo "kept $key"; return; fi
  printf '{"NEXTAUTH_SECRET":"%s","SALT":"%s","ENCRYPTION_KEY":"%s"}' \
    "$(openssl rand -base64 32 | tr -d '\n')" "$(openssl rand -base64 32 | tr -d '\n')" "$(openssl rand -hex 32)" \
    | as_root_in kv put -mount=kv "$key" - >/dev/null
  echo "made $key"
}

databases() {
  local key
  key=platform/ops/langfuse/postgres
  if kept "$key"; then echo "kept $key"; else
    printf '{"admin_password":"%s","password":"%s"}' "$(alnum 32)" "$(alnum 32)" | as_root_in kv put -mount=kv "$key" - >/dev/null
    echo "made $key"
  fi
  for store in clickhouse redis; do
    key=platform/ops/langfuse/$store
    if kept "$key"; then echo "kept $key"; else
      printf '{"password":"%s"}' "$(alnum 32)" | as_root_in kv put -mount=kv "$key" - >/dev/null
      echo "made $key"
    fi
  done
}

copy() {
  local init=platform/ops/langfuse/init key=platform/ops/langfuse/agent-harness
  kept "$init" || { echo "$init does not exist yet: run '$0 init OWNER_EMAIL' first" >&2; exit 1; }
  # public key, then secret key, one per line, from OpenBao to OpenBao: never to the terminal or an argument list
  # (`kv get -field` prints a value with no newline after it, so each is followed by one)
  { as_root kv get -mount=kv -field=LANGFUSE_INIT_PROJECT_PUBLIC_KEY "$init" </dev/null; echo
    as_root kv get -mount=kv -field=LANGFUSE_INIT_PROJECT_SECRET_KEY "$init" </dev/null; echo; } \
    | python3 -I -c 'import json, sys
public, secret = sys.stdin.read().split()
print(json.dumps({"LANGFUSE_PUBLIC_KEY": public, "LANGFUSE_SECRET_KEY": secret}))' \
    | as_root_in kv put -mount=kv "$key" - >/dev/null
  echo "wrote $key (the project's public and secret key, for agent-harness)"
}

init() {
  local key=platform/ops/langfuse/init email=${1:-} name=${2:-Owner}
  if kept "$key"; then
    echo "kept $key"
  else
    [ -n "$email" ] || { echo "init needs the owner's email (the first login)" >&2; usage; }
    case "$email" in ?*@?*.?*) ;; *) echo "'$email' is not an email address" >&2; exit 64 ;; esac
    LANGFUSE_INIT_USER_EMAIL="$email" LANGFUSE_INIT_USER_NAME="$name" python3 -I -c '
import json, os, secrets, string, uuid
env = lambda name, default: os.environ.get(name) or default
alphabet = string.ascii_letters + string.digits
print(json.dumps({
    "LANGFUSE_INIT_ORG_ID": env("LANGFUSE_INIT_ORG_ID", "quantlay"),
    "LANGFUSE_INIT_ORG_NAME": env("LANGFUSE_INIT_ORG_NAME", "Quantlay"),
    "LANGFUSE_INIT_PROJECT_ID": env("LANGFUSE_INIT_PROJECT_ID", "agent-harness"),
    "LANGFUSE_INIT_PROJECT_NAME": env("LANGFUSE_INIT_PROJECT_NAME", "agent-harness"),
    "LANGFUSE_INIT_PROJECT_PUBLIC_KEY": "pk-lf-" + str(uuid.uuid4()),
    "LANGFUSE_INIT_PROJECT_SECRET_KEY": "sk-lf-" + str(uuid.uuid4()),
    "LANGFUSE_INIT_USER_EMAIL": os.environ["LANGFUSE_INIT_USER_EMAIL"],
    "LANGFUSE_INIT_USER_NAME": os.environ["LANGFUSE_INIT_USER_NAME"],
    "LANGFUSE_INIT_USER_PASSWORD": "".join(secrets.choice(alphabet) for _ in range(28)),
}))' | as_root_in kv put -mount=kv "$key" - >/dev/null
    echo "made $key (owner $email; the password is there, field LANGFUSE_INIT_USER_PASSWORD)"
  fi
  if kept platform/ops/langfuse/agent-harness; then echo "kept platform/ops/langfuse/agent-harness"; else copy; fi
}

case "${1:-}" in
  all)
    [ $# -ge 2 ] && [ $# -le 3 ] || usage
    s3; app; databases; init "$2" "${3:-Owner}"
    echo "next: platform/shared-services/bootstrap.sh (the langfuse role and the agent-harness policy), then merge: platform/langfuse/README.md"
    ;;
  s3) [ $# -eq 1 ] || usage; s3 ;;
  app) [ $# -eq 1 ] || usage; app ;;
  databases) [ $# -eq 1 ] || usage; databases ;;
  init) [ $# -ge 2 ] && [ $# -le 3 ] || usage; init "$2" "${3:-Owner}" ;;
  copy) [ $# -eq 1 ] || usage; copy ;;
  *) usage ;;
esac
