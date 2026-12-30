"""Turn the units that separate jobs ran in groups of states into the sweep's files.

Each unit is ``run_unit``'s output: one or more shift levels as national and
state totals. This subtracts the baseline, builds the rows, and writes what a
whole run writes, with ``compute_shift_sweep``'s own functions. It needs no
engine and no data file.

    python -m analysis.join_units SWEEP.json UNIT.json UNIT.json ... \\
        [--levels 0,10,20] [--payroll-output P.json] [--charts-output C.json] \\
        [--intervals-output I.json]

- ``SWEEP.json`` has ``compute_shift_sweep``'s format, with the decile impacts
  that ``compute_decile_impacts`` adds. Its metadata also says how the units ran.
- ``--payroll-output`` has ``state_payroll_by_state``'s format.
- ``--charts-output`` has ``income_distribution_breakdown``'s, less the record
  of a household export, which a run in groups doesn't keep.
- ``--intervals-output`` holds sampling intervals, including each state's change
  with and without its own payroll taxes.

It writes nothing unless the units hold one run: the same data file, engine,
settings, code commit, horizon and national constants, from committed code,
with one baseline and each level once. Each unit must hold every part, and its
states, deciles, charts and interval must add up to its own totals. Units may
use different numbers of groups. Jobs that each work out the constants may do so
on different days, and their totals may differ by one part in a billion.
"""

from __future__ import annotations

import argparse
import json
import math
import sys

from . import compute_shift_sweep as sweep
from . import state_payroll_by_state, upload
from .compare_shift_sweeps import SHIFT_GRID
from .compute_decile_impacts import impacts_table
from .fiscal import net_fiscal_impact
from .income_distribution_breakdown import payload_problems
from .join_sweep import leaves
from .metrics import results
from .national_constants import RELATIVE_TOLERANCE, record_problems
from .run_record import DIRTY, is_sha256, without_location
from .run_unit import check_interval_measures_the_line, check_levels
from .state_groups import STATES

#: What a unit's own record must hold (``run_record``).
REQUIRED = (
    "run_date",
    "policyengine_us_version",
    "policyengine_version",
    "policyengine_core_version",
    "dataset_sha256",
    "code_commit",
    "labor_income_vars",
)
#: What must be the same in every unit, beside the metadata.
SHARED = ("study", "year", "dataset_end_year", "constants")


def _differences(ours, theirs):
    """Paths that only one side has, or whose values differ.

    Jobs may each add up the national totals, on processors that round differently:
    only those may differ, by ``RELATIVE_TOLERANCE``.
    """

    def same(path, a, b):
        if path.startswith("constants.totals.") and type(a) is type(b) is float:
            return math.isclose(a, b, rel_tol=RELATIVE_TOLERANCE, abs_tol=0)
        return a == b

    left, right = dict(leaves(ours)), dict(leaves(theirs))
    return sorted(
        path
        for path in left.keys() | right.keys()
        if path not in left or path not in right or not same(path, left[path], right[path])
    )


def _shared(unit):
    """The parts of a unit that every unit of one run holds alike.

    One data file may sit at another path on each machine: its sha256 is compared.
    Each job may work out the national constants itself, so their date and number of
    groups may differ.
    """
    shared = {
        "repays_credit": bool(unit["levels"]) and _repays(unit["levels"][0]),
        "metadata": unit["metadata"],
        **{key: unit.get(key) for key in SHARED},
    }
    constants = {k: v for k, v in shared["constants"].items() if k != "groups"}
    for part in (shared, constants):
        record = {k: v for k, v in part["metadata"].items() if k != "run_date"}
        part["metadata"] = without_location(record, record.get("dataset_sha256"))
    return {**shared, "constants": constants}


def _repays(level):
    """Whether a level holds any of the engine's repaid advance credit."""
    return not upload.REPAID_CREDIT.keys().isdisjoint(level.get("components") or ())


def _incomplete(unit, alternative=False):
    """What a unit lacks, or says two ways, as messages.

    A state or an amount left out of one level would count as zero in its change.
    """
    constants, metadata = unit["constants"], unit["metadata"]
    found = [
        f"{key} is {value!r}, and its constants say {constants.get(key)!r}"
        for key, value in (("study", unit.get("study")), ("year", unit.get("year")))
        if value != constants.get(key)
    ]
    if metadata.get("year") != unit.get("year"):
        found.append(f"metadata.year is {metadata.get('year')!r}, not {unit.get('year')!r}")
    found += upload.missing(constants.get("totals"), upload.TOTALS, "constants.totals")
    for key in (("groups",) if alternative else ("baseline_fact_sums", "groups")):
        found += upload.missing(unit.get(key), upload.UNIT[key], key)
    states = sorted(s for group in unit.get("groups") or () for s in group.get("states") or ())
    if states != sorted(STATES):
        found.append("the groups don't hold each state once")
    shifts = [level["shift_pct"] for level in unit["levels"]]
    for shift, level in zip(shifts, unit["levels"]):
        fields = upload.ALTERNATIVE_LEVEL if alternative else upload.LEVEL
        found += upload.missing(level, fields, f"level {shift}")
        # In the nation's amounts, in every state's and in every level, or in none.
        needed = upload.REPAID_CREDIT.keys() if _repays(unit["levels"][0]) else set()
        parts = [(level.get("components") or {}, needed)] + [
            (state or {}, needed & upload.STATE_COMPONENTS.keys())
            for state in (level.get("states") or {}).values()
        ]
        if any(upload.REPAID_CREDIT.keys() & part.keys() != names for part, names in parts):
            found.append(f"level {shift}: the repaid advance credit is in only some of its parts")
        if alternative:
            continue
        deciles = [row.get("decile") for row in level.get("deciles") or ()]
        if deciles != list(range(1, 11)):
            found.append(f"level {shift}: its deciles aren't 1 to 10")
    if not alternative and 0 in shifts:
        charts = {k: v for k, v in upload.CHARTS.items() if k != "source"}
        found += upload.missing(unit.get("income_charts"), charts, "income_charts")
    elif "income_charts" in unit:
        found.append("it holds the baseline's income charts and not the baseline")
    if "interval" in unit:
        found += upload.missing(unit["interval"], upload.INTERVAL, "interval")
        if len(shifts) != 2 or min(shifts) != 0:
            found.append("an interval needs the baseline and one shift in its unit")
        elif (unit["interval"] or {}).get("shift_pct") != max(shifts):
            found.append("its interval isn't for its shift")
    # With a part missing there is nothing to add up.
    return found or _inconsistent(unit, alternative)


#: Amounts that a level holds for the nation and for each state: the nation's
#: name, and the state's.
IN_STATES = {
    **{
        name: name
        for name in (
            "household_tax_before_refundable_credits",
            "household_refundable_tax_credits",
            "household_benefits",
            "eitc",
            "snap",
            "tanf",
            *upload.HEALTH,
        )
    },
    "state_tax_before_refundable_credits": "household_state_tax_before_refundable_credits",
    "state_refundable_credits": "household_refundable_state_tax_credits",
    "state_benefits": "household_state_benefits",
    "fed_capital_gains_tax": "capital_gains_tax",
    "fed_alternative_minimum_tax": "alternative_minimum_tax",
    "fed_net_investment_income_tax": "net_investment_income_tax",
}


def differs(parts, whole, floor=1000):
    return abs(parts - whole) > max(floor, 1e-6 * abs(whole))


def weight_problems(states, baseline):
    return [
        f"{state} household_weight differs from baseline"
        for state, row in states.items()
        if differs(row["household_weight"], baseline[state]["household_weight"], 0)
    ]


def amount_problems(revenue, states, measures, distribution):
    found = []
    for place, row in (("nation", revenue), *states.items()):
        if differs(row["federal_health"] + row["state_health"], row["health_total"]):
            found.append(f"{place} federal_health and state_health differ from health_total")
    for income in ("net_income", "market_income"):
        if differs(measures[f"{income}_total"], revenue[f"household_{income}"]):
            found.append(f"{income}_total differs from household_{income}")
    if not 0 <= measures["people_in_poverty"] <= measures["people"]:
        found.append("people_in_poverty outside bounds for people")
    for suffix in ("", "_including_health_benefits"):
        field = f"decile_shares{suffix}"
        if measures[f"net_income{suffix}_total"] and differs(sum(distribution[field]), 1, 0):
            found.append(f"{field} do not sum to one")
    return found


def payroll_parts(level):
    components = level["components"]
    payroll = level["payroll_states"].values()
    employer = components["employer_social_security_tax"] + components["employer_medicare_tax"]
    for name in upload.PAYROLL_TAXES.split():
        total = sum(row[name] for row in payroll)
        if name in components:
            yield f"payroll_states {name}", total, components[name]
        if name.startswith("employer_"):
            employer += total
    yield "payroll_states and federal parts of employer_payroll_tax", employer, components[
        "employer_payroll_tax"
    ]


def _inconsistent(unit, alternative):
    """Where a unit's parts don't add up to its own totals, as messages."""
    levels = {level["shift_pct"]: level for level in unit["levels"]}
    found = []
    if not alternative:
        facts = unit["baseline_fact_sums"]
        if not 0 <= facts["households_with_positive_capital_income"] <= facts["households"]:
            found.append("households_with_positive_capital_income outside bounds for households")
        for kind in ("labor_income", "capital_income"):
            total = sum(unit["constants"]["totals"][kind].values())
            if not math.isclose(facts[f"positive_{kind}"], total, rel_tol=RELATIVE_TOLERANCE):
                found.append(f"baseline_fact_sums.positive_{kind} differs from constants")
    for shift, level in sorted(levels.items()):
        components = level["components"]
        states = level["states"].values()
        counts = []
        dollars = [
            *(
                (f"the states' {theirs}", sum(state[theirs] for state in states), components[name])
                for name, theirs in IN_STATES.items()
            ),
            *(
                (f"the states' {name}", sum(state[name] for state in states), components[name])
                for name in upload.REPAID_CREDIT.keys() & upload.STATE_COMPONENTS.keys()
                if name in components
            ),
        ]
        if not alternative:
            results, deciles = level["results"], level["deciles"]
            found.extend(
                f"level {shift}: {problem}"
                for problem in amount_problems(
                    components, level["states"], results, level["distribution"]
                )
            )
            dollars.extend(payroll_parts(level))
            households = results["households"]
            counts = [
                ("the states' households", sum(s["household_weight"] for s in states), households),
                ("the deciles' households", sum(row["weight"] for row in deciles), households),
            ]
            dollars.append((
                "the deciles' income", sum(row["weight"] * row["mean_net"] for row in deciles),
                results["net_income_total"],
            ))
        # One part in a million, or $1,000 where a total is near zero.
        found += [
            f"level {shift}: {name} don't add up to the nation's"
            for sums, least in ((counts, 0), (dollars, 1e3))
            for name, parts, whole in sums
            if differs(parts, whole, least)
        ]
    if not alternative and 0 in levels:
        baseline = levels[0]
        found += [
            f"income_charts: {problem}"
            for problem in payload_problems(
                unit["income_charts"], baseline["components"], baseline["results"]["households"]
            )
        ]
    if "interval" in unit:
        try:
            check_interval_measures_the_line(
                unit["interval"], levels[0], levels[unit["interval"]["shift_pct"]]
            )
        except ValueError as error:
            found.append(f"interval: {error}")
    return found


def unit_problems(name, unit, committed=True, alternative=False):
    """Check one unit against its own record, constants and totals."""
    metadata = unit["metadata"]
    found = [f"metadata.{key} is missing" for key in REQUIRED if not metadata.get(key)]
    digest = metadata.get("dataset_sha256")
    if digest and not is_sha256(digest):
        found.append(f"metadata.dataset_sha256 is {digest!r}, not a sha256")
    if committed and str(metadata.get("code_commit") or "").endswith(DIRTY):
        found.append("the code had uncommitted changes")
    if not unit["constants"]["metadata"].get("run_date"):
        found.append("constants.metadata.run_date is missing")
    found += record_problems(unit["constants"], metadata, unit["dataset_end_year"])
    found += _incomplete(unit, alternative)
    return [f"{name}: {problem}" for problem in found]


def problems_in(units, levels, committed=True):
    """Why the units don't make one run, as messages. ``units`` maps names to contents.

    ``committed=False`` lets code with uncommitted changes pass, for a test.
    """
    if not units:
        return ["no units to join"]
    found = []
    for name, unit in units.items():
        found += unit_problems(name, unit, committed)
    (first_name, first), *others = units.items()
    for name, unit in others:
        differs = _differences(_shared(first), _shared(unit))
        if differs:
            found.append(f"{first_name} and {name} differ in {', '.join(differs[:5])}")
    try:
        check_levels(levels, intervals=False)
    except ValueError as error:
        found.append(f"the levels asked for: {error}")
    held = sorted(level["shift_pct"] for unit in units.values() for level in unit["levels"])
    if held != sorted(levels):
        found.append(f"the units hold levels {held}, not {sorted(levels)}")
    repeated = sorted({level for level in held if held.count(level) > 1} - {0})
    if repeated:
        found.append(f"more than one unit holds {repeated}")
    if held.count(0) != 1:
        found.append(f"expected one baseline, found {held.count(0)}")
    if not found:
        baseline = next(
            level["states"] for u in units.values() for level in u["levels"] if level["shift_pct"] == 0
        )
        found.extend(
            f"{name}: level {level['shift_pct']}: {problem}"
            for name, unit in units.items()
            for level in unit["levels"]
            for problem in weight_problems(level["states"], baseline)
        )
    return found


def _match_flags(level):
    check = level["federal_match_check"]
    return None if check is None else {name: value / 1e9 for name, value in check.items()}


def sweep_file(units):
    """The sweep's file from units ``problems_in`` found nothing wrong with."""
    levels = sorted(
        (level for unit in units.values() for level in unit["levels"]),
        key=lambda level: level["shift_pct"],
    )
    baseline = levels[0]
    baseline_unit = next(
        unit for unit in units.values() if any(v["shift_pct"] == 0 for v in unit["levels"])
    )
    rows = []
    for level in levels:
        pct = level["shift_pct"]
        fiscal_fields, state_deltas = sweep._zero_fiscal_row(), {}
        if pct:
            fiscal_fields = sweep._fiscal_row(
                net_fiscal_impact(level["components"], baseline["components"])
            )
            state_deltas = sweep._state_delta_rows(level["states"], baseline["states"])
        rows.append(
            sweep._scenario_row(
                pct,
                results("", level["results"], level["distribution"]),
                fiscal_fields,
                state_deltas,
                [],
                _match_flags(level),
                level["medicaid_relative_index_max_abs_diff"],
            )
        )
    first = next(iter(units.values()))
    return {
        "year": first["year"],
        "metadata": {
            **first["metadata"],
            "run_date": min(unit["metadata"]["run_date"] for unit in units.values()),
            "baseline_facts": {
                **sweep._facts_from_sums(baseline_unit["baseline_fact_sums"]),
                "decile_impacts": impacts_table(
                    {level["shift_pct"]: level["deciles"] for level in levels}
                ),
            },
            "state_groups": {
                "dataset_end_year": first["dataset_end_year"],
                "national_totals": first["constants"]["totals"],
                "units": [
                    {
                        "shift_pcts": sorted(level["shift_pct"] for level in unit["levels"]),
                        "run_date": unit["metadata"]["run_date"],
                        "groups": len(unit["groups"]),
                    }
                    for unit in units.values()
                ],
            },
        },
        "scenarios": rows,
    }


def payroll_file(units):
    """``state_payroll_by_state``'s file from the same units."""
    levels = {
        level["shift_pct"]: level["payroll_states"]
        for unit in units.values()
        for level in unit["levels"]
    }
    metadata = next(iter(units.values()))["metadata"]
    record = ("run_date", "labor_income_vars", "code_commit", "dataset_sha256")
    return state_payroll_by_state.run_output(
        levels[0],
        {pct: totals for pct, totals in sorted(levels.items()) if pct},
        {
            **{key: metadata[key] for key in record},
            "policyengine_bundle": metadata["policyengine_bundle"],
        },
    )


def interval_file(units):
    """Every unit's sampling intervals, with the run's record."""
    found = [unit for unit in units.values() if "interval" in unit]
    if not found:
        raise ValueError("no unit holds an interval")
    return {
        "year": found[0]["year"],
        "metadata": found[0]["metadata"],
        "intervals": [unit["interval"] for unit in found],
    }


def charts_file(units):
    """The baseline income charts' file, which the baseline's unit holds."""
    return next(unit["income_charts"] for unit in units.values() if "income_charts" in unit)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output")
    parser.add_argument("units", nargs="+")
    parser.add_argument(
        "--levels", help="comma-separated levels the units must hold (default 0 to 100 by 10)"
    )
    parser.add_argument("--payroll-output")
    parser.add_argument("--charts-output")
    parser.add_argument("--intervals-output")
    args = parser.parse_args(argv)
    if len(set(args.units)) != len(args.units):
        parser.error("a unit is listed twice")
    units = {}
    for path in args.units:
        with open(path) as source:
            units[path] = json.load(source)
        # Before anything prints a part of it.
        upload.check(units[path], upload.UNIT, path)
    levels = [int(level) for level in args.levels.split(",")] if args.levels else SHIFT_GRID
    problems = problems_in(units, levels)
    if problems:
        print(f"NOT JOINED ({len(problems)} problems):")
        for problem in problems[:40]:
            print(f"  {problem}")
        return 1
    files = [(args.output, sweep_file(units), upload.SWEEP)]
    for path, build, fields in (
        (args.payroll_output, payroll_file, upload.PAYROLL),
        (args.charts_output, charts_file, upload.CHARTS),
        (args.intervals_output, interval_file, upload.INTERVALS),
    ):
        if path:
            files.append((path, build(units), fields))
    for path, contents, fields in files:
        upload.write(contents, path, fields)
        print(f"Saved to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
