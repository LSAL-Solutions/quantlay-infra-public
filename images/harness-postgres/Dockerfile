# The harness's Postgres with pgvector, so its LangGraph store can search by meaning (agent-harness's VectorBackend:
# PostgresStore with an index embeds each passage into a vector column and searches it with pgvector).
#
# The same postgres:17 the ml and axis-learning namespaces run (platform/ml/IMAGES.md), plus the PostgreSQL
# project's own pgvector package from apt.postgresql.org, which the official image already lists as a source. A
# 17.x image on the existing data directory: no dump or upgrade. The harness runs `CREATE EXTENSION vector` itself
# (PostgresStore.setup() with an index), so nothing is initialised here.
#
# CI builds it (.github/workflows/images.yml) on any pull request that changes it, pushing
# registry.local:5000/harness-postgres:<commit>; pin the digest from the job summary in
# platform/agent-harness/kustomization.yaml.
FROM registry.local:5000/postgres:17@sha256:40e09a2a64b9404310c27e6aed00fab58960f385279baa46d6fb575d3660914a
RUN apt-get update \
 && apt-get install -y --no-install-recommends "postgresql-${PG_MAJOR}-pgvector" \
 && rm -rf /var/lib/apt/lists/* \
 && test -f "/usr/share/postgresql/${PG_MAJOR}/extension/vector.control" \
 && dpkg-query -W "postgresql-${PG_MAJOR}-pgvector"
