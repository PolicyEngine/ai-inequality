"""Run Windfall Trust and Partnership on AI's 2030 scenarios through PolicyEngine-US.

Each run goes through the same machinery as `compute_ai_scenarios`: a fresh
managed microsimulation, `apply_ai_scenario`, `extract_results`,
`revenue_components` and `state_revenue_components`. On top of that row, each
run records three household-level measures the stock runner discards:

  - mean change in household net income by baseline market-income decile
    (deciles as `compute_decile_impacts.baseline_deciles` defines them);
  - the weighted number of people with positive earnings, which shows that
    the labor shock moves earnings without taking anyone's job;
  - unemployment compensation, a stored input in policyengine-us 1.764.6 that
    no scenario changes.

The run also reruns the study's Slow / Moderate / Rapid proportional
scenarios and refuses to start unless the runtime fingerprint and dataset
checksum match the committed `analysis/outputs/ai_scenarios.json`. `--merge`
checks the reruns against that committed output.

Usage (from the repository root, with the pinned runtime's interpreter):

    HF_HUB_OFFLINE=1 python -m analysis.compute_windfall_scenarios --shard 0/2
    HF_HUB_OFFLINE=1 python -m analysis.compute_windfall_scenarios --shard 1/2
    python -m analysis.compute_windfall_scenarios --merge

Without `--shard`, one process runs every unit. Each shard keeps its own
checkpoint file, so a killed shard resumes where it stopped. Nothing here
writes the site's data files.
"""

from __future__ import annotations

import argparse
import contextlib
import gc
import glob
import json
import os

import numpy as np

from . import branch_arrays
from .ai_scenarios import CAPITAL_INCOME_VARS, TARGET_YEAR, apply_ai_scenario
from .compute_ai_scenarios import (
    _baseline_context,
    _branch_name,
    _fiscal_row,
    _metadata,
    _metrics_row,
    _state_delta_rows,
    append_checkpoint,
    load_checkpoint,
)
from .compute_decile_impacts import baseline_deciles
from .fiscal import net_fiscal_impact, revenue_components, state_revenue_components
from .metrics import extract_results
from .policyengine_runtime import managed_us_microsimulation, runtime_fingerprint
from .windfall_scenarios import (
    STUDY_SCENARIOS,
    WINDFALL_HORIZON_YEARS,
    WINDFALL_LATEST,
    WINDFALL_METHODOLOGY_URL,
    WINDFALL_RETRIEVED,
    WINDFALL_SCENARIOS,
    WINDFALL_URL,
    cbo_growth_factor_over,
    study_scenarios,
    windfall_cells,
)

HERE = os.path.dirname(__file__)
OUTPUT_PATH = os.path.join(HERE, "outputs", "windfall_scenarios.json")
CHECKPOINT_STEM = os.path.join(HERE, "outputs", "windfall_scenarios_checkpoint")

#: The study's committed run. Its runtime fingerprint and dataset checksum are
#: what "the pinned runtime and data" means here; its proportional rows are
#: what the reruns must reproduce.
COMMITTED_RUN_PATH = os.path.join(HERE, "outputs", "ai_scenarios.json")

BASELINE_KEY = "baseline"

#: Fields compared between the reruns and the committed run.
RERUN_CHECK_FIELDS = (
    "total_rev_change_b",
    "fed_income_tax_change_b",
    "payroll_change_b",
    "state_tax_change_b",
    "benefits_change_b",
    "spm_poverty_rate",
    "net_gini",
    "market_gini",
)

#: Largest difference the rerun check accepts, in each field's own units.
#: The same runtime on the same data should reproduce the committed run to
#: floating-point noise.
RERUN_TOLERANCE = 1e-6


def committed_run(path=COMMITTED_RUN_PATH):
    with open(path) as handle:
        return json.load(handle)


def expected_runtime(committed):
    metadata = committed["metadata"]
    return {
        "runtime_digest": metadata["runtime_fingerprint"]["digest"],
        "data_sha256": metadata["certified_data_artifact_sha256"],
        "data_build_id": metadata["certified_data_build_id"],
    }


def check_runtime(metadata, expected):
    """Stop unless this process runs the committed run's runtime and data."""
    found = {
        "runtime_digest": metadata["runtime_fingerprint"]["digest"],
        "data_sha256": metadata["certified_data_artifact_sha256"],
        "data_build_id": metadata["certified_data_build_id"],
    }
    mismatched = {
        key: (found[key], expected[key])
        for key in expected
        if found[key] != expected[key]
    }
    if mismatched:
        raise SystemExit(
            "Runtime does not match the committed ai_scenarios.json "
            f"(found, expected): {mismatched}"
        )


def run_units():
    """Every unit in queue order: the study's reruns first, then Windfall."""
    units = [
        {"key": f"study:{scenario.name}", "kind": "study", "scenario": scenario}
        for scenario in study_scenarios()
    ]
    units += [
        {
            "key": f"windfall:{cell.key}",
            "kind": "windfall",
            "scenario": cell.ai_scenario(),
            "cell": cell,
        }
        for cell in windfall_cells()
    ]
    return units


def shard_units(units, shard, shards):
    return units[shard::shards]


def _labor_earners(sim, year):
    """Weighted count of people with positive wages or self-employment income."""
    employment = sim.calculate("employment_income", period=year)
    self_employment = sim.calculate("self_employment_income", period=year)
    positive = employment.clip(lower=0) + self_employment.clip(lower=0)
    return float((positive > 0).sum())


def baseline_households(sim, year):
    """Household-level baseline series the scenario runs compare against."""
    market = sim.calculate("household_market_income", period=year)
    deciles = baseline_deciles(np.asarray(market, dtype=float), market.weights)
    net = sim.calculate("household_net_income", period=year)
    return {
        "household_id": np.asarray(
            sim.calculate("household_id", period=year), dtype=np.int64
        ),
        "net": net,
        "decile": deciles,
        "labor_earners": _labor_earners(sim, year),
        "unemployment_compensation": float(
            sim.calculate(
                "unemployment_compensation", period=year, map_to="household"
            ).sum()
        ),
    }


def household_outcomes(branch, base, year):
    """Decile impacts, earner count and UI for a scenario branch."""
    household_id = np.asarray(
        branch.calculate("household_id", period=year), dtype=np.int64
    )
    if not np.array_equal(household_id, base["household_id"]):
        raise ValueError("Scenario households are not in the baseline's order.")

    net = branch.calculate("household_net_income", period=year)
    change = net - base["net"]
    by_decile_mean = change.groupby(base["decile"]).mean()
    by_decile_change_total = change.groupby(base["decile"]).sum()
    by_decile_base_total = base["net"].groupby(base["decile"]).sum()
    by_decile_base_mean = base["net"].groupby(base["decile"]).mean()

    deciles = []
    for decile in range(1, 11):
        base_total = float(by_decile_base_total[decile])
        deciles.append(
            {
                "decile": decile,
                "baseline_mean_net": float(by_decile_base_mean[decile]),
                "mean_change": float(by_decile_mean[decile]),
                "pct_change": (
                    float(by_decile_change_total[decile]) / base_total
                    if base_total > 0
                    else None
                ),
            }
        )

    earners = _labor_earners(branch, year)
    ui = float(
        branch.calculate(
            "unemployment_compensation", period=year, map_to="household"
        ).sum()
    )
    return {
        "decile_impacts": deciles,
        "labor_earners": earners,
        "labor_earners_change": earners - base["labor_earners"],
        "unemployment_compensation_b": ui / 1e9,
        "unemployment_compensation_change_b": (ui - base["unemployment_compensation"])
        / 1e9,
    }


def _baseline_payload(sim, year, capital_income_vars):
    metrics = extract_results(sim, "Baseline", year=year)
    row = {
        "scenario": {"name": "Baseline", "label": "Baseline"},
        "context": _baseline_context(sim, year, capital_income_vars),
    }
    row.update(_metrics_row(metrics))
    metadata = _metadata(sim, year, capital_income_vars)
    metadata["branch_arrays"] = branch_arrays.metadata()
    return {
        "row": row,
        "revenue": revenue_components(sim, year=year),
        "states": state_revenue_components(sim, year=year),
        "metadata": metadata,
    }


def _run_unit(unit, baseline, base_households, year, capital_income_vars, factory):
    scenario = unit["scenario"]
    sim = factory()
    branch, diagnostics = apply_ai_scenario(
        sim,
        _branch_name(scenario),
        scenario,
        year=year,
        capital_income_vars=capital_income_vars,
    )
    metrics = extract_results(branch, scenario.label, year=year)
    revenue = revenue_components(branch, year=year)
    delta = net_fiscal_impact(revenue, baseline["revenue"])
    states = state_revenue_components(branch, year=year)

    row = {
        "key": unit["key"],
        "kind": unit["kind"],
        "scenario": scenario.to_dict(),
        "diagnostics": diagnostics,
        "state_deltas": _state_delta_rows(states, baseline["states"]),
        "household": household_outcomes(branch, base_households, year),
    }
    if unit["kind"] == "windfall":
        row["windfall"] = unit["cell"].to_dict()
    row.update(_metrics_row(metrics))
    row.update(_fiscal_row(delta))
    del branch, sim
    gc.collect()
    return row


def checkpoint_path(shard, shards):
    if shards == 1:
        return f"{CHECKPOINT_STEM}.jsonl"
    return f"{CHECKPOINT_STEM}.shard{shard}of{shards}.jsonl"


def load_all_checkpoints(fingerprint):
    """Units from every checkpoint file this runtime wrote, keyed by unit.

    Baselines are returned separately, one per file, so `merge` can confirm
    every shard computed the same baseline.
    """
    records, baselines = {}, []
    for path in sorted(glob.glob(f"{CHECKPOINT_STEM}*.jsonl")):
        for key, payload in load_checkpoint(path, fingerprint).items():
            if key == BASELINE_KEY:
                baselines.append(payload)
            else:
                records[key] = payload
    return records, baselines


def run(shard=0, shards=1, only=None, share_branch_arrays=True, **kwargs):
    """Run this shard's units, appending each to its own checkpoint file.

    Units any checkpoint file already holds are skipped, so a unit run in an
    earlier, differently sharded pass is not run again.

    With ``share_branch_arrays``, the branches policyengine-us makes inside its
    formulas share the simulation's cached arrays until they read them, and an
    in-place write into a shared array raises (``analysis.branch_arrays``).
    Without it, every branch copies the whole cache, and one scenario run
    passed a 90 GB footprint. The reruns of Slow, Moderate and Rapid, which
    ``merge`` checks against the committed run, show whether sharing changed
    any result.
    """
    sharing = (
        branch_arrays.shared_branch_arrays(freeze_sources=True)
        if share_branch_arrays
        else contextlib.nullcontext()
    )
    with sharing:
        return _run(shard, shards, only, **kwargs)


def _run(
    shard,
    shards,
    only,
    year=TARGET_YEAR,
    capital_income_vars=CAPITAL_INCOME_VARS,
    factory=managed_us_microsimulation,
    verbose=True,
):
    expected = expected_runtime(committed_run())
    fingerprint = runtime_fingerprint()["digest"]
    if fingerprint != expected["runtime_digest"]:
        raise SystemExit(
            f"Runtime fingerprint {fingerprint} does not match the committed "
            f"run's {expected['runtime_digest']}."
        )

    path = checkpoint_path(shard, shards)
    done, _ = load_all_checkpoints(fingerprint)
    own = load_checkpoint(path, fingerprint)
    units = [
        u
        for u in shard_units(run_units(), shard, shards)
        if u["key"] not in done and (only is None or u["key"] in only)
    ]
    if verbose:
        print(f"Shard {shard}/{shards}: {len(units)} unit(s) to run", flush=True)
    if not units and BASELINE_KEY in own:
        return path
    done = own

    # The household series are not checkpointed, so a resumed shard rebuilds
    # the baseline; it is deterministic, so the rebuilt one matches the stored.
    sim = factory()
    baseline = _baseline_payload(sim, year, capital_income_vars)
    check_runtime(baseline["metadata"], expected)
    base_households = baseline_households(sim, year)
    del sim
    gc.collect()
    if BASELINE_KEY not in done:
        baseline_record = dict(baseline)
        baseline_record["household"] = {
            "labor_earners": base_households["labor_earners"],
            "unemployment_compensation_b": base_households[
                "unemployment_compensation"
            ]
            / 1e9,
        }
        append_checkpoint(path, BASELINE_KEY, baseline_record, fingerprint)

    for unit in units:
        if verbose:
            print(f"  {unit['key']} ...", flush=True)
        row = _run_unit(
            unit, baseline, base_households, year, capital_income_vars, factory
        )
        append_checkpoint(path, unit["key"], row, fingerprint)
        if verbose:
            print(
                f"    revenue {row['total_rev_change_b']:+,.1f}B"
                f"  payroll {row['payroll_change_b']:+,.1f}B"
                f"  poverty {row['spm_poverty_rate']:.2%}"
                f"  net Gini {row['net_gini']:.4f}",
                flush=True,
            )
    return path


def rerun_check(rows_by_key, committed):
    """Largest gap between each rerun and the committed proportional row."""
    committed_rows = {
        row["scenario"]["name"]: row
        for row in committed["scenarios"]
        if row["scenario"]["inequality"] == "proportional"
        and not row["scenario"]["hold_shares_fixed"]
    }
    result = {}
    for name in STUDY_SCENARIOS:
        rerun = rows_by_key[f"study:{name}"]
        reference = committed_rows[name]
        gaps = {
            field: abs(rerun[field] - reference[field]) for field in RERUN_CHECK_FIELDS
        }
        result[name] = {
            "max_abs_gap": max(gaps.values()),
            "gaps": gaps,
            "within_tolerance": max(gaps.values()) <= RERUN_TOLERANCE,
        }
    return result


def merge(output_path=OUTPUT_PATH, committed_path=COMMITTED_RUN_PATH):
    """Combine shard checkpoints into one output, after checking the reruns."""
    committed = committed_run(committed_path)
    expected = expected_runtime(committed)
    records, baselines = load_all_checkpoints(expected["runtime_digest"])

    if not baselines:
        raise SystemExit("No baseline in any checkpoint.")
    baseline = baselines[0]
    for other in baselines[1:]:
        if other["revenue"] != baseline["revenue"] or other["row"] != baseline["row"]:
            raise SystemExit("Shards computed different baselines.")
    check_runtime(baseline["metadata"], expected)
    missing = [u["key"] for u in run_units() if u["key"] not in records]
    if missing:
        raise SystemExit(f"{len(missing)} unit(s) not run yet: {missing}")

    checks = rerun_check(records, committed)
    if not all(check["within_tolerance"] for check in checks.values()):
        raise SystemExit(f"Reruns do not reproduce the committed run: {checks}")

    baseline_row = dict(baseline["row"])
    baseline_row["household"] = baseline["household"]
    rows = [records[unit["key"]] for unit in run_units()]
    result = {
        "year": TARGET_YEAR,
        "metadata": {
            **baseline["metadata"],
            "description": (
                "Windfall Trust and Partnership on AI's three main 2030 "
                "scenarios, mapped onto the AI-inequality study's scenario "
                "inputs and run on the committed run's runtime and data."
            ),
            "windfall": {
                "url": WINDFALL_URL,
                "methodology_url": WINDFALL_METHODOLOGY_URL,
                "retrieved": WINDFALL_RETRIEVED,
                "latest": WINDFALL_LATEST,
                "scenarios": WINDFALL_SCENARIOS,
                "horizon_years": WINDFALL_HORIZON_YEARS,
                "cbo_growth_factor_over_horizon": cbo_growth_factor_over(
                    WINDFALL_HORIZON_YEARS
                ),
            },
            "rerun_check": checks,
            "committed_run": os.path.relpath(committed_path, os.path.dirname(HERE)),
        },
        "baseline": baseline_row,
        "rows": rows,
    }
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(output_path, "w") as handle:
        json.dump(result, handle, indent=2, default=float)
        handle.write("\n")
    return result


def _parse_shard(text):
    shard, shards = (int(part) for part in text.split("/"))
    if not 0 <= shard < shards:
        raise argparse.ArgumentTypeError(f"bad shard {text!r}")
    return shard, shards


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shard", type=_parse_shard, default=(0, 1))
    parser.add_argument(
        "--only",
        nargs="+",
        help="Run only these unit keys (e.g. study:Rapid), for a gate run.",
    )
    parser.add_argument("--merge", action="store_true")
    parser.add_argument("--output", default=OUTPUT_PATH)
    args = parser.parse_args(argv)
    if args.merge:
        result = merge(args.output)
        print(f"Saved {len(result['rows'])} rows to {args.output}")
        for name, check in result["metadata"]["rerun_check"].items():
            print(f"  rerun {name}: max gap {check['max_abs_gap']:.2e}")
        return
    shard, shards = args.shard
    path = run(shard, shards, only=set(args.only) if args.only else None)
    print(f"Shard {shard}/{shards} done: {path}")


if __name__ == "__main__":
    main()
