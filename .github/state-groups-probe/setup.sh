#!/usr/bin/env bash
# Install the runs' engine, free disk, add swap and fetch one data file, checking it. usage: setup.sh URL SHA256 OUT.h5
set -euo pipefail
[[ "$2" =~ ^[0-9a-f]{64}$ ]] || { echo "no sha256 for the data file"; exit 1; }
python -m pip install --upgrade pip
python -m pip install -r analysis/requirements-shift-sweep-next.txt
python -c "import policyengine_us, importlib.metadata as m; assert m.version('policyengine-us') == '2.247.2'"
python -m pip freeze | grep -iE "policyengine|spm|microdf|pandas|numpy|tables"
sudo rm -rf /usr/local/lib/android /usr/share/dotnet /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache/CodeQL
sudo swapoff -a
sudo fallocate -l 32G /swap-run
sudo chmod 600 /swap-run
sudo mkswap /swap-run
sudo swapon /swap-run
free -g; df -h / "$RUNNER_TEMP"
mkdir -p "$(dirname "$3")"
curl -fsSL --retry 8 --retry-all-errors -o "$3" "$1"
echo "$2  $3" | sha256sum -c
