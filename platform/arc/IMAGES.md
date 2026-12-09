# CI/automation images (mirrored into registry.local 2026-10-02)

| Image | Tag | Upstream digest |
|---|---|---|
| registry.local:5000/moby/buildkit | v0.25.1-rootless | sha256:0c0ce4929976ace509f7a53878303504b2de8857829aea4932af9f7325a30f51 |
| registry.local:5000/actions/gha-runner-scale-set-controller | 0.14.1 | sha256:4f589b93e55a0e20c12ff51c35249877c15429bbfe6a2c531072af18dfce7d00 |
| registry.local:5000/fluxcd/source-controller | v1.9.6 | sha256:6a6693172589f8ff26123a231d5fa6ceb194a6efb4dc647cdf057c959f76a2e3 |
| registry.local:5000/fluxcd/kustomize-controller | v1.9.6 | sha256:2ebeaa341da77d52b6abbbba5efcee0450d47f8b42f0e6f33b08f9020262d606 |
| registry.local:5000/fluxcd/helm-controller | v1.6.5 | sha256:0d52fff5c4d476277b8fcb6beb9041e269adb5db943fe69f5a806ea0c92b1511 |
| registry.local:5000/fluxcd/notification-controller | v1.9.4 | sha256:840f318265ee26f0d2c48a158bf7896b22aa4e998e320a18646309f0e40b15da |
| registry.local:5000/fluxcd/image-reflector-controller | v1.2.5 | sha256:c83ce5c06fed9ebb308cd5165bd144ee934c720f6b47e0da2180869092063c82 |
| registry.local:5000/fluxcd/image-automation-controller | v1.2.5 | sha256:e1a2720d3951694609c39635886d5dcb15b7dffe0b8248461c6693539c522a28 |
| registry.local:5000/fluxcd/source-watcher | v2.2.4 | sha256:86743f5a4cd4ea76b9722eb86222d56e8253e776daa0565ecb186ec68ad1d835 |
| registry.local:5000/actions/actions-runner | 2.337.0 | sha256:0a22f1a531abca7fb918df5aa1764d141c5359d7c980f24679e57bc02aa7214c |
| registry.local:5000/ci/quantlay-runner | 2026-10-02 | sha256:4657850a464a94fbfc45614f71759fe7931c9567fa3509b60495155989e1b715 | built in-cluster on buildkitd from quantlay `ci/runner/Dockerfile` (development); pinned in runner-quantlay.values.yaml |

Pin the digest the mirror returns for a tag (`HEAD /v2/<name>/manifests/<tag>` → Docker-Content-Digest). The upstream ghcr digest is a multi-arch index that the mirror never holds (actions-runner 2.337.0: upstream e5496277… ≠ mirror 0a22f1a5…, single-arch arm64 manifest).
| registry.local:5000/ci/quantmodel-runner | development 56e00a5a | sha256:b64e4e58829051626eae3baaaa4b8f0af7ee257ea9368a9f9a2069f672a83c6c | quantmodel `runner-image.yml`; SQLAlchemy 2.0.54 (2.1 makes psycopg 3 the default driver); pinned in runner-quantmodel.values.yaml |
