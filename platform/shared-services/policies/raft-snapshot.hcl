# The backup CronJob (ServiceAccount openbao-snapshot, role openbao-snapshot): Raft snapshots only.
# Nothing under kv/ — a snapshot is an encrypted copy of the whole store, readable only with the
# unseal keys, so this policy holds no plaintext secret.
path "sys/storage/raft/snapshot" {
  capabilities = ["read"]
}
