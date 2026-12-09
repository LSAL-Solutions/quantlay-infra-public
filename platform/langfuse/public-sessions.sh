#!/usr/bin/env bash
# A public eval run's session opens for anyone with its link (owner 2026-12-08: "limit what they read by session id", then
# "yes and set flag"). agent-harness's langfuse_push.py --public puts every question of a dev eval run in one Langfuse
# session, eval-<split>-<dataset>-<version>-<arm>-<revision>-<utc stamp>; its page lists the run's questions, answers and
# scores, each opening its public trace. Langfuse 4.94 makes a session public only from its UI ("Make public", the tRPC
# sessions.publish mutation, a signed-in member's): no public API and no span attribute. This script sets the same flag,
# trace_sessions.public in Langfuse's Postgres, for the sessions named, and nothing else:
#
#   - only ids of the form eval-<letters, digits, . _ ->: what langfuse_push.py makes. A visitor's conversation is a
#     session too (its thread id, a UUID), and stays private: this script cannot name one.
#   - never eval-heldout-*: a held-out run is never public (langfuse_push.py refuses --public and has no session for it).
#   - only in project agent-harness.
#
# A session's page is let past Cloudflare Access by public-traces.sh (/project/agent-harness/sessions/*). Langfuse answers
# an anonymous read of a session only when it is public ("User is not a member of this project and this session is not
# public", 401, otherwise).
#
#   platform/langfuse/public-sessions.sh eval-dev-ask-grounding-1-haiku-e284d1185880-20261208T161940Z [more ids]
#   platform/langfuse/public-sessions.sh --remove eval-dev-...      # private again (the row stays, public = false)
#   platform/langfuse/public-sessions.sh --list                     # the public sessions of the project
#
# Needs kubectl exec on langfuse-postgresql-0 (namespace langfuse). Each run sets exactly what it names; rerunning is a no-op.
set -euo pipefail
PROJECT=agent-harness
MODE=publish
case "${1:-}" in
  --remove) MODE=remove; shift ;;
  --list) MODE=list; shift ;;
  -*|"") [ "${1:-}" = "" ] || { echo "unknown option $1" >&2; exit 2; } ;;
esac
[ "$MODE" = list ] || [ $# -gt 0 ] || { echo "name at least one eval- session id" >&2; exit 2; }
for id in "$@"; do
  [[ "$id" =~ ^eval-[A-Za-z0-9._-]+$ ]] || { echo "refused: $id is not an eval- session id" >&2; exit 2; }
  [[ "$id" != eval-heldout-* ]] || { echo "refused: $id is a held-out run's, never public" >&2; exit 2; }
done

psql() {
  kubectl -n langfuse exec -i langfuse-postgresql-0 -c postgresql -- \
    sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -q -v ON_ERROR_STOP=1 -U postgres -d "$POSTGRES_DB" "$@"' psql "$@"
}

if [ "$MODE" = list ]; then
  psql -At -v project="$PROJECT" <<'SQL'
SELECT id, updated_at FROM trace_sessions WHERE project_id = :'project' AND public ORDER BY id;
SQL
  exit 0
fi

flag=true
[ "$MODE" = remove ] && flag=false
for id in "$@"; do
  # an upsert: the row may not exist yet (Langfuse writes one when a session is first opened or bookmarked in its UI)
  psql -At -v project="$PROJECT" -v id="$id" -v flag="$flag" <<'SQL'
INSERT INTO trace_sessions (id, project_id, public) VALUES (:'id', :'project', :flag)
ON CONFLICT (id, project_id) DO UPDATE SET public = EXCLUDED.public, updated_at = CURRENT_TIMESTAMP
RETURNING id || ' public=' || public;
SQL
done
