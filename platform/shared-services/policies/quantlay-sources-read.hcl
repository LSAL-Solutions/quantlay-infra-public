# Readers of quantlay/sources: the namespace's workloads (through External Secrets) and group members.
path "kv/data/quantlay/sources/*"     { capabilities = ["read"] }
path "kv/metadata/quantlay/sources/*" { capabilities = ["read", "list"] }
path "kv/metadata/quantlay/sources"   { capabilities = ["list"] }
