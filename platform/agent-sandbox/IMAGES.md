# platform/agent-sandbox images (agent-sandbox v1.0.5)

Mirror before this lands; the controller pulls only from registry.local.

| Image | Tag | Upstream |
|---|---|---|
| registry.local:5000/agent-sandbox/agent-sandbox-controller | v1.0.5 @ `sha256:28a9cbdbfd6ac0a4e5c7e9261ace1aa30ee2da681cb640dccdfed98e8dd9d98b` (pinned in kustomization.yaml) | registry.k8s.io/agent-sandbox/agent-sandbox-controller:v1.0.5 (amd64 and arm64; mirrored 2026-10-08, the digest equals upstream's index) |

```sh
crane copy registry.k8s.io/agent-sandbox/agent-sandbox-controller:v1.0.5 \
  registry.local:5000/agent-sandbox/agent-sandbox-controller:v1.0.5 --insecure
crane digest registry.local:5000/agent-sandbox/agent-sandbox-controller:v1.0.5 --insecure
```

`sandboxd`, the daemon that runs in each sandbox, has no released image (agent-sandbox promotes only the
controller, the router and two example runtimes; its staging builds are garbage-collected). The harness's sandbox
image builds it from the v1.0.5 source: `images/harness-sandbox`.
