"""AI scenarios calibrated to forecaster expectations, applied to US microdata.

The earlier experiment in `labor_capital_shift.py` sweeps an arbitrary grid
("shift 10/25/50% of labor income to capital") holding modelled market income
constant. That isolates a composition effect but has two problems: the sweep
points have no external referent, and holding output fixed rules out the
channel forecasters consider most likely -- that AI raises output *and* tilts
its composition toward capital.

This module replaces the arbitrary grid with the scenario set The Budget Lab
used in "How potential AI futures would play out in the current tax system"
(Iselin & Nunn, first published 2026-07-20, revised 2026-10-09), which in turn
draws its macro inputs from the forecaster survey in Karger et al. (2026).
Matching their calibration lets our results sit next to theirs. The
differences that remain come from the models, their data and how each spreads
the added income across people.

The 2026-10-09 revision (their AI-Fiscal release v1.0.1) corrected the 2030
labor shares. Version 1.0.0 took GDP growth from the Economists column of
Karger et al. Table 19 but the labor share from the pooled Total column of
Table 39 (Moderate 53.8%, Rapid 51.3%); v1.0.1 takes both from the Economists
column (Moderate 54.0%, Rapid 52.0%). Slow is 55.0% in both columns.

Three channels, following their Table 1:

1. Output.   Cumulative real GDP growth in excess of the CBO baseline path,
             g_Y = (1 + r_ai)^5 / G_CBO - 1.
2. Factor    The labor share (nonfarm business) falls from theta0_L to a
   shares.   scenario-specific theta1_L by 2030, implying
             g_K = (theta1_K (1 + g_Y) - theta0_K) / theta0_K   and
             g_L = (theta1_L (1 + g_Y) - theta0_L) / theta0_L.
3. Labor     A log-scale spread transform with parameter lambda = 1 +/- g_Y:
   inequality  ln Y1_i = mu1 + lambda (ln Y0_i - mu0),
             compressive below 1, expansive above 1. The Budget Lab applies it
             to each tax unit's combined labor income; we apply it to each
             person's.

Two calibration inputs sit outside their Table 1: the CBO cumulative baseline
and the pre-shock factor shares. The report gives the CBO path (2.2% growth in
2026, 1.8% a year after), and their AI-Fiscal repository commits both inputs
in `config/scenario_params.yaml`. With those values this module reproduces the
per-cell g_Y, g_K, g_L and lambda in their committed `cell_params` to machine
precision, for v1.0.0 and v1.0.1 alike; `tests/test_ai_scenarios.py` checks
that to 1e-12, which is what pins both constants, and also checks the rounded
Table 1 of both versions.

Two things we model that the Budget Lab analysis does not, and one it models
that we cannot:

  + Benefits and poverty. Their model covers federal taxes plus tax-code
    outlays. Ours carries SNAP, SSI, TANF, WIC, Medicaid/CHIP/ACA and the SPM
    poverty measure, so scenarios can be scored on the bottom of the
    distribution rather than on revenue alone.
  + State tax and benefit systems, which they do not model at all.
  - Corporate income tax. PolicyEngine-US models the household sector only.
    Their headline number includes a corporate tax wedge computed outside
    their microsimulation, so our revenue totals are not comparable to theirs
    without netting it out. See `CORPORATE_TAX_SCOPE_NOTE`.

The `realization_rate` parameter is ours, not theirs. Their capital shock
assumes the realized share of capital income is unchanged by AI, which they
flag as a limitation: a wealthier post-AI world could realize more or less of
its capital income. Because unrealized gains, profits retained by corporations that pay
corporate tax, and growth inside retirement accounts do not reach the individual tax base,
that assumption is doing real work in the revenue estimate. Setting
realization_rate < 1 routes the corresponding fraction of the incremental
capital flow outside the taxable base entirely.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from numbers import Real

import numpy as np

from .income_columns import (
    CAPITAL_VARS,
    check_columns,
    check_parts,
    scale_parts,
)
from .labor_inputs import move_with_labor, set_labor_income

# ---------------------------------------------------------------------------
# Calibration
# ---------------------------------------------------------------------------

#: CBO baseline real GDP growth: 2.2% in 2026 and 1.8% in each later year
#: (CBO publication 62105), as the Budget Lab report states and as AI-Fiscal
#: commits them (`cbo_baseline.g_2026`, `cbo_baseline.g_2027plus`).
CBO_GROWTH_2026 = 0.022
CBO_GROWTH_2027_ON = 0.018

#: Cumulative CBO real GDP growth factor over the 2025-2030 window,
#: (1 + g_2026) (1 + g_2027+)^4 = 1.0975947..., which the report describes as
#: 9.7% cumulative growth. AI-Fiscal computes it the same way (`cum_base` in
#: `code/02_params.R`). The four-decimal 1.0976 this module used before
#: reproduced the July Table 1, but it puts the revised Rapid capital growth at
#: 15.5949%, which rounds to 15.59% rather than the published 15.60%.
CBO_CUMULATIVE_GROWTH_FACTOR = (1 + CBO_GROWTH_2026) * (1 + CBO_GROWTH_2027_ON) ** 4

#: The July study used the CBO growth factor rounded to four decimal places.
JULY_CBO_GROWTH_FACTOR = 1.0976

#: Pre-shock labor share of factor income, AI-Fiscal's
#: `shock.baseline_labor_share`. Their v1.0.1 config sources it to Karger et
#: al. (2026) Sec. 3, the 2025 nonfarm-business labor share baseline (55.48%),
#: rounded. The 53.7% the report cites is the measured share in the first
#: quarter of 2026, shown for historical context; it is not a model input.
BASELINE_LABOR_SHARE = 0.555

#: Horizon in years between the baseline and the scenario target year.
HORIZON_YEARS = 5

#: Scenario target year. The Budget Lab reports FY2030.
TARGET_YEAR = 2030

#: Sensitivity of the labor-inequality parameter to the size of the output
#: shock: lambda = 1 +/- k * g_Y. The Budget Lab uses k = 1.
INEQUALITY_SENSITIVITY = 1.0

CORPORATE_TAX_SCOPE_NOTE = (
    "PolicyEngine-US models household taxes and benefits. It has no corporate "
    "income tax, so revenue totals here exclude the corporate channel that "
    "contributes a large share of the Budget Lab's headline figure. Our totals "
    "also include state and local taxes and subtract benefits, which the Budget "
    "Lab's leave out. To compare the two, use our federal income and payroll tax "
    "lines, and first convert the Budget Lab's fiscal-year receipts to full-year "
    "taxes."
)

#: Labor income sources. Positive values only: a loss is not income that AI can
#: redistribute. policyengine-us records nonfarm self-employment income from a
#: specified service trade or business (26 U.S.C. 199A(d)(2)) apart from other
#: self-employment income; both count in market income and self-employment tax.
LABOR_INCOME_VARS = (
    "employment_income",
    "self_employment_income",
    "sstb_self_employment_income",
)

#: The labor income the Windfall study moves. That study of record left
#: specified service income out, and its reruns must reproduce it.
WINDFALL_LABOR_INCOME_VARS = ("employment_income", "self_employment_income")

#: Capital income sources (``income_columns`` lists each one's stored parts).
CAPITAL_INCOME_VARS = CAPITAL_VARS

#: Retirement distributions are the most debatable members of the capital set.
#: Including them matters for the headline: distributions are taxed at ordinary
#: rates, so routing part of the capital shock through them raises measured
#: revenue and works against the "capital is taxed lightly" result. Defined
#: benefit pension income in particular is annuitised and does not track asset
#: returns year to year. Runners should report both variants rather than pick.
RETIREMENT_INCOME_VARS = (
    "taxable_pension_income",
    "taxable_ira_distributions",
)

CAPITAL_INCOME_VARS_EXCL_RETIREMENT = tuple(
    var for var in CAPITAL_INCOME_VARS if var not in RETIREMENT_INCOME_VARS
)

#: Passthrough profits mix capital and labor. Following Saez and Zucman (2020),
#: The Budget Lab's methodology splits them three ways: passive income 25% labor
#: / 75% capital, and active income 75% labor below the 99.99th wage percentile,
#: 25% labor on the excess. policyengine-us 2.x can record the passive part of
#: this income, and 1.764.6 can't. We apply the single active-below-threshold
#: rule to all positive partnership and S-corporation income on either, so the
#: scenarios mean the same thing on each. That is a smaller capital share than
#: theirs for passive profits and for active profits above the threshold. They
#: also net losses first, and we leave losses unchanged.
PASSTHROUGH_VAR = "partnership_s_corp_income"
PARTNER_EARNINGS = "partnership_self_employment_net_earnings"
PASSTHROUGH_CAPITAL_SHARE = 0.25

INEQUALITY_VARIANTS = ("compressive", "proportional", "expansive")


@dataclass(frozen=True)
class AIScenario:
    """One internally consistent AI future.

    Attributes:
        name: Scenario label ("Slow", "Moderate", "Rapid").
        annual_gdp_growth: Annualised real GDP growth under AI, from the
            Karger et al. (2026) survey.
        target_labor_share: Labor share (nonfarm business) in the target year.
        inequality: Choose "compressive" or "expansive" only at nonnegative
            excess growth, "proportional" or "none" to preserve the spread,
            or "explicit" to set it directly.
        explicit_lambda: Multiplier on the spread of log labor income, finite and
            above 0. Set it only with "explicit".
        realization_rate: Fraction of the incremental capital flow that reaches
            the individual tax base. 1.0 reproduces the Budget Lab assumption.
        hold_shares_fixed: If True, both factors grow at g_Y instead of at
            their own rates. This is the counterfactual the Budget Lab uses to
            show how much of the revenue gain the composition shift costs.
    """

    name: str
    annual_gdp_growth: float
    target_labor_share: float
    inequality: str = "proportional"
    realization_rate: float = 1.0
    hold_shares_fixed: bool = False

    baseline_labor_share: float = BASELINE_LABOR_SHARE
    cbo_growth_factor: float = CBO_CUMULATIVE_GROWTH_FACTOR
    horizon_years: int = HORIZON_YEARS
    inequality_sensitivity: float = INEQUALITY_SENSITIVITY
    explicit_lambda: float | None = None

    def __post_init__(self):
        variants = INEQUALITY_VARIANTS + ("none", "explicit")
        if self.inequality not in variants:
            raise ValueError(
                f"inequality must be one of {variants}, got {self.inequality!r}"
            )
        value = self.explicit_lambda
        if self.inequality == "explicit":
            if (
                isinstance(value, bool)
                or not isinstance(value, Real)
                or not isfinite(value)
                or value <= 0
            ):
                raise ValueError("explicit_lambda must be a finite positive number")
        elif value is not None:
            raise ValueError("explicit_lambda requires inequality='explicit'")
        if self.inequality in ("compressive", "expansive") and (
            self.gdp_growth < 0 or not self.inequality_lambda > 0
        ):
            raise ValueError(
                f"{self.inequality} requires nonnegative excess growth and a "
                "positive lambda; use inequality='explicit'"
            )
        if not 0 <= self.realization_rate <= 2:
            raise ValueError(f"realization_rate {self.realization_rate} outside [0, 2]")
        if not 0 <= self.target_labor_share <= 1:
            raise ValueError(
                f"target_labor_share {self.target_labor_share} outside [0, 1]"
            )

    @property
    def gdp_growth(self) -> float:
        """Cumulative real GDP growth in excess of the CBO baseline path."""
        compounded = (1 + self.annual_gdp_growth) ** self.horizon_years
        return compounded / self.cbo_growth_factor - 1

    @property
    def baseline_capital_share(self) -> float:
        return 1 - self.baseline_labor_share

    @property
    def target_capital_share(self) -> float:
        return 1 - self.target_labor_share

    @property
    def capital_growth(self) -> float:
        """Cumulative growth of capital income, in excess of baseline."""
        if self.hold_shares_fixed:
            return self.gdp_growth
        theta_k0 = self.baseline_capital_share
        return (self.target_capital_share * (1 + self.gdp_growth) - theta_k0) / theta_k0

    @property
    def labor_growth(self) -> float:
        """Cumulative growth of labor income, in excess of baseline."""
        if self.hold_shares_fixed:
            return self.gdp_growth
        theta_l0 = self.baseline_labor_share
        return (self.target_labor_share * (1 + self.gdp_growth) - theta_l0) / theta_l0

    @property
    def inequality_lambda(self) -> float:
        """Log-scale spread multiplier on the labor income distribution."""
        if self.explicit_lambda is not None:
            return float(self.explicit_lambda)
        if self.inequality in ("proportional", "none"):
            return 1.0
        shift = self.inequality_sensitivity * self.gdp_growth
        return 1 + shift if self.inequality == "expansive" else 1 - shift

    @property
    def effective_capital_growth(self) -> float:
        """Capital growth actually routed into the taxable base."""
        return self.capital_growth * self.realization_rate

    @property
    def label(self) -> str:
        parts = [self.name]
        if self.hold_shares_fixed:
            parts.append("shares fixed")
        if self.inequality == "explicit":
            parts.append(f"spread {self.inequality_lambda}")
        elif not self.hold_shares_fixed and self.inequality != "none":
            parts.append(self.inequality)
        if self.realization_rate != 1.0:
            parts.append(f"realization {self.realization_rate:.0%}")
        return " / ".join(parts)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "annual_gdp_growth": self.annual_gdp_growth,
            "target_labor_share": self.target_labor_share,
            "baseline_labor_share": self.baseline_labor_share,
            "inequality": self.inequality,
            "realization_rate": self.realization_rate,
            "hold_shares_fixed": self.hold_shares_fixed,
            "gdp_growth": self.gdp_growth,
            "capital_growth": self.capital_growth,
            "effective_capital_growth": self.effective_capital_growth,
            "labor_growth": self.labor_growth,
            "inequality_lambda": self.inequality_lambda,
        }


#: The July (AI-Fiscal v1.0.0) labor shares came from the pooled Total column.
JULY_TARGET_LABOR_SHARES = {"Slow": 0.550, "Moderate": 0.538, "Rapid": 0.513}

#: The three survey scenarios, before choosing an inequality variant. Median
#: forecasts from the Economists column of Karger et al. (2026): Table 19 for
#: annualised 2025-30 GDP growth under AI, Table 39 for the 2030 labor share.
#: These are the Budget Lab's revised (2026-10-09, AI-Fiscal v1.0.1) inputs;
#: the July version used the Total column's labor shares, 53.8% for Moderate
#: and 51.3% for Rapid.
SCENARIO_INPUTS = {
    "Slow": {"annual_gdp_growth": 0.020, "target_labor_share": 0.550},
    "Moderate": {"annual_gdp_growth": 0.026, "target_labor_share": 0.540},
    "Rapid": {"annual_gdp_growth": 0.033, "target_labor_share": 0.520},
}


def build_scenario(name: str, **overrides) -> AIScenario:
    """Construct a scenario from the survey inputs, with optional overrides."""
    if name not in SCENARIO_INPUTS:
        raise KeyError(
            f"Unknown scenario {name!r}; expected one of {list(SCENARIO_INPUTS)}"
        )
    return AIScenario(name=name, **{**SCENARIO_INPUTS[name], **overrides})


def default_scenario_grid(realization_rate: float = 1.0) -> list[AIScenario]:
    """Growth-only counterfactual plus three inequality variants per scenario."""
    scenarios = []
    for name in SCENARIO_INPUTS:
        scenarios.append(
            build_scenario(
                name,
                inequality="none",
                hold_shares_fixed=True,
                realization_rate=realization_rate,
            )
        )
        for variant in INEQUALITY_VARIANTS:
            scenarios.append(
                build_scenario(
                    name, inequality=variant, realization_rate=realization_rate
                )
            )
    return scenarios


# ---------------------------------------------------------------------------
# Applying a scenario to a microsimulation
# ---------------------------------------------------------------------------


def _weighted(series):
    return (
        np.asarray(series, dtype=float),
        np.asarray(series.weights, dtype=float),
    )


def _labor_log_normalization(values, weights, lam):
    """Log of the ratio of the weighted income and powered income totals."""
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    weighted = (values > 0) & (weights > 0)
    if not weighted.any():
        return None

    log_income = np.log(values[weighted])
    log_baseline = np.log(weights[weighted]) + log_income
    log_power_ratio = (lam - 1) * log_income
    if np.abs(log_power_ratio).max() < 0.5:
        # Preserve small departures from proportionality without subtracting
        # nearly equal log totals.
        baseline = np.exp(log_baseline - log_baseline.max())
        relative_change = np.dot(baseline, np.expm1(log_power_ratio)) / baseline.sum()
        return -np.log1p(relative_change)

    return np.logaddexp.reduce(log_baseline) - np.logaddexp.reduce(
        log_baseline + log_power_ratio
    )


def spread_totals(values, weights, lam):
    """Sum positive labor and its change under the power alone."""
    use = (values > 0) & (weights > 0)
    y = values[use]
    base = y * weights[use]
    return {
        "base": float(base.sum()),
        "change": float((base * np.expm1((lam - 1) * np.log(y))).sum()),
    }


def rescale_labor_income(values, weights, growth, lam, log_normalization=None):
    """Return labor income after an aggregate shock and a spread change.

    Applies ln Y1_i = mu1 + lambda (ln Y0_i - mu0) to units with positive
    labor income, with mu1 pinned so the weighted positive-subset aggregate
    hits (1 + growth) times its baseline. In levels this is
    Y1_i = C * Y0_i ** lambda, so C has a closed form and no solver is needed.

    Zero and negative values pass through unchanged: a spread transform on
    log income is undefined for them, and they are not income AI reallocates.
    Weights are nonnegative. If all positive incomes have zero weight, apply
    the aggregate growth rate proportionally.
    """
    values = np.asarray(values, dtype=float)
    out = values.copy()

    positive = values > 0
    if not positive.any():
        return out

    factor = 1 + growth
    normalization = None
    if lam != 1.0 and factor != 0:
        normalization = log_normalization
        if normalization is None:
            normalization = _labor_log_normalization(values, weights, lam)
    if normalization is None:
        out[positive] = values[positive] * factor
        return out

    log_income = np.log(values[positive])
    out[positive] = np.copysign(
        np.exp(np.log(abs(factor)) + normalization + lam * log_income), factor
    )
    return out


def labor_transform_constant(values, weights, growth, lam):
    """Return C in Y1 = C * Y0 ** lambda for the positive incomes.

    When a positive crossover exists, workers below it lose and those above
    it gain for lambda > 1. The directions reverse for lambda < 1. Returns
    None for lambda = 1 or when positive incomes carry no weight.
    """
    if lam == 1.0:
        return None

    normalization = _labor_log_normalization(values, weights, lam)
    if normalization is None:
        return None

    factor = 1 + growth
    if factor == 0:
        return 0.0
    return float(
        np.copysign(np.exp(np.log(abs(factor)) + normalization), factor)
    )


def labor_crossover_income(values, weights, growth, lam):
    """Income at which the labor transform leaves a worker unchanged.

    Solves C * Y ** lambda = Y, i.e. Y = C ** (1 / (1 - lambda)). Returns
    None when there is no unique positive crossover representable as a float.
    """
    if lam == 1.0 or growth <= -1:
        return None
    normalization = _labor_log_normalization(values, weights, lam)
    return _crossover(growth, lam, normalization)


def _crossover(growth, lam, normalization):
    if normalization is None or lam == 1 or growth <= -1:
        return None

    with np.errstate(over="ignore", under="ignore"):
        crossover = np.exp((np.log1p(growth) + normalization) / (1 - lam))
    return float(crossover) if 0 < crossover < np.inf else None


def _labor_totals(sim, year, labor_income_vars=LABOR_INCOME_VARS):
    """Person-level positive labor income and its split across sources."""
    components = {}
    for var in labor_income_vars:
        values, weights = _weighted(sim.calculate(var, period=year))
        components[var] = (values, weights)

    positive_stack = np.stack(
        [np.where(values > 0, values, 0) for values, _ in components.values()]
    )
    combined = positive_stack.sum(axis=0)
    weights = next(iter(components.values()))[1]
    return components, combined, weights


def apply_ai_scenario(
    baseline,
    branch_name,
    scenario,
    year=TARGET_YEAR,
    capital_income_vars=CAPITAL_INCOME_VARS,
    *,
    labor_income_vars=None,
    legacy_built_labor_only=None,
):
    """Create a branch with the scenario's labor and capital shocks applied.

    Labor and capital are shocked independently -- unlike the pure-shift
    experiment, modelled market income is not conserved, because the scenario
    includes output growth.

    The inequality transform applies to each person's wages and nonfarm
    self-employment income together (``LABOR_INCOME_VARS``), and to nothing else.
    The labor portion of passthrough profits takes the aggregate labor growth
    rate without a spread change, because the passthrough split is itself an
    approximation and compounding a distributional assumption onto it would
    claim more precision than the split supports.

    What goes with the shocked income moves too. Tips, overtime premium and
    elective deferrals take each worker's own change in wages, and business wage
    bills the change in total labor income, as in the income shift
    (``labor_inputs.move_with_labor``). The stored parts of a capital total take
    each person's own change in it (``income_columns.scale_parts``). Where
    ``labor_income_vars`` leaves out wages, nothing that goes with wages moves.
    Refuses a data file with a money column, or a model with a part of an income
    total, that ``income_columns`` doesn't list.

    ``labor_income_vars`` defaults to ``LABOR_INCOME_VARS``. Only the Windfall
    runner passes ``legacy_built_labor_only``: True, for its historical
    control, leaves stored labor inputs at their baseline values, and False
    sets them. Either value keeps that study's own labor income sources
    (``WINDFALL_LABOR_INCOME_VARS``) unless ``labor_income_vars`` is given, and
    moves nothing besides the income itself.

    Returns:
        (branch, diagnostics) where diagnostics records the aggregates that
        went in and out, so callers can verify the shock hit its targets.
        ``passthrough_parts`` holds the shocked labor and capital parts of
        positive passthrough profits, which ``modelled_factor_shares`` needs:
        the branch stores only their sum. It is None when passthrough income
        is outside ``capital_income_vars``.
    """
    branch, sums, settings = shock_sums(
        baseline, branch_name, scenario, year, capital_income_vars,
        labor_income_vars, legacy_built_labor_only,
    )
    return branch, shock_diagnostics(sums, settings)


def shock_sums(
    baseline, branch_name, scenario, year, capital_income_vars,
    labor_income_vars, legacy_built_labor_only=None, log_normalization=None,
    *, move_partners_earnings=False,
):
    """Apply the shock and keep its totals separate from its settings."""
    if move_partners_earnings and PARTNER_EARNINGS not in baseline.input_variables:
        raise ValueError(f"--move-partners-earnings requires {PARTNER_EARNINGS}")
    if labor_income_vars is None:
        labor_income_vars = (
            LABOR_INCOME_VARS
            if legacy_built_labor_only is None
            else WINDFALL_LABOR_INCOME_VARS
        )
    move_related = legacy_built_labor_only is None
    if move_related:
        check_columns(baseline)
        check_parts(baseline)
    branch = baseline.get_branch(branch_name)

    components, combined_labor, labor_weights = _labor_totals(
        baseline, year, labor_income_vars
    )
    baseline_labor_total = float((combined_labor * labor_weights).sum())

    lam = scenario.inequality_lambda
    if lam != 1 and log_normalization is None:
        log_normalization = _labor_log_normalization(combined_labor, labor_weights, lam)
    shocked_labor = rescale_labor_income(
        combined_labor,
        labor_weights,
        scenario.labor_growth,
        lam,
        log_normalization,
    )

    # Split the new person-level total back across wages and each kind of
    # self-employment income in each person's original proportions, so that
    # self-employment tax treatment is preserved. Negative self-employment
    # income passes through untouched.
    with np.errstate(divide="ignore", invalid="ignore"):
        scale = np.where(combined_labor > 0, shocked_labor / combined_labor, 1.0)
    stored_inputs = []
    for var, (values, _) in components.items():
        shifted = np.where(values > 0, values * scale, values)
        if legacy_built_labor_only:
            branch.set_input(var, year, shifted)
        else:
            stored = set_labor_income(baseline, branch, var, year, shifted)
            if stored is not None:
                stored_inputs.append(stored)

    related_inputs = []
    if move_partners_earnings:
        # Use the baseline profit sign even when the capital scope omits profits.
        profits = np.asarray(baseline.calculate(PASSTHROUGH_VAR, period=year))
        earnings = np.asarray(baseline.calculate(PARTNER_EARNINGS, period=year), dtype=float)
        factor = np.where(profits > 0, 1 + scenario.labor_growth, 1.0)
        branch.set_input(PARTNER_EARNINGS, year, earnings * factor)
        related_inputs.append(PARTNER_EARNINGS)

    # Everything ``move_with_labor`` moves is paid as wages, so it stays where a
    # caller's ``labor_income_vars`` leaves wages out.
    if move_related and "employment_income" in components:
        wages = components["employment_income"][0]
        related_inputs += move_with_labor(
            baseline,
            branch,
            year,
            wage_factor=np.where(wages > 0, scale, 1.0),
            wage_bill_factor=1 + scenario.labor_growth,
        )

    capital_growth = scenario.effective_capital_growth
    baseline_capital_total = 0.0
    shocked_capital_total = 0.0
    passthrough_parts = None
    for var in capital_income_vars:
        values, weights = _weighted(baseline.calculate(var, period=year))
        positive = np.where(values > 0, values, 0)

        # Passthrough profits are part labor, part capital. Only the capital
        # part takes the capital shock; the labor part already moved with the
        # labor shock above is not double-counted here because passthrough
        # income is not in LABOR_INCOME_VARS -- so its labor portion instead
        # takes the labor growth rate.
        if var == PASSTHROUGH_VAR:
            capital_part = positive * PASSTHROUGH_CAPITAL_SHARE
            labor_part = positive * (1 - PASSTHROUGH_CAPITAL_SHARE)
            shocked_capital = capital_part * (1 + capital_growth)
            shocked_labor_part = labor_part * (1 + scenario.labor_growth)
            shocked = shocked_capital + shocked_labor_part
            baseline_capital_total += float((capital_part * weights).sum())
            passthrough_parts = {
                "labor": float((shocked_labor_part * weights).sum()),
                "capital": float((shocked_capital * weights).sum()),
            }
        else:
            shocked = shocked_capital = positive * (1 + capital_growth)
            baseline_capital_total += float((positive * weights).sum())
        shocked_capital_total += float((shocked_capital * weights).sum())

        branch.set_input(var, year, np.where(values > 0, shocked, values))
        if move_related:
            factor = np.divide(
                shocked, values, out=np.ones_like(values), where=values > 0
            )
            related_inputs += scale_parts(baseline, branch, year, var, factor)

    sums = {
        "labor_power_change": (
            spread_totals(combined_labor, labor_weights, lam)["change"] if lam != 1 else 0.0
        ),
        "baseline_positive_labor": baseline_labor_total,
        "shocked_positive_labor": float((shocked_labor * labor_weights).sum()),
        "baseline_positive_capital": baseline_capital_total,
        "shocked_positive_capital": shocked_capital_total,
    }
    if passthrough_parts is not None:
        sums["passthrough_parts"] = passthrough_parts
    settings = {
        "labor_stored_inputs_set": stored_inputs,
        "related_inputs_set": related_inputs,
        "target_labor_growth": scenario.labor_growth,
        "target_capital_growth": scenario.capital_growth,
        "effective_capital_growth": capital_growth,
        "inequality_lambda": scenario.inequality_lambda,
        "labor_income_vars": list(labor_income_vars),
        "capital_income_vars": list(capital_income_vars),
        "labor_crossover_income": _crossover(scenario.labor_growth, lam, log_normalization),
    }
    return branch, sums, settings


def shock_diagnostics(sums, settings):
    baseline_labor_total = float(sums["baseline_positive_labor"])
    parts = sums.get("passthrough_parts")
    diagnostics = {
        "labor_stored_inputs_set": settings["labor_stored_inputs_set"],
        "related_inputs_set": settings["related_inputs_set"],
        "baseline_positive_labor": baseline_labor_total,
        "shocked_positive_labor": float(sums["shocked_positive_labor"]),
        "baseline_positive_capital": float(sums["baseline_positive_capital"]),
        "shocked_positive_capital": float(sums["shocked_positive_capital"]),
        "passthrough_parts": {k: float(v) for k, v in parts.items()} if parts else None,
        **settings,
    }
    achieved = (
        diagnostics["shocked_positive_labor"] / baseline_labor_total - 1
        if baseline_labor_total
        else 0.0
    )
    diagnostics["achieved_labor_growth"] = achieved
    diagnostics["labor_growth_error"] = achieved - settings["target_labor_growth"]

    return diagnostics


#: Largest relative gap ``modelled_factor_shares`` accepts between a branch's
#: positive passthrough income and the parts it is given. policyengine-core
#: stores the shocked values as float32, which moves the total by about 1e-7.
PASSTHROUGH_PARTS_TOLERANCE = 1e-5


def modelled_factor_shares(
    sim,
    year=TARGET_YEAR,
    capital_income_vars=CAPITAL_INCOME_VARS,
    labor_income_vars=LABOR_INCOME_VARS,
    passthrough_parts=None,
):
    """Labor and capital shares of positive modelled market income.

    These are shares of the positive income flows that the scenarios change.
    The 55.5% that the scenarios start from is labor's share of nonfarm
    business output, which covers different income: it includes retained
    corporate profits, for example, and leaves out capital gains and
    retirement withdrawals.

    The labor portion of passthrough profits counts toward labor, matching
    how the shock treats it. In the baseline that portion is a fixed share of
    positive profits (``PASSTHROUGH_CAPITAL_SHARE`` goes to capital). A
    scenario grows the two parts at different rates, so the fixed share no
    longer splits a branch's profits: pass ``apply_ai_scenario``'s
    ``passthrough_parts`` for a branch. Refuses parts that don't add up to
    the simulation's positive passthrough income.
    """
    sums = factor_sums(sim, year, capital_income_vars, labor_income_vars, passthrough_parts)
    return factor_shares(sums)


def factor_sums(
    sim, year, capital_income_vars, labor_income_vars, passthrough_parts=None
):
    _, combined_labor, labor_weights = _labor_totals(sim, year, labor_income_vars)
    labor_total = float((combined_labor * labor_weights).sum())

    capital_total = 0.0
    for var in capital_income_vars:
        values, weights = _weighted(sim.calculate(var, period=year))
        positive_total = float((np.where(values > 0, values, 0) * weights).sum())
        if var == PASSTHROUGH_VAR and passthrough_parts is not None:
            parts_total = passthrough_parts["labor"] + passthrough_parts["capital"]
            if not np.isclose(
                parts_total, positive_total, rtol=PASSTHROUGH_PARTS_TOLERANCE, atol=0
            ):
                raise ValueError(
                    f"passthrough parts add up to {parts_total:,.0f}, not the "
                    f"simulation's positive {PASSTHROUGH_VAR} of {positive_total:,.0f}"
                )
            capital_total += passthrough_parts["capital"]
            labor_total += passthrough_parts["labor"]
        elif var == PASSTHROUGH_VAR:
            capital_total += positive_total * PASSTHROUGH_CAPITAL_SHARE
            labor_total += positive_total * (1 - PASSTHROUGH_CAPITAL_SHARE)
        else:
            capital_total += positive_total

    return {"labor": labor_total, "capital": capital_total}


def factor_shares(sums):
    labor_total = float(sums["labor"])
    capital_total = float(sums["capital"])
    total = labor_total + capital_total
    return {
        "positive_labor_income": labor_total,
        "positive_capital_income": capital_total,
        "modelled_labor_share": labor_total / total if total else 0.0,
        "modelled_capital_share": capital_total / total if total else 0.0,
    }


def cap_sums(sim, year):
    values, weights = _weighted(sim.calculate("employment_income", period=year))
    cap = float(
        sim.tax_benefit_system.parameters(
            f"{year}-01-01"
        ).gov.irs.payroll.social_security.cap
    )
    positive = np.where(values > 0, values, 0)
    above = np.maximum(values - cap, 0)
    return {
        "wages": float((positive * weights).sum()),
        "above": float((above * weights).sum()),
        "workers_above": float(weights[values > cap].sum()),
        "workers": float(weights[values > 0].sum()),
    }, cap


def cap_diagnostics(sums, cap):
    """Share of wage income above the Social Security taxable maximum.

    The Budget Lab attributes their falling payroll receipts under expansive
    inequality to labor income crossing the cap. This exposes the same margin
    so the mechanism can be checked rather than asserted.
    """
    above = float(sums["above"])
    return {
        "social_security_cap": cap,
        "wage_income_above_cap": above,
        "share_of_wages_above_cap": above / sums["wages"] if sums["wages"] else 0.0,
        "share_of_workers_above_cap": (
            sums["workers_above"] / sums["workers"] if sums["workers"] else 0.0
        ),
    }
