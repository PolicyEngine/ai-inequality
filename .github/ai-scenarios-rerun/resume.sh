#!/usr/bin/env bash
# Run a script one simulation per process until it has no units left. usage: resume.sh LABEL MODULE ARGS...
# Exit 3 means more units are left; anything but 0 or 3 stops the job.
label=$1; shift
here=$(cd "$(dirname "$0")" && pwd)
for n in $(seq 1 30); do
  "$here/unit.sh" "$label-$n" python -u -m "$@" --max-new-units 1; rc=$?
  [ "$rc" = 0 ] && exit 0
  [ "$rc" = 3 ] || exit "$rc"
done
echo "$label still had units left after 30 processes"
exit 1
