"""Shared fiscal helpers for analysis scenarios.

The decomposition below is non-overlapping and reconciles to the PolicyEngine-US
household net-income identity:

    household_net_income
        = household_market_income
        + household_benefits
        + household_refundable_tax_credits
        - household_tax_before_refundable_credits

Government net revenue (total) = taxes - transfers, where

    taxes     = household_tax_before_refundable_credits + employer_payroll_tax
    transfers = household_refundable_tax_credits + household_benefits

`household_tax_before_refundable_credits` already bundles federal income tax
(before refundable credits), employee payroll tax, self-employment tax, flat
tax, and state income tax before refundable credits. The federal-income-tax
subcomponents (main rates, capital-gains preferential tax, AMT, NIIT,
nonrefundable credits) are pulled out for attribution but their sum equals the
federal income tax portion - they must not be added to the aggregate.

Individual programs (EITC, refundable CTC, SNAP, SSI, ...) are also pulled out
for attribution only; they are already inside the refundable-credit and
benefit aggregates.

Health coverage and TANF: ``household_benefits`` holds no health coverage,
because policyengine-us keeps it out of household net income. It adds a state
TANF program that ``gov.household.household_state_benefits`` also lists
(Massachusetts's TAFDC at policyengine-us 1.764.6) through ``tanf`` for
families that take TANF up and again through ``household_state_benefits``, at
the full amount, for every eligible family. Pass a
``health_tanf.household_frame`` as ``health_frame`` to add each household's
health spending by payer and its TANF; ``net_fiscal_impact`` then reports

    total_change_excluding_health = total_change
                                    + the TANF copy in household_state_benefits
    total_change_with_health_tanf = total_change_excluding_health
                                    - health spending

so each family's TANF counts once, as ``tanf`` pays it.

Build the frame only on a simulation whose Medicaid enrollees cost what they
cost in the baseline: from policyengine-us 2.180.1 the model does this itself
(``health_tanf.prices_medicaid_at_baseline_itself``); before it, apply
``health_tanf.price_medicaid_at_baseline``.

From policyengine-us#10773, ``household_refundable_tax_credits`` adds the
premium tax credit. ``revenue_components`` nets it out of the refundable credit
lines, and the federal health line counts it, so it counts once.
"""

import numpy as np

from . import health_tanf
from .constants import YEAR

#: Taxes inside ``household_tax_before_refundable_credits`` that the site's
#: charts put in no band. The US federal chart adds federal income tax, the
#: employee Social Security and Medicare taxes, self-employment tax and
#: ``employer_payroll_tax``; the state charts add each state's
#: ``household_state_tax_before_refundable_credits``. That leaves the
#: Additional Medicare Tax and workers' state payroll taxes (both inside
#: ``employee_payroll_tax``), the flat tax, and the city and county taxes.
OUTSIDE_CHART_TAXES = (
    "additional_medicare_tax",
    "employee_state_payroll_tax",
    "flat_tax",
    "local_income_tax_before_refundable_credits",
    "local_occupational_tax",
)

#: The health and TANF totals ``revenue_components`` and
#: ``state_revenue_components`` add from a ``health_frame``. ``tanf`` is
#: already a revenue component.
HEALTH_TANF_KEYS = tuple(k for k in health_tanf.TOTAL_KEYS if k != "tanf")


#: Federal income tax inside ``household_tax_before_refundable_credits``
#: outside ``income_tax_before_refundable_credits``: from policyengine-us 2.x,
#: the tax of dependents who file their own returns. The federal chart counts
#: it in its income tax band.
DEPENDENT_INCOME_TAX = "dependent_income_tax"
#: Local refundable credits and benefits inside ``household_refundable_tax_credits``
#: and ``household_benefits``. No government line holds them: the federal chart
#: subtracts state amounts from those aggregates, so it leaves these out too.
LOCAL_REFUNDABLE_CREDITS = "household_refundable_local_tax_credits"
LOCAL_BENEFITS = "household_local_benefits"
#: Advance premium tax credits that a household repays with its federal income
#: tax. policyengine-us 2.273.0 counts the repayment in the tax and the same
#: amount as a refundable credit, so the two cancel in net income.
REPAID_ADVANCE_PTC = "repaid_advance_ptc_in_force"


def _hh_sum(sim, var, year=YEAR):
    return float(sim.calculate(var, map_to="household", period=year).sum())


def _hh_sum_if_defined(sim, var, year=YEAR):
    """``_hh_sum``, or zero on a model that doesn't define ``var``."""
    if var not in health_tanf._variables(sim):
        return 0.0
    return _hh_sum(sim, var, year)


#: Each local aggregate, the household aggregate that must hold it, and the
#: state aggregate that must not. The federal lines subtract the local amount
#: from the household one, so a local amount outside the household aggregate,
#: or also inside a state's, would be counted wrongly.
LOCAL_LINES = (
    (LOCAL_REFUNDABLE_CREDITS, "household_refundable_tax_credits", "household_refundable_state_tax_credits"),
    (LOCAL_BENEFITS, "household_benefits", "household_state_benefits"),
    (
        "local_income_tax_before_refundable_credits",
        "household_tax_before_refundable_credits",
        "household_state_tax_before_refundable_credits",
    ),
)


#: Aggregates that must not add the premium tax credit in force: the federal
#: health line counts it, and only the federal part of the credit lines nets
#: it out. In a state's or locality's credits it would land in their lines.
PTC_FREE_AGGREGATES = (
    "household_benefits",
    "household_state_benefits",
    "household_tax_before_refundable_credits",
    "household_refundable_state_tax_credits",
    LOCAL_REFUNDABLE_CREDITS,
)


def check_local_lines(sim, year):
    """Refuse a model whose local lines the federal and state lines would miscount.

    Two kinds of check. Exclusions follow every declared path, masked and
    formula-built aggregates included (``health_tanf.added_names``): for each
    of ``LOCAL_LINES`` the model defines, the state aggregate must reach none
    of what the local aggregate reaches, and ``PTC_FREE_AGGREGATES`` must not
    reach the premium tax credit in force. Additive equivalence counts every
    path through plain sums only (``health_tanf.leaf_counts``): the household
    aggregate must add each of the local aggregate's parts exactly as many
    times as the local one does, and where the credit lines add the premium
    tax credit, ``household_refundable_tax_credits`` must add it once. Neither
    may also reach those programs, or the credit, inside an aggregate the
    counts can't open (``health_tanf.hidden_routes``), whose amount the lines
    would leave in place. A stand-in without a model passes.
    ``check_premium_tax_credit_lines`` makes the credit's checks.
    """
    variables = health_tanf._variables(sim)
    for local, household, state in LOCAL_LINES:
        if local not in variables:
            continue
        local_leaves = health_tanf.leaf_counts(sim, local, year)
        household_leaves = health_tanf.leaf_counts(sim, household, year)
        reached = health_tanf.added_names(sim, local, year) | {local}
        shared = sorted(reached & (health_tanf.added_names(sim, state, year) | {state}))
        if shared:
            raise ValueError(
                f"{local} and {state} both add {shared}, which the lines would count twice"
            )
        miscounted = {
            name: (household_leaves.get(name, 0), count)
            for name, count in local_leaves.items()
            if household_leaves.get(name, 0) != count
        }
        if miscounted:
            raise ValueError(
                f"{household} doesn't add {local}'s programs as {local} does "
                f"(times {household} adds each, times {local} does): {miscounted}; "
                f"the federal lines subtract {local}"
            )
        hidden = health_tanf.hidden_routes(sim, household, year, reached)
        if hidden:
            raise ValueError(
                f"{household} also reaches {local}'s programs inside aggregates the "
                f"lines can't split: {hidden}; the federal lines subtract {local} once"
            )
    check_premium_tax_credit_lines(sim, year)


def check_premium_tax_credit_lines(sim, year):
    """Refuse a model whose lines would miscount the premium tax credit in force.

    The part of ``check_local_lines`` that also binds a run without local lines.
    """
    variables = health_tanf._variables(sim)
    ptc = health_tanf.PTC_IN_FORCE
    if ptc not in variables:
        return
    stop = (ptc,)
    for aggregate in PTC_FREE_AGGREGATES:
        if aggregate in variables and ptc in health_tanf.added_names(sim, aggregate, year, stop):
            raise ValueError(
                f"{aggregate} adds {ptc}, which the federal health line already counts"
            )
    if health_tanf.ptc_in_credit_lines(sim, year):
        credits = health_tanf.leaf_counts(sim, "household_refundable_tax_credits", year, stop)
        if credits.get(ptc, 0) != 1:
            raise ValueError(
                f"household_refundable_tax_credits adds {ptc} {credits.get(ptc, 0)} times, "
                "and the credit lines net it out once"
            )
        hidden = health_tanf.hidden_routes(
            sim, "household_refundable_tax_credits", year, {ptc}, stop
        )
        if hidden:
            raise ValueError(
                f"household_refundable_tax_credits also reaches {ptc} inside aggregates "
                f"the lines can't split: {hidden}; the credit lines net it out once"
            )


def _refundable_credits(sim, year, local_lines=True):
    """The model's refundable credits, and the premium tax credit among them.

    Returns ``(model_total, premium_tax_credit)``. The premium tax credit is
    zero unless ``household_refundable_tax_credits`` adds it
    (``health_tanf.ptc_in_credit_lines``). Checks the local lines first
    (``check_local_lines``), or without ``local_lines`` only the credit's.
    """
    if local_lines:
        check_local_lines(sim, year)
    else:
        check_premium_tax_credit_lines(sim, year)
    total = _hh_sum(sim, "household_refundable_tax_credits", year)
    if not health_tanf.ptc_in_credit_lines(sim, year):
        return total, 0.0
    return total, _hh_sum(sim, health_tanf.PTC_IN_FORCE, year)


def repays_advance_ptc(sim, year):
    """Whether the credit lines add the repaid advance premium tax credit.

    Refuses a model that adds it more than once, because ``revenue_components``
    nets it out of the tax and credit lines once.
    """
    if REPAID_ADVANCE_PTC not in health_tanf.credit_line_names(sim, year):
        return False
    counts = health_tanf.leaf_counts(
        sim, "household_refundable_tax_credits", year, stop=(REPAID_ADVANCE_PTC,)
    )
    if counts.get(REPAID_ADVANCE_PTC, 0) != 1:
        raise ValueError(
            f"household_refundable_tax_credits adds {REPAID_ADVANCE_PTC} "
            f"{counts.get(REPAID_ADVANCE_PTC, 0)} times, and the lines net it out once"
        )
    return True


def _tu_sum(sim, var, year=YEAR):
    return float(sim.calculate(var, period=year).sum())


def revenue_components(
    sim, year=YEAR, health_frame=None, local_lines=True, chart_lines=True
):
    """Return a comprehensive, non-overlapping revenue/transfer decomposition.

    Top-line aggregates (these reconcile to household net income):
      - household_tax_before_refundable_credits
      - household_refundable_tax_credits
      - household_benefits
      - employer_payroll_tax (government revenue, not in household_tax)

    Attribution subcomponents (already inside the aggregates above):
      Federal income tax before refundable credits:
        - income_tax_main_rates (ordinary-rate tax)
        - capital_gains_tax (preferential LTCG/qualified-dividend tax)
        - alternative_minimum_tax
        - net_investment_income_tax
        - income_tax_capped_non_refundable_credits (reduces tax)
      Payroll / self-employment:
        - employee_social_security_tax, employee_medicare_tax
        - employer_social_security_tax, employer_medicare_tax
        - self_employment_tax
      State:
        - household_state_tax_before_refundable_credits
        - household_refundable_state_tax_credits
        - household_state_benefits
      Federal refundable credits:
        - eitc, refundable_ctc
        - income_tax_refundable_credits (total federal refundable)
      Benefits:
        - snap, ssi, tanf, wic, household_health_benefits
      Taxes no chart band holds: ``OUTSIDE_CHART_TAXES``.

    With a ``health_frame`` (``health_tanf.household_frame`` of ``sim``), it
    also returns the national totals in ``HEALTH_TANF_KEYS``: health spending
    by payer and the TANF that ``household_state_benefits`` already holds.

    Where the model adds the premium tax credit to
    ``household_refundable_tax_credits`` (policyengine-us#10773),
    ``household_refundable_tax_credits`` here is the model's total less that
    credit (``premium_tax_credit_in_force``), because the federal health line
    counts it; ``household_refundable_tax_credits_model`` keeps the model's
    total for the net-income identity.

    Where the model adds a repaid advance premium tax credit to its refundable
    credits (``REPAID_ADVANCE_PTC``), the tax and credit lines here both leave
    it out, because the repayment sits inside federal income tax. The totals
    don't change, and ``household_tax_before_refundable_credits_model`` keeps
    the model's tax for the net-income identity.

    ``local_lines=False`` is for a run that reports no local line and no line
    that subtracts one. It leaves out the local credits and benefits, and with
    them the checks on how the household and state aggregates hold local
    programs. policyengine-us 1.764.6 needs it: its ``household_benefits``
    doesn't add Denver's property tax relief, so ``check_local_lines`` refuses
    the model. No total here uses the local amounts. The charts' lines do, so
    a ``health_frame`` needs them, unless the run also passes
    ``chart_lines=False`` to say that it reports totals alone. Such a run
    passes ``chart_lines=False`` to ``net_fiscal_impact`` too, which then
    leaves out the check on the charts' lines.
    """
    if health_frame is not None and not local_lines and chart_lines:
        raise ValueError("the charts' lines subtract the local lines; pass local_lines=True")
    refundable_model, ptc_in_force = _refundable_credits(sim, year, local_lines)
    components = {
        # --- Aggregates (use these for totals) ---
        "household_tax_before_refundable_credits": _hh_sum(
            sim, "household_tax_before_refundable_credits", year
        ),
        "household_refundable_tax_credits": refundable_model - ptc_in_force,
        "household_refundable_tax_credits_model": refundable_model,
        "premium_tax_credit_in_force": ptc_in_force,
        DEPENDENT_INCOME_TAX: _hh_sum_if_defined(sim, DEPENDENT_INCOME_TAX, year),
        **(
            {
                LOCAL_REFUNDABLE_CREDITS: _hh_sum_if_defined(sim, LOCAL_REFUNDABLE_CREDITS, year),
                LOCAL_BENEFITS: _hh_sum_if_defined(sim, LOCAL_BENEFITS, year),
            }
            if local_lines
            else {}
        ),
        "household_benefits": _hh_sum(sim, "household_benefits", year),
        "employer_payroll_tax": _hh_sum(sim, "employer_payroll_tax", year),
        # --- Federal income tax subcomponents (sum to fed income tax portion) ---
        "fed_income_tax_main_rates": _tu_sum(sim, "income_tax_main_rates", year),
        "fed_capital_gains_tax": _tu_sum(sim, "capital_gains_tax", year),
        "fed_alternative_minimum_tax": _tu_sum(sim, "alternative_minimum_tax", year),
        "fed_net_investment_income_tax": _tu_sum(
            sim, "net_investment_income_tax", year
        ),
        "fed_nonrefundable_credits": _tu_sum(
            sim, "income_tax_capped_non_refundable_credits", year
        ),
        # Catch-all for the three minor additive items inside
        # income_tax_before_refundable_credits that don't get their own line:
        # recapture of investment credit, unreported payroll tax,
        # qualified-retirement penalty. Near-zero in current law, but
        # exposed so the 5-bucket decomposition stays MECE for any reform.
        "fed_other_income_tax_items": (
            _tu_sum(sim, "recapture_of_investment_credit", year)
            + _tu_sum(sim, "unreported_payroll_tax", year)
            + _tu_sum(sim, "qualified_retirement_penalty", year)
        ),
        "fed_income_tax_before_refundable_credits": _tu_sum(
            sim, "income_tax_before_refundable_credits", year
        ),
        # --- Payroll / self-employment ---
        "employee_social_security_tax": _hh_sum(
            sim, "employee_social_security_tax", year
        ),
        "employee_medicare_tax": _hh_sum(sim, "employee_medicare_tax", year),
        "employer_social_security_tax": _hh_sum(
            sim, "employer_social_security_tax", year
        ),
        "employer_medicare_tax": _hh_sum(sim, "employer_medicare_tax", year),
        "self_employment_tax": _hh_sum(sim, "self_employment_tax", year),
        # --- State ---
        "state_tax_before_refundable_credits": _hh_sum(
            sim, "household_state_tax_before_refundable_credits", year
        ),
        "state_refundable_credits": _hh_sum(
            sim, "household_refundable_state_tax_credits", year
        ),
        "state_benefits": _hh_sum(sim, "household_state_benefits", year),
        # --- Federal refundable credit components ---
        "income_tax_refundable_credits": _hh_sum(
            sim, "income_tax_refundable_credits", year
        ),
        "eitc": _hh_sum(sim, "eitc", year),
        "refundable_ctc": _hh_sum(sim, "refundable_ctc", year),
        # --- Benefit components ---
        "snap": _hh_sum(sim, "snap", year),
        "ssi": _hh_sum(sim, "ssi", year),
        "tanf": _hh_sum(sim, "tanf", year),
        "wic": _hh_sum(sim, "wic", year),
        "health_benefits": _hh_sum(sim, "household_health_benefits", year),
        # --- Identity-check variables ---
        "household_market_income": _hh_sum(sim, "household_market_income", year),
        "household_net_income": _hh_sum(sim, "household_net_income", year),
    }
    for variable in OUTSIDE_CHART_TAXES:
        components[variable] = _hh_sum(sim, variable, year)
    if repays_advance_ptc(sim, year):
        repaid = _hh_sum(sim, REPAID_ADVANCE_PTC, year)
        tax = "household_tax_before_refundable_credits"
        components[REPAID_ADVANCE_PTC] = repaid
        components[f"{tax}_model"] = components[tax]
        for line in (
            tax,
            "fed_income_tax_before_refundable_credits",
            "household_refundable_tax_credits",
        ):
            components[line] -= repaid
    if health_frame is not None:
        totals = health_tanf.national_totals(health_frame)
        components.update({key: totals[key] for key in HEALTH_TANF_KEYS})
    return components


def net_fiscal_impact(components, baseline_components, chart_lines=True):
    """Return delta dictionary. Positive = more government revenue.

    Total change is computed from the *aggregates only* to avoid double-counting
    the subcomponents. Subcomponent deltas are reported for attribution.
    ``taxes_outside_charts_change`` adds the ``OUTSIDE_CHART_TAXES`` deltas.
    When the components carry health spending (a ``health_frame``),
    ``total_change_excluding_health`` counts TANF once and
    ``total_change_with_health_tanf`` also pays for health coverage, and
    ``_chart_identity_residual`` is what the site's charts and the taxes
    outside them leave of that total, which should be zero. A run that reports
    totals alone passes ``chart_lines=False`` and gets no residual: without the
    local lines (``revenue_components``), one would read as measured.
    """
    delta = {f"{k}_change": components[k] - baseline_components[k] for k in components}

    # Government net revenue = taxes - transfers
    # Taxes = household_tax_before_refundable_credits + employer_payroll_tax
    # Transfers = household_refundable_tax_credits + household_benefits
    total_change = (
        delta["household_tax_before_refundable_credits_change"]
        + delta["employer_payroll_tax_change"]
        - delta["household_refundable_tax_credits_change"]
        - delta["household_benefits_change"]
    )
    delta["total_change"] = total_change

    # Identity: change in (market - net) should equal the household side of the
    # model's net-income identity, from the model's own aggregates (its
    # refundable credits include the premium tax credit the totals net out, and
    # its tax and credits any repaid advance credit).
    market_minus_net_change = (
        delta["household_market_income_change"] - delta["household_net_income_change"]
    )
    refundable_model_change = delta.get(
        "household_refundable_tax_credits_model_change",
        delta["household_refundable_tax_credits_change"],
    )
    tax_model_change = delta.get(
        "household_tax_before_refundable_credits_model_change",
        delta["household_tax_before_refundable_credits_change"],
    )
    household_side_change = (
        tax_model_change
        - refundable_model_change
        - delta["household_benefits_change"]
    )
    delta["_identity_residual"] = market_minus_net_change - household_side_change
    local_changes = [
        delta[f"{variable}_change"]
        for variable in (LOCAL_REFUNDABLE_CREDITS, LOCAL_BENEFITS)
        if variable in components
    ]
    # A run without local lines gets no local total: zero would read as measured.
    if local_changes:
        delta["local_transfers_change"] = sum(local_changes)

    delta["taxes_outside_charts_change"] = sum(
        delta.get(f"{variable}_change", 0.0) for variable in OUTSIDE_CHART_TAXES
    )
    if "health_total" in components:
        delta["total_change_excluding_health"] = (
            total_change + delta["tanf_in_state_benefits_change"]
        )
        delta["total_change_with_health_tanf"] = (
            delta["total_change_excluding_health"] - delta["health_total_change"]
        )
    if "health_total" in components and chart_lines:
        delta["_chart_identity_residual"] = (
            delta["total_change_with_health_tanf"]
            - federal_chart_change(delta)
            - states_chart_change(delta)
            - delta["taxes_outside_charts_change"]
            # Local refundable credits and benefits sit in no chart either.
            + delta.get("local_transfers_change", 0.0)
        )

    return delta


def federal_chart_change(delta):
    """The US federal chart's total, built from ``net_fiscal_impact`` deltas.

    Mirrors ``federalRow`` in ``src/utils/sweepRevenue.js``: federal
    income tax (dependents' included) less federal refundable credits, payroll
    taxes (employee Social Security and Medicare, self-employment and every
    employer payroll tax), less benefits outside ``household_state_benefits``,
    local benefits and TANF, less the federal government's health spending.
    Federal refundable credits are the credits the totals net less the states'
    and local governments'.
    """
    income_tax = (
        delta["fed_income_tax_before_refundable_credits_change"]
        + delta.get(f"{DEPENDENT_INCOME_TAX}_change", 0.0)
        - (
            delta["household_refundable_tax_credits_change"]
            - delta["state_refundable_credits_change"]
            - delta.get(f"{LOCAL_REFUNDABLE_CREDITS}_change", 0.0)
        )
    )
    payroll = (
        delta["employer_payroll_tax_change"]
        + delta["employee_social_security_tax_change"]
        + delta["employee_medicare_tax_change"]
        + delta["self_employment_tax_change"]
    )
    benefits = (
        delta["household_benefits_change"]
        - delta["state_benefits_change"]
        - delta.get(f"{LOCAL_BENEFITS}_change", 0.0)
        - delta["tanf_change"]
    )
    return income_tax + payroll - benefits - delta["federal_health_change"]


def states_chart_change(delta):
    """Every state chart's total added up, from national ``net_fiscal_impact`` deltas.

    Mirrors ``stateDeltaRow`` in ``src/utils/sweepRevenue.js``: state tax
    before refundable credits, less refundable state credits, the benefits in
    ``household_state_benefits``, the TANF those benefits don't already hold,
    and the states' health spending.
    """
    return (
        delta["state_tax_before_refundable_credits_change"]
        - delta["state_refundable_credits_change"]
        - delta["state_benefits_change"]
        - delta["tanf_charge_change"]
        - delta["state_health_change"]
    )


STATE_BREAKDOWN_VARIABLES = (
    "household_state_tax_before_refundable_credits",
    "household_refundable_state_tax_credits",
    "household_state_benefits",
    "household_tax_before_refundable_credits",
    "household_refundable_tax_credits",
    "household_benefits",
    "eitc",
    "snap",
    "capital_gains_tax",
    "alternative_minimum_tax",
    "net_investment_income_tax",
)


def state_revenue_components(sim, year=YEAR, health_frame=None):
    """Return per-state totals for state tax/credit/benefit lines.

    All variables are mapped to the household entity so per-state sums use the
    household weights and household state_code. TaxUnit-level variables like
    capital_gains_tax are aggregated across tax units within each household.
    With a ``health_frame`` (``health_tanf.household_frame`` of ``sim``), each
    state also gets its totals in ``HEALTH_TANF_KEYS``.
    """
    state_code = np.asarray(
        sim.calculate("state_code_str", map_to="household", period=year)
    )
    hh_weight = np.asarray(sim.calculate("household_weight", period=year), dtype=float)

    unique_states = np.unique(state_code)
    per_state = {str(code): {"household_weight": 0.0} for code in unique_states}
    for code in unique_states:
        mask = state_code == code
        per_state[str(code)]["household_weight"] = float(hh_weight[mask].sum())

    ptc_in_credits = health_tanf.ptc_in_credit_lines(sim, year)
    repays = repays_advance_ptc(sim, year)
    variables = (
        STATE_BREAKDOWN_VARIABLES
        + ((health_tanf.PTC_IN_FORCE,) if ptc_in_credits else ())
        + ((REPAID_ADVANCE_PTC,) if repays else ())
    )
    for var in variables:
        values = np.asarray(
            sim.calculate(var, map_to="household", period=year), dtype=float
        )
        weighted = values * hh_weight
        for code in unique_states:
            mask = state_code == code
            per_state[str(code)][var] = float(weighted[mask].sum())
    if ptc_in_credits:
        # As revenue_components: the federal health line counts the credit.
        for totals in per_state.values():
            totals["household_refundable_tax_credits"] -= totals[health_tanf.PTC_IN_FORCE]
    if repays:
        for totals in per_state.values():
            for line in (
                "household_tax_before_refundable_credits",
                "household_refundable_tax_credits",
            ):
                totals[line] -= totals[REPAID_ADVANCE_PTC]

    if health_frame is not None:
        if not np.array_equal(np.asarray(health_frame["state"]).astype(str), state_code.astype(str)):
            raise ValueError("the health frame's households differ from the simulation's")
        for code, totals in health_tanf.state_totals(health_frame).items():
            per_state[code].update({key: totals[key] for key in HEALTH_TANF_KEYS})
            per_state[code]["tanf"] = totals["tanf"]

    return per_state


def household_net_revenue(sim, year, health_frame):
    """Each household's part of two totals, unweighted, as ``(all governments, its state)``.

    Their weighted changes add up to ``net_fiscal_impact``'s
    ``total_change_with_health_tanf`` and to the sweep's ``state_net_change_b``,
    so an interval that resamples households measures the published lines.
    """

    def household(variable):
        return np.asarray(sim.calculate(variable, map_to="household", period=year), dtype=float)

    credits = household("household_refundable_tax_credits")
    if health_tanf.ptc_in_credit_lines(sim, year):
        # As revenue_components: the federal health line counts the credit.
        credits = credits - household(health_tanf.PTC_IN_FORCE)
    everyone = (
        household("household_tax_before_refundable_credits")
        + household("employer_payroll_tax")
        - credits
        - household("household_benefits")
        + health_frame["tanf_in_state_benefits"]
        - health_frame["health_total"]
    )
    state = (
        household("household_state_tax_before_refundable_credits")
        - household("household_refundable_state_tax_credits")
        - household("household_state_benefits")
        - health_frame["tanf_charge"]
        - health_frame["state_health"]
    )
    return everyone, state


def state_revenue_delta(scenario_state, baseline_state):
    """Compute per-state delta dicts, aligned on state codes."""
    states = set(scenario_state) | set(baseline_state)
    out = {}
    for state in states:
        scen = scenario_state.get(state, {})
        base = baseline_state.get(state, {})
        keys = set(scen) | set(base)
        out[state] = {k: scen.get(k, 0.0) - base.get(k, 0.0) for k in keys}
        # Net state fiscal impact: state tax before refundable credits minus
        # state refundable credits minus state benefits.
        out[state]["state_net_change"] = (
            out[state].get("household_state_tax_before_refundable_credits", 0.0)
            - out[state].get("household_refundable_state_tax_credits", 0.0)
            - out[state].get("household_state_benefits", 0.0)
        )
    return out


def compute_ubi_amount(extra_budget, total_population):
    """Convert fiscal space into a flat per-person annual payment."""
    if extra_budget <= 0 or total_population <= 0:
        return 0.0
    return extra_budget / total_population
