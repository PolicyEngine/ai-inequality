#!/usr/bin/env bash
# Compute one variant, one simulation per process. usage: run_shard.sh VARIANT CHECKPOINT
# shard.py exits 3 while units are left; anything but 0 or 3 stops the job.
here=$(cd "$(dirname "$0")" && pwd)
for n in $(seq 1 8); do
  "$here/unit.sh" "$1-$n" python -u "$here/shard.py" "$1" "$2" 1; rc=$?
  [ "$rc" = 0 ] && exit 0
  [ "$rc" = 3 ] || exit "$rc"
done
echo "$1 still had units left after 8 processes"
exit 1
