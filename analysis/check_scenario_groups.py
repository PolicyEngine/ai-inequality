"""Compare whole and grouped 2030 scenarios on one local file."""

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


def differences(whole, grouped):
    """Compare every entry except the date and the record of grouping."""
    def entries(result):
        metadata = {k: v for k, v in result["metadata"].items()
                    if k not in ("state_groups", "run_date")}
        return dict(leaves({**result, "metadata": metadata}))

    left, right = entries(whole), entries(grouped)
    problems = [f"{path} missing" for path in sorted(left.keys() ^ right.keys())]
    largest = 0.0
    for path in left.keys() & right.keys():
        x, y = left[path], right[path]
        if all(type(v) in (int, float, np.float64) for v in (x, y)):
            gap = abs(x - y)
            absolute = TRILLIONS_TOLERANCE if path.endswith("_t") else TOLERANCE
            if not math.isfinite(gap) or gap > max(absolute, abs(x) * 1e-12):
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
    if not np.array_equal(whole["household_id"], pooled["household_id"]):
        raise ValueError("household order differs")
    return float(np.max([np.abs(whole[k].astype(float) - pooled[k].astype(float))
                         for k in INCOMES]))


def report(whole, grouped, gap):
    problems, largest = differences(whole, grouped)
    print(f"Largest passing gap in field units {largest:.9g}")
    print(f"Largest household income gap in dollars {gap:.9g}")
    for problem in problems:
        print(problem)
    return int(bool(problems) or not gap < HOUSEHOLD_TOLERANCE)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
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
