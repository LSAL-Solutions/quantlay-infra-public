# MCP servers beside the harness

The harness's agents get MCP servers as tools through `HARNESS_MCP` (`10-platform.yaml`; agent-harness
`src/agent_harness/tools/mcp.py`). Owner's decision, 2026-10-07: the servers run in this namespace, beside the
harness, at their latest releases.

| Record | Where | Version | Manifest |
|---|---|---|---|
| `playwright` | `playwright-mcp:8931` | @playwright/mcp 0.0.83 (image built here) | `20-mcp-browsers.yaml` |
| `chrome-devtools` | `chrome-devtools-mcp:8000` | chrome-devtools-mcp 1.10.1 behind supergateway 4.1.0 (built here) | `20-mcp-browsers.yaml` |
| `searxng` | `searxng-mcp:3000`, SearXNG at `searxng:8080` | mcp-searxng 2.5.1, SearXNG 2026.10.7-6671d89be | `40-mcp-search.yaml` |
| `tavily` | `https://mcp.tavily.com/mcp/` | hosted | key `TAVILY_API_KEY` (`web-credentials`) |
| `kubernetes` | `kubernetes-mcp:8080` | kubernetes-mcp-server 0.0.67, read-only | `41-mcp-cluster.yaml` |
| `flux` | `flux-mcp:8080` | flux-operator-mcp 0.61.0, read-only | `41-mcp-cluster.yaml` |
| `prometheus` | `prometheus-mcp:8080` | prometheus-mcp-server 1.6.2 | `41-mcp-cluster.yaml` |
| `dbhub` | `dbhub-mcp:8080` | DBHub 1.4.0, read-only | `42-mcp-dbhub.yaml` |
| `github` | `github-mcp:8000` | github-mcp-server 1.14.0 behind supergateway 4.1.0 (built here), read-only | `43-mcp-github.yaml` |
| `cloudflare` | `https://mcp.cloudflare.com/mcp` | hosted (Code Mode) | key `CLOUDFLARE_API_TOKEN` (`15-openbao.yaml`) |
| `langchain-docs` | `https://docs.langchain.com/mcp` | hosted | none |

Each manifest's header says why it is built that way. Only the agent server reaches the servers. The browsers and
SearXNG reach the public internet and never the estate's ranges.

## Before the first start (owner, in order)

The three images built here (`images/playwright-mcp`, `chrome-devtools-mcp`, `github-mcp`) are pinned in
`kustomization.yaml` from the images job's run on the pull request. A later change to one of them is pinned the same
way, from that pull request's images job.

1. **Give the namespace its OpenBao role.** Run `platform/shared-services/bootstrap.sh`. It writes policy
   `agent-harness-read` (two `platform/ops` paths) and role `agent-harness`.
2. **Put the Cloudflare token in OpenBao.** The ops service's token is a Secret in quantlay-ops, and nothing in this
   repo projects it from OpenBao:
   ```sh
   kubectl -n quantlay-ops get secret cloudflare-token -o jsonpath='{.data.CLOUDFLARE_API_TOKEN}' | base64 -d \
     | bao kv put -mount=kv platform/ops/cloudflare-token CLOUDFLARE_API_TOKEN=-
   ```
   Until then the `cloudflare` record gives no tools, and everything else loads.
3. **Grant the GitHub App read access.** In the quantlay-ci App's settings, add Repository permissions Contents,
   Issues and Pull requests: Read-only, then accept them on the installation. Without them most GitHub tools
   answer 403.
4. **Merge.** Flux starts the servers; the agent server reads `HARNESS_MCP` when it starts (bump its
   `quantlay.world/config-revision` with a change there).
5. **Delete what Flux leaves.** The `platform` Kustomization doesn't prune, so the old browser and its state stay
   until they are deleted:
   ```sh
   kubectl -n agent-harness delete deployment/browser service/browser networkpolicy/browser pvc/browser-state
   kubectl -n agent-harness delete secret browser-accounts web-bot-auth --ignore-not-found
   ```

## Check

```sh
kubectl -n agent-harness get pods -l app.kubernetes.io/component=mcp-server   # eight Running (and searxng)
kubectl -n agent-harness get externalsecret                                    # cloudflare-token, github-mcp-app: SecretSynced
kubectl -n agent-harness exec deploy/agent-server -- python -c '
import asyncio
from agent_harness.tools import McpServer, load_mcp_tools
found = asyncio.run(load_mcp_tools(McpServer.from_env()))
print(len(found.tools), "tools;", found.errors or "every server loaded")'
```

## Known limits

- **One MCP session per tool call.** The harness opens a session for each call, and each session here gets a fresh
  browser. Navigating in one call and clicking in the next doesn't work until the harness keeps a session for an
  agent's run. Single-call reads such as `browser_navigate`, which returns the page's snapshot, work today.
- **DBHub logs in as the database's owner.** Postgres enforces the read-only transactions. A role with
  `pg_read_all_data` only, made by the harness's bootstrap, should replace this login.
- **The Cloudflare token can write.** It is the ops token (Tunnel, Access and DNS edit). `execute` is classed
  `mutate`. A read-only token in its place would make the server read-only.
