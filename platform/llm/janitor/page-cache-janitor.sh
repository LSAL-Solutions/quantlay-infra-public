#!/bin/sh
# The page-cache janitor (40-page-cache-janitor.yaml): one per node. On GB10's unified memory the GPU side
# cannot reclaim the kernel's page cache, and a stopped engine's memory comes back only on a cache drop (README:
# Traps). An arm restarting unattended (after the weekly refit, after a training night) then fails vLLM's start
# gate, or a load squeezes the node until it hangs (spark3, 2026-10-05 14:15Z). So: when MemFree falls under
# FREE_MIN_GIB, drop caches; keep dropping every MIN_GAP while drops pay off (a load in progress), back off to
# MAX_GAP while they free nothing (a busy node), and look again at once when MemFree swings by CHANGE_GIB
# (something started or stopped).
MEMINFO=${MEMINFO:-/proc/meminfo}
DROP=${DROP:-/proc/sys/vm/drop_caches}
FREE_MIN_GIB=${FREE_MIN_GIB:-32}
GAIN_MIN_GIB=${GAIN_MIN_GIB:-2}
CHANGE_GIB=${CHANGE_GIB:-8}
INTERVAL=${INTERVAL:-5}
MIN_GAP=${MIN_GAP:-20}
MAX_GAP=${MAX_GAP:-120}
NODE=${NODE:-node}

free_gib() { awk '/^MemFree:/{print int($2/1048576)}' "$MEMINFO"; }
cached_gib() { awk '/^Cached:/{print int($2/1048576)}' "$MEMINFO"; }
drop() { sync; if [ -n "${DROP_HOOK:-}" ]; then sh -c "$DROP_HOOK"; else echo 3 > "$DROP"; fi; }

gap=$MIN_GAP; last=0; seen=$(free_gib)
echo "$(date -u +%H:%M:%SZ) $NODE: watching MemFree (now ${seen} GiB), dropping caches under ${FREE_MIN_GIB} GiB"
while :; do
  now=$(date +%s); f=$(free_gib)
  swing=$((f - seen)); [ "$swing" -lt 0 ] && swing=$((-swing))
  if [ "$swing" -ge "$CHANGE_GIB" ]; then gap=$MIN_GAP; fi
  seen=$f
  if [ "$f" -lt "$FREE_MIN_GIB" ] && [ $((now - last)) -ge "$gap" ]; then
    c=$(cached_gib); drop; last=$now
    a=$(free_gib); gain=$((a - f)); seen=$a
    if [ "$gain" -ge "$GAIN_MIN_GIB" ]; then gap=$MIN_GAP; else gap=$((gap * 2)); [ "$gap" -gt "$MAX_GAP" ] && gap=$MAX_GAP; fi
    echo "$(date -u +%H:%M:%SZ) $NODE: MemFree ${f} GiB (cache ${c}) -> ${a} GiB after a drop; next no sooner than ${gap}s"
  fi
  [ -n "${ONCE:-}" ] && break
  sleep "$INTERVAL"
done
