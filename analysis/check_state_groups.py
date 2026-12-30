"""Check that a run in groups of whole states gives what one run of the whole file gives.

    python -m analysis.check_state_groups --dataset PATH.h5 --levels 0,10 \\
        --groups 3 --intervals --work-dir DIR --output-dir OUT

It runs the sweep the usual way in one process, then the first pass, the unit
and the join in groups, all on this machine, so both sides use one processor.
It compares every number the two write: the sweep with its decile impacts,
payroll taxes by state, the baseline income charts and the sampling intervals.
It finds the numbers by walking the files, not from a list, and checks that the
largest gap in any household's income stays under a cent.

Two numbers match within 0.000001 in the field's own unit: a share, a rate, a
Gini, or $1,000 in a field in billions. Text and keys must match, apart from
the record of how each file was run. Exits 1 on a gap. OUT holds totals only, so
DIR can't be OUT or a folder in it.

``--whole-only`` and ``--skip-whole`` split the two sides into separate steps.
``--whole-only`` leaves each household's incomes in DIR for the other step. No
other household record outlives the command, whether it passes or fails.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import os
import subprocess
import sys
import tempfile

import numpy as np

from . import (
    join_units,
    national_constants,
    run_unit,
    sampling_interval,
    state_groups,
    state_payroll_by_state,
    upload,
)
from . import compute_shift_sweep as sweep
from .compute_decile_impacts import decile_impacts
from .join_sweep import leaves

#: The largest gap that passes, in the field's own unit. A field in trillions
#: gets the same $1,000 as a field in billions.
TOLERANCE = 1e-6
TRILLIONS_TOLERANCE = 1e-9
#: The gap in a household's income that fails, in dollars.
HOUSEHOLD_TOLERANCE = 0.01
#: Entries that say how a file was run: a whole run ages the data further and
#: keeps a household export, and a run in groups names its groups.
OWN_RECORD = ("state_groups", "run_date", "source")

INCOMES = ("market_income", "net_income", "net_income_with_health")
WHOLE, GROUPED, HOUSEHOLDS = "whole.json", "grouped.json", "whole_households.npz"


def differences(whole, grouped, tolerance=TOLERANCE):
    """``(messages, largest gap that passed)`` from walking two files side by side."""
    left, right = dict(leaves(whole)), dict(leaves(grouped))
    found = [f"{path} is in one file only" for path in sorted(left.keys() ^ right.keys())]
    largest = 0.0
    for path in sorted(left.keys() & right.keys()):
        x, y = left[path], right[path]
        numbers = [isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y)]
        if all(numbers):
            allowed = TRILLIONS_TOLERANCE if path.endswith("_t") else tolerance
            if not (math.isfinite(x) and math.isfinite(y)) or abs(x - y) > allowed:
                # Not the amounts: logs are public before a poverty rate is.
                found.append(f"{path}: the two files differ by {abs(x - y):.3g}")
            else:
                largest = max(largest, abs(x - y))
        elif type(x) is not type(y) or x != y:
            # A text or a missing number: the path is enough to look it up.
            found.append(f"{path}: not the same in the two files")
    return found, largest


def without_own_record(value):
    if isinstance(value, dict):
        return {k: without_own_record(v) for k, v in value.items() if k not in OWN_RECORD}
    if isinstance(value, list):
        return [without_own_record(part) for part in value]
    return value


def whole_run(dataset, levels, folder, intervals=False, parameter_overrides=None):
    """``(files, columns by level)`` of today's sweep on the whole file.

    Runs ``compute_shift_sweep.run_shift_sweep`` as it is. Its two or more
    simulations also supply what the other files need: a wrapper around its
    last calculation on each one keeps the household columns and the payroll
    taxes. ``folder`` takes the household export the decile impacts read.
    A caller that keeps ``folder`` keeps household records.
    """
    kept, payroll, charts = [], [], {}
    original = sweep.state_revenue_components

    def keep(sim, health_frame=None):
        states = original(sim, health_frame=health_frame)
        if not kept:
            charts.update(run_unit.chart_columns(sim))
        kept.append(run_unit.household_columns(sim, health_frame))
        payroll.append(state_payroll_by_state.totals_by_state(sim))
        if intervals:
            kept[-1]["payroll"] = run_unit.own_payroll(sim)
        return states

    exports = os.path.join(folder, "whole")
    sweep.state_revenue_components = keep
    try:
        result = sweep.run_shift_sweep(
            shift_levels=[level / 100 for level in levels],
            microsim_factory=functools.partial(
                national_constants.simulate, dataset, None, parameter_overrides
            ),
            microdata_output_dir=exports,
        )
    finally:
        sweep.state_revenue_components = original
    metadata = result["metadata"]
    metadata["baseline_facts"]["decile_impacts"] = decile_impacts(exports)
    record = ("run_date", "labor_income_vars", "code_commit", "dataset_sha256")
    shifted = [level for level in levels if level]
    files = {
        "sweep": result,
        "payroll": state_payroll_by_state.run_output(
            payroll[0],
            dict(zip(shifted, payroll[1:])),
            {
                **{key: metadata[key] for key in record},
                "policyengine_bundle": metadata["policyengine_bundle"],
            },
        ),
        "charts": run_unit._income_charts(charts, metadata),
    }
    if intervals:
        import pandas as pd

        with pd.HDFStore(dataset, mode="r") as store:
            person, household = store["person"], store["household"]
        home = pd.Index(household["household_id"]).get_indexer(person["person_household_id"])
        files["intervals"] = {
            "year": result["year"],
            "metadata": {**metadata, "baseline_facts": {}},
            "intervals": [
                {
                    "shift_pct": shifted[0],
                    **sampling_interval.summary(
                        {
                            "survey_household": state_groups.survey_households(
                                person, household, home
                            ),
                            **run_unit.shift_interval_columns(*kept),
                        }
                    ),
                }
            ],
        }
    return files, dict(zip([0, *shifted], kept))


def joined_files(units, intervals=False):
    """The same files from units, or a refusal."""
    levels = [level["shift_pct"] for unit in units.values() for level in unit["levels"]]
    # Uncommitted code can't make a published file, and it can be checked.
    problems = join_units.problems_in(units, levels, committed=False)
    if problems:
        raise ValueError("; ".join(problems))
    files = {
        "sweep": join_units.sweep_file(units),
        "payroll": join_units.payroll_file(units),
        "charts": join_units.charts_file(units),
    }
    if intervals:
        files["intervals"] = join_units.interval_file(units)
    return files


def household_gap(whole, pooled, levels):
    """The largest gap in any household's income, in dollars. ``pooled`` is ``run_unit.pool``'s."""
    if not np.array_equal(whole[levels[0]]["household_id"], pooled["household_id"]):
        raise ValueError("the two runs hold different households, or another order")
    # numpy's maximum keeps a missing number, which Python's can drop.
    return float(
        np.max(
            [
                np.abs(whole[level][name].astype(float) - pooled[f"{name}_{level}"].astype(float))
                for level in levels
                for name in INCOMES
            ]
        )
    )


def report(whole, grouped, gap):
    """Print the comparison. Returns the number of differences."""
    found, largest = differences(without_own_record(whole), without_own_record(grouped))
    count = sum(1 for _ in leaves(without_own_record(whole)))
    print(f"{count:,} entries compared; largest gap that passed: {largest:.3g} in its own unit")
    if gap < HOUSEHOLD_TOLERANCE:
        print(f"largest gap in a household's income: ${gap:.6f}")
    else:
        # Households' gaps can cancel in every total. Without the amount: it can
        # be one household's whole income, and logs are public.
        found.insert(0, "a household's income: no match to the cent")
    for problem in found[:60]:
        print(f"  DIFFERS {problem}")
    print(f"{len(found)} differences")
    return len(found)


def _save_whole(files, columns, out, folder):
    upload.write(files, os.path.join(out, WHOLE), upload.COMPARED)
    path = os.path.join(folder, HOUSEHOLDS)
    try:
        np.savez(
            path,
            **{
                f"{name}_{level}": own[name]
                for level, own in columns.items()
                for name in ("household_id", *INCOMES)
            },
        )
    except BaseException:
        if os.path.exists(path):
            os.remove(path)
        raise


def _load_whole(out, folder, levels):
    with open(os.path.join(out, WHOLE)) as source:
        files = json.load(source)
    # Before the comparison prints a part of it.
    upload.check(files, upload.COMPARED, WHOLE)
    with np.load(os.path.join(folder, HOUSEHOLDS), allow_pickle=False) as saved:
        columns = {
            level: {name: saved[f"{name}_{level}"] for name in ("household_id", *INCOMES)}
            for level in levels
        }
    return files, columns


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    national_constants.add_group_options(parser)
    parser.add_argument("--levels", default="0,10")
    parser.add_argument("--intervals", action="store_true")
    parser.add_argument("--output-dir", required=True, help="takes totals only")
    part = parser.add_mutually_exclusive_group()
    part.add_argument("--whole-only", action="store_true")
    part.add_argument("--skip-whole", action="store_true", help="read the whole run's files")
    args = parser.parse_args(argv)
    levels = [int(level) for level in args.levels.split(",")]
    levels = run_unit.check_levels(levels, args.intervals)
    dataset = os.path.abspath(args.dataset)
    args.work_dir = state_groups.check_work_dir(args.work_dir, args.output_dir)
    os.makedirs(args.work_dir, exist_ok=True)

    if args.whole_only:
        with tempfile.TemporaryDirectory(dir=args.work_dir) as export:
            files, columns = whole_run(dataset, levels, export, args.intervals)
        _save_whole(files, columns, args.output_dir, args.work_dir)
        return 0
    if args.skip_whole:
        whole, whole_columns = _load_whole(args.output_dir, args.work_dir, levels)
    else:
        with tempfile.TemporaryDirectory(dir=args.work_dir) as own:
            # In a process of its own, so its memory is free before the groups
            # start. The last --work-dir wins.
            command = [*argv, "--work-dir", os.path.abspath(own), "--whole-only"]
            subprocess.run(
                [sys.executable, "-m", "analysis.check_state_groups", *command], check=True
            )
            whole, whole_columns = _load_whole(args.output_dir, own, levels)

    plan = state_groups.cut(dataset, args.work_dir, args.groups, max_people=sys.maxsize)
    pooled = {}
    try:
        constants = national_constants.first_pass(
            plan, dataset_end_year=national_constants.end_year(args)
        )
        unit = run_unit.run_unit(
            plan, constants, levels, args.work_dir, args.intervals, keep_pooled=pooled
        )
    finally:
        state_groups.delete(plan)
    upload.write(unit, os.path.join(args.output_dir, "unit.json"), upload.UNIT)
    grouped = joined_files({"unit.json": unit}, args.intervals)
    upload.write(grouped, os.path.join(args.output_dir, GROUPED), upload.COMPARED)
    return 1 if report(whole, grouped, household_gap(whole_columns, pooled, levels)) else 0


if __name__ == "__main__":
    sys.exit(main())
