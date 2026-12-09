# Readers of axis/lab: the namespace's workloads (through External Secrets) and group members.
path "kv/data/axis/lab/*"     { capabilities = ["read"] }
path "kv/metadata/axis/lab/*" { capabilities = ["read", "list"] }
path "kv/metadata/axis/lab"   { capabilities = ["list"] }
