"""Add up the few national numbers a run in groups of states needs before it starts.

The income shift frees one share of the country's labor income and scales
everyone's capital income by one factor, 1 + share x labor / capital. A group
of states can't see the country's totals, so this first pass adds them up over
the groups, and ``run_unit`` passes them to every group. It calculates inputs
only, so it takes minutes.

The 2030 scenarios (``--study ai_scenarios``) scale income by growth rates that
need no national total, but a wage spread raises each person's labor income y to
the power lambda and rescales it so that the country's total still hits its
target. Two sums for each lambda set that constant: y, and y (y^(lambda-1) - 1).
``run_scenario_unit`` passes the constant to every group.

    python -m analysis.national_constants --dataset PATH.h5 --work-dir DIR \\
        --output OUT/constants.json [--study ai_scenarios]

The output holds each total by income variable, the data file's sha256, the
engine, the code commit and the last year the data are aged to. Each unit
adds up the same totals from its own groups and refuses to finish unless they
match to one part in a billion, which catches a missing state, another file
and a changed list of income variables.

A study is an entry in ``STUDIES``: its year, and a function that returns
weighted totals of one simulation. Every total must add up across groups.
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
from importlib.metadata import version
from typing import Callable, NamedTuple

import numpy as np

from . import ai_scenarios as ai, scenario_list, state_groups, upload
from .constants import CAPITAL_INCOME_VARS, YEAR
from .labor_inputs import LABOR_VARS
from .run_record import run_record, run_source

#: How closely the groups' totals must match the first pass's.
RELATIVE_TOLERANCE = 1e-9

#: What the constants and a unit must share, by key of ``metadata``.
SHARED_RECORD = (
    "dataset_sha256",
    "code_commit",
    "policyengine_version",
    "policyengine_us_version",
    "policyengine_core_version",
    "labor_income_vars",
)


class NationalTotals(NamedTuple):
    """The whole file's positive labor and capital income, in dollars."""

    labor: float
    capital: float


class Study(NamedTuple):
    year: int
    totals: Callable


def positive_totals(sim, variables, year):
    """The weighted total of each variable's positive amounts, in dollars."""
    totals = {}
    for variable in variables:
        result = sim.calculate(variable, period=year)
        values = np.asarray(result, dtype=float)
        weights = np.asarray(result.weights, dtype=float)
        totals[variable] = float((np.where(values > 0, values, 0.0) * weights).sum())
    return totals


def shift_totals(sim, lambdas=()):
    """What the income shift needs: the income it cuts and the income it scales.

    It has no wage spread, so it ignores ``lambdas``.
    """
    return {
        "labor_income": positive_totals(sim, LABOR_VARS, YEAR),
        "capital_income": positive_totals(sim, CAPITAL_INCOME_VARS, YEAR),
    }


def scenario_totals(sim, lambdas):
    """The scenarios' income by variable, and the two sums behind each wage spread.

    A spread's key is ``repr(lambda)``, which a JSON file gives back exactly.
    """
    _, labor, weights = ai._labor_totals(sim, ai.TARGET_YEAR)
    return {
        "labor_income": positive_totals(sim, ai.LABOR_INCOME_VARS, ai.TARGET_YEAR),
        "capital_income": positive_totals(sim, ai.CAPITAL_INCOME_VARS, ai.TARGET_YEAR),
        "spreads": {
            repr(lam): ai.spread_totals(labor, weights, lam)
            for lam in lambdas if lam != 1
        },
    }


STUDIES = {
    "income_shift": Study(YEAR, shift_totals),
    "ai_scenarios": Study(ai.TARGET_YEAR, scenario_totals),
}


def require_study(constants, name):
    """Refuse another study's constants. ``upload.check`` lets missing fields pass."""
    if constants.get("study") != name or constants.get("year") != STUDIES[name].year:
        raise ValueError(f"expected {name} constants for {STUDIES[name].year}")


def national_totals(totals):
    """``NationalTotals`` from ``shift_totals``'s result, added up over the groups."""
    return NationalTotals(
        sum(totals["labor_income"].values()), sum(totals["capital_income"].values())
    )


def add_up(parts):
    """Add numbers held in dictionaries of one shape, key by key."""
    first = parts[0]
    if isinstance(first, dict):
        for part in parts[1:]:
            if part.keys() != first.keys():
                raise ValueError(
                    f"the groups hold different numbers: {sorted(part.keys() ^ first.keys())}"
                )
        return {key: add_up([part[key] for part in parts]) for key in first}
    total = float(sum(parts))
    if not np.isfinite(total):
        raise ValueError("a group's total isn't a finite number")
    return total


def total_problems(totals, expected, path=""):
    """Where the groups' own totals miss the first pass's, as messages."""
    if isinstance(expected, dict):
        if not isinstance(totals, dict) or totals.keys() != expected.keys():
            return [f"{path or 'the totals'} cover other variables than the first pass"]
        return [
            problem
            for key in expected
            for problem in total_problems(totals[key], expected[key], f"{path}.{key}".strip("."))
        ]
    if abs(totals - expected) > RELATIVE_TOLERANCE * abs(expected):
        return [f"{path}: the groups hold ${totals:,.2f} and the first pass ${expected:,.2f}"]
    return []


def record_problems(constants, metadata, dataset_end_year):
    """Where a run's file, code, engine or horizon differs from the first pass's.

    Also names a study this code doesn't know, or one with another year.
    """
    study = STUDIES.get(constants.get("study"))
    found = []
    if study is None:
        found.append(f"study: the first pass ran {constants.get('study')!r}")
    elif constants.get("year") != study.year:
        found.append(f"year: {study.year} here and {constants.get('year')!r} in the first pass")
    ours = {**metadata, "dataset_end_year": dataset_end_year}
    theirs = {**constants["metadata"], "dataset_end_year": constants["dataset_end_year"]}
    return found + [
        f"{key}: {ours.get(key)!r} here and {theirs.get(key)!r} in the first pass"
        for key in (*SHARED_RECORD, "dataset_end_year")
        if ours.get(key) != theirs.get(key)
    ]


def simulate(path, dataset_end_year=None, parameter_overrides=None, sha256=None):
    """A simulation of one explicit local data file, aged to ``dataset_end_year``.

    None ages the data to the engine's last year. policyengine-us 1.764.6 has
    no other choice. With ``sha256``, refuses a file that isn't the one cut:
    the results name the source file, not the group's.
    """
    from .policyengine_runtime import managed_us_microsimulation, policyengine_bundle

    options = {}
    if dataset_end_year is not None:
        options["dataset_end_year"] = dataset_end_year
    if parameter_overrides:
        options["parameter_overrides"] = parameter_overrides
    sim = managed_us_microsimulation(dataset=path, allow_unmanaged=True, **options)
    if sha256 is not None:
        loaded = run_source(policyengine_bundle(sim))["dataset_sha256"]
        if loaded != sha256:
            raise RuntimeError(f"{path} changed since it was cut: sha256 {loaded}, not {sha256}")
    return sim


def first_pass(plan, study="income_shift", dataset_end_year=None, units=None):
    """The constants file for ``plan``'s groups (``state_groups.cut``).

    ``units`` lists the scenarios, as ``scenario_units`` does by default. The
    income shift ignores it.
    """
    chosen = STUDIES[study]
    lambdas = []
    if study == "ai_scenarios":
        from .compute_ai_scenarios import scenario_units

        units = scenario_units() if units is None else units
        lambdas = sorted({s.inequality_lambda for _, s, _ in units} - {1})
    parts = []
    for group in plan["groups"]:
        sim = simulate(group["file"], dataset_end_year, sha256=group["sha256"])
        if study == "ai_scenarios":
            require_medicaid_pricing(sim)
        parts.append(chosen.totals(sim, lambdas))
        del sim
        # A simulation refers to itself, so its memory waits for the collector.
        gc.collect()
        print(f"added up states {group['states']}", flush=True)
    source = plan["source"]
    return {
        "study": study,
        "year": chosen.year,
        "dataset_end_year": dataset_end_year,
        "groups": len(plan["groups"]),
        "totals": add_up(parts),
        "metadata": {
            **run_record({"runtime_dataset_sha256": source["sha256"]}),
            "dataset_name": source["name"],
            "dataset_uri": source["path"],
            "policyengine_version": version("policyengine"),
            "policyengine_us_version": version("policyengine-us"),
            "policyengine_core_version": version("policyengine-core"),
        },
    }


def require_medicaid_pricing(sim):
    """Refuse an engine whose scenarios need the whole country's Medicaid denominators."""
    from .health_tanf import prices_medicaid_at_baseline_itself

    if not prices_medicaid_at_baseline_itself(sim):
        raise ValueError("grouped scenarios require baseline Medicaid pricing in the model")


def add_group_options(parser, keep=True):
    """The options this script shares with the scripts that run units."""
    parser.add_argument("--dataset", required=True, help="an explicit local .h5")
    parser.add_argument("--groups", type=int, default=state_groups.GROUPS)
    parser.add_argument(
        "--dataset-end-year",
        type=int,
        help="the last year to age the data to (default: the study's year); 0 for the "
        "engine's own last year",
    )
    parser.add_argument(
        "--work-dir",
        required=True,
        help="where the group files go: household records, so not in the output's folder",
    )
    if keep:
        parser.add_argument(
            "--keep-groups", action="store_true", help="leave group files for another step"
        )


def end_year(args, study="income_shift"):
    if args.dataset_end_year is None:
        return STUDIES[study].year
    return args.dataset_end_year or None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_group_options(parser)
    parser.add_argument("--study", choices=sorted(STUDIES), default="income_shift")
    parser.add_argument("--scenarios", metavar="FILE.json")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    scenarios = args.study == "ai_scenarios"
    if scenarios and args.keep_groups:
        parser.error("--keep-groups applies only to income_shift")
    if args.scenarios is not None and not scenarios:
        parser.error("--scenarios requires --study ai_scenarios")
    units = scenario_list.load(args.scenarios) if args.scenarios is not None else None
    args.work_dir = state_groups.check_work_dir(args.work_dir, os.path.dirname(args.output))
    plan = state_groups.cut(args.dataset, args.work_dir, args.groups)
    try:
        constants = first_pass(plan, args.study, end_year(args, args.study), units)
    finally:
        if not args.keep_groups:
            state_groups.delete(plan)
    upload.write(constants, args.output, upload.AI_CONSTANTS if scenarios else upload.CONSTANTS)
    print(f"Saved to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
