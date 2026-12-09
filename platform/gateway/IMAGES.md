# platform/gateway images (agentgateway v1.6.0)

Mirrored 2026-10-09 with `crane copy` (v0.22.1): each digest equals upstream's, a multi-arch index with arm64. The
controller is pinned by `tag@digest` in the HelmRelease values (the chart has no digest field); the proxy by digest in
the Gateway's `AgentgatewayParameters` (`20-platform-gateway.yaml`).

| Image | Tag | Digest | Upstream |
|---|---|---|---|
| registry.local:5000/agentgateway/controller | v1.6.0 | `sha256:d84259a7e2d87f8f39bae385d4b032d823c0a4450aecb32e0e31e2258449645b` | cr.agentgateway.dev/controller:v1.6.0 |
| registry.local:5000/agentgateway/agentgateway | v1.6.0 | `sha256:9d3e6044ddcdc0878b1787f77bd401252b95e22684203fb5e874c4c42d2ed90c` | cr.agentgateway.dev/agentgateway:v1.6.0 |

```sh
for image in controller:v1.6.0 agentgateway:v1.6.0; do
  crane copy "cr.agentgateway.dev/$image" "registry.local:5000/agentgateway/$image" --insecure
  crane digest "registry.local:5000/agentgateway/$image" --insecure
done
```

The Helm charts themselves (`agentgateway`, `agentgateway-crds`) come from `oci://cr.agentgateway.dev/charts`; the
CRD chart is committed rendered (`agentgateway-crds-v1.6.0.yaml`), so Flux applies it before the objects that use it.
