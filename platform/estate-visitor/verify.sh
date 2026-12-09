#!/usr/bin/env bash
# After Flux applies platform/estate-visitor: ask the API server itself what the visitor may do.
# Every line is a SubjectAccessReview for system:serviceaccount:quantlay-ops:estate-visitor (the
# identity the ops service impersonates for a visitor). Exit 1 on the first answer that is wrong.
#
#   bash platform/estate-visitor/verify.sh
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
AS=system:serviceaccount:quantlay-ops:estate-visitor
K() { sudo -n k3s kubectl "$@"; }
mapfile -t BLOCKED < <(python3 -c "import yaml;print('\n'.join(yaml.safe_load(open('$HERE/namespaces.yaml'))['blocked']))")
mapfile -t VISIBLE < <(python3 -c "import yaml;d=yaml.safe_load(open('$HERE/namespaces.yaml'));print('\n'.join(n for n in d['visible'] if n not in d['blocked']))")
fail=0
want() {  # want yes|no verb resource[/subresource] [namespace]
  local expect=$1 verb=$2 res=$3 ns=${4:-}
  # can-i reads "pods/log" as a pod NAMED log; a subresource has to go in --subresource
  local base=${res%%/*} sub=; [[ $res == */* ]] && sub=${res#*/}
  local got; got=$(K auth can-i "$verb" "$base" ${sub:+--subresource="$sub"} --as="$AS" ${ns:+-n "$ns"} 2>/dev/null || true)
  if [[ "$got" != "$expect" ]]; then echo "WRONG  $verb $res ${ns:-(cluster)}: $got, want $expect"; fail=1; else echo "ok     $verb $res ${ns:-(cluster)}: $got"; fi
}
for ns in "${BLOCKED[@]}"; do
  for res in pods deployments services events secrets configmaps; do want no list "$res" "$ns"; done
  want no get pods/log "$ns"
done
for ns in "${VISIBLE[@]}"; do
  want yes list pods "$ns"; want yes list deployments.apps "$ns"
  for res in secrets configmaps pods/log; do want no get "$res" "$ns"; done
  want no create pods/exec "$ns"; want no create pods/portforward "$ns"; want no create pods/attach "$ns"
  want no delete pods "$ns"; want no patch deployments.apps "$ns"; want no create deployments.apps "$ns"
done
want yes list nodes; want yes list namespaces
want no list secrets; want no list configmaps; want no get nodes/proxy; want no create serviceaccounts/token quantlay-ops
want no list pods                                              # no cluster-wide pod list
# the ops service may act as the visitor and as no one else
for who in estate-visitor default estate-operator; do
  expect=no; [[ $who == estate-visitor ]] && expect=yes
  got=$(K auth can-i impersonate "serviceaccounts/$who" -n quantlay-ops --as=system:serviceaccount:quantlay-ops:estate-reader 2>/dev/null || true)
  [[ "$got" == "$expect" ]] && echo "ok     estate-reader impersonates $who: $got" || { echo "WRONG  estate-reader impersonates $who: $got, want $expect"; fail=1; }
done
# and a real read, as the visitor, in the first blocked namespace: the API server refuses it
if out=$(K get pods -n "${BLOCKED[0]}" --as="$AS" 2>&1); then echo "WRONG  read pods in ${BLOCKED[0]} as the visitor succeeded"; fail=1
else echo "ok     get pods -n ${BLOCKED[0]} as the visitor: $(grep -o 'Forbidden.*' <<<"$out" | head -c 160)"; fi
# and the two reads that matter most, made for real: a pod's log in a visible namespace, a node's proxy
pod=$(K get pods -n "${VISIBLE[0]}" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
if [[ -z $pod ]]; then echo "skip   no pod in ${VISIBLE[0]} to try a log read on"
elif out=$(K logs -n "${VISIBLE[0]}" "$pod" --all-containers --tail=1 --as="$AS" 2>&1); then echo "WRONG  read a log in ${VISIBLE[0]} as the visitor"; fail=1
else echo "ok     logs -n ${VISIBLE[0]} as the visitor: $(grep -o 'forbidden.*' <<<"$out" | head -c 120)"; fi
node=$(K get nodes -o jsonpath='{.items[0].metadata.name}')
if out=$(K get --raw "/api/v1/nodes/$node/proxy/healthz" --as="$AS" 2>&1); then echo "WRONG  node proxy as the visitor succeeded"; fail=1
else echo "ok     node proxy as the visitor: $(grep -o 'forbidden.*' <<<"$out" | head -c 120)"; fi
exit $fail
