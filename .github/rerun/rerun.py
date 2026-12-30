"""The jobs of a full US rerun, for ``.github/workflows/rerun.yml``.

    python .github/rerun/rerun.py matrix SET            the jobs of a set, as a matrix
    python .github/rerun/rerun.py fetch DATA FOLDER     download a data file and check it
    python .github/rerun/rerun.py run JOB FOLDER OUT WORK
    python .github/rerun/rerun.py seal JOB OUT FILE

This repository's runs are public, and result files hold figures that aren't
published yet. So a job seals everything it makes, messages included, and only
the holder of the private key can open it. The public log shows each command's
exit code, time and memory. The sealed file holds the job's constants, units and
log, and nothing else that a script may leave beside them. Nothing passes between
jobs: each one adds up the national constants that it needs. Household records
stay in WORK, on the runner.

To open a sealed file, in a new folder for each job and attempt:

    openssl cms -decrypt -inform DER -binary -in FILE -inkey PRIVATE.pem | tar -xf - -C FOLDER

Use the units only if FOLDER holds a file named "complete": a job adds it once
every command has worked.

Needs nothing beyond Python and openssl. The commands that it starts need the
packages in ``analysis/requirements-shift-sweep-next.txt``.
"""

import hashlib
import json
import os
import socket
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
#: Stands for the path of the job's own first unit.
FIRST = "FIRST UNIT"
#: The calibration's targets. Where a data file comes with them, a job runs on a
#: copy whose self-employment income adds up to the IRS total.
TARGETS = "targets.json"
#: An empty file, which a job adds once every command has worked.
COMPLETE = "complete"


def shift(levels, *options, multiplier=None):
    if multiplier:
        options += ("--parameter", f"{MULTIPLIER}={multiplier}")
    return ("shift", ("analysis.run_unit", "--levels", levels, *options))


def scenario(key, multiplier=None):
    options = ("--intervals",) if key == RAPID and not multiplier else ()
    if multiplier:
        options += ("--parameter", f"{MULTIPLIER}={multiplier}")
    return ("scenarios", ("analysis.run_scenario_unit", "--unit", key, *options))


def alternative(name, *options):
    return ("alternatives", ("analysis.run_unit", "--levels", "10", "--alternative", name, *options))


def gains_spread(multiplier=None):
    options = ("--parameter", f"{MULTIPLIER}={multiplier}") if multiplier else ()
    return ("gains", ("analysis.run_unit", "--levels", "0,10", "--alternative", "gains_spread", *options))


def _full_grid(name, multiplier=None):
    return {
        f"{name}-00-10": [shift("0,10", "--intervals", multiplier=multiplier)],
        **{f"{name}-{pair.replace(',', '-')}": [shift(pair, multiplier=multiplier)]
           for pair in ("20,30", "40,50", "60,70", "80,90")},
        f"{name}-100": [shift("100", multiplier=multiplier)],
    }


#: Each job's units, one kind to a job. ``finish_rerun`` takes the units of the
#: shift and the scenarios, ``shift_drivers`` those of the alternatives, and
#: ``large_gains_check`` the gains units beside the first unit of each full grid. A unit takes up to about 50 minutes on a
#: file of a million people, so a job holds three at most.
JOBS = {
    **_full_grid("shift"),
    **_full_grid("shift-medicaid-1.00", "1.0"),
    # Runs of their own, which check the two grids above.
    **{f"shift-check-{m}": [shift("0,10", multiplier=m)] for m in ("0.22", "0.50", "1.00")},
    "alternatives-losses": [
        alternative("job_losses_one_in_ten"), alternative("losses_among_high_earners")],
    "alternatives-capital": [
        alternative("half_of_new_gains_unrealized"), alternative("wider_capital_base")],
    # The ordinary unit, which gives the payroll tax that employers save.
    "alternatives-savings": [
        ("alternatives", ("analysis.run_unit", "--levels", "0,10")),
        alternative("employer_savings_to_capital", "--base-unit", FIRST),
        alternative("employer_savings_to_wages", "--base-unit", FIRST)],
    "gains-spread": [gains_spread()],
    "gains-spread-medicaid-1.00": [gains_spread("1.0")],
    "scenarios-baseline-rapid": [scenario("baseline"), scenario(RAPID)],
    **{f"scenarios-{name.lower()}-{part}": [
        scenario(f"grid:{name} / {case}") for case in cases]
       for name in ("Slow", "Moderate")
       for part, cases in (("a", ("shares fixed", "compressive")),
                           ("b", ("proportional", "expansive")))},
    "scenarios-rapid": [scenario(f"grid:Rapid / {case}")
                        for case in ("shares fixed", "compressive", "expansive")],
    "scenarios-realization-a": [scenario(f"realization:{rate}") for rate in ("0.0", "0.25", "0.5")],
    "scenarios-realization-b": [scenario(f"realization:{rate}") for rate in ("0.75", "1.0")],
    "scenarios-capital-scope": [
        scenario(f"capital_scope:{name}") for name in ("Slow", "Moderate", "Rapid")],
    "scenarios-medicaid-1.00-a": [scenario(key, "1.0") for key in ("baseline", RAPID)],
    "scenarios-medicaid-1.00-b": [
        scenario(f"grid:Rapid / {case}", "1.0") for case in ("compressive", "expansive")],
    # Simulated totals that decide whether the data file may be used at all.
    "acceptance": [("acceptance", ("analysis.acceptance_job",))],
}
SETS = {
    # One job of each kind.
    "probe": ["acceptance", "shift-00-10", "alternatives-savings", "gains-spread",
              "scenarios-baseline-rapid"],
    "gains": ["gains-spread", "gains-spread-medicaid-1.00"],
    "acceptance": ["acceptance"],
    "shift": [name for name in JOBS if name.startswith(("shift", "alternatives", "gains"))],
    "scenarios": [name for name in JOBS if name.startswith("scenarios")],
}
SETS["studies"] = SETS["shift"] + SETS["scenarios"]


def fetch(name, folder):
    """Download a data file under its release's own path, which names the build."""
    data = json.loads((HERE / "data.json").read_text())
    if name not in data:
        raise SystemExit(f"data.json has no file named {name}")
    entry = data[name]
    _download(name, entry, entry, Path(folder) / entry["path"])
    (Path(folder) / TARGETS).unlink(missing_ok=True)
    if "targets" in entry:
        _download(name, entry, entry["targets"], Path(folder) / TARGETS)


def _download(name, release, file, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    socket.setdefaulttimeout(120)
    url = (f"https://huggingface.co/datasets/{release['repository']}/resolve/"
           f"{release['revision']}/{file['path']}")
    for attempt in range(1, 7):
        try:
            urllib.request.urlretrieve(url, part)
            break
        except OSError:
            if attempt == 6:
                raise SystemExit("the download failed six times") from None
            time.sleep(20 * attempt)
    with open(part, "rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != file["sha256"]:
            raise SystemExit(f"{name}: {target.name}: the file isn't the one that data.json names")
    part.rename(target)


def _used_gb():
    """Memory and swap in use on a Linux runner, or None elsewhere."""
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
    except OSError:
        return None
    kb = {line.split(":")[0]: int(line.split()[1]) for line in lines}
    return (kb["MemTotal"] - kb["MemAvailable"] + kb["SwapTotal"] - kb["SwapFree"]) / 1024**2


def quietly(label, command, log):
    """Run ``command`` with all it prints in ``log``. Print its code, time and memory only.

    The command can't write to the run's public summary or outputs: it doesn't
    learn where they are.
    """
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    peak, done, start = [0.0], threading.Event(), time.monotonic()

    def watch():
        while not done.wait(2):
            peak[0] = max(peak[0], _used_gb() or 0.0)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    with open(log, "ab") as out:
        code = subprocess.run(
            command, cwd=ROOT, env=environment, stdin=subprocess.DEVNULL, stdout=out, stderr=out
        ).returncode
    done.set()
    watcher.join()
    minutes = (time.monotonic() - start) / 60
    print(f"{label}: exit {code}, {minutes:.1f} minutes, at most {peak[0]:.1f} GB in use", flush=True)
    return code == 0


def results(job):
    """What a job seals, of all that it makes."""
    units = [f"units/{job}-{i}.json" for i in range(1, len(JOBS[job]) + 1)]
    constants = [] if JOBS[job][0][0] == "acceptance" else ["constants.json"]
    return [*constants, *units, "log.txt", COMPLETE]


def run(job, data, out, work, python=sys.executable):
    """One job: the constants that its units need, then the units. False if a command failed."""
    (dataset,) = Path(data).rglob("*.h5")
    out, units = Path(out), JOBS[job]
    out.mkdir(parents=True)
    (study,) = {study for study, _ in units}
    constants, log = out / "constants.json", out / "log.txt"
    shared = ("--dataset", str(dataset), "--work-dir", str(work))
    if (Path(data) / TARGETS).is_file():
        copy = Path(work) / "scaled" / dataset.name
        if not quietly("scaled copy of the data file", [
            python, "-m", "analysis.scale_self_employment", "--dataset", str(dataset),
            "--targets", str(Path(data) / TARGETS), "--output", str(copy),
        ], log):
            return False
        shared = ("--dataset", str(copy), "--work-dir", str(work))
    first = [python, "-m", "analysis.national_constants", *shared, "--output", str(constants)]
    if study == "scenarios":
        first += ["--study", "ai_scenarios"]
    if study != "acceptance":
        if not quietly("constants", first, log):
            return False
        shared += ("--constants", str(constants))
    paths = [out / "units" / f"{job}-{i}.json" for i in range(1, len(units) + 1)]
    done = []
    for i, (path, (_, (module, *options))) in enumerate(zip(paths, units), 1):
        label = f"unit {i} of {len(units)}"
        # A failed unit stops only those that read it.
        if FIRST in options and not done[0]:
            print(f"{label}: not run, because unit 1 failed", flush=True)
            done.append(False)
            continue
        done.append(quietly(label, [
            python, "-m", module, *(str(paths[0]) if option == FIRST else option for option in options),
            *shared, "--output", str(path),
        ], log))
    missing = [name for name in results(job) if name != COMPLETE and not (out / name).is_file()]
    if missing:
        print("not made:", *missing, flush=True)
    if missing or not all(done):
        return False
    (out / COMPLETE).touch()
    return True


def seal(job, out, target, certificate=HERE / "public.pem"):
    """Encrypt a job's results for the holder of the private key.

    ``target`` appears only when all of it is sealed.
    """
    names = [name for name in results(job) if (Path(out) / name).is_file()]
    part = f"{target}.part"
    tar = subprocess.Popen(["tar", "-C", str(out), "-cf", "-", *names], stdout=subprocess.PIPE)
    subprocess.run(
        ["openssl", "cms", "-encrypt", "-binary", "-stream", "-aes-256-cbc", "-outform", "DER",
         "-out", part, str(certificate)], stdin=tar.stdout, check=True)
    tar.stdout.close()
    if tar.wait():
        raise SystemExit("tar failed")
    Path(part).rename(target)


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
