# Readers of personal/prod: the personal namespace's workloads (through External Secrets) and group members.
path "kv/data/personal/prod/*"     { capabilities = ["read"] }
path "kv/metadata/personal/prod/*" { capabilities = ["read", "list"] }
path "kv/metadata/personal/prod"   { capabilities = ["list"] }
