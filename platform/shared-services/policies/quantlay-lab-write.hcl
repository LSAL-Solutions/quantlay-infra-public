# Writers of quantlay/lab: the team's humans and release automation. No destroy — history stays.
path "kv/data/quantlay/lab/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/quantlay/lab/*"   { capabilities = ["update"] }
path "kv/undelete/quantlay/lab/*" { capabilities = ["update"] }
path "kv/metadata/quantlay/lab/*" { capabilities = ["read", "list"] }
path "kv/metadata/quantlay/lab"   { capabilities = ["list"] }
