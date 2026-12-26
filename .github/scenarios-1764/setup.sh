#!/usr/bin/env bash
# Install the saved run's runtime, add swap and fetch the data file, checking each against its recorded hash.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
python -m pip install --no-deps -r "$here/requirements-frozen.txt"
record=$(python -c "import importlib.metadata as m; print(m.distribution('policyengine-us').locate_file('policyengine_us-1.764.6.dist-info/RECORD'))")
got=$(grep '^policyengine_us/' "$record" | grep -vE '__pycache__|\.pyc' | cut -d, -f1,2 | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
echo "policyengine-us files: $got"
[ "$got" = "$POLICYENGINE_US_FILES" ]
sudo rm -rf /usr/local/lib/android /usr/share/dotnet /opt/ghc /usr/local/.ghcup
sudo swapoff -a
sudo fallocate -l 32G /swap-run
sudo chmod 600 /swap-run
sudo mkswap /swap-run
sudo swapon /swap-run
free -g
for i in 1 2 3 4 5 6 7 8; do
  python "$here/fetch.py" && exit 0
  sleep $((i * 30))
done
exit 1
