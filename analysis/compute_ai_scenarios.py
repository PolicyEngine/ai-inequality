"""Run the forecaster-calibrated AI scenarios through PolicyEngine-US.

Produces `analysis/outputs/ai_scenarios.json`: for each scenario, the revenue
decomposition, inequality and poverty metrics, decile shares, state-level
deltas, and the diagnostics needed to check the shock landed where it was
aimed.

Three families of run:

  scenarios      Slow / Moderate / Rapid, each with a shares-fixed
                 counterfactual and three labor-inequality variants.
  realization    Rapid / proportional swept over the share of the incremental
                 capital flow that reaches the individual tax base. The
                 Budget Lab holds this at 1.0 and flags it as a limitation;
                 it turns out to be the assumption the revenue estimate is
                 most sensitive to.
  capital scope  The same scenario with and without taxable retirement
                 distributions in the capital set, because including them
                 routes part of the capital shock through ordinary rates.

`total_rev_change_b` counts taxes, refundable credits and benefits, TANF among
them, and no health coverage. `total_rev_change_with_health_b` also pays for
Medicaid, CHIP, the Medicare Savings Programs, ACA premium tax credits and the
other health programs `health_tanf` counts. AI_SCENARIOS.md describes both.

Usage:
    python -m analysis.compute_ai_scenarios --max-new-units 1
    Repeat on exit status 3 to compute the next unit in a fresh process.
    Add --inputs v1.0.0 for the July comparison. It writes a separate
    ai_scenarios_v1_0_0_inputs.json and leaves the website payload alone.
    Add --dataset PATH --allow-unmanaged to run on a local file that
    policyengine's release doesn't certify, and --parameter PATH=VALUE for a
    sensitivity run on another parameter value.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import warnings
from dataclasses import replace
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version

import numpy as np

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None

from . import branch_arrays, health_tanf, run_record
from .ai_scenarios import (
    CAPITAL_INCOME_VARS,
    CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    CORPORATE_TAX_SCOPE_NOTE,
    LABOR_INCOME_VARS,
    PASSTHROUGH_CAPITAL_SHARE,
    PASSTHROUGH_VAR,
    TARGET_YEAR,
    WINDFALL_LABOR_INCOME_VARS,
    cap_diagnostics,
    cap_sums,
    build_scenario,
    default_scenario_grid,
    factor_shares,
    factor_sums,
    shock_diagnostics,
    shock_sums,
)
from .compare_scenario_vintages import (
    BEFORE_PATH as JULY_OUTPUT_PATH,
    JULY_CBO_GROWTH_FACTOR,
    JULY_TARGET_LABOR_SHARES,
)
from .fiscal import (
    LOCAL_BENEFITS,
    LOCAL_REFUNDABLE_CREDITS,
    net_fiscal_impact,
    revenue_components,
    state_revenue_components,
)
from .metrics import distribution_measures, result_series, result_sums, results
from .data_source import certified_build_id
from .income_columns import check_columns, check_parts
from .policyengine_runtime import (
    managed_us_run,
    parse_parameter_overrides,
    policyengine_bundle,
    run_with_deep_stack,
    runtime_fingerprint,
)
from .website_exports import ai_scenarios_website_payload

OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "outputs", "ai_scenarios.json")

#: Trimmed, camel-cased payload the site imports.
WEBSITE_OUTPUT_PATH = os.path.join(
    os.path.dirname(__file__), "..", "src", "data", "aiScenariosData.json"
)

#: Append-only record of completed units, so a killed run resumes instead of
#: starting over. Lives beside the run output, outside any temp directory that
#: a restart might clear.
CHECKPOINT_PATH = os.path.join(
    os.path.dirname(__file__), "outputs", "ai_scenarios_checkpoint.jsonl"
)
JULY_CHECKPOINT_PATH = os.path.splitext(JULY_OUTPUT_PATH)[0] + "_checkpoint.jsonl"
INPUT_VERSIONS = ("v1.0.0", "v1.0.1")

BASELINE_KEY = "baseline"

#: Bump when changing how the AI shock is applied or what this runner counts, so
#: a checkpoint can't mix units from before and after: every unit's key carries
#: it, the baseline's included. Revision 1 sets the stored *_before_lsr inputs
#: as well as the public labor variables. Revision 2 also moves specified
#: service self-employment income, counts each state's TANF once
#: (``count_tanf_once``) and reports each scenario's factor totals from the
#: labor and capital parts of passthrough income it grew. Revision 3 moves what
#: goes with the shocked income: tips, overtime premium and deferrals with each
#: worker's wages, business wage bills with total labor income, and the stored
#: parts of partnership and pension income with their totals (``income_columns``).
#: It is separate from
#: ``policyengine_runtime.RUNTIME_REVISION``, which pins what a managed
#: simulation computes for every study and which none of this changes. Every
#: published run records it, and the state, transfer and ingest scripts compare
#: it, so leave it alone for a change that only adds fields.
SHOCK_REVISION = 3

#: Bump when a unit's payload gains fields and the ones it had keep their
#: meaning and values. Every unit's key carries it too, so a checkpoint from
#: before the change is recomputed, not resumed without the new fields.
#: Revision 1 adds health spending (``HEALTH_FIELDS``, ``STATE_HEALTH_FIELDS``)
#: and the baseline's Medicaid denominators, which the scenarios need. Revision 2
#: adds the lines that make a total add up (``LINE_FIELDS``, ``LOCAL_FIELDS``).
OUTPUT_REVISION = 2

#: Exit status of a run that stopped after its unit budget with work left, so
#: a wrapper can relaunch it (fresh process, fresh memory) to resume.
EXIT_MORE_UNITS = 3


class UnitBudgetExhausted(Exception):
    """Raised before computing a unit once the run's unit budget is spent."""


class UnitBudget:
    """How many units a run may compute, as opposed to resume, before stopping.

    One full simulation of this pipeline reaches a memory footprint near the
    host's ceiling, and a process does not hand all of it back between
    units. Running one unit per process, resuming the rest from the
    checkpoint, keeps each process to a single simulation's peak.
    """

    def __init__(self, limit=None):
        self.limit = limit
        self.spent = 0

    def spend(self):
        if self.limit is not None and self.spent >= self.limit:
            raise UnitBudgetExhausted
        self.spent += 1


def add_dataset_args(parser):
    """Add the options that pick the data file a run loads."""
    parser.add_argument(
        "--dataset",
        help="US dataset path or URI (default: the certified release dataset)",
    )
    parser.add_argument(
        "--allow-unmanaged",
        action="store_true",
        help="let policyengine run a dataset or model outside its release bundle; "
        "the output records the file's sha256 and location",
    )


def add_parameter_arg(parser):
    """Add ``--parameter``, as the shift sweep has it."""
    parser.add_argument(
        "--parameter",
        action="append",
        default=[],
        metavar="PATH=VALUE",
        help="set a policyengine-us parameter to VALUE in every year, for a "
        "sensitivity run (repeatable); the output's policyengine_bundle records "
        "it as parameter_overrides",
    )


def parse_unit_args(parser, argv):
    """Add the shared data options and per-process limit, and require a way to resume."""
    parser.add_argument(
        "--max-new-units",
        type=int,
        help=(
            "Compute at most this many units missing from the checkpoint. "
            f"Relaunch on exit status {EXIT_MORE_UNITS} to resume."
        ),
    )
    add_dataset_args(parser)
    args = parser.parse_args(argv)
    if args.max_new_units is not None:
        if args.checkpoint in ("none", ""):
            parser.error("--max-new-units needs a checkpoint to resume from")
        if args.max_new_units < 1:
            parser.error("--max-new-units must be at least 1")
    return args


MODEL_URL = "https://policyengine.github.io/policyengine-us/"

DESCRIPTION = (
    "AI scenarios calibrated to the Karger et al. (2026) forecaster survey as "
    "implemented by The Budget Lab (Iselin and Nunn, 2026-07-20, revised "
    "2026-10-09). Labor and "
    "capital income are grown at scenario-specific rates derived from a "
    "target 2030 labor share, with an optional log-scale spread change in the "
    "labor income distribution. Static current-law microsimulation: no "
    "behavioural response, no labor supply response, no corporate sector."
)

JULY_DESCRIPTION = (
    "Comparison on the Budget Lab's July 2026 inputs (v1.0.0), using the "
    "original replication's rounded CBO growth factor of 1.0976."
)

REALIZATION_SWEEP = (0.0, 0.25, 0.50, 0.75, 1.0)

#: Buckets carried into the JSON, mirroring the shift sweep so the website can
#: reuse its chart code. Names on the left, `net_fiscal_impact` keys on the
#: right; all values are reported in billions.
FISCAL_FIELDS = (
    ("total_rev_change_b", "total_change"),
    ("household_tax_change_b", "household_tax_before_refundable_credits_change"),
    ("refundable_credits_change_b", "household_refundable_tax_credits_change"),
    ("benefits_change_b", "household_benefits_change"),
    ("employer_payroll_change_b", "employer_payroll_tax_change"),
    (
        "fed_income_tax_change_b",
        "fed_income_tax_before_refundable_credits_change",
    ),
    ("fed_main_rates_change_b", "fed_income_tax_main_rates_change"),
    ("fed_capital_gains_tax_change_b", "fed_capital_gains_tax_change"),
    ("fed_amt_change_b", "fed_alternative_minimum_tax_change"),
    ("fed_niit_change_b", "fed_net_investment_income_tax_change"),
    ("employee_ss_tax_change_b", "employee_social_security_tax_change"),
    ("employee_medicare_tax_change_b", "employee_medicare_tax_change"),
    ("employer_ss_tax_change_b", "employer_social_security_tax_change"),
    ("employer_medicare_tax_change_b", "employer_medicare_tax_change"),
    ("self_employment_tax_change_b", "self_employment_tax_change"),
    (
        "state_tax_change_b",
        "state_tax_before_refundable_credits_change",
    ),
    ("state_refundable_credits_change_b", "state_refundable_credits_change"),
    ("state_benefits_change_b", "state_benefits_change"),
    ("eitc_change_b", "eitc_change"),
    ("refundable_ctc_change_b", "refundable_ctc_change"),
    ("snap_change_b", "snap_change"),
    ("ssi_change_b", "ssi_change"),
    ("tanf_change_b", "tanf_change"),
    ("wic_change_b", "wic_change"),
    ("health_benefits_change_b", "health_benefits_change"),
    ("market_income_change_b", "household_market_income_change"),
    ("net_income_change_b", "household_net_income_change"),
    ("identity_residual_b", "_identity_residual"),
)

#: The lines that ``FISCAL_FIELDS`` leaves inside its totals. Kept apart from it
#: because the Windfall runner reports those too. Names on the left,
#: ``net_fiscal_impact`` keys on the right.
LINE_FIELDS = (
    # Federal income tax on the returns dependents file, which policyengine-us
    # computes from 2.x. ``fed_income_tax_change_b`` leaves it out.
    ("dependent_income_tax_change_b", "dependent_income_tax_change"),
    ("additional_medicare_tax_change_b", "additional_medicare_tax_change"),
    ("employee_state_payroll_tax_change_b", "employee_state_payroll_tax_change"),
    ("flat_tax_change_b", "flat_tax_change"),
    ("local_income_tax_change_b", "local_income_tax_before_refundable_credits_change"),
    ("local_occupational_tax_change_b", "local_occupational_tax_change"),
)
#: Local credits and benefits, where the model keeps them apart from the states'
#: (``reports_local_lines``).
LOCAL_FIELDS = (
    ("local_refundable_credits_change_b", f"{LOCAL_REFUNDABLE_CREDITS}_change"),
    ("local_benefits_change_b", f"{LOCAL_BENEFITS}_change"),
)

#: The lines that add up to ``total_rev_change_b``: taxes, then what they pay for.
TAX_LINES = (
    "fed_income_tax_change_b",
    "dependent_income_tax_change_b",
    "employee_ss_tax_change_b",
    "employee_medicare_tax_change_b",
    "additional_medicare_tax_change_b",
    "employee_state_payroll_tax_change_b",
    "employer_payroll_change_b",
    "self_employment_tax_change_b",
    "flat_tax_change_b",
    "state_tax_change_b",
    "local_income_tax_change_b",
    "local_occupational_tax_change_b",
)
TRANSFER_LINES = (
    "federal_refundable_credits_change_b",
    "state_refundable_credits_change_b",
    "local_refundable_credits_change_b",
    "benefits_change_b",
)
#: The largest gap a row may leave between its total and its lines, $B.
LINES_TOLERANCE_B = 1e-3

#: Health spending, which every field in ``FISCAL_FIELDS`` leaves out
#: (``health_benefits_change_b`` is zero while policyengine-us keeps health
#: coverage out of net income). Kept apart from ``FISCAL_FIELDS`` because the
#: Windfall runner reports those too and counts no health spending. Names on
#: the left, ``net_fiscal_impact`` keys on the right.
HEALTH_FIELDS = (
    # total_rev_change_b less health_spending_change_b.
    ("total_rev_change_with_health_b", "total_change_with_health_tanf"),
    # The federal and state parts add up to the total, and the premium tax
    # credit sits inside the federal part.
    ("health_spending_change_b", "health_total_change"),
    ("federal_health_spending_change_b", "federal_health_change"),
    ("state_health_spending_change_b", "state_health_change"),
    ("premium_tax_credit_change_b", "premium_tax_credit_change"),
)

#: Baseline levels of the same spending, for the baseline row's context, as
#: (context field, revenue component).
HEALTH_LEVELS = (
    ("health_spending_b", "health_total"),
    ("federal_health_spending_b", "federal_health"),
    ("state_health_spending_b", "state_health"),
    ("premium_tax_credit_b", "premium_tax_credit"),
)

#: Each state's changes in the same spending and in its TANF, as (row field,
#: state component).
STATE_HEALTH_FIELDS = (
    ("health_spending_change_b", "health_total"),
    ("federal_health_spending_change_b", "federal_health"),
    ("state_health_spending_change_b", "state_health"),
    ("premium_tax_credit_change_b", "premium_tax_credit"),
    ("tanf_change_b", "tanf"),
)

#: Payroll receipts, the line the Social Security cap acts on. Kept separate so
#: the cap mechanism can be shown rather than asserted.
PAYROLL_FIELDS = (
    "employee_ss_tax_change_b",
    "employer_ss_tax_change_b",
    "employee_medicare_tax_change_b",
    "employer_medicare_tax_change_b",
    "self_employment_tax_change_b",
)


def _package_version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def _branch_name(scenario):
    """Deterministic, PolicyEngine-safe branch name derived from the label.

    Deterministic rather than hash-based so a rerun produces the same branch
    names and the run stays diffable.
    """
    slug = "".join(char if char.isalnum() else "_" for char in scenario.label.lower())
    return f"ai_{slug}"[:48]


def _shock_settings(year, capital_income_vars):
    """The settings besides the scenario itself that decide a unit's numbers."""
    return {
        "shock_revision": SHOCK_REVISION,
        "output_revision": OUTPUT_REVISION,
        "year": year,
        "capital_income_vars": list(capital_income_vars),
        "labor_income_vars": list(LABOR_INCOME_VARS),
        "passthrough_var": PASSTHROUGH_VAR,
        "passthrough_capital_share": PASSTHROUGH_CAPITAL_SHARE,
    }


def _digest(payload):
    encoded = json.dumps(payload, sort_keys=True, default=float).encode()
    return hashlib.sha256(encoded).hexdigest()[:12]


def scenario_digest(scenario, capital_income_vars, year=TARGET_YEAR):
    """Short digest of the scenario and the shock settings applied with it.

    Checkpoint keys carry it, so a resumed run cannot return a unit computed
    from other scenario inputs under the same label. The Budget Lab's
    2026-10-09 revision moved the Moderate and Rapid labor shares without
    changing either label; keyed by label alone, a resume would have reused
    the July cells. Bump ``SHOCK_REVISION`` for changes to the shock code and
    ``OUTPUT_REVISION`` for new fields.
    """
    return _digest(
        {"scenario": scenario.to_dict(), **_shock_settings(year, capital_income_vars)}
    )


def scenario_checkpoint_key(prefix, scenario, capital_income_vars, year=TARGET_YEAR):
    """Checkpoint key for one unit: its family prefix plus its input digest."""
    return f"{prefix}@{scenario_digest(scenario, capital_income_vars, year)}"


def baseline_checkpoint_key(year, capital_income_vars):
    """Checkpoint key for the baseline unit, which depends on the year and on
    the capital set its factor-share context is measured with."""
    return f"{BASELINE_KEY}@{_digest(_shock_settings(year, capital_income_vars))}"


def _fiscal_row(delta):
    row = {name: delta.get(key, 0.0) / 1e9 for name, key in FISCAL_FIELDS}
    row["payroll_change_b"] = sum(row[field] for field in PAYROLL_FIELDS)
    return row


def reports_local_lines():
    """Whether this model lets a run take local lines out of the federal ones.

    policyengine-us 1.764.6 counts New York City's and Montgomery County's
    credits with the states', and leaves Denver's property tax relief out of
    ``household_benefits``, so ``fiscal.check_local_lines`` refuses it. A later
    model that it refuses stops the run.
    """
    return not (_package_version("policyengine-us") or "").startswith("1.")


def _line_row(delta, fiscal_row):
    """The rest of a total's lines, in $B, refusing lines that don't add up.

    Federal refundable credits are all refundable credits less the states' and
    the local ones. On a model without local lines, the states' hold those.
    """
    row = {name: delta[key] / 1e9 for name, key in LINE_FIELDS}
    row.update(
        {name: delta[key] / 1e9 for name, key in LOCAL_FIELDS if key in delta}
    )
    row["federal_refundable_credits_change_b"] = (
        fiscal_row["refundable_credits_change_b"]
        - fiscal_row["state_refundable_credits_change_b"]
        - row.get("local_refundable_credits_change_b", 0.0)
    )
    lines = {**fiscal_row, **row}
    row["lines_residual_b"] = lines["total_rev_change_b"] - (
        sum(lines[name] for name in TAX_LINES)
        - sum(lines.get(name, 0.0) for name in TRANSFER_LINES)
    )
    if not abs(row["lines_residual_b"]) <= LINES_TOLERANCE_B:
        raise ValueError(
            f"the lines miss the total by ${row['lines_residual_b']:,.4f}B; the "
            "model may have a tax or credit that no line holds"
        )
    return row


def _diff(scenario, baseline, key):
    return scenario.get(key, 0.0) - baseline.get(key, 0.0)


def _state_delta_rows(scenario_states, baseline_states):
    """Per-state fiscal deltas in billions, keyed by two-letter code."""
    rows = {}
    # Sorted so the output's key order does not depend on the hash seed.
    for code in sorted(set(scenario_states) | set(baseline_states)):
        scenario = scenario_states.get(code, {})
        baseline = baseline_states.get(code, {})

        state_tax = _diff(
            scenario, baseline, "household_state_tax_before_refundable_credits"
        )
        state_credits = _diff(
            scenario, baseline, "household_refundable_state_tax_credits"
        )
        state_benefits = _diff(scenario, baseline, "household_state_benefits")
        rows[code] = {
            "state_tax_change_b": state_tax / 1e9,
            "state_refundable_credits_change_b": state_credits / 1e9,
            "state_benefits_change_b": state_benefits / 1e9,
            "state_net_change_b": (state_tax - state_credits - state_benefits) / 1e9,
            "household_tax_change_b": _diff(
                scenario, baseline, "household_tax_before_refundable_credits"
            )
            / 1e9,
            "eitc_change_b": _diff(scenario, baseline, "eitc") / 1e9,
            "snap_change_b": _diff(scenario, baseline, "snap") / 1e9,
            "household_weight": scenario.get(
                "household_weight", baseline.get("household_weight", 0.0)
            ),
        }
    return rows


def _health_row(delta):
    """``HEALTH_FIELDS`` in billions. Refuses a delta that holds no health spending."""
    return {name: delta[key] / 1e9 for name, key in HEALTH_FIELDS}


def _add_state_health(rows, scenario_states, baseline_states):
    """Add each state's health spending and TANF to ``_state_delta_rows``' rows.

    ``state_net_change_b`` holds no TANF and no health spending, for any state:
    ``count_tanf_once`` takes the one state TANF program that
    ``household_state_benefits`` lists out of it. So
    ``state_net_change_with_health_and_tanf_b`` subtracts all of the state's
    TANF, once, and the state's share of health spending.
    """
    for code, row in rows.items():
        scenario = scenario_states[code]
        baseline = baseline_states[code]
        for field, component in STATE_HEALTH_FIELDS:
            row[field] = (scenario[component] - baseline[component]) / 1e9
        row["state_net_change_with_health_and_tanf_b"] = (
            row["state_net_change_b"]
            - row["tanf_change_b"]
            - row["state_health_spending_change_b"]
        )
    return rows


def _health_frame(sim, year):
    """``health_tanf.household_frame``, refusing a simulation that counts TANF twice.

    ``household_benefits`` holds TANF once after ``count_tanf_once``, so the
    total with health is the published total less health spending, with no TANF
    left to add or take out.
    """
    frame = health_tanf.household_frame(sim, year)
    if np.any(frame["tanf_in_state_benefits"]):
        raise ValueError(
            "household_state_benefits still lists a state TANF program; call "
            "count_tanf_once on the simulation before branching it"
        )
    return frame


#: The branch of a scenario's branch that holds the baseline's Medicaid prices.
HEALTH_BRANCH = "health_at_baseline_prices"


def _scenario_health_frame(branch, denominator_by_state, year):
    """A scenario's health spending, with Medicaid at the baseline's cost per enrollee.

    ``denominator_by_state`` is the baseline's
    ``health_tanf.medicaid_denominator_by_state``. Call it before calculating
    anything on ``branch``.

    From policyengine-us 2.180.1 the model prices the branch's enrollees that
    way itself, and this reads ``branch``. Before that, the model prices them
    from the branch's own enrollment, and the published
    ``net_gini_including_health_benefits`` holds that price. So the baseline's
    denominators go into a second branch, made from ``branch`` with its shocked
    inputs, and ``branch`` keeps computing what it always has. The second
    branch goes once its households' totals are out, so only one of the two
    holds a full set of results at a time.

    Refuses a branch that enrolls people in a state where the baseline enrolls
    nobody (``health_tanf.check_enrollees_priced``). In New York and Vermont an
    enrollee's cost can still move with who else in the tax unit enrolls
    (``health_tanf.price_medicaid_at_baseline``), as in the shift sweep.
    """
    if health_tanf.prices_medicaid_at_baseline_itself(branch):
        return _health_frame(branch, year)
    priced = branch.get_branch(HEALTH_BRANCH)
    try:
        health_tanf.price_medicaid_at_baseline(
            priced,
            health_tanf.medicaid_denominator_from_states(
                priced, denominator_by_state, year
            ),
            year,
        )
        frame = _health_frame(priced, year)
        health_tanf.check_enrollees_priced(priced, year)
        return frame
    finally:
        del branch.branches[HEALTH_BRANCH], priced
        gc.collect()


def _health_sums(root, sim, year):
    drift = health_tanf.relative_index_drift(root, sim, year)
    if health_tanf.model_applies_federal_test(sim):
        return {"flags": health_tanf.model_federal_match_check(sim, year)}, drift
    return {}, drift


def _health_checks(flags, drift):
    checks = {}
    if drift is not None:
        checks["medicaid_relative_index_max_abs_diff"] = drift
    if flags is not None:
        checks["federal_match_flags"] = {
            route: value / 1e9 for route, value in flags.items()
        }
    return checks


def _metric_parts(sim, year):
    series = result_series(sim, year)
    distribution = distribution_measures(
        series["net_income"],
        series["net_income_including_health_benefits"],
        series["market_income"],
    )
    return result_sums(series), distribution


def _metrics_row(metrics):
    """The distributional summary carried for every scenario."""
    return {
        "market_gini": metrics["market_gini"],
        "net_gini": metrics["net_gini"],
        "net_gini_including_health_benefits": metrics[
            "net_gini_including_health_benefits"
        ],
        "spm_poverty_rate": metrics["spm_poverty_rate"],
        "net_top_10_share": metrics["top_10_share"],
        "net_top_1_share": metrics["top_1_share"],
        "net_top_0_1_share": metrics["top_0_1_share"],
        "net_bottom_10_share": metrics["bottom_10_share"],
        "net_bottom_20_share": metrics["bottom_20_share"],
        "market_top_10_share": metrics["market_top_10_share"],
        "market_top_1_share": metrics["market_top_1_share"],
        "market_top_0_1_share": metrics["market_top_0_1_share"],
        "mean_net_income": metrics["mean_net_income"],
        "mean_market_income": metrics["mean_market_income"],
        "decile_shares": metrics["decile_shares"],
        "fed_revenue_b": metrics["fed_revenue"] / 1e9,
        "state_revenue_b": metrics["state_revenue"] / 1e9,
    }


#: The list ``household_state_benefits`` adds.
STATE_BENEFITS_PARAMETER = "gov.household.household_state_benefits"


def count_tanf_once(sim, year):
    """Take state TANF programs out of ``sim``'s state benefits list.

    policyengine-us 1.764.6 adds Massachusetts's TAFDC to
    ``household_benefits`` twice: through ``tanf``, for families that take TANF
    up, and through ``household_state_benefits``, at the full amount for every
    eligible family. This drops the second copy, so ``household_benefits``,
    household net income and everything built from them hold TAFDC once, as
    ``tanf`` pays it. ``household_state_benefits`` then holds no TANF for
    Massachusetts, as for every other state. SPM resources never held the
    second copy: ``spm_unit_benefits`` adds ``tanf`` and no state TANF program.

    Call it on a new simulation, before calculating anything or making a
    branch. It edits the dated lists of the parameter on the simulation's own
    tax-benefit system. policyengine-core looks up an ``adds`` parameter there
    each time it runs the variable, and a branch shares the system or clones
    its parameters, so branches read the same list. A simulation running
    policyengine-us's shared default system gets its own copy first, as
    ``Simulation.get_branch(clone_system=True)`` does, so no other simulation
    in the process changes.

    Returns what it did: the parameter and the programs removed, none when the
    list holds no state TANF program. Refuses a simulation that has already
    calculated a benefit total, and a model whose ``household_benefits``
    doesn't add ``tanf``, where dropping the program would lose it. A stand-in
    without a tax-benefit system passes.
    """
    record = {"parameter": STATE_BENEFITS_PARAMETER, "programs_removed": []}
    system = getattr(sim, "tax_benefit_system", None)
    if system is None:
        return record
    node = _state_benefits_node(system)
    if node is None:
        return record
    listed = {name for dated in node.values_list for name in dated.value or ()}
    programs = health_tanf.tanf_programs_in_state_benefits(
        health_tanf.state_tanf_variables(sim), listed
    )
    if not programs:
        return record

    added = health_tanf.adds(sim, "household_benefits", year)
    if added.count(health_tanf.TANF_VARIABLE) != 1:
        raise ValueError(
            f"household_benefits adds {health_tanf.TANF_VARIABLE} "
            f"{added.count(health_tanf.TANF_VARIABLE)} times, so taking {programs} "
            f"out of {STATE_BENEFITS_PARAMETER} would not count them once"
        )
    for name in ("household_state_benefits", "household_benefits"):
        if len(sim.get_holder(name).get_known_periods()):
            raise ValueError(
                f"{name} is already calculated with {programs} counted twice; "
                "call count_tanf_once on a new simulation"
            )
    if getattr(sim, "branches", None):
        raise ValueError("call count_tanf_once before making a branch")

    if system is getattr(type(sim), "default_tax_benefit_system_instance", None):
        system = sim.tax_benefit_system = system.clone()
        node = _state_benefits_node(system)

    def drop(parameters):
        for dated in node.values_list:
            dated.value = [name for name in dated.value or () if name not in programs]
        # Lists already read at an instant are cached on each parent node;
        # modify_parameters clears only the system's own cache.
        node.parent.clear_parent_cache()
        return parameters

    system.modify_parameters(drop)
    left = set(programs) & set(health_tanf.adds(sim, "household_state_benefits", year))
    if left:
        raise RuntimeError(f"household_state_benefits still adds {sorted(left)}")
    record["programs_removed"] = programs
    return record


def _state_benefits_node(system):
    """The parameter ``household_state_benefits`` adds, or None if undefined."""
    node = getattr(system, "parameters", None)
    for part in STATE_BENEFITS_PARAMETER.split("."):
        node = getattr(node, part, None)
    return node


def _removed_tanf_b(sim, year, programs):
    """What the programs ``count_tanf_once`` removed would have added, $B."""
    return (
        sum(
            float(sim.calculate(name, map_to="household", period=year).sum())
            for name in programs
        )
        / 1e9
    )


def _baseline_context(
    sim, year, capital_income_vars, labor_income_vars=WINDFALL_LABOR_INCOME_VARS
):
    """Aggregates that make the calibration mapping auditable.

    The Windfall runner calls this without ``labor_income_vars``, so the
    default is that study's labor income; this module passes its own.
    """
    return context_row(*context_sums(sim, year, capital_income_vars, labor_income_vars))


def context_sums(sim, year, capital_income_vars, labor_income_vars):
    factors = factor_sums(sim, year, capital_income_vars, labor_income_vars)
    wages, cap = cap_sums(sim, year)
    return {"factors": factors, "wages": wages}, cap


def context_row(sums, cap):
    shares = factor_shares(sums["factors"])
    context = {
        "modelled_labor_share": shares["modelled_labor_share"],
        "modelled_capital_share": shares["modelled_capital_share"],
        "positive_labor_income_t": shares["positive_labor_income"] / 1e12,
        "positive_capital_income_t": shares["positive_capital_income"] / 1e12,
    }
    context.update(cap_diagnostics(sums["wages"], cap))
    return context


def data_record(bundle, fingerprint):
    """Which data file a run loaded, as fields of its output's metadata.

    ``fingerprint`` holds the file's sha256. The certified build's fields are
    None unless that file is the certified one.
    """
    record = {
        "dataset_uri": bundle.get("runtime_dataset_uri"),
        "dataset_sha256": fingerprint.get("dataset_sha256"),
        "certified_data_build_id": bundle.get("certified_data_build_id"),
        "certified_data_artifact_sha256": bundle.get("certified_data_artifact_sha256"),
    }
    if certified_build_id(record) is None:
        record["certified_data_build_id"] = None
        record["certified_data_artifact_sha256"] = None
    return record


def _metadata(baseline, year, capital_income_vars, fingerprint):
    bundle = policyengine_bundle(baseline)
    return {
        "year": year,
        "description": DESCRIPTION,
        "model_url": MODEL_URL,
        "corporate_tax_scope_note": CORPORATE_TAX_SCOPE_NOTE,
        "capital_income_vars": list(capital_income_vars),
        "policyengine_version": (
            bundle.get("policyengine_version") or _package_version("policyengine")
        ),
        "country_model_package": bundle.get("model_package") or "policyengine-us",
        "country_model_version": (
            bundle.get("model_version") or _package_version("policyengine-us")
        ),
        "data_package": bundle.get("data_package"),
        "data_version": bundle.get("data_version"),
        "dataset_name": bundle.get("runtime_dataset"),
        **data_record(bundle, fingerprint),
        "legacy_input_renames": bundle.get("legacy_input_renames", {}),
        "net_income_excluded_benefits": bundle.get(
            "net_income_excluded_benefits", []
        ),
        "branch_arrays": branch_arrays.metadata(),
        "runtime_fingerprint": fingerprint,
        "policyengine_bundle": bundle or None,
    }


def load_checkpoint(path, fingerprint=None):
    """Read completed units from a checkpoint file, keyed by unit name.

    A run of this length should not be all-or-nothing, so each finished unit is
    appended as one JSON line. A process killed mid-write leaves a torn final
    line; that line is discarded rather than failing the resume.

    With ``fingerprint`` (a ``runtime_fingerprint``'s digest), only units that
    the same runtime wrote are returned. A unit from another engine, data file
    or runtime revision, or one written before units carried a fingerprint, is
    skipped with a warning: resuming it would pass old numbers off as new.
    """
    if not path or not os.path.exists(path):
        return {}
    records = {}
    skipped = 0
    with open(path, "rb") as handle:
        for raw_line in handle:
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                record = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(record, dict) or "key" not in record or "payload" not in record:
                continue
            if fingerprint is not None and record.get("fingerprint") != fingerprint:
                skipped += 1
                continue
            records[record["key"]] = record["payload"]
    if skipped:
        warnings.warn(
            f"{path}: skipped {skipped} checkpoint unit(s) written by another "
            f"runtime (current fingerprint {fingerprint}); they will be recomputed.",
            stacklevel=2,
        )
    return records


def _is_complete_checkpoint_line(raw_line):
    stripped = raw_line.strip()
    if not stripped:
        return True
    try:
        record = json.loads(stripped.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    return isinstance(record, dict) and "key" in record and "payload" in record


def _read_exact(handle, count):
    chunks = []
    remaining = count
    while remaining > 0:
        chunk = handle.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _write_all(handle, data):
    view = memoryview(data)
    written = 0
    while written < len(view):
        n = handle.write(view[written:])
        if not n:
            raise OSError("short write to checkpoint")
        written += n


def _last_line_start(handle, size):
    """Byte offset immediately after the last newline before ``size`` (or 0)."""
    chunk_size = 65536
    pos = size
    while pos > 0:
        read_size = min(chunk_size, pos)
        pos -= read_size
        handle.seek(pos)
        idx = _read_exact(handle, read_size).rfind(b"\n")
        if idx != -1:
            return pos + idx + 1
    return 0


def append_checkpoint(path, key, payload, fingerprint=None):
    """Append one completed unit, repairing any torn final line first."""
    if not path:
        return
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    record = {"key": key, "payload": payload}
    if fingerprint is not None:
        record["fingerprint"] = fingerprint
    encoded = (json.dumps(record, default=float) + "\n").encode("utf-8")
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        handle = os.fdopen(fd, "r+b", buffering=0)
    except BaseException:
        os.close(fd)
        raise
    with handle:
        # Hold LOCK_EX until descriptor close releases it; buffering=0 ensures
        # close() cannot retry buffered writes after a failed write or fsync.
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        repair_end = size
        prefix = b""
        if size > 0:
            handle.seek(size - 1)
            if _read_exact(handle, 1) != b"\n":
                line_start = _last_line_start(handle, size)
                handle.seek(line_start)
                tail = _read_exact(handle, size - line_start)
                if _is_complete_checkpoint_line(tail):
                    prefix = b"\n"
                    handle.seek(size)
                else:
                    handle.seek(line_start)
                    handle.truncate(line_start)
                    repair_end = line_start
            else:
                handle.seek(size)
        try:
            _write_all(handle, prefix + encoded)
            os.fsync(handle.fileno())
        except BaseException:
            try:
                handle.truncate(repair_end)
            except OSError:
                pass
            raise


def _run_one(
    scenario,
    baseline_revenue,
    baseline_states,
    microsim_factory,
    year,
    capital_income_vars,
    verbose,
    checkpoint_path=None,
    checkpoint=None,
    checkpoint_key=None,
    checkpoint_fingerprint=None,
    unit_budget=None,
    medicaid_denominator_by_state=None,
):
    """Run a single scenario from a fresh microsimulation.

    ``medicaid_denominator_by_state`` comes from the baseline, computed in this
    process or read from its checkpoint. A model that needs it refuses None.
    """
    key = scenario_checkpoint_key(
        checkpoint_key or scenario.label, scenario, capital_income_vars, year
    )
    if checkpoint and key in checkpoint:
        if verbose:
            print(f"  {scenario.label} ... (from checkpoint)", flush=True)
        return checkpoint[key]

    if unit_budget is not None:
        unit_budget.spend()
    if verbose:
        print(f"  {scenario.label} ...", flush=True)

    sim = microsim_factory()
    sums, other = scenario_sums(
        sim, scenario, year, capital_income_vars, medicaid_denominator_by_state
    )
    row = scenario_row(scenario, sums, other, baseline_revenue, baseline_states)

    if verbose:
        print(
            f"    revenue {row['total_rev_change_b']:+,.1f}B"
            f" (with health {row['total_rev_change_with_health_b']:+,.1f}B)"
            f"  payroll {row['payroll_change_b']:+,.1f}B"
            f"  poverty {row['spm_poverty_rate']:.2%}"
            f"  net Gini {row['net_gini']:.4f}",
            flush=True,
        )

    del sim
    gc.collect()
    append_checkpoint(checkpoint_path, key, row, checkpoint_fingerprint)
    return row


def _fiscal_sums(sim, year, health):
    local = reports_local_lines()
    revenue = revenue_components(
        sim, year=year, health_frame=health, local_lines=local, chart_lines=local
    )
    states = state_revenue_components(sim, year=year, health_frame=health)
    return revenue, states, local


def scenario_sums(
    sim, scenario, year, capital_income_vars, medicaid_denominator_by_state,
    log_normalization=None, *, move_partners_earnings=False,
):
    """A scenario's sums, which add up over groups of states, and what doesn't add up.

    A wage spread needs the same national log normalization in every group.
    ``distribution`` holds the Ginis and shares of the households in ``sim``.
    """
    counted_once = count_tanf_once(sim, year)
    branch, shock, settings = shock_sums(
        sim, _branch_name(scenario), scenario, year, capital_income_vars,
        LABOR_INCOME_VARS, log_normalization=log_normalization,
        move_partners_earnings=move_partners_earnings,
    )
    # Price health before calculating anything else in the branch.
    health = _scenario_health_frame(branch, medicaid_denominator_by_state, year)
    metrics, distribution = _metric_parts(branch, year)
    revenue, states, local = _fiscal_sums(branch, year, health)
    factors = factor_sums(
        branch, year, capital_income_vars, LABOR_INCOME_VARS,
        shock.get("passthrough_parts"),
    )
    removed = _removed_tanf_b(branch, year, counted_once["programs_removed"])
    wages, cap = cap_sums(branch, year)
    flags, drift = _health_sums(sim, branch, year)
    return {
        "shock": shock,
        "metrics": metrics,
        "revenue": revenue,
        "factors": factors,
        "removed_b": removed,
        "wages": wages,
        **flags,
    }, {
        "settings": settings,
        "distribution": distribution,
        "states": states,
        "local_lines": local,
        "counted_once": counted_once,
        "cap": cap,
        "drift": drift,
    }


def scenario_row(scenario, sums, other, baseline_revenue, baseline_states):
    delta = net_fiscal_impact(
        sums["revenue"], baseline_revenue, chart_lines=other["local_lines"]
    )
    states = other["states"]
    row = {
        "scenario": scenario.to_dict(),
        "diagnostics": shock_diagnostics(sums["shock"], other["settings"]),
        "factor_shares": factor_shares(sums["factors"]),
        "tanf_counted_once": {
            **other["counted_once"],
            "amount_removed_b": sums["removed_b"],
        },
        "social_security_cap": cap_diagnostics(sums["wages"], other["cap"]),
        "state_deltas": _add_state_health(
            _state_delta_rows(states, baseline_states), states, baseline_states
        ),
    }
    metrics = results(scenario.label, sums["metrics"], other["distribution"])
    row.update(_metrics_row(metrics))
    row.update(_fiscal_row(delta))
    row.update(_line_row(delta, row))
    row.update(_health_row(delta))
    row.update(_health_checks(sums.get("flags"), other["drift"]))
    return row


def run_ai_scenarios(
    scenarios=None,
    year=TARGET_YEAR,
    microsim_factory=None,
    capital_income_vars=CAPITAL_INCOME_VARS,
    realization_sweep=REALIZATION_SWEEP,
    include_capital_scope_sensitivity=True,
    verbose=False,
    checkpoint_path=CHECKPOINT_PATH,
    max_new_units=None,
    input_version="v1.0.1",
    dataset=None,
    allow_unmanaged=False,
    dataset_sha256=None,
    parameter_overrides=None,
    factory_settings=None,
):
    """Run the scenario grid plus sensitivities and return an export payload.

    Completed units are appended to `checkpoint_path` as they finish, and a
    rerun with the same path skips them. Each unit carries the runtime
    fingerprint (package versions, runtime revision and the data file's
    sha256), and only units the same runtime wrote are resumed, so an engine or
    data change recomputes everything instead of mixing vintages. Pass
    `checkpoint_path=None` to disable. Delete the file to force a clean run.

    `max_new_units` caps how many units (the baseline counts as one) this call
    computes rather than resumes; past it, `UnitBudgetExhausted` is raised
    before the next simulation starts.

    `dataset` and `allow_unmanaged` pick the data file, as in
    `managed_us_microsimulation`. A caller that passes its own
    `microsim_factory` picks the file itself, and must give its
    `dataset_sha256`. With a checkpoint it must also give `factory_settings`,
    a JSON value that names whatever else its simulations depend on (`{}` for
    nothing), because units are resumed without calling the factory. Each
    simulation's own record is checked against both. `parameter_overrides` maps parameter paths to values for a
    sensitivity run; the output's `policyengine_bundle` records them.

    `input_version="v1.0.0"` restores the July labor shares and the rounded
    CBO factor used in the original replication, including in both sweeps.

    Each scenario prices its Medicaid enrollees at the baseline's cost per
    enrollee (`_scenario_health_frame`). Before policyengine-us 2.180.1 that
    takes the baseline's Medicaid denominators, which the baseline's checkpoint
    unit keeps as one number per state, and it leaves one exception, in New York
    and Vermont (`health_tanf.price_medicaid_at_baseline`).

    Runs on a deep stack (`run_with_deep_stack`), as the shift sweep does: a
    scenario branch's first Medicaid read can recurse past Python's default
    limit. Branches share arrays where `analysis.branch_arrays` applies.
    """
    return run_with_deep_stack(
        _run_ai_scenarios,
        scenarios=scenarios,
        year=year,
        microsim_factory=microsim_factory,
        capital_income_vars=capital_income_vars,
        realization_sweep=realization_sweep,
        include_capital_scope_sensitivity=include_capital_scope_sensitivity,
        verbose=verbose,
        checkpoint_path=checkpoint_path,
        max_new_units=max_new_units,
        input_version=input_version,
        dataset=dataset,
        allow_unmanaged=allow_unmanaged,
        dataset_sha256=dataset_sha256,
        parameter_overrides=parameter_overrides,
        factory_settings=factory_settings,
    )


def _checked(microsim_factory, dataset_sha256, factory_settings):
    """``microsim_factory``, refusing a simulation whose record says otherwise.

    A record that identifies no data file, such as one whose file is gone, can't
    show that it is the one given, so it is refused. A simulation without a
    policyengine record at all has nothing to compare.
    """
    declared = factory_settings if isinstance(factory_settings, dict) else {}

    def factory():
        sim = microsim_factory()
        bundle = policyengine_bundle(sim) or {}
        if bundle:
            loaded = run_record.dataset_sha256(bundle)
            if loaded != dataset_sha256:
                raise ValueError(
                    f"the simulation loaded a data file with sha256 {loaded}, not the "
                    f"dataset_sha256 given, {dataset_sha256}"
                )
        overrides = bundle.get("parameter_overrides") or {}
        if overrides != (declared.get("parameter_overrides") or {}):
            raise ValueError(
                f"the simulation records parameter_overrides {overrides}, which "
                "factory_settings doesn't name"
            )
        return sim

    return factory


def baseline_sums(baseline, year, capital_income_vars, fingerprint):
    """The baseline's sums and what doesn't add up, as ``scenario_sums``."""
    check_columns(baseline)
    check_parts(baseline)
    counted_once = count_tanf_once(baseline, year)
    metrics, distribution = _metric_parts(baseline, year)
    health = _health_frame(baseline, year)
    revenue, states, _ = _fiscal_sums(baseline, year, health)
    denominators = health_tanf.medicaid_denominator_by_state(baseline, year)
    metadata = {
        **_metadata(baseline, year, capital_income_vars, fingerprint),
        "health_programs": health_tanf.programs_metadata(baseline, year),
        "labor_income_vars": list(LABOR_INCOME_VARS),
        "tanf_counted_once": counted_once,
    }
    removed = _removed_tanf_b(baseline, year, counted_once["programs_removed"])
    context, cap = context_sums(
        baseline, year, capital_income_vars, LABOR_INCOME_VARS
    )
    flags, drift = _health_sums(baseline, baseline, year)
    return {
        "metrics": metrics,
        "revenue": revenue,
        "removed_b": removed,
        "context": context,
        **flags,
    }, {
        "distribution": distribution,
        "states": states,
        "medicaid_denominator_by_state": denominators,
        "metadata": metadata,
        "cap": cap,
        "drift": drift,
    }


def baseline_payload(sums, other):
    """Build the baseline row and the inputs each scenario needs."""
    revenue = sums["revenue"]
    metadata = other["metadata"]
    row = {
        "scenario": {"name": "Baseline", "label": "Baseline"},
        "context": {
            **context_row(sums["context"], other["cap"]),
            **{name: revenue[key] / 1e9 for name, key in HEALTH_LEVELS},
        },
    }
    row.update(_metrics_row(results("Baseline", sums["metrics"], other["distribution"])))
    row.update(_health_checks(sums.get("flags"), other["drift"]))
    return {
        "row": row,
        "revenue": revenue,
        "states": other["states"],
        "metadata": {
            **metadata,
            "tanf_counted_once": {
                **metadata["tanf_counted_once"],
                "amount_removed_b": sums["removed_b"],
            },
        },
        "medicaid_denominator_by_state": other["medicaid_denominator_by_state"],
    }


def scenario_units(
    scenarios=None,
    capital_income_vars=CAPITAL_INCOME_VARS,
    realization_sweep=REALIZATION_SWEEP,
    include_capital_scope_sensitivity=True,
    input_version="v1.0.1",
):
    """List checkpoint prefixes, scenarios and capital variables in run order."""
    if scenarios is None:
        scenarios = default_scenario_grid()
    units = []

    def add(key, scenario, scope=capital_income_vars):
        if input_version == "v1.0.0":
            scenario = replace(
                scenario,
                target_labor_share=JULY_TARGET_LABOR_SHARES[scenario.name],
                cbo_growth_factor=JULY_CBO_GROWTH_FACTOR,
            )
        units.append((key, scenario, scope))

    for scenario in scenarios:
        add(f"grid:{scenario.label}", scenario)
    for rate in realization_sweep or ():
        add(
            f"realization:{rate}",
            build_scenario("Rapid", inequality="proportional", realization_rate=rate),
        )
    if include_capital_scope_sensitivity:
        for name in ("Slow", "Moderate", "Rapid"):
            add(
                f"capital_scope:{name}",
                build_scenario(name, inequality="proportional"),
                CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
            )
    return units


@branch_arrays.sharing_where_ported()
def _run_ai_scenarios(
    scenarios,
    year,
    microsim_factory,
    capital_income_vars,
    realization_sweep,
    include_capital_scope_sensitivity,
    verbose,
    checkpoint_path,
    max_new_units,
    input_version,
    dataset,
    allow_unmanaged,
    dataset_sha256,
    parameter_overrides,
    factory_settings,
):
    if input_version not in INPUT_VERSIONS:
        raise ValueError(f"Unknown Budget Lab input version {input_version!r}")
    budget = UnitBudget(max_new_units)

    if microsim_factory is None:
        if dataset_sha256 is not None or factory_settings is not None:
            raise ValueError(
                "dataset_sha256 and factory_settings go with a microsim_factory of your own"
            )
        microsim_factory, fingerprint = managed_us_run(
            dataset=dataset,
            allow_unmanaged=allow_unmanaged,
            parameter_overrides=parameter_overrides,
        )
    else:
        if dataset is not None or allow_unmanaged or parameter_overrides:
            raise ValueError(
                "a microsim_factory picks its own data file and parameters; give "
                "its dataset_sha256"
            )
        if checkpoint_path and factory_settings is None:
            raise ValueError(
                "a checkpoint is resumed without calling microsim_factory; give "
                "factory_settings, or checkpoint_path=None"
            )
        fingerprint = runtime_fingerprint(dataset_sha256, factory_settings=factory_settings)
        microsim_factory = _checked(microsim_factory, dataset_sha256, factory_settings)
    checkpoint_fingerprint = fingerprint["digest"] if checkpoint_path else None
    checkpoint = load_checkpoint(checkpoint_path, checkpoint_fingerprint)
    if checkpoint and verbose:
        print(f"Resuming: {len(checkpoint)} unit(s) already in the checkpoint.")

    if verbose:
        print(f"Baseline microsimulation for {year}...", flush=True)

    baseline_key = baseline_checkpoint_key(year, capital_income_vars)
    payload = checkpoint.get(baseline_key)
    if payload:
        if verbose:
            print("  (from checkpoint)", flush=True)
    else:
        budget.spend()
        baseline = microsim_factory()
        sums, other = baseline_sums(
            baseline, year, capital_income_vars, fingerprint
        )
        payload = baseline_payload(sums, other)
        del baseline
        gc.collect()
        append_checkpoint(checkpoint_path, baseline_key, payload, checkpoint_fingerprint)

    baseline_row = payload["row"]
    baseline_revenue = payload["revenue"]
    baseline_states = payload["states"]
    denominator_by_state = payload.get("medicaid_denominator_by_state")

    def row_for(key, scenario, scope):
        return _run_one(
            scenario, baseline_revenue, baseline_states, microsim_factory,
            year, scope, verbose,
            checkpoint_path=checkpoint_path,
            checkpoint=checkpoint,
            checkpoint_fingerprint=checkpoint_fingerprint,
            checkpoint_key=key,
            unit_budget=budget,
            medicaid_denominator_by_state=denominator_by_state,
        )

    units = scenario_units(
        scenarios, capital_income_vars, realization_sweep,
        include_capital_scope_sensitivity, input_version,
    )
    return scenario_file(
        year, baseline_row, payload["metadata"], units, row_for,
        datetime.now(timezone.utc).date().isoformat(), input_version, verbose,
    )


def scenario_file(year, baseline_row, metadata, units, row_for, run_date,
                  input_version="v1.0.1", verbose=False):
    """Describe this invocation and collect its rows in run order."""
    july = input_version == "v1.0.0"
    metadata = {
        **metadata,
        "run_date": run_date,
        "budget_lab_version": input_version,
        "shock_revision": SHOCK_REVISION,
        "output_revision": OUTPUT_REVISION,
        "description": JULY_DESCRIPTION if july else DESCRIPTION,
        "model_url": MODEL_URL,
        "corporate_tax_scope_note": CORPORATE_TAX_SCOPE_NOTE,
    }

    if verbose:
        context = baseline_row["context"]
        print(
            f"  modelled labor share {context['modelled_labor_share']:.1%}"
            f"  (labor ${context['positive_labor_income_t']:.2f}T,"
            f" capital ${context['positive_capital_income_t']:.2f}T)",
            flush=True,
        )
        print(
            f"  wages above the SS cap: "
            f"{context['share_of_wages_above_cap']:.1%} of wage income,"
            f" {context['share_of_workers_above_cap']:.1%} of workers",
            flush=True,
        )
        print("\nScenario grid:", flush=True)

    rows = []
    sensitivities = {}
    for key, scenario, scope in units:
        target = rows
        if key.startswith("realization:"):
            if verbose and "realization" not in sensitivities:
                print("\nRealization sweep (Rapid / proportional):", flush=True)
            target = sensitivities.setdefault("realization", [])
        elif key.startswith("capital_scope:"):
            name = "capital_scope_excluding_retirement"
            if verbose and name not in sensitivities:
                print("\nCapital scope sensitivity (retirement excluded):", flush=True)
            target = sensitivities.setdefault(name, [])
        target.append(row_for(key, scenario, scope))

    return {
        "year": year,
        "metadata": metadata,
        "baseline": baseline_row,
        "scenarios": rows,
        "sensitivities": sensitivities,
    }


def summary_table(result):
    """Return printable rows: label, revenue, payroll, poverty, Gini."""
    header = (
        f"{'scenario':38s} {'revenue $B':>11s} {'payroll $B':>11s} "
        f"{'poverty':>8s} {'net Gini':>9s}"
    )
    lines = [header, "-" * len(header)]
    baseline = result["baseline"]
    lines.append(
        f"{'Baseline':38s} {'--':>11s} {'--':>11s} "
        f"{baseline['spm_poverty_rate']:>7.2%} {baseline['net_gini']:>9.4f}"
    )
    for row in result["scenarios"]:
        lines.append(
            f"{row['scenario']['label']:38s} "
            f"{row['total_rev_change_b']:>+11,.1f} "
            f"{row['payroll_change_b']:>+11,.1f} "
            f"{row['spm_poverty_rate']:>7.2%} "
            f"{row['net_gini']:>9.4f}"
        )
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--inputs",
        choices=INPUT_VERSIONS,
        default="v1.0.1",
        help="Use the October revision (default) or the July v1.0.0 comparison.",
    )
    parser.add_argument(
        "--output",
        help="Full run output. Defaults to the selected vintage in analysis/outputs.",
    )
    parser.add_argument(
        "--website-output",
        help="Site payload path (default: the checked-in src/data file).",
    )
    parser.add_argument(
        "--no-website",
        action="store_true",
        help="Do not write the site payload, e.g. for a comparison run.",
    )
    parser.add_argument(
        "--checkpoint",
        help="Resume store; 'none' disables resuming.",
    )
    add_parameter_arg(parser)
    args = parse_unit_args(parser, argv)
    overrides = parse_parameter_overrides(parser, args.parameter)
    if overrides and not (args.output and args.checkpoint and args.no_website):
        parser.error(
            "a --parameter run needs its own --output and --checkpoint, and "
            "--no-website"
        )
    july = args.inputs == "v1.0.0"
    if july and args.website_output is not None:
        parser.error("The July comparison does not export a website payload")
    args.output = args.output or (JULY_OUTPUT_PATH if july else OUTPUT_PATH)
    args.website_output = args.website_output or WEBSITE_OUTPUT_PATH
    args.checkpoint = args.checkpoint or (
        JULY_CHECKPOINT_PATH if july else CHECKPOINT_PATH
    )
    checkpoint_path = None if args.checkpoint == "none" else args.checkpoint

    print("=" * 78)
    print("AI SCENARIOS (Budget Lab calibration, PolicyEngine-US)")
    print("=" * 78)

    try:
        result = run_ai_scenarios(
            verbose=True,
            checkpoint_path=checkpoint_path,
            max_new_units=args.max_new_units,
            input_version=args.inputs,
            dataset=args.dataset,
            allow_unmanaged=args.allow_unmanaged,
            parameter_overrides=overrides or None,
        )
    except UnitBudgetExhausted:
        print(
            f"\nUnit budget of {args.max_new_units} spent; relaunch to resume "
            "from the checkpoint.",
            flush=True,
        )
        return EXIT_MORE_UNITS

    output_dir = os.path.dirname(args.output)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    with open(args.output, "w") as handle:
        json.dump(result, handle, indent=2, default=float)
    print(f"\nSaved to {args.output}")

    if not july and not args.no_website:
        website_dir = os.path.dirname(args.website_output)
        if website_dir:
            os.makedirs(website_dir, exist_ok=True)
        payload = ai_scenarios_website_payload(result)
        with open(args.website_output, "w") as handle:
            json.dump(payload, handle, indent=2, default=float)
        print(f"Saved website payload to {args.website_output}")

    print()
    for line in summary_table(result):
        print(line)

    print(f"\n{result['metadata']['corporate_tax_scope_note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
