# quantlay-ops images

From 2026-10-03 the ops image is built by CI (quantlay-agent `.github/workflows/ops.yml`) and pinned only in
`kustomization.yaml` (`images:`); its rows below are history. The console image follows the same path from estate-dashboard's
`.github/workflows/console.yml` (merge to main), so its rows below are history too.

| Image | Tag | Digest | Built |
|---|---|---|---|
| registry.local:5000/quantlay/ops | 2026-10-02c (superseded) | sha256:9f3e6ca57a38577b9cf2796861e72e0a93554ad5af66ecf279c44c5c50328075 | quantlay_agent/deploy/ops/Dockerfile |
| registry.local:5000/quantlay/estate-console | 2026-10-02a (superseded) | sha256:96bdf1ef35a9b873ae5ed71d8bc5364abfc2e65937eca3ea78955b7ae149b7cb | estate-dashboard/deploy/Dockerfile over web-base |
| registry.local:5000/quantlay/ops | 2026-10-02d (superseded) | sha256:84e0ff93e9a2cd52bdf6db12cef4f132c987443801da997e1d58ceabfa0649e4 | quantlay_agent/deploy/ops/Dockerfile, built on buildkitd (feature/ops-console-v2 @ 9352b1c) |
| registry.local:5000/quantlay/estate-console | 2026-10-02b (superseded) | sha256:d3cabb0b060e7f44a41d6220bc639780ae4560ae475cfbec963dcf5e4413b16f | estate-dashboard deploy/build-and-push.sh (main b769a83): W3/W4 client — pods, logs, actions, delivery tray |
| registry.local:5000/quantlay/estate-console | 2026-10-02c (superseded) | sha256:89d25fdd6f31679647dd36f47402bdf310a20936422cc98eb0d62c598e7de8ba | estate-dashboard deploy/build-and-push.sh: flutter_bootstrap.js names main.dart.js?v=<digest> so browsers and the edge never reuse an old build; manifest link crossorigin=use-credentials |
| registry.local:5000/prometheus/node-exporter | v1.10.2 | sha256:608e1c9432b358f093a304db957a13d2cff1d6dd7492d50e07f63fb4c4a6afd7 | 52-node-exporter.yaml (replaces the quay.io pin; the older filesystem collector failed on snapd mount namespaces) |
| registry.local:5000/quantlay/ops | 2026-10-02e (superseded) | sha256:9703cb379a1c08b93d287e6ec44bde362e84c7d957abc25aa64a98db2c689b42 | quantlay_agent/deploy/ops/Dockerfile, buildkitd (feature/ops-console-v2 @ 4b85527): map v3 server — node health, pods, tunnels, tiered grid |
| registry.local:5000/quantlay/estate-console | 2026-10-02d (superseded) | sha256:3ebcc8adc89675dc03f41337f7c30e54b61af44ada18a174e5022d5441adf8a4 | estate-dashboard deploy/build-and-push.sh (main 28fcfd8): map v3 client |
| registry.local:5000/quantlay/estate-console | 2026-10-02e (superseded) | sha256:faa6ef9fd94195a09cfceefc22e1bb597892dd60f34b65a26b47230ab0c7cde7 | estate-dashboard main: node cards keep full names; selection ring in ink |
| registry.local:5000/quantlay/estate-console | 2026-10-02f (superseded) | sha256:c9decb02757a0bd5070f211b7b111d8c8dc19d861bd2277da36313fa0a9870cb | estate-dashboard main: node card footer names only the voter-only role |
| registry.local:5000/quantlay/ops | 2026-10-02f (superseded) | sha256:af0b47410272bfcb88fc54ce90638e0fce66dfaf535b83448407df92cb6ec108 | feature/ops-console-v2 @ 907dee3: the ML workspace (Dagster GraphQL) |
| registry.local:5000/quantlay/estate-console | 2026-10-02g (superseded) | sha256:f7a71b62f7e59a71e17ed331eb3a194c2ab3bd01673d5a0c40f81d4db5fd1f71 | estate-dashboard main: ML workspace view, url_launcher links, ?sel= permalink, fonts before the first frame |
| registry.local:5000/quantlay/ops | 2026-10-02g | sha256:8e9f37d2048c025dbf75de1ad8cfbc44a30000078b935021f6bb6ddf87d38159 | feature/ops-console-v2 @ 77559de: data lake, CronJob health, edge column |
| registry.local:5000/quantlay/estate-console | 2026-10-02h | sha256:97ea20e3dd81a21e09dbf88852ff6d3ea04f20b4b28fab9f27ce49455c47d3a0 | estate-dashboard 95e8699: data lake view |
