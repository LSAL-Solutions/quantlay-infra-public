# The agent server's caller keys (platform/agent-harness/14-agent-keys.yaml): External Secrets generates each key in
# agent-harness and a PushSecret stores it here, at kv/platform/ops/agent-keys/<caller>. Create and read under that
# prefix only (the push checks for an existing key first: IfNotExists); no list, no delete. Role
# agent-harness-agent-keys (bootstrap.sh) binds it to the agent-keys-writer ServiceAccount in agent-harness.
path "kv/data/platform/ops/agent-keys/*"     { capabilities = ["create", "read", "update", "patch"] }
path "kv/metadata/platform/ops/agent-keys/*" { capabilities = ["create", "read", "update", "patch"] }
