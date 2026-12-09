#!/usr/bin/env bash
# The runner's window gate (run.sh --gate) and its refusals, with a fixed clock: bash test_run.sh
set -u
here=$(cd "$(dirname "$0")" && pwd); fail=0
check() {   # check <expected output> <expected exit> <env...>
  local want=$1 code=$2; shift 2
  local got rc; got=$(env "$@" bash "$here/run.sh" --gate); rc=$?
  if [ "$got" = "$want" ] && [ "$rc" = "$code" ]; then echo "ok   $* -> $got"; else echo "FAIL $* -> '$got' ($rc), wanted '$want' ($code)"; fail=1; fi
}
check "inside 360" 0 NOW_HHMM=01:00                       # the window opens: six hours left
check "inside 1"   0 NOW_HHMM=06:59
check "outside"    3 NOW_HHMM=07:00                       # it closes at WINDOW_END
check "outside"    3 NOW_HHMM=00:59
check "outside"    3 NOW_HHMM=13:30
check "inside 120" 0 NOW_HHMM=02:00 WINDOW_START=22:00 WINDOW_END=04:00   # a window across midnight
check "inside 300" 0 NOW_HHMM=23:00 WINDOW_START=22:00 WINDOW_END=04:00
check "outside"    3 NOW_HHMM=12:00 WINDOW_START=22:00 WINDOW_END=04:00
# outside the window a run says so and does nothing (exit 0); with the override it goes on to the recipe
out=$(env NOW_HHMM=13:30 RECIPE=x RUN=y bash "$here/run.sh"); [ $? = 0 ] && [[ "$out" == "outside the window"* ]] && echo "ok   outside: $out" || { echo "FAIL outside: $out"; fail=1; }
out=$(env NOW_HHMM=06:50 RECIPE=x RUN=y bash "$here/run.sh"); [ $? = 0 ] && [[ "$out" == "only 10 min"* ]] && echo "ok   late: $out" || { echo "FAIL late: $out"; fail=1; }

# staging: a recipe's DATA comes from the lake (here a directory laid out like the bucket) onto the work
# volume, checked file by file against its manifest; the run sees it under $DATA_DIR and records it
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bucket/demo/v1" "$tmp/bucket/demo/v2" "$tmp/bucket/demo/v3" "$tmp/recipe" "$tmp/work" "$tmp/nrl"
printf '{"messages": [{"role": "user", "content": "hi"}]}\n' > "$tmp/bucket/demo/v1/train.jsonl"
cp "$tmp/bucket/demo/v1/train.jsonl" "$tmp/bucket/demo/v2/train.jsonl"
cp "$tmp/bucket/demo/v1/train.jsonl" "$tmp/bucket/demo/v3/train.jsonl"
python3 - "$tmp/bucket/demo" <<'PY'
import hashlib, json, sys, pathlib
root = pathlib.Path(sys.argv[1]); data = (root / "v1/train.jsonl").read_bytes()
good = {"train.jsonl": {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}}
(root / "v1/manifest.json").write_text(json.dumps({"use": "train", "files": good}))
(root / "v2/manifest.json").write_text(json.dumps({"files": {"train.jsonl": {"sha256": "0" * 64, "bytes": len(data)}}}))   # a wrong sum
(root / "v3/manifest.json").write_text(json.dumps({"files": {"../escape.jsonl": good["train.jsonl"]}}))                    # a name that leaves its version
PY
printf 'ls "$DATA_DIR/demo/v1"\n' > "$tmp/recipe/entry.sh"
run() { env NOW_HHMM=02:00 RECIPE=r RUN=1 RECIPE_DIR="$tmp/recipe" WORK="$tmp/work" NRL_DIR="$tmp/nrl" STAGE="python3 $here/stage.py" STAGE_FROM_DIR="$tmp/bucket" bash "$here/run.sh" 2>&1; }
printf 'KIND=script\nENTRY=%s\nDATA="demo@v1"\n' "$tmp/recipe/entry.sh" > "$tmp/recipe/recipe.env"
out=$(run); rc=$?
if [ $rc = 0 ] && [[ "$out" == *"demo@v1: staged 1 file"* ]] && [[ "$out" == *"train.jsonl"* ]] && grep -q '"demo@v1"' "$tmp/work/runs/r/1/manifest.json"; then echo "ok   staged, seen by the run, recorded"; else echo "FAIL staging: $out"; fail=1; fi
out=$(run); [[ "$out" == *"demo@v1: already staged"* ]] && echo "ok   a second night skips it" || { echo "FAIL restage: $out"; fail=1; }
printf 'KIND=script\nENTRY=%s\nDATA="demo@v2"\n' "$tmp/recipe/entry.sh" > "$tmp/recipe/recipe.env"
out=$(run); rc=$?
if [ $rc != 0 ] && [[ "$out" == *"does not match its manifest"* ]] && [ ! -e "$tmp/work/data/demo/v2" ]; then echo "ok   a file that fails its sum stops the run, nothing left half-staged"; else echo "FAIL checksum: $rc $out"; fail=1; fi
printf 'KIND=script\nENTRY=%s\nDATA="demo@v3"\n' "$tmp/recipe/entry.sh" > "$tmp/recipe/recipe.env"
out=$(run); rc=$?
if [ $rc != 0 ] && [[ "$out" == *"outside its version"* ]] && [ ! -e "$tmp/work/data/escape.jsonl" ]; then echo "ok   a manifest cannot write outside its version"; else echo "FAIL escape: $rc $out"; fail=1; fi
exit $fail
