# Readers of platform/ops: the namespace's workloads (through External Secrets) and group members.
path "kv/data/platform/ops/*"     { capabilities = ["read"] }
path "kv/metadata/platform/ops/*" { capabilities = ["read", "list"] }
path "kv/metadata/platform/ops"   { capabilities = ["list"] }
