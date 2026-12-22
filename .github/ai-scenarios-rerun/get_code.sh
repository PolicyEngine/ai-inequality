#!/usr/bin/env bash
# Apply the accounting fixes to the code checkout and check the result. usage: get_code.sh (from the workspace root)
set -euo pipefail
git -C code apply "$PWD/helpers/.github/ai-scenarios-rerun/fix.patch"
git -C code diff --stat
grep -q '^SHOCK_REVISION = 2$' code/analysis/compute_ai_scenarios.py
mkdir -p out d
git -C code diff > out/code.diff
sha256sum helpers/.github/ai-scenarios-rerun/fix.patch | cut -d' ' -f1 | tee out/fix_sha256
