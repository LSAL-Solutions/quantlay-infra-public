# Writers of quantlay/prod: the team's humans and release automation. No destroy — history stays.
path "kv/data/quantlay/prod/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/quantlay/prod/*"   { capabilities = ["update"] }
path "kv/undelete/quantlay/prod/*" { capabilities = ["update"] }
path "kv/metadata/quantlay/prod/*" { capabilities = ["read", "list"] }
path "kv/metadata/quantlay/prod"   { capabilities = ["list"] }
