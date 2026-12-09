# Writers of datalake/lake: create and update, never destroy (platform-admin destroys).
path "kv/data/datalake/lake/*"     { capabilities = ["create", "update", "read"] }
path "kv/metadata/datalake/lake/*" { capabilities = ["read", "list"] }
path "kv/metadata/datalake/lake"   { capabilities = ["list"] }
