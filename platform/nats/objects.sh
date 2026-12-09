#!/usr/bin/env bash
# The JetStream objects each environment's live tracking uses, created as that account's writer so
# they belong to the account: KV ql-<env>-live (history 10, R3) and stream ql-<env>-live-events on
# ql.<env>.live.> (file, R3, 7 days). Idempotent. Passwords come from OpenBao on stdin, never argv.
set -euo pipefail
INIT=$HOME/.env/openbao-init.json
B() { sudo -n k3s kubectl -n shared-services "$@"; }
N() { sudo -n k3s kubectl -n infra "$@"; }
j() { python3 -c "import json; d=json.load(open('$INIT')); print($1)"; }
pw() { j "d['root_token']" | B exec -i openbao-0 -- sh -c 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao kv get -mount=kv -field=password "$1"' -- "platform/ops/nats/$1"; }
as_user() { # as_user ACCOUNT-user <nats args…>: password on stdin into the nats-box shell
  local key=$1; shift
  pw "$key" | N exec -i deploy/nats-box -- sh -c 'read -r PW; user=$1; shift; exec nats --server nats://nats.infra.svc.cluster.local:4222 --user "$user" --password "$PW" "$@"' -- "${key,,}" "$@"
}
for env in prod lab; do
  key="$( [ $env = prod ] && echo PROD || echo LAB )-live-writer"
  if as_user "$key" kv info "ql-$env-live" >/dev/null 2>&1; then echo "kv ql-$env-live exists"; else
    as_user "$key" kv add "ql-$env-live" --history 10 --replicas 3 --storage file --description "live game state ($env)" >/dev/null && echo "kv ql-$env-live created"; fi
  if as_user "$key" stream info "ql-$env-live-events" >/dev/null 2>&1; then echo "stream ql-$env-live-events exists"; else
    as_user "$key" stream add "ql-$env-live-events" --subjects "ql.$env.live.>" --storage file --replicas 3 --retention limits --max-age 7d --defaults >/dev/null && echo "stream ql-$env-live-events created"; fi
done
as_user PROD-data stream ls 2>/dev/null | tail -n +1 | head -8
