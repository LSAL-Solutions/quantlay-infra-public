# Writers of platform/ops: the team's humans and release automation. No destroy — history stays.
path "kv/data/platform/ops/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/platform/ops/*"   { capabilities = ["update"] }
path "kv/undelete/platform/ops/*" { capabilities = ["update"] }
path "kv/metadata/platform/ops/*" { capabilities = ["read", "list"] }
path "kv/metadata/platform/ops"   { capabilities = ["list"] }
