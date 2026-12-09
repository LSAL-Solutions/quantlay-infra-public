# Writers of axis/prod: the family's grown-ups who run the app and release automation. No destroy — history stays.
path "kv/data/axis/prod/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/axis/prod/*"   { capabilities = ["update"] }
path "kv/undelete/axis/prod/*" { capabilities = ["update"] }
path "kv/metadata/axis/prod/*" { capabilities = ["read", "list"] }
path "kv/metadata/axis/prod"   { capabilities = ["list"] }
