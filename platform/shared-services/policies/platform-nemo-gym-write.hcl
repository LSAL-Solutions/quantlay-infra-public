# Writers of platform/nemo-gym: create and update, never destroy (platform-admin destroys).
path "kv/data/platform/nemo-gym/*"     { capabilities = ["create", "update", "read"] }
path "kv/metadata/platform/nemo-gym/*" { capabilities = ["read", "list"] }
path "kv/metadata/platform/nemo-gym"   { capabilities = ["list"] }
