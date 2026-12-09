# Writers of platform/ml: create and update, never destroy (platform-admin destroys).
path "kv/data/platform/ml/*"     { capabilities = ["create", "update", "read"] }
path "kv/metadata/platform/ml/*" { capabilities = ["read", "list"] }
path "kv/metadata/platform/ml"   { capabilities = ["list"] }
