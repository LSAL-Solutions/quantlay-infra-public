#!/usr/bin/env bash
# The backend's secrets in OpenBao, the source of truth: base/secrets.yaml projects them into each env's namespace.
# Made or copied once and kept, never shown:
#
#   kv/quantlay/<env>/backend-db       POSTGRES_PASSWORD, AUTHENTICATOR_PASSWORD, SUPABASE_ADMIN_PASSWORD,
#                                      REALTIME_API_JWT_SECRET, REALTIME_SECRET_KEY_BASE, REALTIME_DB_ENC_KEY (16),
#                                      REALTIME_METRICS_JWT_SECRET, and <ROLE>_PASSWORD for each worker login
#                                      (random)
#   kv/quantlay/<env>/backend-account  SESSION_KEY, AUTH0_*, STRIPE_KEY, STRIPE_PRICE_ID, STRIPE_WEBHOOK_SECRET,
#                                      PASS_*, FREE_*, AGENT_SERVER_KEY (copied: ~/.env/{session,auth0,stripe,pass}.env
#                                      as the sunset session service had them; the Desk's key from kv/quantlay/lab/harness)
#   (the odds key is the pipeline's alone: kv/datalake/sources/odds-api, platform/ml/26-pipeline-secrets.yaml)
#
#   kv/quantlay/<env>/nats-live-writer url, user, password (copied: the live lane's NATS login,
#                                      kv/platform/ml/nats-live-writer-<env>, which the old live sync used)
#
#   kv/quantlay/<env>/reports-writer   password: the agent server's report_writer login (random; made by the retired
#                                      reports datastore's script where it ran, and kept)
#   kv/quantlay/<env>/tensorlens-writer  password: the engine's tensorlens_engine login (likewise)
#   kv/quantlay/<env>/pipeline-writer  REFERENCE_WORKER_PASSWORD, ODDS_WORKER_PASSWORD: the producer pipeline's runs
#                                      (platform/ml/26-pipeline-secrets.yaml) log in as those two roles; copies of
#                                      backend-db's, so the ml workspace never reads the superuser's
#   kv/quantlay/<env>/hypervolume-writer  password: hypervolume_engine's login (the __v1 engine's runs in ml hold it
#                                      too, platform/ml/24-hypervolume-backend-secrets.yaml) (random)
# Idempotent: an existing entry is never replaced. Runs where the owner runs the other credential scripts (sudo k3s
# kubectl, ~/.env/openbao-init.json).
set -euo pipefail
INIT=$HOME/.env/openbao-init.json
K() { sudo -n k3s kubectl "$@"; }
j() { python3 -c "import json; d=json.load(open('$INIT')); print($1)"; }
as_root() { j "d['root_token']" | K -n shared-services exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
as_root_in() { { j "d['root_token']"; cat; } | K -n shared-services exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"' -- "$@"; }
made() { as_root kv get -mount=kv -field="$2" "$1" </dev/null >/dev/null 2>&1; }
field() { as_root kv get -mount=kv -field="$2" "$1" </dev/null; }

# letters and digits only: every value goes into a connection URL unescaped
values() {
  python3 -c '
import json, secrets, string, sys
alnum = string.ascii_letters + string.digits
make = lambda n: "".join(secrets.choice(alnum) for _ in range(n))
print(json.dumps({name: make(int(size)) for name, size in (pair.split(":") for pair in sys.argv[1:])}))' "$@"
}

# The named files' KEY=value lines (and extra pairs from stdin's JSON) as one JSON object; renamed keys as asked.
from_env_files() {
  python3 -c '
import json, pathlib, sys
out = {}
for name in sys.argv[1:]:
    for line in (pathlib.Path.home() / ".env" / name).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip().strip("\"").strip("'"'"'")
extra = json.loads(sys.stdin.read() or "{}")
renames = {"dev_secret_key": "STRIPE_KEY", "API_KEY": "ODDS_API_KEY"}
out = {renames.get(k, k): v for k, v in out.items() if k not in ("dev_publishable_key", "AUTH0_M2M_ID", "AUTH0_M2M_SECRET")}
out.update(extra)
print(json.dumps(out))' "$@"
}

desk_key=$(field quantlay/lab/harness HARNESS_GATEWAY_KEY)
for env in lab prod; do
  key="quantlay/${env}/backend-db"
  if made "$key" POSTGRES_PASSWORD; then
    echo "kept $key"
  else
    values POSTGRES_PASSWORD:32 AUTHENTICATOR_PASSWORD:32 SUPABASE_ADMIN_PASSWORD:32 REALTIME_API_JWT_SECRET:48 \
           REALTIME_SECRET_KEY_BASE:64 REALTIME_DB_ENC_KEY:16 REALTIME_METRICS_JWT_SECRET:48 \
           REFERENCE_WORKER_PASSWORD:32 LIVE_WORKER_PASSWORD:32 ODDS_WORKER_PASSWORD:32 FORECAST_WORKER_PASSWORD:32 \
           INSIGHT_WRITER_PASSWORD:32 OUTCOME_WORKER_PASSWORD:32 CONTEXT_WORKER_PASSWORD:32 \
           ACCOUNT_SERVICE_PASSWORD:32 TICKET_READER_PASSWORD:32 |
      as_root_in kv put -mount=kv "$key" - >/dev/null
    echo "made $key"
  fi
  key="quantlay/${env}/backend-account"
  if made "$key" SESSION_KEY; then
    echo "kept $key"
  else
    printf '{"AGENT_SERVER_KEY": "%s"}' "$desk_key" | from_env_files session.env auth0.env stripe.env pass.env |
      as_root_in kv put -mount=kv "$key" - >/dev/null
    echo "made $key"
  fi
  key="quantlay/${env}/nats-live-writer"
  if made "$key" password; then
    echo "kept $key"
  else
    printf '{"url": "%s", "user": "%s", "password": "%s"}' \
      "$(field platform/ml/nats-live-writer-${env} url)" "$(field platform/ml/nats-live-writer-${env} user)" \
      "$(field platform/ml/nats-live-writer-${env} password)" | as_root_in kv put -mount=kv "$key" - >/dev/null
    echo "made $key"
  fi
  key="quantlay/${env}/pipeline-writer"      # the producer pipeline's two logins, copied from backend-db apart from its superuser's
  if made "$key" REFERENCE_WORKER_PASSWORD; then
    echo "kept $key"
  else
    printf '{"REFERENCE_WORKER_PASSWORD": "%s", "ODDS_WORKER_PASSWORD": "%s"}' \
      "$(field quantlay/${env}/backend-db REFERENCE_WORKER_PASSWORD)" "$(field quantlay/${env}/backend-db ODDS_WORKER_PASSWORD)" |
      as_root_in kv put -mount=kv "$key" - >/dev/null
    echo "made $key"
  fi
  key="quantlay/${env}/hypervolume-writer"
  if made "$key" password; then
    echo "kept $key"
  else
    values password:32 | as_root_in kv put -mount=kv "$key" - >/dev/null
    echo "made $key"
  fi
  for key in "quantlay/${env}/reports-writer" "quantlay/${env}/tensorlens-writer"; do
    if made "$key" password; then
      echo "kept $key"
    else
      values password:32 | as_root_in kv put -mount=kv "$key" - >/dev/null
      echo "made $key"
    fi
  done
done
