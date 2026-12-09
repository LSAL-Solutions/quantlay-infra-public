# Platform admins (the owner): everything in the secrets tree, auth and policy administration.
path "kv/*"                      { capabilities = ["create", "read", "update", "delete", "list", "patch"] }
path "sys/policies/acl/*"        { capabilities = ["create", "read", "update", "delete", "list"] }
path "sys/policies/acl"          { capabilities = ["list"] }
path "auth/*"                    { capabilities = ["create", "read", "update", "delete", "list", "sudo"] }
path "sys/auth/*"                { capabilities = ["create", "read", "update", "delete", "sudo"] }
path "sys/auth"                  { capabilities = ["read", "list"] }
path "sys/mounts/*"              { capabilities = ["create", "read", "update", "delete", "list"] }
path "sys/mounts"                { capabilities = ["read", "list"] }
path "identity/*"                { capabilities = ["create", "read", "update", "delete", "list"] }
path "sys/audit"                 { capabilities = ["read", "list"] }
path "sys/audit/*"               { capabilities = ["create", "read", "update", "delete", "sudo"] }
path "sys/health"                { capabilities = ["read"] }
path "sys/leases/*"              { capabilities = ["read", "update", "list", "sudo"] }
