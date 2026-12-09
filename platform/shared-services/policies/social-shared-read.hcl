# Readers of social/shared: the namespace's workloads (through External Secrets) and group members.
path "kv/data/social/shared/*"     { capabilities = ["read"] }
path "kv/metadata/social/shared/*" { capabilities = ["read", "list"] }
path "kv/metadata/social/shared"   { capabilities = ["list"] }
