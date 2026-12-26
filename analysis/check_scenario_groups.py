"""Run the 2030 scenarios on a whole file and in groups of states, and compare them.

    python -m analysis.check_scenario_groups --dataset PATH.h5 --groups 6 \\
        --work-dir DIR --output-dir OUT

It needs the memory of a whole run, so it is for a small file or a large machine.
It prints the names of the fields that differ and the sizes of the gaps, never a
poverty rate, an income share or an amount that could be one household's income.
"""

import argparse
import math
import os
import tempfile
from unittest.mock import patch

import numpy as np

from . import compute_ai_scenarios as runner
from . import join_scenario_units, national_constants, run_scenario_unit, state_groups, upload
from .check_state_groups import HOUSEHOLD_TOLERANCE, INCOMES, TOLERANCE, TRILLIONS_TOLERANCE
from .join_sweep import leaves

#: How far a large amount may differ, as a share of it. A whole run adds up its
#: wage spread's constant person by person in logs, and the rounding grows with
#: the number of people: about 1e-12 for a million.
RELATIVE_TOLERANCE = 1e-10
#: A few steps of the float32 values policyengine-core stores.
FLOAT32_STEPS = 5e-7


def differences(whole, grouped):
    """The entries that differ, and the largest gap that passes.

    It leaves out the date and the record of grouping.
    """
    def entries(result):
        return {path: value for path, value in leaves(result)
                if path != "metadata.run_date" and not path.startswith("metadata.state_groups")}

    left, right = entries(whole), entries(grouped)
    problems = [f"{path} missing" for path in sorted(left.keys() ^ right.keys())]
    largest = 0.0
    for path in left.keys() & right.keys():
        x, y = left[path], right[path]
        if all(type(v) in (int, float, np.float64) for v in (x, y)):
            gap = abs(x - y)
            absolute = TRILLIONS_TOLERANCE if path.endswith("_t") else TOLERANCE
            if not math.isfinite(gap) or gap > max(absolute, abs(x) * RELATIVE_TOLERANCE):
                problems.append(f"{path}: gap {gap:.6g}")
            else:
                largest = max(largest, gap)
        elif x != y or type(x) is not type(y):
            problems.append(f"{path} differs")
    return sorted(problems), largest


def whole_run(dataset, **options):
    """Keep incomes from each simulation in run order."""
    columns = []
    original = runner._metric_parts

    def keep(sim, year):
        result = original(sim, year)
        columns.append(run_scenario_unit.household_columns(sim))
        return result

    with patch.object(runner, "_metric_parts", keep):
        result = runner.run_ai_scenarios(
            dataset=dataset, allow_unmanaged=True, checkpoint_path=None,
            verbose=False, **options
        )
    return result, columns


def household_gap(whole, pooled):
    """The largest gap in a household's income beyond float32 rounding, in dollars."""
    if not np.array_equal(whole["household_id"], pooled["household_id"]):
        raise ValueError("household order differs")
    pairs = [(whole[k].astype(float), pooled[k].astype(float)) for k in INCOMES]
    return float(np.max([np.abs(x - y) - FLOAT32_STEPS * np.abs(x) for x, y in pairs]).clip(0))


def report(whole, grouped, gap):
    """Print what differs. Returns 1 if anything does."""
    problems, largest = differences(whole, grouped)
    print(f"Largest passing gap in field units {largest:.9g}")
    if gap < HOUSEHOLD_TOLERANCE:
        print(f"Largest household income gap beyond rounding in dollars {gap:.9g}")
    else:
        # Without the amount: it can be one household's whole income.
        problems.insert(0, "a household's income differs by a cent or more beyond rounding")
    for problem in problems:
        print(problem)
    return int(bool(problems))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    national_constants.add_group_options(parser, keep=False)
    runner.add_parameter_arg(parser)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    overrides = runner.parse_parameter_overrides(parser, args.parameter)
    work = state_groups.check_work_dir(args.work_dir, args.output_dir)
    os.makedirs(work, exist_ok=True)
    dataset = os.path.abspath(args.dataset)
    whole, columns = whole_run(dataset, parameter_overrides=overrides)
    upload.write(whole, os.path.join(args.output_dir, "whole.json"), upload.AI_SCENARIOS)
    saved, gaps = [], []
    with tempfile.TemporaryDirectory(dir=work) as folder:
        plan = state_groups.cut(dataset, folder, args.groups)
        constants = national_constants.first_pass(
            plan, "ai_scenarios", national_constants.end_year(args, "ai_scenarios")
        )
        for key, reference in zip(run_scenario_unit.keys(), columns, strict=True):
            pooled = {}
            saved.append(run_scenario_unit.run_unit(
                plan, constants, key, folder, parameter_overrides=overrides, keep_pooled=pooled
            ))
            gaps.append(household_gap(reference, pooled))
    grouped = join_scenario_units.join(saved, committed=False)
    upload.write(grouped, os.path.join(args.output_dir, "grouped.json"), upload.AI_SCENARIOS)
    return report(whole, grouped, np.max(gaps))


if __name__ == "__main__":
    raise SystemExit(main())
