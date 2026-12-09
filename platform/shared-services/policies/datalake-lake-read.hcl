# Readers of datalake/lake: the lake's own secrets (Garage RPC secret, admin token, S3 keys of the lake's workloads).
path "kv/data/datalake/lake/*"     { capabilities = ["read"] }
path "kv/metadata/datalake/lake/*" { capabilities = ["read", "list"] }
path "kv/metadata/datalake/lake"   { capabilities = ["list"] }
