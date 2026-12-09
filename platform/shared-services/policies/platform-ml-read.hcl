# Readers of platform/ml (the ML workspace's workloads through External Secrets): Dagster's database
# password and whatever the workspace needs later.
path "kv/data/platform/ml/*"     { capabilities = ["read"] }
path "kv/metadata/platform/ml/*" { capabilities = ["read", "list"] }
path "kv/metadata/platform/ml"   { capabilities = ["list"] }
# The research tenants' agent-server keys (generated in agent-harness, 14-agent-keys.yaml): the live sync posts a game
# checkpoint's ready event with its env's (apps/quantlay-live).
path "kv/data/platform/ops/agent-keys/quantlay-research-lab"  { capabilities = ["read"] }
path "kv/data/platform/ops/agent-keys/quantlay-research-prod" { capabilities = ["read"] }
# Completed TensorLens output publishers only; independent restricted DB logins.
path "kv/data/quantlay/lab/tensorlens-writer"  { capabilities = ["read"] }
path "kv/data/quantlay/prod/tensorlens-writer" { capabilities = ["read"] }
# The hypervolume engine's publish runs (quantmodel src/__v1 via src/engines; platform/ml/24-hypervolume-backend-secrets.yaml).
path "kv/data/quantlay/lab/hypervolume-writer"  { capabilities = ["read"] }
path "kv/data/quantlay/prod/hypervolume-writer" { capabilities = ["read"] }
# The producer pipeline's runs (platform/ml/26-pipeline-secrets.yaml): each env's two worker logins, copied apart from the
# backend-db entry by apps/quantlay-backend/credentials.sh, and the books' key (the owner's, one for both envs).
path "kv/data/quantlay/lab/pipeline-writer"  { capabilities = ["read"] }
path "kv/data/quantlay/prod/pipeline-writer" { capabilities = ["read"] }
path "kv/data/datalake/sources/odds-api"     { capabilities = ["read"] }
