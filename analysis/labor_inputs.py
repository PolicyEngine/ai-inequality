"""Set a shifted branch's labor income where every formula reads it.

policyengine-us builds ``employment_income`` and ``self_employment_income`` by
adding a stored input (``employment_income_before_lsr``,
``self_employment_income_before_lsr``) to a labor supply response, which is
zero unless a reform sets an elasticity. Some formulas read the stored inputs
directly: at policyengine-us 1.764.6, the default TANF earned-income list
(``gov.hhs.tanf.cash.income.sources.earned``), Massachusetts's, Montana's and
South Carolina's TANF lists, SNAP's self-employment income, and Massachusetts's
child care assistance (CCFA) countable income. A branch that
sets only the built variables leaves those formulas reading pre-shift earnings,
so this sets the stored input to the same values.

That is right only while the labor supply response is zero, so the stored input
equals the built variable. ``set_labor_income`` checks that in the baseline and
refuses otherwise. A dataset can also set the built variable itself and leave
the stored input at zero; the formulas that read the stored input then see zero
in the baseline, so the branch leaves it at zero too.
"""

from __future__ import annotations

import numpy as np

#: Suffix of the stored input policyengine-us adds a labor supply response to.
STORED_INPUT_SUFFIX = "_before_lsr"


def stored_labor_input(sim, variable):
    """The stored input ``variable`` adds, or None if the engine has none.

    A simulation without a tax-benefit system, such as a test stand-in, has none.
    """
    system = getattr(sim, "tax_benefit_system", None)
    stored = f"{variable}{STORED_INPUT_SUFFIX}"
    if system is None or stored not in system.variables:
        return None
    return stored


def set_labor_income(baseline, branch, variable, year, values):
    """Set ``variable`` on ``branch``, and its stored input when the data use it.

    Returns the stored input it set, or None. It sets none when the engine has
    no stored input, or when the baseline's stored input is zero for everyone
    while ``variable`` isn't, which means the dataset set ``variable`` itself.
    Refuses when the baseline's built ``variable`` differs from a stored input
    that holds data, as it does under a labor supply response: the shifted
    values would then mean different things in the two variables.
    """
    values = np.asarray(values, dtype=float)
    stored = stored_labor_input(baseline, variable)
    if stored is not None:
        built = np.asarray(baseline.calculate(variable, period=year), dtype=float)
        before = np.asarray(baseline.calculate(stored, period=year), dtype=float)
        if built.any() and not before.any():
            stored = None
        else:
            gap = np.abs(built - before)
            if gap.size and float(gap.max()) > 1e-6:
                # Without the amount: it can be one person's wage, and logs are public.
                raise ValueError(
                    f"{variable} differs from {stored} in the baseline, so a labor "
                    "supply response is active; the shift can't set both"
                )
    if stored is not None:
        branch.set_input(stored, year, values)
    branch.set_input(variable, year, values)
    return stored


#: The labor income the shift cuts: wages and nonfarm self-employment income.
#: policyengine-us records Schedule C income from a specified service trade or
#: business (26 U.S.C. 199A(d)(2)) apart from other self-employment income;
#: both count in market income, gross income and self-employment tax.
LABOR_VARS = (
    "employment_income",
    "self_employment_income",
    "sstb_self_employment_income",
)

#: Parts of wages that policyengine-us stores as inputs of their own, for the
#: formulas that read them: the federal deductions for tips and overtime
#: (26 U.S.C. 224 and 225), Georgia's exclusions and Washington's long-term
#: care premium. ``employment_income`` already includes them, so they fall
#: with each worker's wages.
WAGE_COMPONENTS = ("tip_income", "fsla_overtime_premium")

#: Elective deferrals, which come out of wages. Workers keep their contribution
#: rates, so deferrals fall with their wages and can't outlast them.
WAGE_DEFERRALS = (
    "traditional_401k_contributions_desired",
    "roth_401k_contributions_desired",
    "traditional_403b_contributions_desired",
    "roth_403b_contributions_desired",
)

#: The W-2 wages that pass-through businesses pay, which set the qualified
#: business income deduction's wage limit (26 U.S.C. 199A(b)(2)). The shift
#: cuts every employer's wage bill by the same share.
BUSINESS_WAGE_BILLS = (
    "w2_wages_from_qualified_business",
    "sstb_w2_wages_from_qualified_business",
)


def _has(sim, variable):
    """True if the engine defines ``variable``. A test stand-in has no engine."""
    system = getattr(sim, "tax_benefit_system", None)
    return system is not None and variable in system.variables


def _scale(baseline, branch, year, variables, keep):
    """Set each defined ``variable`` on ``branch`` to its baseline value times ``keep``."""
    scaled = []
    for variable in variables:
        if not _has(baseline, variable):
            continue
        values = np.asarray(baseline.calculate(variable, period=year), dtype=float)
        branch.set_input(variable, year, values * keep)
        scaled.append(variable)
    return scaled


def move_with_labor(baseline, branch, year, wage_factor, wage_bill_factor):
    """Move what goes with labor income on ``branch``, for any change in it.

    Tips, overtime premium and elective deferrals take each worker's own change
    in wages, ``wage_factor``. Every business's wage bill takes the change in
    total labor income, ``wage_bill_factor``. Returns the variables set.
    """
    return _scale(
        baseline, branch, year, WAGE_COMPONENTS + WAGE_DEFERRALS, wage_factor
    ) + _scale(baseline, branch, year, BUSINESS_WAGE_BILLS, wage_bill_factor)


def require_labor_vars(sim):
    """Raise if the model lacks any of the labor income the shift cuts.

    Leaving some out would change what the shift means without a word in the
    output. Does nothing for a test stand-in without a model.
    """
    if getattr(sim, "tax_benefit_system", None) is None:
        return
    missing = [variable for variable in LABOR_VARS if not _has(sim, variable)]
    if missing:
        raise ValueError(f"the model defines no {', '.join(missing)}, which the shift cuts")


def cut_labor(baseline, branch, year, shift_pct):
    """Cut positive labor income by ``shift_pct`` on ``branch``, and what moves with it.

    Positive amounts of each labor variable fall by the share, in the variable
    and its stored input (``set_labor_income``); losses free nothing. A worker
    whose wages fall loses the same share of their tips, overtime premium and
    elective deferrals, and every business's wage bill falls by the share.

    Create ``branch`` before calculating anything on ``baseline``. Returns
    ``{variable: (cut, weights)}`` for each labor variable cut, with the cut
    per record, so callers can total the freed income however they need.

    Refuses a model that lacks a labor variable (``require_labor_vars``).
    """
    require_labor_vars(baseline)
    cuts = {}
    keep_wages = None
    for variable in LABOR_VARS:
        if variable == "sstb_self_employment_income" and not _has(baseline, variable):
            continue  # a test stand-in without a model
        result = baseline.calculate(variable, period=year)
        raw = np.asarray(result, dtype=float)
        weights = np.asarray(result.weights, dtype=float)
        cut = np.where(raw > 0, raw * shift_pct, 0.0)
        set_labor_income(baseline, branch, variable, year, raw - cut)
        cuts[variable] = (cut, weights)
        if variable == "employment_income":
            keep_wages = np.where(raw > 0, 1 - shift_pct, 1.0)
    move_with_labor(baseline, branch, year, keep_wages, 1 - shift_pct)
    return cuts
