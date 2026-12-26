"""Run a baseline or one 2030 scenario in groups of whole states."""

import argparse
import json
import os
import sys
import tempfile
from dataclasses import asdict
from importlib.metadata import version

import numpy as np

from . import compute_ai_scenarios as runner
from . import health_tanf, metrics, national_constants as national, run_unit as shared
from . import state_groups, upload
from .ai_scenarios import AIScenario, CAPITAL_INCOME_VARS, TARGET_YEAR as YEAR
from .policyengine_runtime import parse_parameter_overrides, run_with_deep_stack, runtime_fingerprint
from .run_record import run_record


def keys(units=None):
    units = runner.scenario_units() if units is None else units
    return {"baseline": (None, CAPITAL_INCOME_VARS),
            **{key: (scenario, scope) for key, scenario, scope in units}}


def checkpoint(key, scenario, scope):
    if scenario is None:
        return runner.baseline_checkpoint_key(YEAR, scope)
    return runner.scenario_checkpoint_key(key, scenario, scope, YEAR)


def normalization(constants, scenario):
    national.require_study(constants, "ai_scenarios")
    if scenario is None or scenario.inequality_lambda == 1:
        return None
    pair = constants["totals"]["spreads"].get(repr(scenario.inequality_lambda))
    if not pair:
        raise ValueError("missing national totals for this lambda")
    return -np.log1p(pair["change"] / pair["base"]) if pair["base"] else None


def check_shock(shock, scenario, log_normalization):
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
    series = metrics.result_series(sim, YEAR)
    return {
        "household_id": np.asarray(sim.calculate("household_id", period=YEAR)),
        "weight": np.asarray(series["net_income"].weights, dtype=float),
        "net_income": np.asarray(series["net_income"]),
        "net_income_with_health": np.asarray(series["net_income_including_health_benefits"]),
        "market_income": np.asarray(series["market_income"]),
    }


def run_group(task):
    shared.check_engine_list()
    run_with_deep_stack(_run_group, task)


def _run_group(task):
    sim = shared.refuse_cross_state_formulas(national.simulate(
        task["file"], task["dataset_end_year"], task["overrides"], sha256=task["sha256"]
    ))
    national.require_medicaid_pricing(sim)
    fingerprint = task["fingerprint"]
    if task["scenario"] is None:
        sums, other = runner.baseline_sums(sim, YEAR, CAPITAL_INCOME_VARS, fingerprint)
        metadata = other.pop("metadata")
        if other.pop("medicaid_denominator_by_state") is not None:
            raise ValueError("unexpected Medicaid denominators")
        branch = sim
    else:
        scenario = AIScenario(**task["scenario"])
        sums, other = runner.scenario_sums(
            sim, scenario, YEAR, task["scope"], None, log_normalization=task["normalization"]
        )
        branch = sim.get_branch(runner._branch_name(scenario))
        metadata = runner._metadata(sim, YEAR, CAPITAL_INCOME_VARS, fingerprint)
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
    upload.check(saved, upload.AI_GROUP)
    np.savez(task["columns"], **household_columns(branch))
    with open(task["sums"], "w") as out:
        json.dump(saved, out)


def combine(parts):
    """Add amounts, take the largest drift and require common settings."""
    health_tanf.check_national_gaps(national.add_up([p["health_gaps"] for p in parts]))
    records = [dict(p["metadata"]) for p in parts]
    date = min([r.pop("run_date") for r in records])
    if any(r != records[0] for r in records):
        raise ValueError("group metadata differs")
    others = [dict(p["other"]) for p in parts]
    states = shared._join_states([o.pop("states") for o in others])
    drifts = [o.pop("drift") for o in others]
    if None in drifts:
        raise ValueError("missing Medicaid drift")
    if "settings" in others[0]:
        names = [o["settings"]["labor_stored_inputs_set"] for o in others]
        common = [k for k in names[0] if all(k in group for group in names)]
        for o in others:
            o["settings"] = {**o["settings"], "labor_stored_inputs_set": common}
    if any(o != others[0] for o in others):
        raise ValueError("group settings differ")
    return {
        "metadata": {**records[0], "run_date": date},
        "sums": national.add_up([p["sums"] for p in parts]),
        "other": {**others[0], "states": states, "drift": shared._largest_drift(drifts)},
    }


def assemble(plan, constants, key, groups, units=None, keep_pooled=None):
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
    if keep_pooled is not None:
        keep_pooled.update(pooled)
    data["other"]["distribution"] = metrics.distribution_measures(*(
        metrics.weighted_series(pooled[name], pooled["weight"])
        for name in ("net_income", "net_income_with_health", "market_income")
    ))
    return {
        **data, "key": key, "checkpoint_key": checkpoint(key, scenario, scope),
        "study": "ai_scenarios", "year": YEAR, "dataset_end_year": constants["dataset_end_year"],
        "constants": constants,
        "groups": [{k: g[k] for k in ("states", "people", "households")} for g in plan["groups"]],
    }


def run_unit(plan, constants, key, folder, units=None, parameter_overrides=None,
             keep_pooled=None, run=None):
    scenario, scope = keys(units)[key]
    norm = normalization(constants, scenario)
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
                "sums": stem + ".json", "columns": stem + ".npz",
            }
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
    parser = argparse.ArgumentParser(description=__doc__)
    national.add_group_options(parser, keep=False)
    runner.add_parameter_arg(parser)
    parser.add_argument("--constants", required=True)
    parser.add_argument("--unit", required=True, choices=keys())
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    overrides = parse_parameter_overrides(parser, args.parameter)
    with open(args.constants) as source:
        constants = json.load(source)
    upload.check(constants, upload.AI_CONSTANTS)
    normalization(constants, keys()[args.unit][0])
    if constants["dataset_end_year"] != national.end_year(args, "ai_scenarios"):
        parser.error("dataset end year differs from the first pass")
    work = state_groups.check_work_dir(args.work_dir, os.path.dirname(args.output))
    os.makedirs(work, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as folder:
        plan = state_groups.cut(args.dataset, folder, args.groups)
        unit = run_unit(plan, constants, args.unit, folder, parameter_overrides=overrides)
    upload.write(unit, args.output, upload.AI_UNIT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
