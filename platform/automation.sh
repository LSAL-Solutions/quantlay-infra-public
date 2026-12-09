#!/usr/bin/env bash
# Hook the automation up (owner 2026-10-02): ARC runners, BuildKit, Flux. Run on spark2 from ~/infra.
#   platform/automation.sh all            everything below, in order
#   platform/automation.sh arc            controller + the four per-repo scale sets
#   platform/automation.sh buildkit       the rootless build daemon
#   platform/automation.sh flux           Flux components + sync objects (lab/prod stay suspended)
#   platform/automation.sh check          what is running
# Images were mirrored into registry.local (platform/*/IMAGES.md); secrets come from OpenBao through
# External Secrets (kv/platform/ops/arc-github-app), so no credential is typed here.
set -euo pipefail
cd "$(dirname "$0")/.."
K="sudo -n k3s kubectl"
ARC_CHARTS=oci://ghcr.io/actions/actions-runner-controller-charts
step() { printf '\n== %s\n' "$*"; }

arc() {
  step "ARC secrets (OpenBao → arc-runners)"; $K apply -k platform/arc
  $K -n arc-runners wait externalsecret/arc-github-app --for=condition=Ready --timeout=120s
  step "ARC controller 0.14.1 (arc-systems)"
  helm upgrade --install arc $ARC_CHARTS/gha-runner-scale-set-controller --version 0.14.1 -n arc-systems -f platform/arc/controller.values.yaml --wait --timeout 5m
  for values in platform/arc/runner-*.values.yaml; do   # every scale set the repo has a values file for
    set=${values#platform/arc/runner-}; set=${set%.values.yaml}
    step "scale set $set"
    helm upgrade --install "$set" $ARC_CHARTS/gha-runner-scale-set --version 0.14.1 -n arc-runners -f "platform/arc/runner-$set.values.yaml" --wait --timeout 5m
  done
  $K -n arc-runners get autoscalingrunnersets
}
buildkit() {
  step "BuildKit (arc-runners)"; $K apply -k platform/buildkit
  $K -n arc-runners rollout status deploy/buildkitd --timeout=300s
}
flux() {
  step "Flux v2.9.6 (flux-system): CRDs first, then the rest"
  $K apply -k platform/flux 2>/dev/null || true     # first pass may race the CRDs
  $K -n flux-system wait --for=condition=established crd/kustomizations.kustomize.toolkit.fluxcd.io --timeout=120s
  $K apply -k platform/flux
  $K -n flux-system rollout status deploy/source-controller deploy/kustomize-controller --timeout=300s
  $K -n flux-system wait externalsecret/flux-github-app --for=condition=Ready --timeout=120s
  sleep 20; $K -n flux-system get gitrepositories,kustomizations
}
check() {
  $K -n arc-systems get deploy; $K -n arc-runners get autoscalingrunnersets,deploy,pods 2>/dev/null
  $K -n flux-system get gitrepositories,kustomizations 2>/dev/null || echo "flux: not installed"
}
case "${1:-}" in
  all) arc; buildkit; flux; check ;;
  arc) arc ;; buildkit) buildkit ;; flux) flux ;; check) check ;;
  *) sed -n 2,7p "$0"; exit 2 ;;
esac
