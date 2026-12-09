# Readers of quantlay/prod: the namespace's workloads (through External Secrets) and group members.
path "kv/data/quantlay/prod/*"     { capabilities = ["read"] }
path "kv/metadata/quantlay/prod/*" { capabilities = ["read", "list"] }
path "kv/metadata/quantlay/prod"   { capabilities = ["list"] }
# The prod research tenant's agent-server key (generated in agent-harness, 14-agent-keys.yaml): the retired data
# service's completion outbox posted ready events with it (the backend's research worker asks the team now).
path "kv/data/platform/ops/agent-keys/quantlay-research-prod" { capabilities = ["read"] }
