# Writers of datalake/sources: create and update, never destroy (platform-admin destroys).
path "kv/data/datalake/sources/*"     { capabilities = ["create", "update", "read"] }
path "kv/metadata/datalake/sources/*" { capabilities = ["read", "list"] }
path "kv/metadata/datalake/sources"   { capabilities = ["list"] }
