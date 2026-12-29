"""Run the baseline or one 2030 scenario in groups of whole states, and publish totals only.

``run_unit`` does this for the income shift, and its docstring describes the
steps: cut the file, simulate each group in a process of its own, add up dollars
and people, pool a few columns per household for the Ginis and shares, and delete
the household files. A unit here is the baseline or one entry of
``compute_ai_scenarios.scenario_units``, or of the file that ``--scenarios`` names.

    python -m analysis.national_constants --study ai_scenarios \\
        --dataset PATH.h5 --work-dir DIR --output OUT/constants.json
    python -m analysis.run_scenario_unit --dataset PATH.h5 \\
        --constants OUT/constants.json --unit "grid:Rapid / proportional" \\
        --work-dir DIR --output OUT/unit.json

With ``--intervals`` a scenario's unit also gets a sampling interval. Each group
then lets go of its scenario, simulates the baseline again and pools each
household's change in revenue and poverty. The draws stay in memory.

``join_scenario_units`` turns the units into ``ai_scenarios.json``.
"""

import argparse
import gc
import json
import os
import sys
import tempfile
from dataclasses import asdict
from importlib.metadata import version

import numpy as np

from . import compute_ai_scenarios as runner
from . import compute_state_exposure as exposure
from . import compute_transfer_detail as transfers
from . import health_tanf, join_units, metrics, national_constants as national, run_unit as shared
from . import sampling_interval, scenario_list, state_groups, upload
from .ai_scenarios import AIScenario, CAPITAL_INCOME_VARS, TARGET_YEAR as YEAR
from .policyengine_runtime import parse_parameter_overrides, run_with_deep_stack, runtime_fingerprint
from .run_record import run_record


def keys(units=None):
    """Each unit's scenario (None for the baseline) and capital variables, by its key."""
    units = runner.scenario_units() if units is None else units
    return {"baseline": (None, CAPITAL_INCOME_VARS),
            **{key: (scenario, scope) for key, scenario, scope in units}}


def checkpoint(key, scenario, scope, move_partners_earnings=False):
    """The key a whole run saves the unit under, with a digest of the scenario's settings."""
    if scenario is None:
        return runner.baseline_checkpoint_key(YEAR, scope)
    ordinary = runner.scenario_checkpoint_key(key, scenario, scope, YEAR)
    return ordinary + ":move-partners-earnings" if move_partners_earnings else ordinary


def normalization(constants, scenario):
    """The log of the national constant that rescales a wage spread.

    None without a spread, and in a country without positive weighted labor
    income: a whole run then scales by growth alone.
    """
    national.require_study(constants, "ai_scenarios")
    if scenario is None or scenario.inequality_lambda == 1:
        return None
    pair = constants["totals"]["spreads"].get(repr(scenario.inequality_lambda))
    if not pair:
        raise ValueError("missing national totals for this lambda")
    return -np.log1p(pair["change"] / pair["base"]) if pair["base"] else None


def check_shock(shock, scenario, log_normalization):
    """Refuse a group that missed the country's constant or the capital growth rate.

    A group that worked out its own constant would hit the growth target by
    itself, and so would the groups' sum, so the totals can't show it. The sums
    are float64, which leaves room for a gap of one part in a billion only.
    """
    labor = shock["baseline_positive_labor"]
    capital = shock["baseline_positive_capital"]
    expected = ((1 + scenario.labor_growth) * np.exp(log_normalization or 0)
                * (labor + shock["labor_power_change"]))
    for name, base, target in (
        ("labor", labor, expected),
        ("capital", capital, (1 + scenario.effective_capital_growth) * capital),
    ):
        gap = abs(shock[f"shocked_positive_{name}"] - target)
        if not gap <= national.RELATIVE_TOLERANCE * base:
            raise ValueError(f"shocked {name} gap {gap:.6g}")


def household_columns(sim):
    """The columns the pooled Ginis and shares need, one entry per household."""
    series = metrics.result_series(sim, YEAR)
    return {
        "household_id": np.asarray(sim.calculate("household_id", period=YEAR)),
        "weight": np.asarray(series["net_income"].weights, dtype=float),
        "net_income": np.asarray(series["net_income"]),
        "net_income_with_health": np.asarray(series["net_income_including_health_benefits"]),
        "market_income": np.asarray(series["market_income"]),
    }


def run_group(task):
    """Simulate one group and leave its sums and household columns on disk."""
    shared.check_engine_list()
    run_with_deep_stack(_run_group, task)


def _simulation(task):
    sim = shared.refuse_cross_state_formulas(national.simulate(
        task["file"], task["dataset_end_year"], task["overrides"], sha256=task["sha256"]
    ))
    national.require_medicaid_pricing(sim)
    return sim


def _run_group(task):
    sim = _simulation(task)
    fingerprint = task["fingerprint"]
    if task["scenario"] is None:
        local = runner.reports_local_lines()
        exposure._verify_narrow_tax_states(sim)
        exposure._verify_scope_note(sim, YEAR, local)
        sums, other = runner.baseline_sums(sim, YEAR, CAPITAL_INCOME_VARS, fingerprint)
        other["local_lines"] = local
        metadata = other.pop("metadata")
        if other.pop("medicaid_denominator_by_state") is not None:
            raise ValueError("unexpected Medicaid denominators")
        branch = sim
    else:
        scenario = AIScenario(**task["scenario"])
        move = task.get("move_partners_earnings", False)
        sums, other = runner.scenario_sums(
            sim, scenario, YEAR, task["scope"], None, log_normalization=task["normalization"],
            move_partners_earnings=move,
        )
        branch = sim.get_branch(runner._branch_name(scenario))
        metadata = runner._metadata(sim, YEAR, CAPITAL_INCOME_VARS, fingerprint)
        if move:
            metadata["move_partners_earnings"] = True
    del other["distribution"]
    bundle = metadata["policyengine_bundle"]
    local = {
        "dataset_uri": bundle["runtime_dataset_uri"],
        "dataset_name": bundle["runtime_dataset"],
        "dataset_sha256": bundle["runtime_dataset_sha256"],
    }
    metadata = shared._name_source(metadata, local, task["source"])
    saved = {
        "sums": sums, "other": other,
        "health_gaps": health_tanf.frame_gaps(runner._health_frame(branch, YEAR)),
        "totals": national.scenario_totals(sim, task["lambdas"]),
        "metadata": {
            **metadata,
            **run_record({"runtime_dataset_sha256": task["source"]["sha256"]}),
            "policyengine_us_version": version("policyengine-us"),
            "policyengine_core_version": version("policyengine-core"),
        },
    }
    columns = household_columns(branch)
    programs = transfers.benefit_programs(branch, YEAR)
    health = transfers.health_programs(branch, YEAR)
    sums["program_totals"] = transfers.program_totals(branch, YEAR, programs, health)
    if task["scenario"] is None:
        other.update(benefit_programs=programs, health_programs=health)
    upload.write(saved, task["sums"], upload.AI_GROUP)
    if task["intervals"]:
        after = shared.household_columns(branch, runner._health_frame(branch, YEAR), YEAR)
        del branch, sim
        gc.collect()
        baseline = _simulation(task)
        runner.count_tanf_once(baseline, YEAR)
        before = shared.household_columns(baseline, runner._health_frame(baseline, YEAR), YEAR)
        columns.update(shared.interval_columns(before, after))
    np.savez(task["columns"], **columns)


def _refuse_differences(records, what):
    paths = {path for r in records[1:] for path in join_units._differences(records[0], r)}
    if paths:
        raise ValueError(f"group {what} differ in {', '.join(sorted(paths)[:5])}")


def combine(parts):
    """The groups' results as the country's: sums added up, the rest joined by its own rule."""
    # Each group passed its own check, but 20 small gaps can add up to a large one.
    health_tanf.check_national_gaps(national.add_up([p["health_gaps"] for p in parts]))
    records = [dict(p["metadata"]) for p in parts]
    date = min([r.pop("run_date") for r in records])
    _refuse_differences(records, "records")
    others = [dict(p["other"]) for p in parts]
    states = shared._join_states([o.pop("states") for o in others])
    drifts = [o.pop("drift") for o in others]
    if None in drifts:
        raise ValueError("missing Medicaid drift")
    if "settings" in others[0]:
        # A group where nobody has a type of income can list a stored input that
        # the country doesn't, so keep the names that every group lists.
        names = [o["settings"]["labor_stored_inputs_set"] for o in others]
        common = [k for k in names[0] if all(k in group for group in names)]
        for o in others:
            o["settings"] = {**o["settings"], "labor_stored_inputs_set": common}
    _refuse_differences(others, "settings")
    return {
        "metadata": {**records[0], "run_date": date},
        "sums": national.add_up([p["sums"] for p in parts]),
        "other": {**others[0], "states": states, "drift": shared._largest_drift(drifts)},
    }


def interval_summary(columns):
    """Name the health-inclusive measures as the scenario rows do."""
    interval = sampling_interval.summary({
        k: columns[k] for k in ("survey_household", *shared.INTERVAL_COLUMNS)
    })
    revenue = interval["revenue"]
    revenue["total_rev_change_with_health_b"] = revenue.pop("total_rev_change_b")
    for state in interval["states"].values():
        state["state_net_change_with_health_and_tanf_b"] = state.pop("state_net_change_b")
    return interval


def assemble(plan, constants, key, groups, units=None, keep_pooled=None):
    """The unit's file from its groups' results (``run_unit.load_groups``).

    ``keep_pooled`` is a dictionary to fill with the pooled household columns,
    for a comparison on the same machine.
    """
    scenario, scope = keys(units)[key]
    log_normalization = normalization(constants, scenario)
    parts, columns = zip(*groups)
    if scenario:
        for part in parts:
            check_shock(part["sums"]["shock"], scenario, log_normalization)
    data = combine(parts)
    problems = national.record_problems(constants, data["metadata"], constants["dataset_end_year"])
    totals = national.add_up([p["totals"] for p in parts])
    problems += national.total_problems(totals, constants["totals"])
    if problems:
        raise ValueError("; ".join(problems))
    pooled = shared.pool(columns, plan["households"])
    if "revenue_change" in pooled:
        data["interval"] = interval_summary(pooled)
    if keep_pooled is not None:
        keep_pooled.update(pooled)
    data["other"]["distribution"] = metrics.distribution_measures(*(
        metrics.weighted_series(pooled[name], pooled["weight"])
        for name in ("net_income", "net_income_with_health", "market_income")
    ))
    return {
        **data, "key": key,
        "checkpoint_key": checkpoint(
            key, scenario, scope, data["metadata"].get("move_partners_earnings", False)
        ),
        "study": "ai_scenarios", "year": YEAR, "dataset_end_year": constants["dataset_end_year"],
        "constants": constants,
        "groups": [{k: g[k] for k in ("states", "people", "households")} for g in plan["groups"]],
    }


def run_unit(plan, constants, key, folder, units=None, parameter_overrides=None,
             keep_pooled=None, run=None, intervals=False, move_partners_earnings=False):
    """The unit's results.

    The household columns' files stay in ``folder`` and go when the call ends.
    With ``keep_pooled`` the caller keeps the pooled columns in memory.
    """
    scenario, scope = keys(units)[key]
    norm = normalization(constants, scenario)
    if move_partners_earnings and scenario is None:
        raise ValueError("baseline cannot take --move-partners-earnings")
    if intervals and scenario is None:
        raise ValueError("baseline cannot take --intervals")
    if intervals and plan["survey_households"] is None:
        raise ValueError(f"{key}: --intervals needs survey households")
    source = plan["source"]
    overrides = parameter_overrides or {}
    fingerprint = runtime_fingerprint(source["sha256"], overrides)
    tasks = []
    with tempfile.TemporaryDirectory(dir=os.path.abspath(folder)) as work:
        for i, group in enumerate(plan["groups"]):
            stem = os.path.join(work, str(i))
            task = {
                "file": group["file"], "sha256": group["sha256"], "source": source,
                "scenario": asdict(scenario) if scenario else None, "scope": scope,
                "normalization": norm, "overrides": overrides, "fingerprint": fingerprint,
                "lambdas": list(map(float, constants["totals"]["spreads"])),
                "dataset_end_year": constants["dataset_end_year"],
                "intervals": intervals,
                "sums": stem + ".json", "columns": stem + ".npz",
            }
            if move_partners_earnings:
                task["move_partners_earnings"] = True
            tasks.append(task)
            print(f"{key}, group {i + 1} of {len(plan['groups'])}", flush=True)
            if run is None:
                shared._run_in_process_of_its_own(task, "analysis.run_scenario_unit")
            else:
                run(task)
        return assemble(plan, constants, key, shared.load_groups(plan, tasks), units, keep_pooled)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--one-group"]:
        with open(argv[1]) as source:
            run_group(json.load(source))
        return 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    national.add_group_options(parser, keep=False)
    runner.add_parameter_arg(parser)
    parser.add_argument("--constants", required=True)
    parser.add_argument("--scenarios", metavar="FILE.json")
    parser.add_argument("--unit", required=True,
                        help=f"baseline, or a key of --scenarios or of the list: {', '.join(keys())}")
    parser.add_argument("--output", required=True)
    parser.add_argument("--intervals", action="store_true")
    parser.add_argument("--move-partners-earnings", action="store_true",
                        help="Scale partners' self-employment earnings with labor for positive profits")
    args = parser.parse_args(argv)
    overrides = parse_parameter_overrides(parser, args.parameter)
    units = scenario_list.load(args.scenarios) if args.scenarios is not None else None
    available = keys(units)
    if args.unit not in available:
        choices = ", ".join(available) if units is None else f"{len(available)} units"
        parser.error(f"unknown --unit, choose from {choices}")
    if args.intervals and args.unit == "baseline":
        parser.error("baseline cannot take --intervals")
    if args.move_partners_earnings and args.unit == "baseline":
        parser.error("baseline cannot take --move-partners-earnings")
    with open(args.constants) as source:
        constants = json.load(source)
    upload.check(constants, upload.AI_CONSTANTS)
    normalization(constants, available[args.unit][0])
    if constants["dataset_end_year"] != national.end_year(args, "ai_scenarios"):
        parser.error("dataset end year differs from the first pass")
    work = state_groups.check_work_dir(args.work_dir, os.path.dirname(args.output))
    os.makedirs(work, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as folder:
        plan = state_groups.cut(args.dataset, folder, args.groups)
        unit = run_unit(plan, constants, args.unit, folder, units, parameter_overrides=overrides,
                        intervals=args.intervals, move_partners_earnings=args.move_partners_earnings)
    upload.write(unit, args.output, upload.AI_UNIT)
    print(f"Saved to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
