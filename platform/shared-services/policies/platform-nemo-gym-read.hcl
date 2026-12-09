# Readers of platform/nemo-gym (the training runs through External Secrets): the data lake key and whatever
# a run needs later (an HF token for a gated base, a tracking key).
path "kv/data/platform/nemo-gym/*"     { capabilities = ["read"] }
path "kv/metadata/platform/nemo-gym/*" { capabilities = ["read", "list"] }
path "kv/metadata/platform/nemo-gym"   { capabilities = ["list"] }
