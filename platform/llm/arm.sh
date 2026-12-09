#!/usr/bin/env bash
# The model arms' runbook (run on spark2 as the owner; ssh to the nodes, kubectl via sudo -n k3s).
#   arm.sh retire <omni|lightning>   stop + remove the arm's Docker container on its node, flush the page cache
#   arm.sh deploy <omni|lightning>   wait for the node's memory, apply the Deployment, wait for Ready, smoke-test
#   arm.sh smoke  <omni|lightning>   /health, /v1/models and one short chat completion through the Service
#   arm.sh switch <omni|lightning>   point the gateway's endpoints.json at the Service (then restart the gateway)
#   arm.sh dns                       resolve chat.llm.internal from inside the cluster (after coredns-custom is applied)
# Order per the owner (2026-10-01): retire first, deploy after. One arm at a time; outside game windows.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
KUBECTL=${KUBECTL:-sudo -n k3s kubectl}
declare -A NODE=([omni]=spark1 [lightning]=spark3)
declare -A PORT=([omni]=8600 [lightning]=8601)
declare -A IP=([omni]=10.43.1.20 [lightning]=10.43.1.21)
declare -A MODEL=([omni]=nemotron-3-nano-omni [lightning]=nemotron-3.5-lightning)
declare -A FILE=([omni]=30-vllm-omni.yaml [lightning]=31-vllm-lightning.yaml)
declare -A DOCKER=([omni]=vllm-omni [lightning]=vllm-lightning)
# engine budget (0.30 / 0.25 of 121 GB) + host-side process + headroom; the Docker launchers gated at 70 for 0.50
declare -A NEED_GB=([omni]=60 [lightning]=58)

mem() { ssh -o BatchMode=yes -o ConnectTimeout=5 "$1" 'awk "/MemAvailable/{print int(\$2/1048576)}" /proc/meminfo'; }
wait_mem() {
  local node=$1 need=$2 avail
  for _ in $(seq 1 80); do
    avail=$(mem "$node")
    if [ "$avail" -ge "$need" ]; then echo "$node: $avail GB available (need $need)"; return 0; fi
    echo "$(date -u +%H:%M:%S) waiting for memory on $node: $avail GB available, need $need GB (the driver returns a stopped engine's memory over minutes)"
    sleep 15
  done
  echo "REFUSED: $node still below $need GB after 20 min"; return 3
}

arm=${2:-}
case "${1:-}" in
  retire)
    ssh -o BatchMode=yes "${NODE[$arm]}" "docker stop -t 60 ${DOCKER[$arm]} && docker rm ${DOCKER[$arm]} && echo retired ${DOCKER[$arm]}"
    ssh -o BatchMode=yes "${NODE[$arm]}" 'sudo -n sh -c "sync; echo 3 > /proc/sys/vm/drop_caches" && echo "page cache flushed"' ;;
  deploy)
    wait_mem "${NODE[$arm]}" "${NEED_GB[$arm]}"
    $KUBECTL apply -f "$HERE/${FILE[$arm]}"
    $KUBECTL -n llm rollout status "deploy/vllm-$arm" --timeout=30m
    $KUBECTL -n llm get pods -o wide -l "app.kubernetes.io/name=vllm-$arm"
    "$0" smoke "$arm" ;;
  smoke)
    base="http://${IP[$arm]}:${PORT[$arm]}"
    for _ in $(seq 1 12); do curl -sf -m 5 "$base/health" >/dev/null && break; echo "health: not yet ($base), endpoints settle after Ready"; sleep 5; done
    curl -sf -m 5 "$base/health" >/dev/null && echo "health: ok ($base)"
    curl -sf -m 5 "$base/v1/models" | python3 -c 'import json,sys; print("models:", [m["id"] for m in json.load(sys.stdin)["data"]])'
    curl -sf -m 180 "$base/v1/chat/completions" -H 'content-type: application/json' \
      -d "{\"model\":\"${MODEL[$arm]}\",\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the single word ready.\"}],\"max_tokens\":32,\"chat_template_kwargs\":{\"enable_thinking\":false}}" \
      | python3 -c 'import json,sys; r=json.load(sys.stdin); print("chat:", (r["choices"][0]["message"]["content"] or "").strip()[:80], "| tokens", r["usage"]["completion_tokens"])' ;;
  switch)
    python3 "$HERE/switch_endpoints.py" "$arm" ;;
  dns)
    $KUBECTL -n quantlay-ops exec deploy/quantlay-ops -- python3 -c 'import socket; [print(n, socket.gethostbyname(n)) for n in ("chat.llm.internal", "vllm-omni.llm.internal", "vllm-lightning.llm.internal")]' ;;
  *) sed -n 2,8p "$0"; exit 2 ;;
esac
