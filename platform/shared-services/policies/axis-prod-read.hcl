# Readers of axis/prod: the namespace's workloads (through External Secrets) and group members.
path "kv/data/axis/prod/*"     { capabilities = ["read"] }
path "kv/metadata/axis/prod/*" { capabilities = ["read", "list"] }
path "kv/metadata/axis/prod"   { capabilities = ["list"] }
