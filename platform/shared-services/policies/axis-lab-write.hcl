# Writers of axis/lab: the family's grown-ups who run the app and release automation. No destroy — history stays.
path "kv/data/axis/lab/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/delete/axis/lab/*"   { capabilities = ["update"] }
path "kv/undelete/axis/lab/*" { capabilities = ["update"] }
path "kv/metadata/axis/lab/*" { capabilities = ["read", "list"] }
path "kv/metadata/axis/lab"   { capabilities = ["list"] }
