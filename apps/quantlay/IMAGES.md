# Pinned images (quantlay namespace)

| Role | Image | Digest | Note |
|---|---|---|---|
| web-base | registry.local:5000/quantlay/web-base:1.28-alpine | sha256:46a9de599a09271c480bb7816fb76cf7592234def54bd9fbd49f1084e447209c | nginxinc/nginx-unprivileged:1.28-alpine (upstream sha256:7377697a…), 2026-09-30 |
| web (site) | registry.local:5000/quantlay/web | sha256:813c4046157258d1e4e909526a6a1b6501770757b1538207cba4c74385ef3626 | release flutter-20260929084738-b78562f1f508 (bakes the week; harmless behind the cell conf) |
| feed | registry.local:5000/quantlay/feed | sha256:cd1caf18346376b7ab78947ae68ad60a46856495bc092d89daf70bb5752686af | feed-20260926-1cb5fab25177 |
| scenario (retired) | registry.local:5000/quantlay/scenario | sha256:177d7550ebf8bc97eb531b521345f672966301acd75dc186a957174e1ae93ce4 | retired 2026-10-11; scenario state volume deleted |
| mirror | registry.local:5000/quantlay/mirror:2026-09-30 | sha256:e76fe54cb30a38b17690c009fc3fed6191f7fd2bb25ec783954eace9d5797c9d | deploy/web/Dockerfile.mirror, node@sha256:0a7108bf… |
| cloudflared | cloudflare/cloudflared:2026.9.1 | (tag) | shared token tunnel |
