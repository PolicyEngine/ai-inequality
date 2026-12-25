#!/usr/bin/env bash
# Run one command and print its time and the runner's peak memory plus swap in use. usage: unit.sh LABEL CMD...
label=$1; shift
used() { awk '/^MemTotal/{t=$2}/^MemAvailable/{a=$2}/^SwapTotal/{s=$2}/^SwapFree/{f=$2}END{printf "%d %d\n",(t-a)/1024,(s-f)/1024}' /proc/meminfo; }
peak=$(mktemp); echo "0 0 0" > "$peak"
( while :; do read -r m s < <(used); read -r a b c < "$peak"; (( m + s > a )) && echo "$((m + s)) $m $s" > "$peak"; sleep 2; done ) &
watcher=$!
start=$(date +%s)
here=$(cd "$(dirname "$0")" && pwd); logs=$(dirname "${UNITS_LOG:-units.log}"); mkdir -p "$logs"
"$@" 2>&1 | python -u -I "$here/quiet.py" | tee "$logs/$label.txt"; rc=${PIPESTATUS[0]}
kill "$watcher" 2>/dev/null
read -r a b c < "$peak"
mkdir -p "$(dirname "${UNITS_LOG:-units.log}")"
echo "UNIT $label rc $rc after $(( $(date +%s) - start )) s; peak in use $a MB (memory $b, swap $c)" | tee -a "${UNITS_LOG:-units.log}"
exit "$rc"
