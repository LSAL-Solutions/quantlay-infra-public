# Writers of models/shared: the team's humans and release automation. No destroy — history stays.
path "kv/data/models/shared/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/models/shared/*"   { capabilities = ["update"] }
path "kv/undelete/models/shared/*" { capabilities = ["update"] }
path "kv/metadata/models/shared/*" { capabilities = ["read", "list"] }
path "kv/metadata/models/shared"   { capabilities = ["list"] }
