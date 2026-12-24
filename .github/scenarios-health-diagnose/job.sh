#!/usr/bin/env bash
# Run the baseline and one scenario, one simulation per process, and write their totals.
# usage: job.sh baseline|LABEL OUT_FOLDER   People's records stay in $RUNNER_TEMP and go when the job does.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
label=$1; out=$2
scratch=$(mktemp -d "${RUNNER_TEMP:?}/people.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
mkdir -p "$out"
"$here/unit.sh" "baseline" python -u "$here/diagnose.py" collect baseline "$scratch"
[ "$label" = baseline ] || "$here/unit.sh" "$label" python -u "$here/diagnose.py" collect "$label" "$scratch"
python "$here/diagnose.py" tables "$label" "$scratch" "$out/diagnosis.json"
