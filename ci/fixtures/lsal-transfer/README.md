# Pre-migration test fixtures

These five manifests are the public configuration before the LSAL repository
transfer. They are fixtures for `ci/test_prepare_lsal_repo_transfer.py`, not live
Kubernetes resources. They contain secret references, not credentials.

Keep their original owner and installation references so the migration tests
remain independent of the current live manifests. Tests copy these fixtures into
temporary directories and use a synthetic organization installation ID.

Captured from infrastructure commit `05b5407b463ad9464763cde73e2db3578928f12e`:

- `platform/flux/gotk-sync.yaml` — SHA256 `13ddcc742c1e4b669662318e7e79840fc35e333a310b0d94fac125e1f637246f`
- `platform/flux/secrets.yaml` — SHA256 `97ce1cb2cfb6851701f0d098573ffdc2bb10b3dcbc0a68d7be75c20b560ee8b1`
- `platform/arc/secrets.yaml` — SHA256 `abc16d1519a5c48158ebc905df987f8f4349d26d87133f157ab154824404e288`
- `platform/arc/runner-quantmodel.values.yaml` — SHA256 `9bec76652bfdff5b8e8eebbd731568495eb5f63e6ff960df811ebc44dd2f2fb4`
- `platform/arc/runner-quantlay-infra.values.yaml` — SHA256 `4a7aeff2f45321fe74cda9b69831305bd70e32d4216346cb9575b001f0011e78`
