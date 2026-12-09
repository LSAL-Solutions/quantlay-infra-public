# Writers of personal/prod: the owner's own sites. No destroy — history stays.
path "kv/data/personal/prod/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/personal/prod/*"   { capabilities = ["update"] }
path "kv/undelete/personal/prod/*" { capabilities = ["update"] }
path "kv/metadata/personal/prod/*" { capabilities = ["read", "list"] }
path "kv/metadata/personal/prod"   { capabilities = ["list"] }
