# Readers of quantlay/lab: the namespace's workloads (through External Secrets) and group members.
path "kv/data/quantlay/lab/*"     { capabilities = ["read"] }
path "kv/metadata/quantlay/lab/*" { capabilities = ["read", "list"] }
path "kv/metadata/quantlay/lab"   { capabilities = ["list"] }
# The lab research tenant's agent-server key (generated in agent-harness, 14-agent-keys.yaml), read only: the retired
# data service's completion outbox posted ready events with it (the backend's research worker asks the team now), and
# the Desk's research tool asks the research team with it (apps/quantlay-agent overlays/lab desk-research).
path "kv/data/platform/ops/agent-keys/quantlay-research-lab" { capabilities = ["read"] }
