#!/bin/sh
# The janitor's decisions against a fake /proc/meminfo, one look each (ONCE=1): sh test_janitor.sh
here=$(cd "$(dirname "$0")" && pwd); t=$(mktemp -d); fail=0
meminfo() { printf 'MemTotal:       127601388 kB\nMemFree:        %s kB\nCached:         %s kB\n' "$(($1 * 1048576))" "$(($2 * 1048576))" > "$t/meminfo"; }
run() { MEMINFO=$t/meminfo DROP=$t/drop NODE=spark3 ONCE=1 sh "$here/page-cache-janitor.sh" | tail -n +2; }
check() { case "$2" in $3) echo "ok   $1: ${2:-no drop}";; *) echo "FAIL $1: '$2' wanted '$3'"; fail=1;; esac; }

meminfo 107 1; rm -f "$t/drop"
check "plenty free: no drop" "$(run)" ""
[ ! -f "$t/drop" ] || { echo "FAIL dropped with plenty free"; fail=1; }

meminfo 21 5   # the failed restart: 21 free, a drop freed the stopped engine's 86
out=$(DROP_HOOK="sed -i 's/^MemFree:.*/MemFree: $((107 * 1048576)) kB/' $t/meminfo" run)
check "held memory: drop, keep the short gap" "$out" "*MemFree 21 GiB (cache 5) -> 107 GiB after a drop; next no sooner than 20s"

meminfo 9 1    # Super running, nothing to win: drop once, then back off
out=$(DROP_HOOK=true run)
check "busy node: back off" "$out" "*MemFree 9 GiB (cache 1) -> 9 GiB after a drop; next no sooner than 40s"

meminfo 9 1; rm -f "$t/drop"
run >/dev/null; [ "$(cat "$t/drop" 2>/dev/null)" = 3 ] && echo "ok   the real drop writes 3 to drop_caches" || { echo "FAIL drop file: $(cat "$t/drop" 2>/dev/null)"; fail=1; }
rm -rf "$t"; exit $fail
