# Readers of datalake/sources: credentials of the outside sources the pollers read (the odds API key).
path "kv/data/datalake/sources/*"     { capabilities = ["read"] }
path "kv/metadata/datalake/sources/*" { capabilities = ["read", "list"] }
path "kv/metadata/datalake/sources"   { capabilities = ["list"] }

# Completion-driven reference publication uses only these two writer passwords.
# No wildcard over report credentials, administrator key or model selection.
path "kv/data/quantlay/lab/site-reference-writer"  { capabilities = ["read"] }
path "kv/data/quantlay/prod/site-reference-writer" { capabilities = ["read"] }
