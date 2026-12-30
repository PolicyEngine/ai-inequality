"""Decompose the transfer response, program by program, including health.

The headline run (`compute_ai_scenarios.py`) stores five named benefit
components (SNAP, SSI, TANF, WIC and the programs in
`household_state_benefits`) plus a total, which
leaves two gaps this script closes:

  1. Part of the non-credit benefit swing across the Rapid wage-inequality
     variants sits in programs the headline run never separated (school
     meals, housing, the commodity food program and others). This run uses
     the revised inputs from `ai_scenarios.json`. The original published
     build-p run also counted Head Start and Early Head Start, before the
     `NET_INCOME_EXCLUDED_BENEFITS` correction.

  2. Health programs are absent from `household_benefits` entirely: the
     registry routes them through `household_health_benefits`, which returns
     zero unless `gov.simulation.include_health_benefits_in_net_income` is
     enabled, and it is off by default. The unconditional value of the same
     coverage lives in `healthcare_benefit_value` (Medicaid, MSP, CHIP, the
     assigned ACA premium tax credit, the Basic Health Program and state
     programs), which is what `household_net_income_including_health_benefits`
     adds. At policyengine-us 1.764.6 the refundable credits leave out the
     premium tax credit. From 2.x they add it, so this script takes it out of
     them (`program_totals`) and counts it once, as health coverage.

Health coverage cannot move the SPM poverty results: `spm_unit_net_income`
counts cash benefits and subtracts out-of-pocket medical expenses, and never
adds coverage value. So this is reported as a variant of the income and
inequality measures, not a replacement basis for the headline numbers.

Runs the 2030 baseline plus the three Rapid wage-inequality variants — four
simulations rather than the headline run's twelve-plus.

Usage:
    python -m analysis.compute_transfer_detail --max-new-units 1
    Repeat on exit status 3 to compute the next unit in a fresh process.
    Add --dataset PATH --allow-unmanaged to run on a local file that
    policyengine's release doesn't certify.
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
from datetime import datetime, timezone

from . import branch_arrays, fiscal, health_tanf
from .ai_scenarios import (
    CAPITAL_INCOME_VARS,
    TARGET_YEAR,
    apply_ai_scenario,
    build_scenario,
)
from .compute_ai_scenarios import (
    EXIT_MORE_UNITS,
    SHOCK_REVISION,
    UnitBudget,
    UnitBudgetExhausted,
    _package_version,
    data_record,
    append_checkpoint,
    count_tanf_once,
    load_checkpoint,
    parse_unit_args,
    scenario_checkpoint_key,
)
from .policyengine_runtime import managed_us_run, policyengine_bundle, run_with_deep_stack

OUTPUT_PATH = os.path.join(
    os.path.dirname(__file__), "outputs", "transfer_detail.json"
)

#: Checkpoints live under $HOME, not the session scratchpad, which is wiped on
#: restart and has cost this analysis a completed run before.
CHECKPOINT_PATH = os.path.join(
    os.path.expanduser("~"),
    ".policyengine-runs",
    "ai-inequality-transfer-detail.jsonl",
)

#: The programs `household_benefits` adds at policyengine-us 1.764.6, kept as
#: the record of what the published run decomposed. Runs read the live list
#: from the engine instead (`benefit_programs`), because it changes across
#: versions: 2.x folds `head_start` and `early_head_start` into
#: `household_head_start_benefits`, counts `housing_assistance` instead of
#: `spm_unit_capped_housing_subsidy`, and adds `trump_dividend`. Inputs the
#: shock cannot move (Social Security, unemployment compensation, workers'
#: compensation, child support) stay in the decomposition so their invariance
#: is visible rather than assumed.
BENEFIT_PROGRAMS_1_764_6 = [
    "social_security",
    "ssi",
    "snap",
    "wic",
    "free_school_meals",
    "reduced_price_school_meals",
    "acp",
    "ebb",
    "tanf",
    "high_efficiency_electric_home_rebate",
    "residential_efficiency_electrification_rebate",
    "unemployment_compensation",
    "child_support_received",
    "workers_compensation",
    "educational_assistance",
    "financial_assistance",
    "survivor_benefits",
    "head_start",
    "early_head_start",
    "basic_income",
    "spm_unit_capped_housing_subsidy",
    "household_state_benefits",
    "commodity_supplemental_food_program",
]


def benefit_programs(sim, year):
    """Every program the running engine's `household_benefits` adds.

    Read from `gov.household.household_benefits`, so the decomposition sums
    back to the total on whichever engine version runs.
    """
    return list(
        sim.tax_benefit_system.parameters(f"{year}-01-01").gov.household.household_benefits
    )


#: Components of `healthcare_benefit_value`, which is unconditional, at
#: policyengine-us 1.764.6. Runs read the live list (`health_programs`).
HEALTH_PROGRAMS_1_764_6 = [
    "medicaid_cost",
    "msp_cost",
    "chip",
    "assigned_aca_ptc",
    "basic_health_program",
    "co_omnisalud",
    "or_healthier_oregon_cost",
]


def health_programs(sim, year):
    """Every program the running engine's `healthcare_benefit_value` adds."""
    return list(health_tanf.adds(sim, "healthcare_benefit_value", year))


AGGREGATES = [
    "household_benefits",
    "healthcare_benefit_value",
    "household_net_income",
    "household_net_income_including_health_benefits",
    "household_refundable_tax_credits",
]

VARIANTS = ["compressive", "proportional", "expansive"]


def _sum(sim, variable, year):
    """Weighted national total for a variable, at whatever entity it lives on."""
    return float(sim.calculate(variable, year).sum())


def program_totals(sim, year, programs, health):
    """Every benefit program, the health components, and the aggregates.

    ``health`` is ``health_programs``. Where the model's refundable credits add
    the premium tax credit, `household_refundable_tax_credits` here leaves it
    out, because a health program counts it. It also leaves out any repaid
    advance credit, which cancels a repayment inside income tax.
    Each term is a weighted sum, so subtracting within each state group
    and adding the differences gives the same national credit total.
    `household_refundable_tax_credits_model` is the model's total.
    `fiscal.revenue_components` uses the same names. Raises, naming every one,
    if the engine can't calculate a total or gives one that isn't finite.
    """
    # What the credit line holds that this script counts elsewhere or not at all.
    outside_credits = []
    if health_tanf.ptc_in_credit_lines(sim, year):
        outside_credits.append(health_tanf.PTC_IN_FORCE)
        if fiscal.repays_advance_ptc(sim, year):
            outside_credits.append(fiscal.REPAID_ADVANCE_PTC)
    totals, failed = {}, []
    for variable in [*programs, *health, *AGGREGATES, *outside_credits]:
        try:
            totals[variable] = _sum(sim, variable, year)
        except Exception as error:  # noqa: BLE001 - name every failure at once
            failed.append(f"{variable}: {type(error).__name__}: {error}")
        else:
            if not math.isfinite(totals[variable]):
                failed.append(f"{variable}: {totals[variable]}")
    if failed:
        raise RuntimeError("no total for " + "; ".join(failed))
    if outside_credits:
        credits = "household_refundable_tax_credits"
        totals[f"{credits}_model"] = totals[credits]
        totals[credits] -= sum(totals[variable] for variable in outside_credits)
    return totals


def _is_complete(totals, names):
    """Whether a saved unit has a finite amount under each of ``names``."""
    return isinstance(totals, dict) and all(
        isinstance(totals.get(name), (int, float)) and math.isfinite(totals[name])
        for name in names
    )


def _deltas(scenario_totals, baseline_totals):
    return {
        name: (
            None
            if scenario_totals.get(name) is None or baseline_totals.get(name) is None
            else (scenario_totals[name] - baseline_totals[name]) / 1e9
        )
        for name in scenario_totals
    }


def run(
    year=TARGET_YEAR,
    verbose=True,
    output_path=None,
    checkpoint_path=None,
    max_new_units=None,
    dataset=None,
    allow_unmanaged=False,
):
    """Run the four units and write the output. Returns it.

    Runs on a deep stack (``run_with_deep_stack``), as the scenarios do.
    """
    return run_with_deep_stack(
        _run,
        year,
        verbose,
        output_path,
        checkpoint_path,
        max_new_units,
        dataset,
        allow_unmanaged,
    )


@branch_arrays.sharing_where_ported()
def _run(
    year, verbose, output_path, checkpoint_path, max_new_units, dataset, allow_unmanaged
):
    budget = UnitBudget(max_new_units)
    output_path = output_path or OUTPUT_PATH
    checkpoint_path = CHECKPOINT_PATH if checkpoint_path is None else checkpoint_path
    if checkpoint_path == "none":
        checkpoint_path = None
    microsim_factory, fingerprint = managed_us_run(
        dataset=dataset, allow_unmanaged=allow_unmanaged
    )
    stamp = fingerprint["digest"] if checkpoint_path else None
    checkpoint = load_checkpoint(checkpoint_path, stamp)

    baseline_key, names_key, programs_key, health_key, bundle_key = keys = [
        f"{name}@{year}@shock{SHOCK_REVISION}"
        for name in ("baseline", "names", "programs", "health_programs", "bundle")
    ]
    # ``names`` lists what the baseline held when it was saved. Only the engine
    # knows whether its credit line has parts of its own (``program_totals``).
    if all(key in checkpoint for key in keys) and _is_complete(
        checkpoint[baseline_key],
        [
            *checkpoint[names_key],
            *checkpoint[programs_key],
            *checkpoint[health_key],
            *AGGREGATES,
        ],
    ):
        baseline_totals = checkpoint[baseline_key]
        programs = checkpoint[programs_key]
        health = checkpoint[health_key]
        bundle = checkpoint[bundle_key]
        if verbose:
            print("baseline ... (from checkpoint)", flush=True)
    else:
        budget.spend()
        if verbose:
            print("baseline ...", flush=True)
        sim = microsim_factory()
        count_tanf_once(sim, year)
        programs = benefit_programs(sim, year)
        health = health_programs(sim, year)
        baseline_totals = program_totals(sim, year, programs, health)
        bundle = policyengine_bundle(sim)
        append_checkpoint(checkpoint_path, baseline_key, baseline_totals, stamp)
        append_checkpoint(checkpoint_path, names_key, sorted(baseline_totals), stamp)
        append_checkpoint(checkpoint_path, programs_key, programs, stamp)
        append_checkpoint(checkpoint_path, health_key, health, stamp)
        append_checkpoint(checkpoint_path, bundle_key, bundle or {}, stamp)
        del sim
        gc.collect()

    rows = {}
    for variant in VARIANTS:
        scenario = build_scenario("Rapid", inequality=variant)
        key = scenario_checkpoint_key(
            f"rapid:{variant}", scenario, CAPITAL_INCOME_VARS, year
        )
        if _is_complete(checkpoint.get(key), baseline_totals):
            rows[variant] = checkpoint[key]
            if verbose:
                print(f"Rapid / {variant} ... (from checkpoint)", flush=True)
            continue

        budget.spend()
        if verbose:
            print(f"Rapid / {variant} ...", flush=True)
        sim = microsim_factory()
        count_tanf_once(sim, year)
        branch, _diagnostics = apply_ai_scenario(
            sim,
            f"transfer_detail_{variant}",
            scenario,
            year=year,
            capital_income_vars=CAPITAL_INCOME_VARS,
        )
        totals = program_totals(branch, year, programs, health)
        rows[variant] = totals
        append_checkpoint(checkpoint_path, key, totals, stamp)

        if verbose:
            d = _deltas(totals, baseline_totals)
            print(
                f"    benefits {d['household_benefits']:+,.1f}B"
                f"  health {d['healthcare_benefit_value']:+,.1f}B"
                f"  snap {d['snap']:+,.1f}B",
                flush=True,
            )
        del branch, sim
        gc.collect()

    payload = transfer_payload(
        year, datetime.now(timezone.utc).date().isoformat(), bundle, fingerprint,
        branch_arrays.metadata(), programs, health, baseline_totals, rows,
    )
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w") as handle:
        json.dump(payload, handle, indent=2, default=float)

    if verbose:
        _report(payload)
    return payload


def transfer_payload(year, run_date, bundle, fingerprint, arrays, programs, health,
                     baseline_totals, rows):
    """Describe the simulations that supplied the totals."""
    return {
        "year": year,
        "metadata": {
            "run_date": run_date,
            "budget_lab_version": "v1.0.1",
            "shock_revision": SHOCK_REVISION,
            "policyengine_version": (
                bundle.get("policyengine_version") or _package_version("policyengine")
            ),
            "country_model_version": (
                bundle.get("model_version") or _package_version("policyengine-us")
            ),
            **data_record(bundle, fingerprint),
            "legacy_input_renames": bundle.get("legacy_input_renames", {}),
            "net_income_excluded_benefits": bundle.get(
                "net_income_excluded_benefits", []
            ),
            "branch_arrays": arrays,
            "runtime_fingerprint": fingerprint,
            "benefit_programs": programs,
            "health_programs": health,
            "benefit_programs_sum_residual_b": _sum_residual_b(
                baseline_totals, programs
            ),
            "note": (
                "healthcare_benefit_value is unconditional; household_health_benefits "
                "is gated on gov.simulation.include_health_benefits_in_net_income and "
                "is zero in these runs. SPM poverty excludes coverage value by "
                "construction, so health is a variant of income and inequality only."
            ),
        },
        "baseline_totals": baseline_totals,
        "scenarios": {
            variant: {
                "totals": totals,
                "deltas_b": _deltas(totals, baseline_totals),
            }
            for variant, totals in rows.items()
        },
    }


def _sum_residual_b(totals, programs):
    """household_benefits minus the sum of its programs, $B; None if unscored."""
    values = [totals.get(name) for name in programs]
    total = totals.get("household_benefits")
    if total is None or any(value is None for value in values):
        return None
    return (total - sum(values)) / 1e9


def _report(payload):
    scenarios = payload["scenarios"]
    if not all(v in scenarios for v in VARIANTS):
        return
    print("\nPROGRAM-BY-PROGRAM RESPONSE ($B vs baseline)")
    header = f"{'program':44s} {'compress':>9s} {'prop':>8s} {'expand':>9s} {'swing':>8s}"
    print(header)
    print("-" * len(header))
    metadata = payload["metadata"]
    ordered = [
        *metadata["benefit_programs"],
        "household_benefits",
        *metadata["health_programs"],
        "healthcare_benefit_value",
    ]
    for name in ordered:
        vals = [scenarios[v]["deltas_b"].get(name) for v in VARIANTS]
        if any(x is None for x in vals):
            continue
        if all(abs(x) < 0.05 for x in vals):
            continue
        swing = vals[2] - vals[0]
        marker = "  <-- total" if name in ("household_benefits", "healthcare_benefit_value") else ""
        print(
            f"{name:44s} {vals[0]:>+9.2f} {vals[1]:>+8.2f} {vals[2]:>+9.2f} "
            f"{swing:>+8.2f}{marker}"
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", default=OUTPUT_PATH)
    parser.add_argument(
        "--checkpoint",
        default=CHECKPOINT_PATH,
        help="Resume store; 'none' disables resuming.",
    )
    args = parse_unit_args(parser, argv)
    try:
        run(
            output_path=args.output,
            checkpoint_path=args.checkpoint,
            max_new_units=args.max_new_units,
            dataset=args.dataset,
            allow_unmanaged=args.allow_unmanaged,
        )
    except UnitBudgetExhausted:
        print("Relaunch to resume from the checkpoint.", flush=True)
        return EXIT_MORE_UNITS
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
