"""Sensitivity sweep of labor→capital shift at multiple magnitudes.

Runs the shift at 0%, 10%, 20%, ..., 100% and records:
  - Net income Gini and market Gini
  - SPM poverty rate
  - Revenue decomposition: income tax, payroll, EITC, CTC, SNAP
  - Health spending and TANF by payer, which the revenue totals pay for

``total_rev_change_b`` (and its alias ``revenue_change_b``) counts health
coverage and TANF: it is ``fiscal.net_fiscal_impact``'s
``total_change_with_health_tanf``. Each state's ``state_net_change_b`` likewise
nets its share of health spending and its TANF. The rows keep the totals
without them (``total_rev_change_excluding_health_b``,
``total_rev_change_published_definition_b`` and each state's
``state_net_excluding_health_tanf_change_b``). Every shifted branch prices
Medicaid enrollees at the baseline's cost per enrollee: from policyengine-us
2.180.1 the model does this itself, and before it
``health_tanf.price_medicaid_at_baseline`` does.

Run it with ``python -m analysis.compute_shift_sweep``; ``--help`` lists the
options for an explicit local dataset.
"""

import contextlib
import gc
import json
import math
import os
from importlib.metadata import PackageNotFoundError, version

import numpy as np

from . import branch_arrays, health_tanf
from .constants import CAPITAL_INCOME_VARS, YEAR, whole_percent
from .fiscal import (
    LOCAL_BENEFITS,
    LOCAL_REFUNDABLE_CREDITS,
    OUTSIDE_CHART_TAXES,
    net_fiscal_impact,
    revenue_components,
    state_revenue_components,
)
from .labor_capital_shift import _apply_shift
from .labor_inputs import LABOR_VARS, require_labor_vars
from .metrics import extract_results as _extract_results
from .microdata_export import (
    write_microdata_manifest,
    write_scenario_household_microdata,
)
from .policyengine_runtime import (
    managed_us_microsimulation,
    policyengine_bundle,
    run_with_deep_stack,
)
from .run_record import require_same_source, run_record, run_source

SHIFT_LEVELS = [pct / 100 for pct in range(0, 101, 10)]

# Fiscal fields attached to each scenario row. The bucket names are the
# storytelling primitives for the website chart and the EA Forum post.
_FISCAL_FIELDS = [
    # All governments, counting health coverage and TANF once.
    ("total_rev_change_b", "total_change_with_health_tanf"),
    # The same less health spending, with TANF counted once.
    ("total_rev_change_excluding_health_b", "total_change_excluding_health"),
    # Taxes less household_refundable_tax_credits and household_benefits, as
    # the site defined the total before it counted health coverage and TANF:
    # no health spending, and a second copy of each state TANF program that
    # household_state_benefits also lists, at the full amount for every
    # eligible family.
    ("total_rev_change_published_definition_b", "total_change"),
    # Non-overlapping top-line aggregates.
    ("household_tax_change_b", "household_tax_before_refundable_credits_change"),
    # Refundable credits the totals net: the model's, less the premium tax
    # credit where the model adds it there (the health lines count it).
    ("refundable_credits_change_b", "household_refundable_tax_credits_change"),
    ("refundable_credits_model_change_b", "household_refundable_tax_credits_model_change"),
    ("premium_tax_credit_in_force_change_b", "premium_tax_credit_in_force_change"),
    ("benefits_change_b", "household_benefits_change"),
    ("employer_payroll_change_b", "employer_payroll_tax_change"),
    # Federal income-tax attribution (already inside household_tax_before...).
    ("fed_income_tax_before_refundable_credits_change_b",
     "fed_income_tax_before_refundable_credits_change"),
    ("fed_main_rates_change_b", "fed_income_tax_main_rates_change"),
    ("fed_capital_gains_tax_change_b", "fed_capital_gains_tax_change"),
    ("fed_amt_change_b", "fed_alternative_minimum_tax_change"),
    ("fed_niit_change_b", "fed_net_investment_income_tax_change"),
    ("fed_nonrefundable_credits_change_b", "fed_nonrefundable_credits_change"),
    ("fed_other_income_tax_items_change_b", "fed_other_income_tax_items_change"),
    # Dependents' federal income tax (policyengine-us 2.x), which the federal
    # chart's income tax band adds.
    ("dependent_income_tax_change_b", "dependent_income_tax_change"),
    # Payroll / self-employment (already inside household_tax_before...).
    ("employee_ss_tax_change_b", "employee_social_security_tax_change"),
    ("employee_medicare_tax_change_b", "employee_medicare_tax_change"),
    ("employer_ss_tax_change_b", "employer_social_security_tax_change"),
    ("employer_medicare_tax_change_b", "employer_medicare_tax_change"),
    ("self_employment_tax_change_b", "self_employment_tax_change"),
    # State (already inside household_tax_before... / refundable / benefits).
    ("state_tax_before_refundable_credits_change_b",
     "state_tax_before_refundable_credits_change"),
    ("state_refundable_credits_change_b", "state_refundable_credits_change"),
    ("state_benefits_change_b", "state_benefits_change"),
    # Federal refundable credit attribution.
    ("eitc_change_b", "eitc_change"),
    ("refundable_ctc_change_b", "refundable_ctc_change"),
    # Benefit attribution.
    ("snap_change_b", "snap_change"),
    ("ssi_change_b", "ssi_change"),
    ("tanf_change_b", "tanf_change"),
    ("wic_change_b", "wic_change"),
    # Health spending by payer (health_tanf), which household benefits leave out.
    ("health_change_b", "health_total_change"),
    ("federal_health_change_b", "federal_health_change"),
    ("state_health_change_b", "state_health_change"),
    ("health_value_change_b", "health_value_change"),
    # The premium tax credit inside federal_health_change_b, and what
    # healthcare_benefit_value prices beyond it (its assigned credit less the
    # credit in force).
    ("premium_tax_credit_change_b", "premium_tax_credit_change"),
    ("ptc_value_not_in_force_change_b", "ptc_value_not_in_force_change"),
    ("healthier_oregon_overlap_change_b", "healthier_oregon_overlap_change"),
    ("state_only_coverage_change_b", "state_only_coverage_change"),
    # Coverage policyengine-us prices that no government pays for, and the
    # programs whose pricing we leave out (health_tanf.EXCLUDED_HEALTH).
    ("unfunded_federal_coverage_change_b", "unfunded_federal_change"),
    ("unfunded_state_coverage_change_b", "unfunded_state_change"),
    ("excluded_health_programs_change_b", "excluded_health_programs_change"),
    # The TANF charged to the states beyond the copy household_state_benefits
    # holds, and that copy, which the totals above drop.
    ("tanf_state_charge_change_b", "tanf_charge_change"),
    ("tanf_in_state_benefits_change_b", "tanf_in_state_benefits_change"),
    # Taxes the totals count that no chart band holds.
    ("taxes_outside_charts_change_b", "taxes_outside_charts_change"),
    *((f"{variable}_change_b", f"{variable}_change") for variable in OUTSIDE_CHART_TAXES),
    # Local refundable credits and benefits, which no chart band holds either.
    ("local_refundable_credits_change_b", f"{LOCAL_REFUNDABLE_CREDITS}_change"),
    ("local_benefits_change_b", f"{LOCAL_BENEFITS}_change"),
    ("local_transfers_change_b", "local_transfers_change"),
    # Identity diagnostics.
    ("market_income_change_b", "household_market_income_change"),
    ("net_income_change_b", "household_net_income_change"),
    ("identity_residual_b", "_identity_residual"),
    ("chart_identity_residual_b", "_chart_identity_residual"),
]

# Legacy aliases preserved so downstream code/tests reading older keys still
# works. These all equal one of the new fields above.
_LEGACY_ALIASES = {
    # The website previously read "revenue_change_b"; keep it.
    "revenue_change_b": "total_rev_change_b",
    # Leaves out dependents' own tax (dependent_income_tax_change_b).
    "income_tax_change_b": "fed_income_tax_before_refundable_credits_change_b",
}


def _match_flags(sim):
    """``health_tanf.model_federal_match_check`` of ``sim``, in $B, by route.

    Each scenario row's ``federal_match_flags``: weighted costs the model books
    for people its own immigration tests bar, flagged for review. ``medicaid``,
    ``chip_child`` and ``chip_pregnant_standard`` are federal shares, and the
    standard pregnancy route can keep a federal match; ``msp`` counts federal
    and state costs. The revenue totals count all of them as the model books
    them.
    """
    return {
        name: value / 1e9
        for name, value in health_tanf.model_federal_match_check(sim, YEAR).items()
    }


def _fiscal_row(delta):
    missing = [key for _, key in _FISCAL_FIELDS if key not in delta]
    if missing:
        raise KeyError(f"net_fiscal_impact returned no {missing}")
    row = {name: delta[key] / 1e9 for name, key in _FISCAL_FIELDS}
    for alias, source in _LEGACY_ALIASES.items():
        row[alias] = row[source]
    return row


def _zero_fiscal_row():
    row = {name: 0.0 for name, _ in _FISCAL_FIELDS}
    for alias in _LEGACY_ALIASES:
        row[alias] = 0.0
    return row


#: Each state's health and TANF fields, as (row field, state component).
_STATE_HEALTH_TANF_FIELDS = (
    ("state_health_change_b", "state_health"),
    ("federal_health_change_b", "federal_health"),
    ("health_change_b", "health_total"),
    ("state_only_coverage_change_b", "state_only_coverage"),
    ("healthier_oregon_overlap_change_b", "healthier_oregon_overlap"),
    ("unfunded_federal_coverage_change_b", "unfunded_federal"),
    ("unfunded_state_coverage_change_b", "unfunded_state"),
    ("excluded_health_programs_change_b", "excluded_health_programs"),
    ("premium_tax_credit_change_b", "premium_tax_credit"),
    ("ptc_value_not_in_force_change_b", "ptc_value_not_in_force"),
    # Medicaid, CHIP and the Medicare Savings Programs, each split by the payer
    # shares policyengine-us books. These are gross program shares, not
    # matched spending alone: coverage a state pays for by itself stays in the
    # state's part, and the Qualifying Individual program, which the federal
    # government pays in full, in the federal part.
    ("federal_health_split_change_b", "federal_health_split"),
    ("state_health_split_change_b", "state_health_split"),
    ("tanf_change_b", "tanf"),
    ("tanf_state_charge_change_b", "tanf_charge"),
    ("tanf_in_state_benefits_change_b", "tanf_in_state_benefits"),
)


def _state_delta_rows(scenario_states, baseline_states):
    """Return per-state delta dicts keyed by two-letter state code, in $B.

    ``state_net_change_b`` is state tax less refundable state credits, the
    benefits in ``household_state_benefits``, the state's TANF beyond the copy
    those benefits hold (so the line holds its TANF once, as ``tanf`` pays
    it), and the state's share of health spending.
    ``state_net_excluding_health_tanf_change_b`` leaves out the last two, as
    the site's state measure did before it counted them. Refuses state
    components built without a ``health_frame``.
    """
    for states in (scenario_states, baseline_states):
        for code, components in states.items():
            if "state_health" not in components:
                raise KeyError(
                    f"{code}: the state components carry no health spending; pass "
                    "a health_frame to state_revenue_components"
                )
    if scenario_states.keys() != baseline_states.keys():
        # A state on one side only would count as zero on the other.
        differ = sorted(scenario_states.keys() ^ baseline_states.keys())
        raise ValueError(f"the scenario and the baseline hold different states: {differ}")
    rows = {}
    # Sorted so the output's key order does not depend on the hash seed.
    for code in sorted(scenario_states):
        scen, base = scenario_states[code], baseline_states[code]

        def change(component, scen=scen, base=base):
            return scen.get(component, 0.0) - base.get(component, 0.0)

        state_tax = change("household_state_tax_before_refundable_credits")
        state_credits = change("household_refundable_state_tax_credits")
        state_benefits = change("household_state_benefits")
        excluding = state_tax - state_credits - state_benefits
        row = {
            "state_tax_before_refundable_credits_change_b": state_tax / 1e9,
            "state_refundable_credits_change_b": state_credits / 1e9,
            "state_benefits_change_b": state_benefits / 1e9,
            "state_net_change_b": (
                excluding - change("tanf_charge") - change("state_health")
            ) / 1e9,
            "state_net_excluding_health_tanf_change_b": excluding / 1e9,
        }
        row.update(
            {field: change(component) / 1e9 for field, component in _STATE_HEALTH_TANF_FIELDS}
        )
        row.update(
            {
                "household_tax_before_refundable_credits_change_b": change(
                    "household_tax_before_refundable_credits"
                ) / 1e9,
                "household_refundable_tax_credits_change_b": change(
                    "household_refundable_tax_credits"
                ) / 1e9,
                "household_benefits_change_b": change("household_benefits") / 1e9,
                "eitc_change_b": change("eitc") / 1e9,
                "snap_change_b": change("snap") / 1e9,
                "capital_gains_tax_change_b": change("capital_gains_tax") / 1e9,
                "amt_change_b": change("alternative_minimum_tax") / 1e9,
                "niit_change_b": change("net_investment_income_tax") / 1e9,
                "household_weight": scen.get(
                    "household_weight", base.get("household_weight", 0.0)
                ),
            }
        )
        rows[code] = row
    return rows


OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "outputs", "shift_sweep.json")
MICRODATA_OUTPUT_DIR = os.path.join(
    os.path.dirname(__file__), "outputs", "shift_sweep_microdata"
)
MODEL_URL = "https://policyengine.github.io/policyengine-us/"
SHIFT_SWEEP_DESCRIPTION = (
    "Positive employment income and positive nonfarm self-employment "
    "income, including income from specified service businesses, fall by the "
    "selected share, and the same weighted total goes to positive capital "
    "income: "
    "long- and short-term capital gains, taxable interest, qualified and "
    "non-qualified dividends, and rental income. We scale every positive "
    "amount by one common factor, so each person gains in proportion to the "
    "capital income they already receive, and losses stay as they are. Tips, "
    "overtime premiums and retirement deferrals fall with each worker's wages, "
    "and pass-through businesses' wage bills fall by the selected share. We "
    "simulate current law with no behavioral responses."
)


def _package_version(package_name):
    try:
        return version(package_name)
    except PackageNotFoundError:
        return None


POLICYENGINE_PACKAGE = "policyengine"
POLICYENGINE_VERSION = (
    _package_version(POLICYENGINE_PACKAGE)
    or _package_version("policyengine-core")
    or "unknown"
)
POLICYENGINE_US_VERSION = _package_version("policyengine-us") or "unknown"


MTR_SOURCES = [
    ("employment_income", "Employment"),
    ("self_employment_income", "Self-employment"),
    ("long_term_capital_gains", "Long-term capital gains"),
    ("short_term_capital_gains", "Short-term capital gains"),
    ("qualified_dividend_income", "Qualified dividends"),
    ("non_qualified_dividend_income", "Ordinary dividends"),
    ("taxable_interest_income", "Taxable interest"),
    ("rental_income", "Rental income"),
]

MTR_TAX_TARGETS = [
    # (output_key, [PE variable(s) to sum]).
    ("fed_income_tax", ["income_tax"]),
    (
        "fed_income_tax_before_refundable_credits",
        ["income_tax_before_refundable_credits"],
    ),
    (
        "fed_income_plus_payroll_tax",
        [
            "income_tax",
            "employer_payroll_tax",
            "employee_social_security_tax",
            "employee_medicare_tax",
            "self_employment_tax",
        ],
    ),
]

MTR_DELTA_PCT = 0.01


def _federal_mtrs(sim, branch_prefix="mtr"):
    """Dollar-weighted federal income tax MTRs by income source.

    Each source is bumped by +1% of its (positive) values on a fresh
    sub-branch, then the change in federal income tax is divided by the
    weighted dollar change in the source to get a dollar-weighted MTR.
    `branch_prefix` lets the caller keep per-scenario branches from
    clashing.

    Branches must be created (with modified inputs) BEFORE any downstream
    variable is computed on the parent sim, otherwise PE's memoization
    propagates the parent value to child branches and all MTRs come out
    zero. Phases:
      1. Create all branches + set modified inputs
      2. Compute base totals on parent sim
      3. Compute bumped totals on each branch
    """
    try:
        branches = {}
        positive_totals = {}
        labels = {}
        for source_var, source_label in MTR_SOURCES:
            try:
                original = sim.calculate(source_var, period=YEAR)
            except Exception:
                continue
            raw = np.asarray(original, dtype=float)
            weights = np.asarray(original.weights, dtype=float)
            positive = np.where(raw > 0, raw, 0)
            positive_total = float((positive * weights).sum())
            if positive_total <= 0:
                continue

            branch_name = f"{branch_prefix}_{source_var}"[:48]
            branch = sim.get_branch(branch_name)
            branch.set_input(source_var, YEAR, raw + positive * MTR_DELTA_PCT)
            branches[source_var] = branch
            positive_totals[source_var] = positive_total
            labels[source_var] = source_label

        if not branches:
            return []

        def _sum_vars(source_sim, variables):
            return sum(
                float(
                    source_sim.calculate(
                        v, map_to="household", period=YEAR
                    ).sum()
                )
                for v in variables
            )

        base_totals = {
            key: _sum_vars(sim, variables)
            for key, variables in MTR_TAX_TARGETS
        }

        rows = []
        for source_var, branch in branches.items():
            positive_total = positive_totals[source_var]
            delta_gross = positive_total * MTR_DELTA_PCT
            row = {
                "source": source_var,
                "label": labels[source_var],
                "positive_total_t": positive_total / 1e12,
            }
            for key, variables in MTR_TAX_TARGETS:
                bumped_total = _sum_vars(branch, variables)
                delta_tax = bumped_total - base_totals[key]
                row[f"{key}_mtr"] = (
                    delta_tax / delta_gross if delta_gross else None
                )
            rows.append(row)
        return rows
    except Exception as exc:  # noqa: BLE001
        import traceback

        print(f"  _federal_mtrs failed: {exc}", flush=True)
        traceback.print_exc()
        return []


def _baseline_fact_sums(sim):
    """The totals behind ``_baseline_facts``. Each adds up across groups of households."""
    # The labor income the shift cuts (labor_inputs.LABOR_VARS).
    positive_labor_income = 0.0
    for var in LABOR_VARS:
        values = sim.calculate(var, period=YEAR)
        raw = np.asarray(values, dtype=float)
        positive_labor_income += float(
            (np.where(raw > 0, raw, 0) * np.asarray(values.weights, dtype=float)).sum()
        )

    positive_capital_income = 0.0
    for var in CAPITAL_INCOME_VARS:
        values = sim.calculate(var, period=YEAR)
        raw = np.asarray(values, dtype=float)
        weights = np.asarray(values.weights, dtype=float)
        positive_capital_income += float(
            (np.where(raw > 0, raw, 0) * weights).sum()
        )

    household_weight = np.asarray(
        sim.calculate("household_weight", period=YEAR), dtype=float
    )
    household_positive_capital = np.zeros_like(household_weight, dtype=float)
    for var in CAPITAL_INCOME_VARS:
        household_values = np.asarray(
            sim.calculate(var, period=YEAR, map_to="household"),
            dtype=float,
        )
        household_positive_capital += np.where(
            household_values > 0, household_values, 0
        )

    return {
        "positive_labor_income": positive_labor_income,
        "positive_capital_income": positive_capital_income,
        "households_with_positive_capital_income": float(
            household_weight[household_positive_capital > 0].sum()
        ),
        "households": float(household_weight.sum()),
    }


def _facts_from_sums(sums):
    """The baseline facts the website explainer shows, from ``_baseline_fact_sums``."""
    return {
        "labor_income_t": sums["positive_labor_income"] / 1e12,
        "positive_labor_income_t": sums["positive_labor_income"] / 1e12,
        "positive_capital_income_t": sums["positive_capital_income"] / 1e12,
        "households_with_positive_capital_income_share": (
            sums["households_with_positive_capital_income"] / sums["households"]
        ),
    }


def _baseline_facts(sim):
    """Return high-level baseline totals used in the website explainer."""
    try:
        return _facts_from_sums(_baseline_fact_sums(sim))
    except Exception:
        return {}


def _metadata(baseline, facts=None):
    """The run's record. ``facts`` replaces the baseline facts of ``baseline``'s own households."""
    bundle = policyengine_bundle(baseline)
    recorded = (bundle or {}).get("model_version")
    if recorded and POLICYENGINE_US_VERSION != "unknown" and recorded != POLICYENGINE_US_VERSION:
        # A managed bundle names the release's pinned model, not the one that ran.
        raise RuntimeError(
            f"the run's bundle records policyengine-us {recorded}, but "
            f"{POLICYENGINE_US_VERSION} is installed; run with the bundle's model "
            "or pass an explicit local dataset with --allow-unmanaged"
        )
    return {
        "year": YEAR,
        # The run's date, its labor income variables, and the code commit and
        # data file behind it (run_record).
        **run_record(bundle),
        "description": SHIFT_SWEEP_DESCRIPTION,
        "model_url": MODEL_URL,
        "policyengine_package": POLICYENGINE_PACKAGE,
        "policyengine_version": (
            bundle.get("policyengine_version") or POLICYENGINE_VERSION
        ),
        "country_model_package": (
            bundle.get("model_package") or "policyengine-us"
        ),
        "country_model_version": (
            bundle.get("model_version") or POLICYENGINE_US_VERSION
        ),
        "policyengine_us_version": (
            bundle.get("model_version") or POLICYENGINE_US_VERSION
        ),
        "policyengine_core_version": _package_version("policyengine-core"),
        "data_package": bundle.get("data_package"),
        "data_version": bundle.get("data_version"),
        "dataset_name": (
            bundle.get("runtime_dataset")
            or getattr(getattr(baseline, "dataset", None), "name", None)
        ),
        "dataset_uri": bundle.get("runtime_dataset_uri"),
        "policyengine_bundle": bundle or None,
        "baseline_facts": _baseline_facts(baseline) if facts is None else facts,
        # total_rev_change_b and each state's state_net_change_b net these.
        "health_tanf_programs": health_tanf.programs_metadata(baseline, YEAR),
        "branch_arrays": branch_arrays.metadata(),
    }


def _metrics_fields(metrics):
    """The distribution, poverty and income tax fields every scenario row holds."""
    return {
        "net_gini": metrics["net_gini"],
        "net_gini_including_health_benefits": (
            metrics["net_gini_including_health_benefits"]
        ),
        "market_gini": metrics["market_gini"],
        "net_top_10_share": metrics["top_10_share"],
        "net_top_1_share": metrics["top_1_share"],
        "net_top_0_1_share": metrics["top_0_1_share"],
        "market_top_10_share": metrics["market_top_10_share"],
        "market_top_1_share": metrics["market_top_1_share"],
        "market_top_0_1_share": metrics["market_top_0_1_share"],
        "spm_poverty_rate": metrics["spm_poverty_rate"],
        "fed_revenue_b": metrics["fed_revenue"] / 1e9,
    }


def _shift_label(shift_pct):
    return f"{shift_pct}% shift" if shift_pct else "Baseline"


def _scenario_row(
    shift_pct, metrics, fiscal_fields, state_deltas, federal_mtrs, match_flags, index_drift
):
    """One row of ``scenarios``. ``shift_pct`` is a whole percent, 0 for the baseline.

    ``match_flags`` and ``index_drift`` are None where the model reports neither.
    """
    row = {
        "shift_pct": shift_pct,
        "label": _shift_label(shift_pct),
        **_metrics_fields(metrics),
        "state_deltas": state_deltas,
        "federal_mtrs": federal_mtrs,
        **fiscal_fields,
    }
    if match_flags is not None:
        row["federal_match_flags"] = match_flags
    if index_drift is not None:
        row["medicaid_relative_index_max_abs_diff"] = index_drift
    return row


def run_shift_sweep(
    shift_levels=None,
    microsim_factory=managed_us_microsimulation,
    verbose=False,
    microdata_output_dir=MICRODATA_OUTPUT_DIR,
    include_mtrs=False,
    share_branch_arrays="auto",
):
    """Run the labor→capital shift sweep and return website/export-ready rows.

    Each shift level is simulated from a fresh baseline microsimulation. This
    avoids retaining many live PolicyEngine branches in memory at once, which
    becomes expensive when sweeping the full 0–100% grid. Each shifted branch's
    Medicaid enrollees cost what they cost in the baseline: the model prices
    them so from policyengine-us 2.180.1, and before it the branch takes the
    baseline's Medicaid denominator before it calculates anything.

    With ``share_branch_arrays``, the branches policyengine-us makes inside its
    formulas share the simulation's cached arrays until they read them, and an
    in-place write into a shared array raises (``analysis.branch_arrays``).
    Without it, every branch copies the whole cache, and the baseline stage
    passes a 39 GB footprint on the full microdata. ``"auto"`` (the default)
    installs the port on the policyengine-core it ports to, and otherwise
    relies on policyengine-core 3.32.12 or later, which shares branch arrays
    itself (``branch_arrays.core_shares_natively``). ``True`` installs the port
    except on such a core, and ``False`` skips it; neither turns a native
    core's sharing off.

    Runs on a deep stack (``run_with_deep_stack``): a shifted branch's first
    Medicaid read evaluates the fresh baseline's whole Medicaid chain, deeper
    than Python's default recursion limit.
    """
    return run_with_deep_stack(
        _run_shift_sweep,
        shift_levels,
        microsim_factory,
        verbose,
        microdata_output_dir,
        include_mtrs,
        share_branch_arrays,
    )


def _run_shift_sweep(
    shift_levels,
    microsim_factory,
    verbose,
    microdata_output_dir,
    include_mtrs,
    share_branch_arrays,
):
    # The setting controls the port. policyengine-core 3.32.12 and later share
    # branch arrays themselves whatever it says, and branch_arrays.metadata
    # records that.
    if share_branch_arrays == "auto":
        install_port = branch_arrays.port_applies()
    else:
        install_port = bool(share_branch_arrays) and not branch_arrays.core_shares_natively()
    sharing = (
        branch_arrays.shared_branch_arrays(freeze_sources=True)
        if install_port
        else contextlib.nullcontext()
    )
    with sharing:
        return _shift_sweep(
            shift_levels, microsim_factory, verbose, microdata_output_dir, include_mtrs
        )


def _shift_sweep(
    shift_levels, microsim_factory, verbose, microdata_output_dir, include_mtrs
):
    if shift_levels is None:
        shift_levels = SHIFT_LEVELS

    baseline = microsim_factory()
    require_labor_vars(baseline)
    source = run_source(policyengine_bundle(baseline))
    if verbose:
        print("\nComputing baseline metrics...")
    # Compute MTRs FIRST on fresh sim — PE memoizes downstream variables
    # on the parent, and once they're cached the MTR sub-branches return
    # the parent value instead of recomputing against the bumped input.
    baseline_mtrs = (
        _federal_mtrs(baseline, branch_prefix="mtr_base")
        if include_mtrs
        else []
    )
    base_metrics = _extract_results(baseline, "Baseline")
    base_frame = health_tanf.household_frame(baseline, YEAR)
    base_rev = revenue_components(baseline, health_frame=base_frame)
    base_states = state_revenue_components(baseline, health_frame=base_frame)
    # None where the model prices each branch at the baseline itself.
    medicaid_denominator = health_tanf.medicaid_denominator(baseline, YEAR)
    del base_frame
    # Where the model applies the federal immigration tests itself, each row
    # reports the federal shares it books for people those tests bar.
    report_match_flags = health_tanf.model_applies_federal_test(baseline)
    base_match_flags = _match_flags(baseline) if report_match_flags else None
    # Zero, or None where the model has no Medicaid relative cost index.
    base_drift = health_tanf.relative_index_drift(baseline, baseline, YEAR)
    metadata = _metadata(baseline)
    # The metadata reads the data file's sha256 again where policyengine keeps none.
    require_same_source(source, policyengine_bundle(baseline))
    microdata_files = []
    if microdata_output_dir:
        if verbose:
            print(f"Writing baseline household microdata to {microdata_output_dir}...")
        microdata_files.append(
            write_scenario_household_microdata(
                baseline,
                microdata_output_dir,
                "Baseline",
                0,
            )
        )
    del baseline

    scenarios = []

    scenarios.append(
        _scenario_row(
            0, base_metrics, _zero_fiscal_row(), {}, baseline_mtrs, base_match_flags, base_drift
        )
    )

    for pct in shift_levels:
        if pct == 0.0:
            continue
        shift_pct = whole_percent(pct)
        label = f"{shift_pct}% shift"
        if verbose:
            print(f"\nComputing {label} metrics...")

        sim = microsim_factory()
        require_same_source(source, policyengine_bundle(sim))
        branch, _ = _apply_shift(sim, f"sweep_{shift_pct}", pct)
        # Before anything reads Medicaid costs, so new enrollees add cost. A
        # no-op where the model prices the branch at the baseline itself.
        health_tanf.price_medicaid_at_baseline(branch, medicaid_denominator, YEAR)
        # Compute MTRs on a freshly-shifted branch before any downstream
        # metrics populate PE's memoization cache.
        scenario_mtrs = (
            _federal_mtrs(branch, branch_prefix=f"mtr_{shift_pct}")
            if include_mtrs
            else []
        )
        metrics = _extract_results(branch, label)
        frame = health_tanf.household_frame(branch, YEAR)
        match_flags = _match_flags(branch) if report_match_flags else None
        # Zero where the model prices the branch's Medicaid at the baseline.
        index_drift = health_tanf.relative_index_drift(sim, branch, YEAR)
        rev = revenue_components(branch, health_frame=frame)
        delta = net_fiscal_impact(rev, base_rev)
        scenario_states = state_revenue_components(branch, health_frame=frame)
        del frame
        state_deltas = _state_delta_rows(scenario_states, base_states)
        if microdata_output_dir:
            if verbose:
                print(f"  Writing household microdata for {label}...")
            microdata_files.append(
                write_scenario_household_microdata(
                    branch,
                    microdata_output_dir,
                    label,
                    shift_pct,
                )
            )

        scenarios.append(
            _scenario_row(
                shift_pct,
                metrics,
                _fiscal_row(delta),
                state_deltas,
                scenario_mtrs,
                match_flags,
                index_drift,
            )
        )

        if verbose:
            print(f"  Net Gini: {metrics['net_gini']:.4f}  Market Gini: {metrics['market_gini']:.4f}")
            print(f"  Poverty: {metrics['spm_poverty_rate']:.2%}")
            print(
                f"  Revenue change: ${delta['total_change_with_health_tanf']/1e9:+.1f}B "
                f"(health ${-delta['health_total_change']/1e9:+.1f}B; "
                f"without health ${delta['total_change_excluding_health']/1e9:+.1f}B)"
            )
            print(
                f"  Identity residuals: net income ${delta['_identity_residual']/1e9:+.2f}B, "
                f"charts ${delta['_chart_identity_residual']/1e9:+.3f}B"
            )
            if match_flags is not None:
                print(
                    "  Costs flagged for review, for people the model's tests bar "
                    f"($B; msp counts both payers): {match_flags}"
                )

        del branch
        del sim
        gc.collect()

    if microdata_output_dir:
        write_microdata_manifest(
            microdata_output_dir,
            metadata,
            microdata_files,
        )

    return {"year": YEAR, "metadata": metadata, "scenarios": scenarios}


def _parse_args(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dataset",
        help="an explicit local .h5 to run on (needs --allow-unmanaged); "
        "default: the policyengine release's certified dataset",
    )
    parser.add_argument(
        "--allow-unmanaged",
        action="store_true",
        help="let policyengine run a dataset or model outside its release bundle; "
        "the output's policyengine_bundle records the pairing as unverified",
    )
    parser.add_argument(
        "--levels",
        help="comma-separated shift percentages, e.g. 0,10 (default 0 to 100 by 10)",
    )
    parser.add_argument(
        "--parameter",
        action="append",
        default=[],
        metavar="PATH=VALUE",
        help="set a policyengine-us parameter to VALUE in every year, for a "
        "sensitivity run (repeatable); the output's policyengine_bundle records "
        "it as parameter_overrides",
    )
    parser.add_argument("--output", default=OUTPUT_PATH)
    parser.add_argument(
        "--microdata-output-dir",
        default=MICRODATA_OUTPUT_DIR,
        help="where to write household microdata; '' writes none",
    )
    args = parser.parse_args(argv)
    args.parameter_overrides = _parameter_overrides(parser, args.parameter)
    return args


def _parameter_overrides(parser, pairs):
    """``{path: value}`` from ``PATH=VALUE`` strings; each path at most once."""

    overrides = {}
    for pair in pairs:
        path, sep, value = pair.partition("=")
        path = path.strip()
        if not sep or not path:
            parser.error(f"--parameter takes PATH=VALUE, not {pair!r}")
        if path in overrides:
            parser.error(f"--parameter sets {path} twice")
        try:
            number = float(value)
        except ValueError:
            number = math.nan
        if not math.isfinite(number):
            parser.error(f"--parameter {path} needs a finite number, not {value!r}")
        overrides[path] = number
    return overrides


def main(argv=None):
    import functools

    args = _parse_args(argv)
    print("=" * 60)
    print("LABOR→CAPITAL SHIFT SWEEP")
    print("=" * 60)

    overrides = (
        {"parameter_overrides": args.parameter_overrides}
        if args.parameter_overrides
        else {}
    )
    factory = functools.partial(
        managed_us_microsimulation,
        dataset=args.dataset,
        allow_unmanaged=args.allow_unmanaged,
        **overrides,
    )
    levels = (
        [int(level) / 100 for level in args.levels.split(",")]
        if args.levels
        else None
    )
    result = run_shift_sweep(
        shift_levels=levels,
        microsim_factory=factory,
        verbose=True,
        microdata_output_dir=args.microdata_output_dir or None,
    )

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(result, f, indent=2)
    print(f"\nSaved to {args.output}")

    # Print summary table
    print("\n" + "=" * 75)
    print(f"{'Shift':>7} {'Market Gini':>12} {'Net Gini':>10} {'Poverty':>9} {'Rev Chg':>10}")
    print("-" * 75)
    for s in result["scenarios"]:
        print(
            f"{s['shift_pct']:>6}%"
            f"  {s['market_gini']:.4f}"
            f"  {s['net_gini']:.4f}"
            f"  {s['spm_poverty_rate']:.2%}"
            f"  ${s['total_rev_change_b']:>+.1f}B"
        )


if __name__ == "__main__":
    main()
