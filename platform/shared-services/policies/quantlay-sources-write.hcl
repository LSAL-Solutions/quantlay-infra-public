# Writers of quantlay/sources: the team's humans and release automation. No destroy — history stays.
path "kv/data/quantlay/sources/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/quantlay/sources/*"   { capabilities = ["update"] }
path "kv/undelete/quantlay/sources/*" { capabilities = ["update"] }
path "kv/metadata/quantlay/sources/*" { capabilities = ["read", "list"] }
path "kv/metadata/quantlay/sources"   { capabilities = ["list"] }
