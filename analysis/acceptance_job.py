"""Simulate the data checks in groups of whole states.

Keep acceptance.json private. It includes one person's weighted tax.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from . import accept_data_file, metrics, national_constants, run_unit, state_groups, upload
from .policyengine_runtime import run_with_deep_stack
from .run_record import ROOT, run_record

YEARS = (2024, 2026, 2030)
HALVES = ("survey", "copies")
FIELDS = {
    "metadata": upload.RUN,
    "model_version": upload.VERSION,
    "dataset_sha256": upload.SHA256,
    "baseline_2024": {
        "federal_income_tax_b": upload.NUMBER,
        "snap_b": upload.NUMBER,
        "medicaid_enrollment_m": upload.NUMBER,
    },
    "returns_over_10m_2024": upload.NUMBER,
    "dependents_own_tax_2026": {
        **{half: {"tax_b": upload.NUMBER, "people_m": upload.NUMBER} for half in HALVES},
        "total_b": upload.NUMBER,
        "largest_record_b": upload.NUMBER,
    },
    "spm_poverty_rate_2026": upload.NUMBER,
    "medicaid_spending_b": {"2026": upload.NUMBER, "2030": upload.NUMBER},
}


def _baseline(sim):
    def values(name):
        return np.asarray(sim.calculate(name, period=2024), dtype=float)

    filed = sim.calculate("files_return_for_aca_ptc", period=2024)
    weights = np.asarray(filed.weights, dtype=float) * np.asarray(filed)
    net = values("income_tax_before_credits") - values("income_tax_non_refundable_credits")
    line22 = np.floor(np.maximum(net, 0) + 0.5)
    return {
        "tax": float((weights * line22).sum()),
        "returns": float((weights * (values("adjusted_gross_income") >= 10_000_000)).sum()),
        "snap": metrics._weighted_total(sim.calculate("snap", period=2024)),
        "enrolled": metrics._weighted_total(sim.calculate("medicaid_enrolled", period=2024)),
    }


def _dependents(sim, person):
    ids = pd.Index(np.asarray(sim.calculate("person_id", period=2026)))
    stored = state_groups._unique_ids(person, "person_id")
    rows = stored.get_indexer(ids)
    if not ids.is_unique or len(ids) != len(stored) or (rows < 0).any():
        raise ValueError("group person_id differs from the simulation")
    copies = accept_data_file._copies(person).iloc[rows]
    amount = sim.calculate("dependent_income_tax", period=2026)
    weight = np.asarray(amount.weights, dtype=float)
    tax = np.asarray(amount, dtype=float)
    people = np.asarray(sim.calculate("is_tax_unit_dependent", period=2026)) * weight
    missing = copies.isna().to_numpy() & ((tax != 0) | (people > 0))
    weighted = tax * weight
    result = {"missing": bool(missing.any()), "largest": float(weighted.max())}
    for half, flag in zip(HALVES, (False, True)):
        mask = copies.eq(flag).fillna(False).to_numpy(dtype=bool)
        result[half] = {"tax": float(weighted[mask].sum()), "people": float(people[mask].sum())}
    return result


class _Failed(RuntimeError):
    """Name only the check, even when the engine reports a record."""


@contextmanager
def _checking(field):
    try:
        yield
    except Exception:
        raise _Failed(field) from None


def _simulate(path, digest, year):
    with _checking("cross-state formula list"):
        run_unit.check_engine_list()
    with _checking("dataset and sha256"):
        sim = national_constants.simulate(path, year, sha256=digest)
    with _checking("cross-state formulas"):
        sim = run_unit.refuse_cross_state_formulas(sim)
    if year == 2024:
        with _checking("baseline_2024 and returns_over_10m_2024"):
            return _baseline(sim)
    with _checking("medicaid_spending_b"):
        cost = sim.calculate("medicaid_cost", period=year, map_to="household")
        sums = {"medicaid": float(cost.sum())}
    if year == 2026:
        with _checking("spm_poverty_rate_2026"):
            poverty = sim.calculate("spm_unit_is_in_spm_poverty", period=year, map_to="person")
            sums["poor"] = metrics._weighted_total(poverty)
            sums["people"] = float(np.asarray(poverty.weights, dtype=float).sum())
        with _checking("dependents_own_tax_2026 and person_id"):
            columns = {"person_id", "person_support_clone_index", "person_support_channel"}
            with pd.HDFStore(path, "r") as store:
                person = accept_data_file._read_table(store, "/person", columns)
            sums.update(_dependents(sim, person))
    return sums


def _worker(pipe):
    path, digest, year = sys.argv[1:]
    try:
        result = run_with_deep_stack(_simulate, path, digest, int(year))
    except _Failed as error:
        result = str(error)
    with pipe:
        json.dump(result, pipe, allow_nan=False)


# Reserve a duplicate of the pipe for sums. Silence both streams before imports.
_WORKER = """
import os
pipe = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
from analysis.acceptance_job import _worker
_worker(pipe)
"""


def _run(group, year):
    command = [sys.executable, "-c", _WORKER, group["file"], group["sha256"], str(year)]
    for _ in range(2):
        done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        check = "simulation"
        if done.returncode == 0:
            result = json.loads(done.stdout)
            if isinstance(result, dict):
                return result
            check = result
    raise RuntimeError(f"{Path(group['file']).stem} {year}: {check} failed twice")


def _national(source, parts):
    baseline, current, future = [national_constants.add_up(parts[y]) for y in YEARS]
    if current["people"] <= 0:
        raise ValueError("acceptance.json: SPM poverty needs positive people")
    metadata = {
        **run_record({"runtime_dataset_sha256": source["sha256"]}),
        "dataset_name": source["name"],
        "dataset_uri": source["path"],
        "policyengine_version": version("policyengine"),
        "policyengine_us_version": version("policyengine-us"),
        "policyengine_core_version": version("policyengine-core"),
    }
    result = {
        "metadata": metadata,
        "model_version": metadata["policyengine_us_version"],
        "dataset_sha256": source["sha256"],
        "baseline_2024": {
            "federal_income_tax_b": baseline["tax"] / 1e9,
            "snap_b": baseline["snap"] / 1e9,
            "medicaid_enrollment_m": baseline["enrolled"] / 1e6,
        },
        "returns_over_10m_2024": baseline["returns"],
        "spm_poverty_rate_2026": current["poor"] / current["people"],
        "medicaid_spending_b": {"2026": current["medicaid"] / 1e9, "2030": future["medicaid"] / 1e9},
    }
    if current["missing"] or any(current[h]["people"] <= 0 for h in HALVES):
        print("Missing dependents_own_tax_2026: incomplete markers or empty half")
    else:
        halves = {
            h: {"tax_b": current[h]["tax"] / 1e9, "people_m": current[h]["people"] / 1e6}
            for h in HALVES
        }
        result["dependents_own_tax_2026"] = {
            **halves,
            "total_b": sum(half["tax_b"] for half in halves.values()),
            "largest_record_b": max(part["largest"] for part in parts[2026]) / 1e9,
        }
    return result


def _write(result, output):
    upload.check(result, FIELDS, "acceptance.json")
    accept_data_file.check_dependents_tax(result)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        part = Path(folder) / output.name
        part.touch(mode=0o600)
        part.write_text(json.dumps(result, indent=2))
        os.replace(part, output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--groups", type=int, default=state_groups.GROUPS)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    # Links and ".." in the folders are followed. A cached download is itself a link,
    # and its own name is the release's, so the name stays.
    dataset = Path(args.dataset)
    dataset = dataset.parent.resolve(strict=True) / dataset.name
    output = args.output.parent.resolve() / args.output.name
    work = state_groups.check_work_dir(args.work_dir, output.parent)
    if output.exists() and output.samefile(dataset):
        parser.error("--output would replace --dataset")
    os.makedirs(work, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as folder:
        plan = state_groups.cut(str(dataset), folder, args.groups)
        parts = {year: [] for year in YEARS}
        for group in plan["groups"]:
            for year in YEARS:
                parts[year].append(_run(group, year))
        source = plan["source"]
        if state_groups.sha256(source["path"]) != source["sha256"]:
            raise ValueError("--dataset sha256 changed during simulation")
    _write(_national(source, parts), output)
    return 0


if __name__ == "__main__":
    # A stopped run removes its household files too.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, OSError) as error:
        sys.exit(str(error))
