# Scoped GitHub App repair after the LSAL repository transfer

The existing `quantlay-ci` App ID and private key are valid. The App now belongs
to `LSAL-Solutions`; transferring ownership does not install it on repositories.
The ownership transfer removed the former personal installation. Its configured
ID is still shared by ARC, the console, and the harness. Preserve unrelated
OpenBao values and secret projections while repairing the two repository
bindings below.

Only `LSAL-Solutions/quantlay-infra` and `LSAL-Solutions/quantmodel` are in this
repair. The App's organization installation must be verified before generating or
applying the manifest patch. No placeholder installation ID belongs in a live
manifest.

## Owner installation and verification

An LSAL organization owner opens
[the App installation page](https://github.com/apps/quantlay-ci/installations/new),
chooses `LSAL-Solutions`, and selects only `quantlay-infra` and `quantmodel`.
If the owner has already installed the App for all repositories, preserve that
selection and record it accurately. Verification still mints a read-only token
limited to the two named repositories and checks its returned repository list.
The App requests administration and organization permissions, so repository-only
administrator authority is insufficient for a new installation. If the organization
is absent, check the App's install visibility; do not change App ownership,
visibility, or permissions implicitly.

The separate configured `gh` token is rejected by the org's maximum-lifetime
policy. GitHub supplied its owner a settings link to shorten that token's lifetime
to at most 366 days. Changing the org policy is unnecessary. This does not prevent
the existing App key from working after the correct installation exists.

Run `python3 -I ci/verify_lsal_installation.py > /path/to/verified-installation.json`
from the infrastructure checkout. Isolated mode prevents sibling files from
shadowing Python's standard library.
It authenticates with the already configured `quantlay-ops/console-github-app`
secret in memory, discovers the organization installation, verifies both repo
bindings, reads default-branch refs with a token restricted to those two repos,
and revokes that token. Save its successful JSON output as the verification
receipt. No token or private key is printed or saved.

The five-file patch covers Flux and the two ARC runner sets. The quantmodel
promotion client must also use `LSAL-Solutions/quantlay-infra` in `ci/promote.py`.
Its standard post-merge image build separately fetches the private `quantlay`
contract; that repository's installation access is outside this two-repository
repair. TensorLens image builds and pull-request checks do not fetch it. The
console's older repository routes and shared installation projection also need
separate verification before claiming the whole estate's GitHub access is fixed.

## Prepare the five-file patch

```sh
python ci/prepare_lsal_repo_transfer.py \
  --verification-receipt /path/to/verified-installation.json \
  --output /path/outside/checkout/lsal-transfer-review
```

The generator requires a recent successful verification receipt and has no apply
mode. It writes `plan.json`, `repair.patch`, and the proposed manifest files into
a new directory outside the checkout. It never reads credentials or contacts the
cluster. Review these five changes:

- Flux's `quantlay-infra` GitRepository URL moves to `LSAL-Solutions`.
- Its existing ExternalSecret keeps the App ID and private-key `remoteRef`s. The
  target template supplies the verified public `githubAppInstallationID` literal.
- ARC gains `arc-github-app-lsal`, fetching the same two App identity fields from
  the existing OpenBao object and templating `github_app_installation_id`.
- Only the two migrated runner values use their new repo URLs and the new secret.

Both target templates explicitly use `engineVersion: v2` and `mergePolicy: Merge`,
so the fetched ID and private key remain in the generated Kubernetes Secrets.
The old `arc-github-app` and `quantlay-ci-app` definitions remain unchanged. This
does not require an OpenBao write or a manually copied private key.

After confirming the receipt and patch, check and apply the patch in the intended
infrastructure checkout, then run the repository's pinned CI validators. The plan
records source hashes to identify changes since preparation.

## Reconcile the existing owners

These ARC sets are **Helm-owned releases**, named `quantmodel` and `quantlay-infra`
in `arc-runners`. They are not HelmRelease resources. A Flux reconciliation of
the values files alone will not upgrade them.

After the scoped ExternalSecrets are reconciled and report Ready, upgrade those
same releases with the checked-in values and the existing chart version:

```sh
helm upgrade quantmodel \
  oci://ghcr.io/actions/actions-runner-controller-charts/gha-runner-scale-set \
  --version 0.14.1 -n arc-runners -f platform/arc/runner-quantmodel.values.yaml
helm upgrade quantlay-infra \
  oci://ghcr.io/actions/actions-runner-controller-charts/gha-runner-scale-set \
  --version 0.14.1 -n arc-runners -f platform/arc/runner-quantlay-infra.values.yaml
```

Coordinate these release upgrades with active jobs. Preserve all other scale
sets, their secret references, runner labels, images, and placement settings.
Verify the resulting AutoscalingRunnerSet repo URL and secret reference, listener
registration, and a repository workflow. Check Flux's GitRepository Ready
condition and fetched revision separately. Other consumers' access needs its own
verification after the ownership transfer; this repair changes only the two
named repository bindings.

References:

- [GitHub App installation](https://docs.github.com/en/apps/using-github-apps/installing-your-own-github-app)
- [GitHub App installation requirements](https://docs.github.com/en/apps/using-github-apps/installing-a-github-app-from-a-third-party)
- [External Secrets merge policy](https://external-secrets.io/latest/guides/templating/#mergepolicy)
