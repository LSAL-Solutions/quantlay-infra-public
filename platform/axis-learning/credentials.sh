#!/usr/bin/env bash
# Axis Learning's secrets in OpenBao (the source of truth; 50-secrets.yaml projects them into the namespaces).
#
#   ./credentials.sh                                    each env's Postgres password, made once and kept:
#                                                       kv/axis/{prod,lab}/postgres {password}
#   ./credentials.sh auth0 <lab|prod> DOMAIN AUDIENCE CLIENT_ID
#                                                       kv/axis/<env>/auth0 {domain, audience, client_id}, then
#                                                       restarts the web app so accounts turn on
#   ./credentials.sh backend                            each env's server keys, made once and kept:
#                                                       kv/axis/<env>/backend {data_keys, live_key, live_key_id,
#                                                       live_jwks}: the keyring what's personal is sealed with
#                                                       (AES-256, "<id>:<base64url>"), and the P-256 key live tokens
#                                                       are signed with, with its public key set for Realtime
#   ./credentials.sh realtime                           each env's Supabase Realtime secrets, made once and kept:
#                                                       kv/axis/<env>/realtime {supabase_admin_password, db_enc_key,
#                                                       api_jwt_secret, secret_key_base, metrics_jwt_secret}
#   ./credentials.sh auth0-management <lab|prod> CLIENT_ID   (the Client Secret on stdin, or typed unseen)
#                                                       kv/axis/<env>/auth0-management: an Auth0 machine-to-machine
#                                                       application (delete:users, read:users, read:user_idp_tokens)
#   ./credentials.sh apple <lab|prod> TEAM_ID KEY_ID SERVICES_ID AuthKey_KEYID.p8
#                                                       kv/axis/<env>/apple: Sign in with Apple's key, as Auth0's Apple
#                                                       connection has it (after auth0-management: the server needs both)
#   ./credentials.sh pass <lab|prod> UNTIL PRICE_CENTS STRIPE_PRICE_ID BUNDLE_ID PASS_PRODUCT
#                                                       (Stripe's secret key, then the webhook's signing secret, on
#                                                       stdin or typed unseen; "-" for a way it isn't sold)
#                                                       kv/axis/<env>/pass: the Axis Learning pass on sale
#   ./credentials.sh langsmith <lab|prod>               kv/axis/<env>/langsmith {LANGSMITH_API_KEY}: LangSmith tracing of the
#                                                       server's model calls for the alpha (owner 2026-10-19): the key
#                                                       is copied from kv/platform/ops/langsmith, the one the agent
#                                                       server traces with (nothing typed, nothing shown). Remove with
#                                                       the prod overlay's LANGSMITH_TRACING before users enter
#   ./credentials.sh anthropic prod                     kv/axis/prod/anthropic {AXIS_WRITER_KEY}: the Anthropic API key prod's
#                                                       guide writer calls Claude with (owner 2026-10-19); the key on stdin
#                                                       or typed unseen (nothing shown).
#                                                       The writer (AXIS_WRITER_KEY) and the study helper (AXIS_HELPER_KEY,
#                                                       the same stored key) get it; the checker stays on the cluster
#
# NATS users for the web app (accounts AXIS and AXISLAB) come from platform/nats/credentials.sh, which writes
# the copies at kv/axis/<env>/nats-web. Idempotent: an existing password is never replaced (rotate = delete the
# key in OpenBao, run this, then restart Postgres and the web app). Runs where the owner runs the other
# credential scripts (sudo k3s kubectl, ~/.env/openbao-init.json).
set -euo pipefail
INIT=$HOME/.env/openbao-init.json
K() { sudo -n k3s kubectl "$@"; }
j() { python3 -c "import json; d=json.load(open('$INIT')); print($1)"; }
as_root() { j "d['root_token']" | K -n shared-services exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
as_root_in() { { j "d['root_token']"; cat; } | K -n shared-services exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
ns() { [ "$1" = prod ] && echo axis-learning || echo axis-learning-lab; }
kept() { as_root kv get -mount=kv "$1" </dev/null >/dev/null 2>&1; }
# A Secret refreshes within the hour: nudge it now, then restart the server so it reads it.
restart() { K -n "$(ns "$1")" annotate externalsecret "$2" force-sync="$(date +%s)" --overwrite >/dev/null; sleep 5; K -n "$(ns "$1")" rollout restart deploy/axis-web; }
alnum() { openssl rand -base64 $(( $1 * 2 )) | tr -d '/+=\n' | cut -c1-"$1"; }

case "${1:-postgres}" in
  postgres)
    for env in prod lab; do
      key="axis/${env}/postgres"
      if as_root kv get -mount=kv -field=password "$key" </dev/null >/dev/null 2>&1; then
        echo "kept $key"
      else
        openssl rand -base64 30 | tr -d '/+=\n' | cut -c1-32 | tr -d '\n' | as_root_in kv put -mount=kv "$key" password=- >/dev/null
        echo "made $key"
      fi
    done
    ;;
  auth0)
    [ $# -eq 5 ] || { echo "usage: $0 auth0 <lab|prod> DOMAIN AUDIENCE CLIENT_ID" >&2; exit 64; }
    env=$2; domain=${3#https://}; domain=${domain%/}
    case "$env" in lab|prod) ;; *) echo "env is lab or prod" >&2; exit 64 ;; esac
    as_root kv put -mount=kv "axis/${env}/auth0" domain="$domain" audience="$4" client_id="$5" </dev/null >/dev/null
    echo "wrote axis/${env}/auth0 (domain $domain, audience $4)"
    # The Secret refreshes within the hour; nudge it now, then restart so the app reads it.
    K -n "$(ns "$env")" annotate externalsecret axis-web-accounts force-sync="$(date +%s)" --overwrite >/dev/null
    sleep 5
    K -n "$(ns "$env")" rollout restart deploy/axis-web
    ;;
  backend)
    for env in prod lab; do
      key="axis/${env}/backend"
      if kept "$key"; then echo "kept $key"; continue; fi
      work=$(mktemp -d); trap 'rm -rf "$work"' EXIT; chmod 700 "$work"
      openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$work/live.pem" 2>/dev/null
      openssl pkey -in "$work/live.pem" -pubout -outform DER -out "$work/live.pub.der"
      # Everything goes straight from here to OpenBao on stdin; nothing is printed or kept.
      KEY_ID="axis-live-${env}" DATA_ID="$(date -u +%Y-%m)" python3 - "$work" <<'PYJSON' | as_root_in kv put -mount=kv "$key" - >/dev/null
import base64, json, os, secrets, sys
work = sys.argv[1]
b64u = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
point = open(f"{work}/live.pub.der", "rb").read()[-65:]   # the uncompressed point: 0x04 | x | y
assert point[0] == 4
jwks = {"keys": [{"kty": "EC", "crv": "P-256", "x": b64u(point[1:33]), "y": b64u(point[33:]),
                  "kid": os.environ["KEY_ID"], "alg": "ES256", "use": "sig"}]}
print(json.dumps({"data_keys": f"{os.environ['DATA_ID']}:{b64u(secrets.token_bytes(32))}",
                  "live_key": open(f"{work}/live.pem").read(), "live_key_id": os.environ["KEY_ID"],
                  "live_jwks": json.dumps(jwks)}))
PYJSON
      rm -rf "$work"; trap - EXIT
      echo "made $key"
    done
    ;;
  realtime)
    for env in prod lab; do
      key="axis/${env}/realtime"
      if kept "$key"; then echo "kept $key"; continue; fi
      printf '{"supabase_admin_password":"%s","db_enc_key":"%s","api_jwt_secret":"%s","secret_key_base":"%s","metrics_jwt_secret":"%s"}' \
        "$(alnum 32)" "$(alnum 16)" "$(alnum 48)" "$(alnum 64)" "$(alnum 48)" | as_root_in kv put -mount=kv "$key" - >/dev/null
      echo "made $key"
    done
    ;;
  langsmith)
    [ $# -eq 2 ] || { echo "usage: $0 langsmith <lab|prod>" >&2; exit 64; }
    env=$2; case "$env" in lab|prod) ;; *) echo "env is lab or prod" >&2; exit 64 ;; esac
    as_root kv get -mount=kv -field=LANGSMITH_API_KEY platform/ops/langsmith </dev/null | tr -d '\n' \
      | as_root_in kv put -mount=kv "axis/${env}/langsmith" LANGSMITH_API_KEY=- >/dev/null
    echo "wrote axis/${env}/langsmith (copied from platform/ops/langsmith)"
    restart "$env" axis-server-langsmith
    ;;
  anthropic)
    [ $# -eq 2 ] || { echo "usage: $0 anthropic prod  (the Anthropic API key on stdin)" >&2; exit 64; }
    env=$2; [ "$env" = prod ] || { echo "only prod writes guides with Claude: lab's run on its agents" >&2; exit 64; }
    [ -t 0 ] && printf 'Anthropic API key (not shown): ' >&2
    IFS= read -rs key || true; [ -t 0 ] && echo >&2
    case "$key" in sk-ant-?*) ;; *) echo "that isn't an Anthropic API key (sk-ant-…)" >&2; exit 64 ;; esac
    printf %s "$key" | as_root_in kv put -mount=kv "axis/${env}/anthropic" AXIS_WRITER_KEY=- >/dev/null
    unset key
    echo "wrote axis/${env}/anthropic"
    restart "$env" axis-server-anthropic
    ;;
  auth0-management)
    [ $# -eq 3 ] || { echo "usage: $0 auth0-management <lab|prod> CLIENT_ID  (the Client Secret on stdin)" >&2; exit 64; }
    env=$2; case "$env" in lab|prod) ;; *) echo "env is lab or prod" >&2; exit 64 ;; esac
    [ -t 0 ] && printf 'Client Secret (not shown): ' >&2
    IFS= read -rs secret || true; [ -t 0 ] && echo >&2
    [ -n "$secret" ] || { echo "no Client Secret given" >&2; exit 64; }
    CLIENT="$3" SECRET="$secret" python3 -c 'import json, os
print(json.dumps({"client_id": os.environ["CLIENT"], "client_secret": os.environ["SECRET"]}))' \
      | as_root_in kv put -mount=kv "axis/${env}/auth0-management" - >/dev/null
    unset secret
    echo "wrote axis/${env}/auth0-management (client $3)"
    restart "$env" axis-server-auth0-management
    ;;
  apple)
    [ $# -eq 6 ] || { echo "usage: $0 apple <lab|prod> TEAM_ID KEY_ID SERVICES_ID AuthKey_KEYID.p8" >&2; exit 64; }
    env=$2; case "$env" in lab|prod) ;; *) echo "env is lab or prod" >&2; exit 64 ;; esac
    grep -q 'BEGIN PRIVATE KEY' "$6" || { echo "$6 isn't a .p8 private key" >&2; exit 64; }
    kept "axis/${env}/auth0-management" || { echo "write axis/${env}/auth0-management first: the server needs both" >&2; exit 64; }
    TEAM="$3" KEY="$4" CLIENT="$5" python3 -c 'import json, os, sys
print(json.dumps({"team_id": os.environ["TEAM"], "key_id": os.environ["KEY"], "client_id": os.environ["CLIENT"],
                  "private_key": sys.stdin.read()}))' < "$6" | as_root_in kv put -mount=kv "axis/${env}/apple" - >/dev/null
    echo "wrote axis/${env}/apple (team $3, key $4, Services ID $5)"
    restart "$env" axis-server-apple
    ;;
  pass)
    [ $# -eq 7 ] || { echo "usage: $0 pass <lab|prod> UNTIL PRICE_CENTS STRIPE_PRICE_ID BUNDLE_ID PASS_PRODUCT" >&2; exit 64; }
    env=$2; case "$env" in lab|prod) ;; *) echo "env is lab or prod" >&2; exit 64 ;; esac
    [ -t 0 ] && printf 'Stripe secret key, or - (not shown): ' >&2
    IFS= read -rs stripe_key || true; [ -t 0 ] && echo >&2
    [ -t 0 ] && printf 'Stripe webhook signing secret, or - (not shown): ' >&2
    IFS= read -rs webhook || true; [ -t 0 ] && echo >&2
    UNTIL="$3" CENTS="$4" PRICE="$5" BUNDLE="$6" PRODUCT="$7" KEY="$stripe_key" HOOK="$webhook" python3 -c 'import json, os
e = lambda k: "" if os.environ[k] in ("", "-") else os.environ[k]
print(json.dumps({"until": e("UNTIL"), "price_cents": e("CENTS"), "stripe_secret_key": e("KEY"),
                  "stripe_price_id": e("PRICE"), "stripe_webhook_secret": e("HOOK"),
                  "app_store_bundle_id": e("BUNDLE"), "app_store_pass_product": e("PRODUCT")}))' \
      | as_root_in kv put -mount=kv "axis/${env}/pass" - >/dev/null
    unset stripe_key webhook
    echo "wrote axis/${env}/pass (until $3; web: price $5; App Store: $6 $7)"
    restart "$env" axis-server-pass
    ;;
  *) echo "usage: $0 [postgres] | $0 auth0 <lab|prod> DOMAIN AUDIENCE CLIENT_ID | $0 backend | $0 realtime | $0 auth0-management <lab|prod> CLIENT_ID | $0 apple <lab|prod> TEAM_ID KEY_ID SERVICES_ID KEY.p8 | $0 pass <lab|prod> UNTIL PRICE_CENTS STRIPE_PRICE_ID BUNDLE_ID PASS_PRODUCT" >&2; exit 64 ;;
esac
