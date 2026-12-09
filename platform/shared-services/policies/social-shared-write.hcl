# Writers of social/shared: the team's humans and release automation. No destroy — history stays.
path "kv/data/social/shared/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/social/shared/*"   { capabilities = ["update"] }
path "kv/undelete/social/shared/*" { capabilities = ["update"] }
path "kv/metadata/social/shared/*" { capabilities = ["read", "list"] }
path "kv/metadata/social/shared"   { capabilities = ["list"] }
