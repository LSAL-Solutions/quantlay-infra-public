#!/usr/bin/env bash
# Pull an image (by digest) onto the cell nodes before a rollout, so the rollout never waits on
# the registry pod (spark3) or the chain fabric: prepull.sh <image@sha256:...> [more images...]
set -euo pipefail
nodes=(${PREPULL_NODES:-10.10.12.1 10.10.13.2})
for image in "$@"; do
  for node in "${nodes[@]}"; do
    if ssh -o BatchMode=yes -o ConnectTimeout=10 "$node" "sudo -n k3s crictl pull '$image' >/dev/null"; then
      echo "pulled  $node  $image"
    else
      echo "FAILED  $node  $image" >&2; exit 1
    fi
  done
done
