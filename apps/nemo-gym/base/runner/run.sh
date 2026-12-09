#!/usr/bin/env bash
# One training run in nemo-gym (a CronJob in apps/nemo-gym, or a Job made from one): the night window, the run
# directory a run resumes from, the recipe's entry point, and a manifest of what it left.
#
#   RECIPE                     the recipe's name; its ConfigMap is mounted at /recipe (recipe.env, config.yaml)
#   RUN                        the run's name: the same name resumes across nights, a new name starts afresh
#   WINDOW_START, WINDOW_END   HH:MM in WINDOW_TZ (01:00 and 07:00 America/New_York unless set)
#   STOP_MARGIN_MIN            minutes before the window closes that the trainer saves and stops (20)
#   ALLOW_OUTSIDE_WINDOW=1     run now regardless (a one-off by hand)
#   NOW_HHMM                   tests only: the clock in WINDOW_TZ
#   RECIPE_DIR, WORK, NRL_DIR  where the recipe, the work volume and NeMo RL sit (/recipe, /work, /opt/nemo-rl)
#   STAGE                      tests only: the command that stages a recipe's DATA (stage.py through uv)
#
# A recipe's DATA ("name@version …", curated versions in the lake's datasets bucket) is staged onto
# the work volume before the run, each file checked against its manifest: $WORK/data/<name>/<version>/.
#
#   run.sh --gate              print "inside <minutes left>" (exit 0) or "outside" (exit 3), nothing else
set -euo pipefail

WINDOW_TZ=${WINDOW_TZ:-America/New_York}
RECIPE_DIR=${RECIPE_DIR:-/recipe}
WORK=${WORK:-/work}
NRL_DIR=${NRL_DIR:-/opt/nemo-rl}
RUNNER_DIR=$(cd "$(dirname "$0")" && pwd)
WINDOW_START=${WINDOW_START:-01:00}
WINDOW_END=${WINDOW_END:-07:00}
STOP_MARGIN_MIN=${STOP_MARGIN_MIN:-20}

minutes() { local h=${1%%:*} m=${1##*:}; echo $((10#$h * 60 + 10#$m)); }

# Minutes left in the window, or -1 outside it. The window may wrap midnight (22:00-04:00).
window_left() {
  local now start end
  now=$(minutes "${NOW_HHMM:-$(TZ=$WINDOW_TZ date +%H:%M)}")
  start=$(minutes "$WINDOW_START"); end=$(minutes "$WINDOW_END")
  if { [ "$start" -lt "$end" ] && [ "$now" -ge "$start" ] && [ "$now" -lt "$end" ]; } ||
     { [ "$start" -gt "$end" ] && { [ "$now" -ge "$start" ] || [ "$now" -lt "$end" ]; }; }; then
    echo $(( (end - now + 1440) % 1440 ))
  else
    echo -1
  fi
}

if [ "${1:-}" = "--gate" ]; then
  left=$(window_left)
  if [ "$left" -ge 0 ]; then echo "inside $left"; exit 0; fi
  echo outside; exit 3
fi

RECIPE=${RECIPE:?the recipe to run}
RUN=${RUN:?the run name (the same name resumes)}
left=$(window_left)
if [ "$left" -lt 0 ]; then
  if [ "${ALLOW_OUTSIDE_WINDOW:-0}" != 1 ]; then
    echo "outside the window ($WINDOW_START-$WINDOW_END $WINDOW_TZ): nothing to do; ALLOW_OUTSIDE_WINDOW=1 runs it anyway"
    exit 0
  fi
  left=$((24 * 60))   # by hand outside the window: the Job's own deadline is the only limit
  echo "outside the window, ALLOW_OUTSIDE_WINDOW=1: running"
fi
budget=$((left - STOP_MARGIN_MIN))
if [ "$budget" -lt 10 ]; then
  echo "only $left min of the window left: not starting a run that cannot save in time"
  exit 0
fi
# NeMo RL saves a checkpoint and stops before this much time has passed (DD:HH:MM:SS)
must_save_by=$(printf '00:%02d:%02d:00' $((budget / 60)) $((budget % 60)))

# shellcheck disable=SC1091
. "$RECIPE_DIR/recipe.env"    # KIND (python|script), ENTRY; BASE when it trains from a prefetched checkpoint; DATA
if [ -n "${BASE:-}" ] && [ ! -f "$WORK/base/$BASE/manifest.json" ]; then
  echo "base checkpoint $BASE is not prefetched ($WORK/base/$BASE/manifest.json): run prefetch.job.template.yaml for it first" >&2
  exit 1
fi
if [ -n "${DATA:-}" ]; then
  # shellcheck disable=SC2086
  WORK=$WORK ${STAGE:-uv run --quiet --no-project --with boto3==1.43.108 python "$RUNNER_DIR/stage.py"} $DATA || { echo "could not stage $DATA" >&2; exit 1; }
fi
export DATA_DIR=$WORK/data

run_dir=$WORK/runs/$RECIPE/$RUN
mkdir -p "$run_dir/checkpoints" "$run_dir/logs" "$WORK/cache/hf"
export HF_HOME=$WORK/cache/hf
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
resumed=$(find "$run_dir/checkpoints" -maxdepth 1 -name 'step_*' 2>/dev/null | sort -V | tail -1)
echo "run $RECIPE/$RUN: $budget min to train${resumed:+, resuming from $(basename "$resumed")}"

cd "$NRL_DIR"
status=0
case "$KIND" in
  python)
    # NeMo RL resumes from the newest checkpoint in checkpoint_dir on its own
    uv run python "$ENTRY" --config "$RECIPE_DIR/config.yaml" \
      checkpointing.checkpoint_dir="$run_dir/checkpoints" \
      checkpointing.checkpoint_must_save_by="$must_save_by" \
      logger.log_dir="$run_dir/logs" logger.wandb_enabled=false logger.tensorboard_enabled=true \
      ${RECIPE_OVERRIDES:-} || status=$?
    ;;
  script)
    bash "$ENTRY" > >(tee "$run_dir/logs/$(date -u +%Y%m%dT%H%M%SZ).log") 2>&1 || status=$?
    ;;
  *) echo "recipe $RECIPE: unknown KIND '$KIND'" >&2; exit 2 ;;
esac

latest=$(find "$run_dir/checkpoints" -maxdepth 1 -name 'step_*' 2>/dev/null | sort -V | tail -1)
python3 - "$run_dir/manifest.json" <<EOF
import json, sys
json.dump({"recipe": "$RECIPE", "run": "$RUN", "image": "${IMAGE_DIGEST:-unknown}", "started": "$started",
           "ended": "$(date -u +%Y-%m-%dT%H:%M:%SZ)", "exit": $status, "resumedFrom": "${resumed##*/}" or None,
           "latestCheckpoint": "${latest##*/}" or None, "window": "$WINDOW_START-$WINDOW_END $WINDOW_TZ",
           "data": "${DATA:-}".split()},
          open(sys.argv[1], "w"), indent=1)
EOF
echo "run $RECIPE/$RUN ended with $status; latest checkpoint: ${latest##*/}"
exit "$status"
