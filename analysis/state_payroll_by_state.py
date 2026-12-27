"""Payroll taxes by state across the labor-to-capital income shift.

The shift sweep's state lines count each state's income and use tax, credits,
benefits and health coverage. Payroll taxes that states and localities levy sit
elsewhere: workers' state payroll taxes (such as California's State Disability
Insurance) in a line outside both, and employers' state unemployment and other
state and local payroll taxes inside employer payroll tax, in the federal line.
The federal Additional Medicare Tax also sits outside the federal line.

This computes, for every shift and state, those payroll taxes, so each can be
charged to the government that levies it. Payroll taxes depend on earnings and
not on how Medicaid prices enrollees, so one run serves every multiplier.

Run on the shift sweep's runtime and data, for example::

    python -m analysis.state_payroll_by_state --dataset PATH.h5 --allow-unmanaged \\
        --output analysis/outputs/state_payroll_by_state.json
"""

from __future__ import annotations

import argparse
import functools
import json
import os

import numpy as np

from .compute_shift_sweep import SHIFT_LEVELS
from .constants import YEAR
from .labor_capital_shift import _apply_shift
from .policyengine_runtime import managed_us_microsimulation, policyengine_bundle
from .run_record import require_same_source, run_record, run_source

OWN_PAYROLL = (
    "employee_state_payroll_tax",
    "employer_state_payroll_tax",
    "employer_local_payroll_tax",
)

VARIABLES = (
    *OWN_PAYROLL,
    "employer_federal_unemployment_tax",
    "additional_medicare_tax",
)


def totals_by_state(sim) -> dict[str, dict[str, float]]:
    """Weighted totals of VARIABLES by household state, in dollars."""
    state = np.asarray(sim.calculate("state_code_str", map_to="household", period=YEAR))
    weight = np.asarray(sim.calculate("household_weight", period=YEAR), dtype=float)
    codes = [str(code) for code in np.unique(state)]
    out = {code: {} for code in codes}
    for var in VARIABLES:
        values = np.asarray(sim.calculate(var, map_to="household", period=YEAR), dtype=float)
        if not np.all(np.isfinite(values)):
            raise ValueError(f"{var} has non-finite values")
        weighted = values * weight
        for code in codes:
            out[code][var] = float(weighted[state == code].sum())
    return out


def changes(scenario: dict, baseline: dict) -> dict[str, dict[str, float]]:
    if scenario.keys() != baseline.keys():
        raise ValueError("the scenario's states differ from the baseline's")
    return {
        code: {
            f"{var}_change_b": (scenario[code][var] - baseline[code][var]) / 1e9
            for var in VARIABLES
        }
        for code in baseline
    }


def run(factory, levels=SHIFT_LEVELS, verbose=True) -> dict:
    baseline_sim = factory()
    bundle = policyengine_bundle(baseline_sim)
    source = run_source(bundle)
    record = run_record(bundle)
    baseline = totals_by_state(baseline_sim)
    del baseline_sim
    shifted = {}
    for pct in levels:
        if pct == 0:
            continue
        if verbose:
            print(f"{int(round(pct * 100))}% shift...", flush=True)
        sim = factory()
        require_same_source(source, policyengine_bundle(sim))
        branch, _ = _apply_shift(sim, f"payroll_{int(round(pct * 100))}", pct)
        shifted[int(round(pct * 100))] = totals_by_state(branch)
        del branch, sim
    return run_output(baseline, shifted, {**record, "policyengine_bundle": bundle})


def run_output(baseline: dict, shifted: dict, metadata: dict) -> dict:
    """The output file, from ``totals_by_state`` of the baseline and of each shift, by percent."""
    rows = [{"shift_pct": 0, "states": changes(baseline, baseline)}]
    rows += [
        {"shift_pct": pct, "states": changes(totals, baseline)} for pct, totals in shifted.items()
    ]
    for row in rows:
        row["national"] = {
            key: sum(state[key] for state in row["states"].values())
            for key in next(iter(row["states"].values()))
        }
    return {
        "year": YEAR,
        "variables": list(VARIABLES),
        "baseline_b": {
            code: {var: value / 1e9 for var, value in values.items()}
            for code, values in baseline.items()
        },
        "metadata": metadata,
        "scenarios": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset")
    parser.add_argument("--allow-unmanaged", action="store_true")
    parser.add_argument(
        "--levels", help="comma-separated shift percentages (default 0 to 100 by 10)"
    )
    parser.add_argument(
        "--output",
        default=os.path.join(os.path.dirname(__file__), "outputs", "state_payroll_by_state.json"),
    )
    args = parser.parse_args(argv)
    factory = functools.partial(
        managed_us_microsimulation, dataset=args.dataset, allow_unmanaged=args.allow_unmanaged
    )
    levels = (
        [int(level) / 100 for level in args.levels.split(",")] if args.levels else SHIFT_LEVELS
    )
    result = run(factory, levels)
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(result, f, indent=2)
    print(f"Saved to {args.output}")


if __name__ == "__main__":
    main()
