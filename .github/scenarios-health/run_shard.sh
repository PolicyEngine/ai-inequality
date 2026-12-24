#!/usr/bin/env bash
# Compute one shard, one simulation per process. usage: run_shard.sh INPUTS FAMILY CHECKPOINT
# shard.py exits 3 while units are left; anything but 0 or 3 stops the job.
here=$(cd "$(dirname "$0")" && pwd)
for n in $(seq 1 10); do
  "$here/unit.sh" "$1-$2-$n" python -u "$here/shard.py" "$1" "$2" "$3" 1; rc=$?
  [ "$rc" = 0 ] && exit 0
  [ "$rc" = 3 ] || exit "$rc"
done
echo "$1 $2 still had units left after 10 processes"
exit 1
