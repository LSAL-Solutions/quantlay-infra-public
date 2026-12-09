# What the agent-harness namespace reads through External Secrets (role agent-harness, bootstrap.sh; its SecretStore
# is platform/agent-harness/15-openbao.yaml), by exact path. No list, and nothing else in any tree (platform-ops-read
# would give it every ops secret).
#   arc-github-app          the ARC GitHub App, for github-mcp (platform/agent-harness/43-mcp-github.yaml)
#   cloudflare-token        the ops Cloudflare token, for the agents' Cloudflare MCP server
#   live-resume, harness    the platform keys the agent server accepts (the résumé's, the Desk's in lab): only their
#                           SHA-256 reaches the namespace (12-agent-server.yaml, agent-server-keys)
#   estate-console-access   the console's Cloudflare Access team and audience, so the agent server names people by
#                           Access's signed assertion
path "kv/data/platform/ops/arc-github-app"        { capabilities = ["read"] }
path "kv/data/platform/ops/cloudflare-token"      { capabilities = ["read"] }
path "kv/data/personal/prod/live-resume"          { capabilities = ["read"] }
path "kv/data/quantlay/lab/harness"               { capabilities = ["read"] }
path "kv/data/platform/ops/estate-console-access" { capabilities = ["read"] }
#   nats/HARNESS-agent-server  the agent server's NATS user (events)
#   github-webhook             the GitHub App's webhook secret (POST /webhooks/github checks it)
path "kv/data/platform/ops/nats/HARNESS-agent-server" { capabilities = ["read"] }
path "kv/data/platform/ops/github-webhook"            { capabilities = ["read"] }
#   langsmith                  the LangSmith API key the agent server traces runs with (12-agent-server.yaml,
#                              agent-server-langsmith)
path "kv/data/platform/ops/langsmith"                 { capabilities = ["read"] }
#   axis/prod/anthropic        the owner's Anthropic API key (Axis's prod writer keeps it there), which the frontier model
#                              (Claude Haiku 5.5) calls with for the public sites' agents (12-agent-server.yaml,
#                              agent-server-anthropic). Only this path of axis/, nothing else of Axis's.
path "kv/data/axis/prod/anthropic"                    { capabilities = ["read"] }
#   harness-corpus             the tuning corpus's platform keys (12-agent-server.yaml, agent-server-keys: only their
#                              SHA-256 reaches the namespace)
path "kv/data/platform/ops/harness-corpus"            { capabilities = ["read"] }
#   agent-keys/<caller>        the callers' platform keys, generated in the namespace (14-agent-keys.yaml); only their
#                              SHA-256 reaches the agent server (agent-server-keys)
path "kv/data/platform/ops/agent-keys/*"              { capabilities = ["read"] }
#   quantlay/<env>/reports-writer  report_writer's password for each env's backend database: the agent server publishes
#                                  the research team's reports with it (12-agent-server.yaml, agent-server-publish;
#                                  apps/quantlay-backend). Only the writer's: the backend's other secrets are
#                                  quantlay/<env>/backend-*, which this namespace doesn't read.
path "kv/data/quantlay/lab/reports-writer"            { capabilities = ["read"] }
path "kv/data/quantlay/prod/reports-writer"           { capabilities = ["read"] }
#   langfuse/agent-harness     the Langfuse project's public and secret key (LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY) the
#                              agent server sends traces and reads datasets with (platform/langfuse/25-agent-harness-keys.yaml,
#                              ExternalSecret agent-server-langfuse); a copy made by platform/langfuse/credentials.sh, apart from the
#                              owner's Langfuse login and the stores' passwords, which this namespace never reads
path "kv/data/platform/ops/langfuse/agent-harness"    { capabilities = ["read"] }
