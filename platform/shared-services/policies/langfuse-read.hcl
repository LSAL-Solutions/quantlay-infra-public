# What the langfuse namespace reads through External Secrets (role langfuse, bootstrap.sh; its SecretStore is
# platform/langfuse/20-secrets.yaml): its own tree under platform/ops, by prefix, and nothing else in platform/ops
# (platform-ops-read would give it every ops secret). Written by platform/langfuse/credentials.sh and, for the Garage key,
# platform/datalake/bootstrap.py:
#   langfuse/app          NEXTAUTH_SECRET, SALT, ENCRYPTION_KEY
#   langfuse/init         the headless org, project, project API keys and the owner's first login (LANGFUSE_INIT_*)
#   langfuse/postgres, langfuse/clickhouse, langfuse/redis   the stores' passwords
#   langfuse/s3           the Garage key for bucket `langfuse`
#   langfuse/agent-harness  a copy of the project's public and secret key, for the agent-harness namespace (that
#                           namespace reads it by exact path: policies/agent-harness-read.hcl)
path "kv/data/platform/ops/langfuse/*" { capabilities = ["read"] }
