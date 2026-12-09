# langfuse images (checked 2026-12-07; chart langfuse/langfuse-k8s 2.3.3, Langfuse 4.94.0)

Public images are pinned by the **multi-arch index digest of their tag** (`tag@digest`: the chart has no digest field, so
the digest rides in the tag value, as in `ml/40-dagster.yaml`), pulled from Docker Hub as the agent-harness's MCP images
are: nothing to mirror by hand. Each index lists a `linux/arm64` manifest, read from the registry the day the pin was made
(the Sparks are arm64). Postgres is the cluster's own mirror, already running ml, axis-learning and agent-harness.

| Image | Tag | Pin (index digest) | arm64 manifest | Used by |
|---|---|---|---|---|
| `docker.io/langfuse/langfuse` | 4.94.0 | `sha256:6a08d0f90e11e05149197117602735d9aaa98c30eeeb445bc1844538f499aa67` | `sha256:6176b5fc0e2e9393b73960eead9a624e360d86464a6379ab28064455ec5eb594` | web (`40-langfuse.yaml`) |
| `docker.io/langfuse/langfuse-worker` | 4.94.0 | `sha256:32b94b87c99ad51375e5dddf15c57f572e3d8a59aa602c63e68158c014caad8d` | `sha256:a5d05bb83d72a3082e051c31cfc118dcadf4838ffc9c72b3aa6cb738ada46364` | worker (`40-langfuse.yaml`) |
| `docker.io/clickhouse/clickhouse-server` | 26.8.36.3 | `sha256:d426d2f612e1e189c90f9a3f8dcd85a03c6851273833817a296bb327e63aa7a7` | `sha256:46ec9b0b588c2c37ca091e0d636c54db0740f9a9c936ad950dc28c2b552ed7cb` | ClickHouse (`30-clickhouse.yaml`) |
| `docker.io/valkey/valkey` | 8.0.13 | `sha256:3a1994e6054d97ec975adfaf05eea3c9be77aef47e61696030491a515b44f9fc` | `sha256:785fd76c329439534913f61236c4dfb6d2c03973d383060c7889a16b83cfd929` | Valkey, and its init container (`40-langfuse.yaml`) |
| `registry.local:5000/postgres` | 17 | `sha256:40e09a2a64b9404310c27e6aed00fab58960f385279baa46d6fb575d3660914a` (the mirror's single linux/arm64 manifest, PostgreSQL 17.11) | the same | Postgres, and its init container (`40-langfuse.yaml`) |

Notes:

- `langfuse/langfuse` and `langfuse/langfuse-worker` are what the chart's default registry `docker.langfuse.com` redirects
  to on Docker Hub; the values name `docker.io` directly, and the digest is the same either way. Both images run as uid 1001.
- ClickHouse 26.8.36.3 is the tag the chart pins for Langfuse 4.94.0 (its `clickhouse.cluster.image.tag`); a newer 26.8
  patch exists (26.8.58.3 on 2026-12-07). Langfuse v4's minimum is ClickHouse 25.12.
- Valkey 8.0 is the line Langfuse's chart tests; 8.0.13 is its newest 8.0 patch. The Valkey and Postgres sub-charts
  (valkey-io/valkey 0.9.4, groundhog2k/postgres 1.6.3) come inside the chart's package, not from their own repositories.
- The chart's other images (SeaweedFS and the AI gateway) are switched off and not pulled.

## Bumping or re-checking a pin

```sh
crane digest docker.io/langfuse/langfuse:TAG                       # the index digest to pin
crane manifest docker.io/langfuse/langfuse:TAG | python3 -c 'import json,sys; print([m["platform"] for m in json.load(sys.stdin)["manifests"]])'   # must list linux/arm64
```

Change the tag and digest together in the file named in the table; `langfuse.web.image.tag` and `langfuse.worker.image.tag`
move together. Without crane, `curl` against `registry-1.docker.io/v2/<repo>/manifests/<tag>` with a pull token from
`auth.docker.io` and an `Accept` of the OCI index and Docker manifest-list types returns the same index and its
`Docker-Content-Digest` header.
