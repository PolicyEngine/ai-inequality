"""The jobs of a full US rerun, for ``.github/workflows/rerun.yml``.

    python .github/rerun/rerun.py matrix SET            the jobs of a set, as a matrix
    python .github/rerun/rerun.py fetch DATA FOLDER     download a data file and check it
    python .github/rerun/rerun.py run JOB FOLDER OUT WORK
    python .github/rerun/rerun.py seal OUT FILE

This repository's runs are public, and result files hold figures that aren't
published yet. So a job seals everything it makes, messages included, and only
the holder of the private key can open it. The public log shows each command's
exit code, time and memory. Nothing passes between jobs: each one adds up the
national constants that it needs. Household records stay in WORK, on the runner.

To open a sealed file:

    openssl cms -decrypt -inform DER -binary -in FILE -inkey PRIVATE.pem | tar -xf - -C FOLDER

Needs nothing beyond Python and openssl. The commands that it starts need the
packages in ``analysis/requirements-shift-sweep-next.txt``.
"""

import hashlib
import json
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MULTIPLIER = "calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier"
RAPID = "grid:Rapid / proportional"


def shift(levels, *options, multiplier=None):
    if multiplier:
        options += ("--parameter", f"{MULTIPLIER}={multiplier}")
    return ("shift", ("analysis.run_unit", "--levels", levels, *options))


def scenario(key, multiplier=None):
    options = ("--intervals",) if key == RAPID and not multiplier else ()
    if multiplier:
        options += ("--parameter", f"{MULTIPLIER}={multiplier}")
    return ("scenarios", ("analysis.run_scenario_unit", "--unit", key, *options))


def _full_grid(name, multiplier=None):
    return {
        f"{name}-00-10": [shift("0,10", "--intervals", multiplier=multiplier)],
        **{f"{name}-{pair.replace(',', '-')}": [shift(pair, multiplier=multiplier)]
           for pair in ("20,30", "40,50", "60,70", "80,90")},
        f"{name}-100": [shift("100", multiplier=multiplier)],
    }


#: Each job's units, one study to a job.
JOBS = {
    **_full_grid("shift"),
    **_full_grid("shift-medicaid-1.00", "1.0"),
    # Runs of their own, which check the two grids above.
    **{f"shift-check-{m}": [shift("0,10", multiplier=m)] for m in ("0.22", "0.50", "1.00")},
    "scenarios-baseline-rapid": [scenario("baseline"), scenario(RAPID)],
    **{f"scenarios-{name.lower()}": [
        scenario(f"grid:{name} / {case}") for case in cases]
       for name, cases in (
           ("Slow", ("shares fixed", "compressive", "proportional", "expansive")),
           ("Moderate", ("shares fixed", "compressive", "proportional", "expansive")),
           ("Rapid", ("shares fixed", "compressive", "expansive")))},
    "scenarios-realization": [
        scenario(f"realization:{rate}") for rate in ("0.0", "0.25", "0.5", "0.75", "1.0")],
    "scenarios-capital-scope": [
        scenario(f"capital_scope:{name}") for name in ("Slow", "Moderate", "Rapid")],
    "scenarios-medicaid-1.00-a": [scenario(key, "1.0") for key in ("baseline", RAPID)],
    "scenarios-medicaid-1.00-b": [
        scenario(f"grid:Rapid / {case}", "1.0") for case in ("compressive", "expansive")],
}
SETS = {
    "probe": ["shift-00-10", "scenarios-baseline-rapid"],
    "shift": [name for name in JOBS if name.startswith("shift")],
    "scenarios": [name for name in JOBS if name.startswith("scenarios")],
    "all": list(JOBS),
}


def fetch(name, folder):
    """Download a data file under its release's own path, which names the build."""
    data = json.loads((HERE / "data.json").read_text())
    if name not in data:
        raise SystemExit(f"data.json has no file named {name}")
    entry, target = data[name], Path(folder) / data[name]["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    url = (f"https://huggingface.co/datasets/{entry['repository']}/resolve/"
           f"{entry['revision']}/{entry['path']}")
    for attempt in range(1, 7):
        try:
            urllib.request.urlretrieve(url, target)
            break
        except OSError:
            if attempt == 6:
                raise SystemExit("the download failed six times") from None
            time.sleep(20 * attempt)
    with open(target, "rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != entry["sha256"]:
            raise SystemExit(f"{name}: the file isn't the one that data.json names")
    return target


def _used_gb():
    """Memory and swap in use on a Linux runner, or None elsewhere."""
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
    except OSError:
        return None
    kb = {line.split(":")[0]: int(line.split()[1]) for line in lines}
    return (kb["MemTotal"] - kb["MemAvailable"] + kb["SwapTotal"] - kb["SwapFree"]) / 1024**2


def quietly(label, command, log):
    """Run ``command`` with all it prints in ``log``. Print its code, time and memory only."""
    peak, done, start = [0.0], threading.Event(), time.monotonic()

    def watch():
        while not done.wait(2):
            peak[0] = max(peak[0], _used_gb() or 0.0)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    with open(log, "ab") as out:
        code = subprocess.run(
            command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=out
        ).returncode
    done.set()
    watcher.join()
    minutes = (time.monotonic() - start) / 60
    print(f"{label}: exit {code}, {minutes:.1f} minutes, at most {peak[0]:.1f} GB in use", flush=True)
    return code == 0


def run(job, data, out, work, python=sys.executable):
    """One job: the constants of its study, then its units. False if a command failed."""
    (dataset,) = Path(data).rglob("*.h5")
    out, units = Path(out), JOBS[job]
    out.mkdir(parents=True)
    (study,) = {study for study, _ in units}
    constants, log = out / "constants.json", out / "log.txt"
    shared = ("--dataset", str(dataset), "--work-dir", str(work))
    first = [python, "-m", "analysis.national_constants", *shared, "--output", str(constants)]
    if study == "scenarios":
        first += ["--study", "ai_scenarios"]
    if not quietly("constants", first, log):
        return False
    # One failed unit doesn't stop the others.
    return all([
        quietly(f"unit {i} of {len(units)}", [
            python, "-m", module, *options, *shared, "--constants", str(constants),
            "--output", str(out / "units" / f"{job}-{i}.json"),
        ], log)
        for i, (_, (module, *options)) in enumerate(units, 1)
    ])


def seal(out, target, certificate=HERE / "public.pem"):
    """Encrypt a folder for the holder of the private key."""
    tar = subprocess.Popen(["tar", "-C", str(out), "-cf", "-", "."], stdout=subprocess.PIPE)
    subprocess.run(
        ["openssl", "cms", "-encrypt", "-binary", "-stream", "-aes-256-cbc", "-outform", "DER",
         "-out", str(target), str(certificate)], stdin=tar.stdout, check=True)
    tar.stdout.close()
    if tar.wait():
        raise SystemExit("tar failed")


def main(argv):
    command, *args = argv
    if command == "matrix":
        print(json.dumps({"job": SETS[args[0]]}))
    elif command == "fetch":
        fetch(*args)
    elif command == "run":
        return 0 if run(*args) else 1
    elif command == "seal":
        seal(*args)
    else:
        raise SystemExit(f"unknown command {command}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
