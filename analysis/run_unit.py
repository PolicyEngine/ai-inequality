"""Run one level of the income shift in groups of whole states, and publish totals only.

A unit is one or more shift levels on one data file, 0 being the baseline. The
script cuts the file into groups (``state_groups``), simulates the groups one
after another, each in a process of its own, and adds up dollars and people.
Ginis, shares and deciles don't add up, so each group leaves a few columns per
household on this machine's disk; the script pools them in the file's order and
applies the functions a whole run applies. It then deletes them and writes one
JSON file of totals. ``join_units`` turns the units into the sweep's files.

    python -m analysis.run_unit --dataset PATH.h5 --constants constants.json \\
        --levels 0,10 --intervals --work-dir DIR --output OUT/unit.json

``--constants`` is ``national_constants``'s output for the same file, engine,
code and horizon. ``--intervals`` needs level 0 and one shift in the unit,
because it compares each person in the two. It reports state intervals both
with and without the state's own payroll taxes.

It refuses to write a file if the groups' income misses the first pass's, if a
household is missing or repeated, if a formula ranked households or chose its
method by which states are present, or if the file would hold a field that
``upload`` doesn't list.

Cutting, pooling and adding up know nothing of the income shift.
``_run_group``, ``_simulate_level``, ``_level_from_groups`` and
``check_one_factor`` do; ``run_scenario_unit`` holds the 2030 scenarios' own.
"""

from __future__ import annotations

import argparse
import contextlib
import gc
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

from . import (
    branch_arrays,
    compute_shift_sweep,
    health_tanf,
    national_constants,
    sampling_interval,
    shift_alternatives as alt,
    state_groups,
    upload,
)
from .compute_decile_impacts import _decile_stats, baseline_deciles
from .constants import CAPITAL_INCOME_VARS, YEAR
from .fiscal import (
    household_net_revenue,
    net_fiscal_impact,
    revenue_components,
    state_revenue_components,
)
from .labor_capital_shift import _apply_shift
from .metrics import distribution_measures, result_series, result_sums, weighted_series
from .policyengine_runtime import parse_parameter_overrides, run_with_deep_stack
from .run_record import ROOT
from .state_payroll_by_state import OWN_PAYROLL, totals_by_state

#: Formulas in policyengine-us that add up or rank across households, as its own
#: ``POPULATION_AGGREGATE_VARIABLES`` lists them. The Medicaid ones add up
#: within a state, so whole states hold them; the two deciles rank everyone.
STATE_AGGREGATES = frozenset(
    {
        "medicaid_slcsp_relative_cost_index",
        "medicaid_slcsp_state_average_cost_index",
        "medicaid_slcsp_state_denominator",
    }
)
#: Variables whose value in a group can differ from the whole country's: the
#: income deciles, and Medicaid's long-term-care income test, which takes
#: another route depending on which states the simulation holds.
CROSS_STATE_VARIABLES = frozenset(
    {
        "household_income_decile",
        "spm_unit_income_decile",
        "medicaid_ltss_individual_countable_income",
    }
)

#: Columns ``sampling_interval.summary`` reads, beside the survey household.
INTERVAL_COLUMNS = (
    "state",
    "people",
    "poor_before",
    "leave_poverty",
    "enter_poverty",
    "revenue_change",
    "state_net_change",
)


# --- What one group calculates -------------------------------------------------


def check_engine_list(listed=None):
    """Refuse an engine whose own list of cross-household formulas has grown.

    A name this module doesn't know could make groups differ from the country.
    policyengine-us 1.764.6 keeps no such list.
    """
    if listed is None:
        try:
            from policyengine_us.tools.calculate_chunked import (
                POPULATION_AGGREGATE_VARIABLES as listed,
            )
        except ImportError:
            return
    unknown = sorted(set(listed) - STATE_AGGREGATES - CROSS_STATE_VARIABLES)
    if unknown:
        raise RuntimeError(f"policyengine-us also adds up across households in {unknown}")


class _WholeStatesOnly:
    """Refuses a formula whose result can depend on which states are present.

    policyengine-core calls ``_check_period_consistency`` once before each
    formula runs, in branches too, since a branch keeps its parent's class.
    """

    def _check_period_consistency(self, period, variable):
        if variable.name in CROSS_STATE_VARIABLES:
            raise RuntimeError(
                f"{variable.name} depends on which states a simulation holds, so a "
                "run in groups of states can't calculate it"
            )
        return super()._check_period_consistency(period, variable)


def refuse_cross_state_formulas(sim):
    """Make ``sim``, and every branch made from it later, refuse those formulas."""
    if not hasattr(sim, "_check_period_consistency"):
        raise RuntimeError("this policyengine-core has no step to check formulas at")
    sim.__class__ = type("WholeStates" + type(sim).__name__, (_WholeStatesOnly, type(sim)), {})
    return sim


def household_columns(sim, frame, year=YEAR):
    """What the interval and the pooled measures need from each household, as arrays."""
    series = result_series(sim, year)
    poor = np.asarray(series["in_poverty"], dtype=float)
    everyone, state = household_net_revenue(sim, year, frame)
    return {
        "household_id": np.asarray(sim.calculate("household_id", period=year)),
        "weight": np.asarray(series["net_income"].weights, dtype=float),
        "state": np.asarray(frame["state"]).astype("U2"),
        "market_income": np.asarray(series["market_income"]),
        "net_income": np.asarray(series["net_income"]),
        "net_income_with_health": np.asarray(series["net_income_including_health_benefits"]),
        "net_revenue": everyone,
        "state_net_revenue": state,
        # One entry per person, for people who enter or leave poverty.
        "person_poor": poor,
        "person_weight": np.asarray(series["in_poverty"].weights, dtype=float),
        "person_household": np.asarray(
            sim.calculate("household_id", map_to="person", period=year)
        ),
    }


def interval_columns(before, after):
    """``sampling_interval.summary``'s columns from two sets of ``household_columns``."""
    for name in ("household_id", "weight", "person_household", "person_weight"):
        if not np.array_equal(before[name], after[name]):
            raise ValueError(f"the two simulations differ in {name}")
    order = np.argsort(before["household_id"], kind="stable")
    home = order[
        np.searchsorted(before["household_id"], before["person_household"], sorter=order)
    ]
    weight, person_weight = before["weight"], before["person_weight"]
    change = after["person_poor"] - before["person_poor"]

    def by_household(values):
        return np.bincount(home, values * person_weight, minlength=len(weight))

    return {
        "state": before["state"],
        "people": by_household(np.ones(len(home))),
        "poor_before": by_household(before["person_poor"]),
        "leave_poverty": by_household((change < 0) * 1.0),
        "enter_poverty": by_household((change > 0) * 1.0),
        "revenue_change": (after["net_revenue"] - before["net_revenue"]) * weight,
        "state_net_change": (after["state_net_revenue"] - before["state_net_revenue"]) * weight,
    }


def own_payroll(sim):
    """Each household's payroll taxes that its state and locality levy, in dollars."""
    return sum(
        np.asarray(sim.calculate(name, map_to="household", period=YEAR), dtype=float)
        for name in OWN_PAYROLL
    )


def shift_interval_columns(before, after):
    """``interval_columns``, with the change in the state's own payroll taxes."""
    return {
        **interval_columns(before, after),
        "payroll_change": (after["payroll"] - before["payroll"]) * before["weight"],
    }


def chart_columns(sim):
    """The baseline income charts' columns, one entry per household."""
    from .income_distribution_breakdown import _net_component_frame
    from .microdata_export import scenario_household_microdata

    frame = scenario_household_microdata(sim, "Baseline", 0)
    frame = _net_component_frame(sim, frame).drop(columns=["scenario_label", "shift_pct"])
    return {f"chart_{name}": frame[name].to_numpy() for name in frame.columns}


def _simulate_level(simulate, level, national, intervals):
    """One level's sums and columns from one group, in the order the sweep calculates them.

    Returns ``(unshifted simulation, sums, columns)``. ``level`` is a whole percent.
    """
    sim = simulate()
    branch = sim
    if level:
        branch, _ = _apply_shift(sim, f"sweep_{level}", level / 100, national)
        # None from policyengine-us 2.180.1, which prices a branch at the
        # baseline itself. A group holds whole states, so its own are right.
        health_tanf.price_medicaid_at_baseline(
            branch, health_tanf.medicaid_denominator(sim, YEAR), YEAR
        )
    series = result_series(branch, YEAR)
    frame = health_tanf.household_frame(branch, YEAR)
    flags = (
        health_tanf.model_federal_match_check(branch, YEAR)
        if health_tanf.model_applies_federal_test(branch)
        else None
    )
    drift = health_tanf.relative_index_drift(sim, branch, YEAR)
    sums = {
        "results": result_sums(series),
        "components": revenue_components(branch, health_frame=frame),
        "states": state_revenue_components(branch, health_frame=frame),
        "payroll_states": totals_by_state(branch),
        "health_gaps": health_tanf.frame_gaps(frame),
        "federal_match_check": flags,
        "medicaid_relative_index_max_abs_diff": drift,
        "capital_income": national_constants.positive_totals(branch, CAPITAL_INCOME_VARS, YEAR),
    }
    columns = household_columns(branch, frame)
    if intervals:
        columns["payroll"] = own_payroll(branch)
    return sim, sums, columns


def run_group(task):
    """Simulate one group at each of the unit's levels and leave the results on disk.

    ``task`` holds the group's data file, the levels, the national totals, the
    options of the simulation and the two files to write.
    """
    check_engine_list()
    return run_with_deep_stack(_run_group, task)


def _run_group(task):
    national = national_constants.NationalTotals(*task["national"])

    def simulate():
        return _simulation(task)

    saved = {"levels": {}}
    columns = {}
    kept = {}
    with branch_arrays.sharing_where_ported():
        for level in task["levels"]:
            sim, sums, own = _simulate_level(simulate, level, national, task["intervals"])
            saved["levels"][str(level)] = sums
            if "metadata" not in saved:
                saved["metadata"] = compute_shift_sweep._metadata(sim, facts={})
                # Now, and not when the last group is done.
                upload.check(saved["metadata"], upload.UNIT["metadata"], "the run's record")
                for part in ("components", "states"):
                    upload.check(sums[part], upload.LEVEL[part], f"the first level's {part}")
                saved["totals"] = national_constants.STUDIES["income_shift"].totals(sim)
                saved["facts"] = compute_shift_sweep._baseline_fact_sums(sim)
                columns["baseline_market_income"] = np.asarray(
                    sim.calculate("household_market_income", period=YEAR)
                )
                columns["household_id"] = own["household_id"]
                columns["weight"] = own["weight"]
            for name in ("market_income", "net_income", "net_income_with_health"):
                columns[f"{name}_{level}"] = own[name]
            if level == 0:
                columns.update(chart_columns(sim))
            if task["intervals"]:
                kept[level] = own
            del sim, own
            gc.collect()
    if task["intervals"]:
        columns.update(shift_interval_columns(*(kept[level] for level in task["levels"])))
    np.savez(task["columns"], **columns)
    with open(task["sums"], "w") as out:
        json.dump(saved, out)


# --- What the unit does with the groups ----------------------------------------


def _group_tasks(plan, constants, levels, folder, intervals, parameter_overrides):
    national = national_constants.national_totals(constants["totals"])
    for i, group in enumerate(plan["groups"]):
        stem = os.path.join(folder, f"result_{i:02d}")
        yield {
            "file": group["file"],
            "sha256": group["sha256"],
            "levels": list(levels),
            "national": list(national),
            "dataset_end_year": constants["dataset_end_year"],
            "parameter_overrides": parameter_overrides,
            "intervals": intervals,
            "sums": f"{stem}.json",
            "columns": f"{stem}.npz",
        }


def _run_in_process_of_its_own(task, module="analysis.run_unit"):
    """``run_group`` in a fresh process, whose memory goes back when it ends. Retries once."""
    path = f"{task['sums']}.task"
    with open(path, "w") as out:
        json.dump(task, out)
    command = [sys.executable, "-m", module, "--one-group", path]
    try:
        for attempt in (1, 2):
            done = subprocess.run(command, cwd=ROOT)
            if done.returncode == 0:
                return
            print(f"attempt {attempt} at {task['file']} failed", flush=True)
        raise RuntimeError(f"{task['file']} failed twice")
    finally:
        os.remove(path)


def load_groups(plan, tasks):
    """Each group's ``(sums, columns)``, with its households' rows in the source file."""
    loaded = []
    for group, task in zip(plan["groups"], tasks):
        with open(task["sums"]) as saved:
            sums = json.load(saved)
        with np.load(task["columns"], allow_pickle=False) as saved:
            columns = {name: saved[name] for name in saved.files}
        if state_groups.sha256(group["rows"]) != group["rows_sha256"]:
            raise ValueError(f"{group['rows']} changed since it was cut")
        with np.load(group["rows"], allow_pickle=False) as rows:
            if not np.array_equal(rows["household_id"], columns["household_id"]):
                raise ValueError(f"{task['columns']}: other households than its data file's")
            columns["row"] = rows["row"]
            if "survey_household" in rows.files:
                columns["survey_household"] = rows["survey_household"]
        loaded.append((sums, columns))
    return loaded


def pool(parts, households):
    """Every group's columns as one set, in the source file's row order.

    Ties in the deciles fall in row order, so another order gives other deciles.
    """
    names = parts[0].keys()
    if any(part.keys() != names for part in parts):
        raise ValueError("the groups hold different columns")
    row = np.concatenate([part["row"] for part in parts])
    if len(row) != households or not np.array_equal(np.sort(row), np.arange(households)):
        raise ValueError(f"the groups don't hold each of the file's {households:,} households once")
    order = np.argsort(row, kind="stable")
    return {
        name: np.concatenate([part[name] for part in parts])[order]
        for name in names
        if name != "row"
    }


def _join_states(parts):
    states = {}
    for part in parts:
        repeated = sorted(states.keys() & part.keys())
        if repeated:
            raise ValueError(f"two groups hold {repeated}")
        states.update(part)
    return {code: states[code] for code in sorted(states)}


def _largest_drift(drifts):
    """The largest group's value: the measure is a maximum over people, not a sum."""
    if all(drift is None for drift in drifts):
        return None
    return max(drifts)


def check_one_factor(level, national, before, after):
    """Refuse a group whose capital income didn't grow by the whole country's factor.

    ``before`` and ``after`` hold each group's positive capital income. The
    allowance covers the float32 values policyengine-us stores.
    """
    factor = 1 + level / 100 * national.labor / national.capital
    for number, (start, end) in enumerate(zip(before, after), 1):
        start, end = sum(start.values()), sum(end.values())
        if abs(end - factor * start) > 1e-6 * factor * start:
            raise ValueError(
                f"group {number} scaled capital income by {end / start:.6f} at the {level}% "
                f"shift, not by the country's {factor:.6f}"
            )


def check_interval_measures_the_line(interval, before, after):
    """Refuse an interval around another change than the one the sweep reports.

    Compares the revenue change and each state's, to $1,000, and the poverty
    rate and its change, which the interval holds in percentage points.
    """
    line = net_fiscal_impact(after["components"], before["components"])
    rates = [
        100 * level["results"]["people_in_poverty"] / level["results"]["people"]
        for level in (before, after)
    ]
    expected = {
        "revenue change": line["total_change_with_health_tanf"] / 1e9,
        "poverty rate": rates[0],
        "poverty change": rates[1] - rates[0],
    }
    measured = {
        "revenue change": interval["revenue"]["total_rev_change_b"],
        "poverty rate": interval["poverty"]["baseline_poverty_percent"],
        "poverty change": interval["poverty"]["change_points"],
    }
    for code, row in compute_shift_sweep._state_delta_rows(
        after["states"], before["states"]
    ).items():
        expected[f"{code} change"] = row["state_net_change_b"]
        payroll = sum(
            (after["payroll_states"][code][name] - before["payroll_states"][code][name]) / 1e9
            for name in OWN_PAYROLL
        )
        expected[f"{code} change with payroll"] = row["state_net_change_b"] + payroll
    for code, state in interval.get("states_with_payroll", {}).items():
        measured[f"{code} change with payroll"] = state["state_net_change_with_payroll_b"]
    for code, state in interval["states"].items():
        measured[f"{code} change"] = state["state_net_change_b"]
    compare_interval(expected, measured)


def compare_interval(expected, measured):
    """Check the interval's point estimates without logging the estimates."""
    if measured.keys() != expected.keys():
        raise ValueError(
            f"the interval covers other states: {sorted(measured.keys() ^ expected.keys())}"
        )
    for name, value in expected.items():
        if abs(measured[name] - value) > max(1e-6, 1e-9 * abs(value)):
            # Not the amounts: logs are public before a poverty rate is.
            raise ValueError(f"{name}: the households add up to another amount than the sweep")


def _level_from_groups(level, sums, columns, deciles):
    """One level's results for the whole country."""
    gaps = national_constants.add_up([part["health_gaps"] for part in sums])
    health_tanf.check_national_gaps(gaps)
    flags = [part["federal_match_check"] for part in sums]
    weight = columns["weight"]
    distribution = distribution_measures(
        *(
            weighted_series(columns[f"{name}_{level}"], weight)
            for name in ("net_income", "net_income_with_health", "market_income")
        )
    )
    return {
        "shift_pct": level,
        "results": national_constants.add_up([part["results"] for part in sums]),
        "distribution": distribution,
        "components": national_constants.add_up([part["components"] for part in sums]),
        "states": _join_states([part["states"] for part in sums]),
        "payroll_states": _join_states([part["payroll_states"] for part in sums]),
        "health_gaps": gaps,
        "federal_match_check": (
            None if all(f is None for f in flags) else national_constants.add_up(flags)
        ),
        "medicaid_relative_index_max_abs_diff": _largest_drift(
            [part["medicaid_relative_index_max_abs_diff"] for part in sums]
        ),
        "deciles": _decile_stats(
            columns[f"net_income_{level}"].astype(float), weight, deciles
        ),
    }


def _name_source(value, group_metadata, source):
    """``value`` with the group file's path, name and sha256 replaced by the source's."""
    if isinstance(value, dict):
        return {key: _name_source(part, group_metadata, source) for key, part in value.items()}
    if isinstance(value, list):
        return [_name_source(part, group_metadata, source) for part in value]
    swaps = {
        group_metadata["dataset_uri"]: source["path"],
        group_metadata["dataset_name"]: source["name"],
        group_metadata["dataset_sha256"]: source["sha256"],
    }
    return swaps.get(value, value) if isinstance(value, str) else value


def _national_metadata(parts, source):
    """The run's record, naming the whole file. Refuses groups that ran on different setups."""
    named = [_name_source(part, part, source) for part in parts]
    for other in named[1:]:
        differs = sorted(
            key
            for key in named[0].keys() | other.keys()
            if key != "run_date" and named[0].get(key) != other.get(key)
        )
        if differs:
            raise ValueError(f"the groups ran on different setups: {differs}")
    return {**named[0], "run_date": min(part["run_date"] for part in named)}


def _income_charts(columns, metadata):
    """The baseline income charts' file, from the pooled baseline columns."""
    import pandas as pd

    from . import income_distribution_breakdown as breakdown
    from .microdata_export import _package_version

    prefix = "chart_"
    frame = pd.DataFrame(
        {name[len(prefix):]: c for name, c in columns.items() if name.startswith(prefix)}
    )
    breakdown._add_income_groups(frame)
    source = {
        "year": YEAR,
        "policyengine_core_version": _package_version("policyengine-core"),
        **{
            key: metadata.get(key)
            for key in (
                "dataset_name",
                "dataset_uri",
                "policyengine_package",
                "policyengine_version",
                "country_model_package",
                "country_model_version",
                "policyengine_us_version",
                "data_package",
                "data_version",
                "policyengine_bundle",
            )
        },
    }
    return breakdown.payload_from_frames(frame, frame, source)


def assemble(plan, constants, levels, groups, intervals=False, keep_pooled=None):
    """The unit's file from its groups' results (``load_groups``).

    ``keep_pooled`` is a dictionary to fill with the pooled household columns,
    for a comparison on the same machine.
    """
    sums = [part for part, _ in groups]
    metadata = _national_metadata([part["metadata"] for part in sums], plan["source"])
    problems = national_constants.record_problems(
        constants, metadata, constants["dataset_end_year"]
    )
    totals = national_constants.add_up([part["totals"] for part in sums])
    problems += national_constants.total_problems(totals, constants["totals"])
    if problems:
        raise ValueError("this unit and the first pass differ: " + "; ".join(problems))

    for level in levels:
        check_one_factor(
            level,
            national_constants.national_totals(constants["totals"]),
            [part["totals"]["capital_income"] for part in sums],
            [part["levels"][str(level)]["capital_income"] for part in sums],
        )

    columns = pool([part for _, part in groups], plan["households"])
    if keep_pooled is not None:
        keep_pooled.update(columns)
    deciles = baseline_deciles(columns["baseline_market_income"], columns["weight"])
    unit = {
        "study": constants["study"],
        "year": constants["year"],
        "dataset_end_year": constants["dataset_end_year"],
        "metadata": metadata,
        "constants": upload.only(constants, upload.CONSTANTS),
        "baseline_fact_sums": national_constants.add_up([part["facts"] for part in sums]),
        "groups": [
            {key: group[key] for key in ("states", "households", "people")}
            for group in plan["groups"]
        ],
        "levels": [
            _level_from_groups(
                level, [part["levels"][str(level)] for part in sums], columns, deciles
            )
            for level in levels
        ],
    }
    if 0 in levels:
        unit["income_charts"] = _income_charts(columns, metadata)
    if intervals:
        if "survey_household" not in columns:
            raise ValueError(
                f"the data name no survey households ({state_groups.SURVEY_YEAR} and "
                f"{state_groups.SURVEY_HOUSEHOLD}), so there is nothing to resample"
            )
        unit["interval"] = {
            "shift_pct": max(levels),
            **sampling_interval.summary(
                {
                    name: columns[name]
                    for name in ("survey_household", *INTERVAL_COLUMNS, "payroll_change")
                }
            ),
        }
        check_interval_measures_the_line(unit["interval"], *unit["levels"])
    return unit


def check_levels(levels, intervals):
    """``levels`` from the lowest up, or a refusal."""
    if not levels or len(set(levels)) != len(levels) or not set(levels) <= set(range(101)):
        raise ValueError(f"levels are different whole percentages from 0 to 100, not {levels}")
    if intervals and (len(levels) != 2 or 0 not in levels):
        raise ValueError("--intervals compares level 0 with one shift: --levels 0,10")
    return sorted(levels)


def run_unit(
    plan,
    constants,
    levels,
    folder,
    intervals=False,
    parameter_overrides=None,
    run=_run_in_process_of_its_own,
    keep_pooled=None,
):
    """The unit's results. ``folder`` takes the household columns, which don't outlive the call."""
    levels = check_levels(levels, intervals)
    folder = os.path.abspath(folder)
    os.makedirs(folder, exist_ok=True)
    tasks = list(
        _group_tasks(plan, constants, levels, folder, intervals, parameter_overrides or {})
    )
    try:
        for number, task in enumerate(tasks, 1):
            print(f"group {number} of {len(tasks)}", flush=True)
            run(task)
        return assemble(
            plan, constants, levels, load_groups(plan, tasks), intervals, keep_pooled
        )
    finally:
        for task in tasks:
            for name in ("sums", "columns"):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(task[name])


class AlternativeError(ValueError):
    """A failure safe to print in a public log."""


@contextlib.contextmanager
def _guard(name, group, check):
    try:
        with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            yield
    except AlternativeError:
        raise
    except Exception:
        raise AlternativeError(f"{name}, group {group}: {check} failed") from None


def _simulation(task):
    return refuse_cross_state_formulas(
        national_constants.simulate(
            task["file"], task["dataset_end_year"], task["parameter_overrides"],
            sha256=task["sha256"],
        )
    )


def _spread_group(task):
    name, number = task["alternative"], task["number"]
    settings = task["settings"]
    national = national_constants.NationalTotals(*task["national"])
    with _guard(name, number, "original shift_totals"):
        check_engine_list()
        original = _simulation(task)
        gains, weights = alt.collect(original, name, task["file"])
        totals = national_constants.shift_totals(original)
        if national_constants.total_problems(totals, task["original"]):
            raise ValueError("original incomes")
    levels = []
    changed = []
    incomes = []
    for pct in (0, 10):
        with _guard(name, number, "long_term_capital_gains inputs"):
            sim = _simulation(task)
            values = alt.spread_values(gains, weights, settings)
            inputs = alt.CheckedInputs(sim)
            alt.set_gains(original, inputs, gains, values)
            inputs.check()
            held = alt.amounts(sim, alt.GAINS)
            if not np.all(held * weights <= settings["limit"] * (1 + 1e-6)):
                raise ValueError("weighted gains")
            changed.append(float(np.sum(np.maximum(values, 0) * weights)))
        branch = sim
        with _guard(name, number, "income factors"):
            if pct:
                branch, _ = _apply_shift(sim, "sweep_10", 0.10, national)
            incomes.append(national_constants.shift_totals(branch))
            if pct:
                before, after = incomes
                alt.check_factors(name, national, settings, before["capital_income"], after["capital_income"])
                for key, start in before["labor_income"].items():
                    if not abs(after["labor_income"][key] - 0.9 * start) <= 1e-6 * start:
                        raise ValueError("labor income")
        with _guard(name, number, "health_tanf and fiscal components"):
            level = _alternative_level(sim, branch, pct)
            level["payroll_states"] = totals_by_state(branch)
            upload.check(level, upload.SPREAD_LEVEL)
            levels.append(level)
        if not pct:
            metadata = _alternative_metadata(sim)
        del sim, branch, inputs
        gc.collect()
    return {"metadata": metadata, "totals": totals, "levels": levels, "changed": changed}


def _alternative_level(sim, branch, pct):
    if pct:
        health_tanf.price_medicaid_at_baseline(
            branch, health_tanf.medicaid_denominator(sim, YEAR), YEAR
        )
    frame = health_tanf.household_frame(branch, YEAR)
    return {
        "shift_pct": pct,
        "components": revenue_components(branch, health_frame=frame),
        "states": state_revenue_components(branch, health_frame=frame),
        "health_gaps": health_tanf.frame_gaps(frame),
        "federal_match_check": (
            health_tanf.model_federal_match_check(branch, YEAR)
            if health_tanf.model_applies_federal_test(branch) else None
        ),
        "medicaid_relative_index_max_abs_diff": health_tanf.relative_index_drift(sim, branch, YEAR),
    }


def _alternative_metadata(sim):
    metadata = compute_shift_sweep._metadata(sim, facts={})
    del metadata["description"], metadata["baseline_facts"]
    upload.check(metadata, upload.ALTERNATIVE_UNIT["metadata"])
    return metadata


def _alternative_group(task):
    name, number = task["alternative"], task["number"]
    with branch_arrays.sharing_where_ported():
        if name == alt.SPREAD:
            return _spread_group(task)
        with _guard(name, number, "simulation and income inputs"):
            check_engine_list()
            sim = _simulation(task)
            branch, changes = alt.apply(sim, name, task["settings"])
            totals = national_constants.shift_totals(sim)
            with _guard(name, number, "capital income factors"):
                alt.check_factors(
                    name, national_constants.NationalTotals(*task["national"]), task["settings"],
                    *(national_constants.positive_totals(s, alt.scaled(name), YEAR) for s in (sim, branch)),
                )
        with _guard(name, number, "health_tanf and fiscal components"):
            level = _alternative_level(sim, branch, 10)
        with _guard(name, number, "metadata and level fields"):
            metadata = _alternative_metadata(sim)
            upload.check(level, upload.ALTERNATIVE_LEVEL)
        return dict(metadata=metadata, totals=totals, level=level, changes=changes)


def _alternative_process(task):
    command = [sys.executable, "-m", "analysis.run_unit", "--alternative-group"]
    payload = json.dumps(task)
    for _ in range(2):
        done = subprocess.run(command, input=payload, cwd=ROOT, capture_output=True, text=True)
        if not done.returncode:
            return json.loads(done.stdout)
    # Only repeat a check name from the child's fixed vocabulary.
    for check in ("original shift_totals", "long_term_capital_gains inputs", "income factors",
                  "capital income factors", "health_tanf and fiscal components",
                  "metadata and level fields", "simulation and income inputs"):
        if f": {check} failed" in done.stderr:
            raise AlternativeError(f"{task['alternative']}, group {task['number']}: {check} failed")
    raise RuntimeError("group process failed")


def _assemble_alternative(plan, constants, name, settings, parts):
    add = national_constants.add_up
    with _guard(name, "all", "record_problems and total_problems"):
        metadata = _national_metadata([p["metadata"] for p in parts], plan["source"])
        totals = add([p["totals"] for p in parts])
        if national_constants.record_problems(constants, metadata, constants["dataset_end_year"]):
            raise ValueError("record")
        if national_constants.total_problems(totals, constants["totals"]):
            raise ValueError("totals")
    national = national_constants.national_totals(constants["totals"])
    if name == alt.SPREAD:
        with _guard(name, "all", "national long_term_capital_gains"):
            for index in (0, 1):
                changed = add([p["changed"][index] for p in parts])
                if national_constants.total_problems(changed, settings["total"]):
                    raise ValueError("changed total")
        changes = {"labor": -0.1 * national.labor, "capital": 0.1 * national.labor}
        levels = [_combine_level(name, [p["levels"][i] for p in parts]) for i in (0, 1)]
    else:
        with _guard(name, "all", "labor and capital changes"):
            changes = add([p["changes"] for p in parts])
            alt.check_changes(changes, settings, national)
        levels = [_combine_level(name, [p["level"] for p in parts])]
    return {
        **{k: constants[k] for k in ("study", "year", "dataset_end_year")},
        "metadata": metadata, "constants": constants, "alternative": name,
        "groups": [
            {key: group[key] for key in ("states", "households", "people")}
            for group in plan["groups"]
        ],
        "labor_income_change_b": changes["labor"] / 1e9,
        "capital_income_change_b": changes["capital"] / 1e9,
        "levels": levels,
    }


def _combine_level(name, levels):
    add = national_constants.add_up
    gaps = add([level["health_gaps"] for level in levels])
    with _guard(name, "all", "health_tanf.check_national_gaps"):
        health_tanf.check_national_gaps(gaps)
    flags = [level["federal_match_check"] for level in levels]
    result = {
        "shift_pct": levels[0]["shift_pct"],
        "components": add([level["components"] for level in levels]),
        "states": _join_states([level["states"] for level in levels]),
        "health_gaps": gaps,
        "federal_match_check": None if all(f is None for f in flags) else add(flags),
        "medicaid_relative_index_max_abs_diff": _largest_drift(
            [level["medicaid_relative_index_max_abs_diff"] for level in levels]
        ),
    }
    if name == alt.SPREAD:
        result["payroll_states"] = _join_states([level["payroll_states"] for level in levels])
    return result


def run_alternative(plan, constants, name, overrides, base=None, run=_alternative_process):
    from . import shift_drivers

    savings = 0
    if (name in alt.PAYROLL) != (base is not None):
        raise AlternativeError(f"{name}, group all: wrong --base-unit option")
    if base is not None:
        with _guard(name, "all", "--base-unit record, levels and components"):
            shift_drivers.validate("--base-unit", base)
            before, after = shift_drivers.ordinary_levels(base)
            savings = before["employer_payroll_tax"] - after["employer_payroll_tax"]
    tasks = [
        dict(file=group["file"], sha256=group["sha256"], alternative=name, number=number,
             national=national_constants.national_totals(constants["totals"]),
             dataset_end_year=constants["dataset_end_year"], parameter_overrides=overrides)
        for number, group in enumerate(plan["groups"], 1)
    ]
    columns = []
    if name in (alt.JOBS, alt.HIGH, alt.WIDE, alt.SPREAD):
        for number, task in enumerate(tasks, 1):
            with _guard(name, number, "first pass person_id and income columns"):
                sim = _simulation(task)
                columns.append(alt.collect(sim, name, task["file"]))
                if name == alt.SPREAD:
                    task["original"] = national_constants.shift_totals(sim)
                del sim
                gc.collect()
    with _guard(name, "all", "national settings"):
        if name == alt.SPREAD:
            totals = national_constants.add_up([task["original"] for task in tasks])
            if national_constants.total_problems(totals, constants["totals"]):
                raise AlternativeError("gains_spread: original shift_totals differ from constants")
            settings = alt.spread_settings(columns)
            if settings is None:
                raise AlternativeError("gains_spread: too few records can take the gains")
        else:
            settings = alt.national_settings(name, constants["totals"], columns, savings)
    del columns
    parts = []
    for number, task in enumerate(tasks, 1):
        with _guard(name, number, "group process"):
            parts.append(run(dict(task, settings=settings)))
    with _guard(name, "all", "assembly"):
        unit = _assemble_alternative(plan, constants, name, settings, parts)
    if base is not None:
        with _guard(name, "all", "--base-unit constants, metadata and parameters"):
            shift_drivers.match(base, unit, "--base-unit")
    return unit


def _alternative_command(args, overrides):
    from . import shift_drivers

    name = args.alternative
    with _guard(name, "all", "constants and dataset_end_year"):
        constants = shift_drivers.read(args.constants)
        upload.check(constants, upload.CONSTANTS)
        national_constants.require_study(constants, "income_shift")
        if constants["dataset_end_year"] != national_constants.end_year(args):
            raise ValueError("horizon")
    with _guard(name, "all", "--base-unit JSON"):
        base = shift_drivers.read(args.base_unit) if args.base_unit else None
    with _guard(name, "all", "work directory and state groups"):
        work = state_groups.check_work_dir(args.work_dir, os.path.dirname(args.output))
        os.makedirs(work, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as folder:
            plan = state_groups.cut(args.dataset, folder, args.groups)
            unit = run_alternative(plan, constants, name, overrides, base)
    with _guard(name, "all", "upload"):
        fields = upload.SPREAD_UNIT if name == alt.SPREAD else upload.ALTERNATIVE_UNIT
        upload.write(unit, args.output, fields)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--alternative-group"]:
        try:
            task = json.load(sys.stdin)
            with _guard(task["alternative"], task["number"], "group process"):
                result = run_with_deep_stack(_alternative_group, task)
            print(json.dumps(result))
            return 0
        except AlternativeError as error:
            sys.exit(str(error))
    if argv[:1] == ["--one-group"]:
        with open(argv[1]) as source:
            run_group(json.load(source))
        return 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    national_constants.add_group_options(parser)
    parser.add_argument("--constants", required=True, help="national_constants' output")
    parser.add_argument("--levels", required=True, help="comma-separated percentages, e.g. 0,10")
    parser.add_argument("--intervals", action="store_true")
    parser.add_argument("--alternative", choices=(*alt.NAMES, alt.SPREAD))
    parser.add_argument("--base-unit")
    parser.add_argument(
        "--parameter",
        action="append",
        default=[],
        metavar="PATH=VALUE",
        help="as compute_shift_sweep's: set a policyengine-us parameter in every year",
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    overrides = parse_parameter_overrides(parser, args.parameter)
    try:
        levels = [int(level) for level in args.levels.split(",")]
    except ValueError:
        parser.error("--levels needs whole percentages")
    if (args.alternative in alt.PAYROLL) != (args.base_unit is not None):
        parser.error("--base-unit applies only to the two employer savings alternatives and is required there")
    if args.alternative:
        required = [0, 10] if args.alternative == alt.SPREAD else [10]
        if levels != required or args.intervals or args.keep_groups:
            option = ",".join(map(str, required))
            parser.error(f"--alternative requires --levels {option} without --intervals or --keep-groups")
        try:
            _alternative_command(args, overrides)
        except AlternativeError as error:
            sys.exit(str(error))
        return 0
    with open(args.constants) as source:
        constants = json.load(source)
    upload.check(constants, upload.CONSTANTS, "the constants file")
    national_constants.require_study(constants, "income_shift")
    if constants["dataset_end_year"] != national_constants.end_year(args, constants["study"]):
        parser.error(f"the first pass aged the data to {constants['dataset_end_year']}")
    levels = check_levels(levels, args.intervals)
    args.work_dir = state_groups.check_work_dir(args.work_dir, os.path.dirname(args.output))
    plan = state_groups.cut(args.dataset, args.work_dir, args.groups)
    try:
        unit = run_unit(plan, constants, levels, args.work_dir, args.intervals, overrides)
    finally:
        if not args.keep_groups:
            state_groups.delete(plan)
    upload.write(unit, args.output, upload.UNIT)
    print(f"Saved to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
