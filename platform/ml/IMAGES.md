# ml images (mirrored into registry.local on 2026-10-02; pinned by the MIRROR's manifest digest)

| Image | Tag | Digest | Used by |
|---|---|---|---|
| registry.local:5000/dagster/dagster-k8s | 1.13.25 | sha256:ddf058fca0965927e02ad4756fe1ba06d6162841e2027671f29db7df0d22ac60 | webserver, daemon, fallback run image (40-dagster.yaml) |
| registry.local:5000/postgres | 17 | sha256:40e09a2a64b9404310c27e6aed00fab58960f385279baa46d6fb575d3660914a | 30-postgres.yaml, 31-postgres-dump.yaml |
| registry.local:5000/quantmodel/quantmodel | by digest | promoted by the quantmodel CI | code locations + run pods (apps/quantmodel) |
