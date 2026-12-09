# Readers of models/shared: the namespace's workloads (through External Secrets) and group members.
path "kv/data/models/shared/*"     { capabilities = ["read"] }
path "kv/metadata/models/shared/*" { capabilities = ["read", "list"] }
path "kv/metadata/models/shared"   { capabilities = ["list"] }
