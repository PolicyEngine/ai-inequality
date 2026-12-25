"""Utility functions for inequality metrics not provided by microdf."""

import numpy as np

from .constants import YEAR

TOP_SHARE_FRACTIONS = (0.10, 0.01, 0.001)


def _calculate_first_available(sim, variable_names, *, period=None, map_to=None):
    """Calculate the first available variable in priority order.

    The managed PolicyEngine bundle can lag newer country-model APIs. This
    keeps the analysis compatible with renamed variables across bundle versions.
    """

    last_error = None
    for variable_name in variable_names:
        try:
            return sim.calculate(variable_name, map_to=map_to, period=period)
        except (KeyError, ValueError) as error:
            last_error = error

    if last_error is not None:
        raise last_error
    raise ValueError("No candidate variable names were provided.")


def _preceding_weights(weights):
    return np.concatenate([[0.0], np.cumsum(weights[:-1])])


def compute_decile_shares(values, weights, n=10):
    """Compute income shares by quantile.

    Args:
        values: Array of income values.
        weights: Array of corresponding nonnegative weights.
        n: Number of quantile groups (default 10 for deciles).

    Returns:
        List of n shares of total income. Returns zeros if total weight is
        nonpositive or total income is zero.
    """
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)

    if n <= 0:
        raise ValueError("n must be positive")

    idx = np.argsort(values)
    values, weights = values[idx], weights[idx]

    total_w = float(weights.sum())
    total_income = float((values * weights).sum())
    if total_w <= 0 or total_income == 0:
        return [0.0] * n

    if n == 1:
        return [1.0]

    # Measure each bucket from the nearest tail. Clip to the original record
    # weight so tiny weights survive even when cumulative weights round together.
    before = _preceding_weights(weights)
    after = _preceding_weights(weights[::-1])[::-1]
    shares = []
    for i in range(n):
        preceding, bucket = (before, i) if i < n // 2 else (after, n - 1 - i)
        start = (bucket / n) * total_w
        stop = ((bucket + 1) / n) * total_w
        end = np.minimum(stop - preceding, weights)
        begin = np.maximum(start - preceding, 0.0)
        overlap = np.maximum(end - begin, 0.0)
        shares.append(float((values * overlap).sum()) / total_income)
    return shares


def compute_top_share(values, weights, top_fraction):
    """Compute the income share received by the top weighted fraction.

    Splits weighted records across the cutoff when a household weight spans the
    threshold separating the top group from the rest of the distribution.
    Returns zero if total weight is nonpositive or total income is zero.
    """
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)

    if not 0 < top_fraction <= 1:
        raise ValueError("top_fraction must be between 0 and 1")

    idx = np.argsort(values)
    values, weights = values[idx], weights[idx]

    total_w = float(weights.sum())
    if total_w <= 0:
        return 0.0

    total_income = float((values * weights).sum())
    if total_income == 0:
        return 0.0
    if top_fraction == 1:
        return 1.0

    after = _preceding_weights(weights[::-1])[::-1]
    overlap = np.clip(top_fraction * total_w - after, 0.0, weights)
    top_income = float((values * overlap).sum())
    return top_income / total_income


def compute_top_shares(values, weights, top_fractions=TOP_SHARE_FRACTIONS):
    """Return a mapping of weighted top-share cutoffs to income shares."""
    return {
        top_fraction: compute_top_share(values, weights, top_fraction)
        for top_fraction in top_fractions
    }


def lorenz_curve(values, weights, n_points=100):
    """Compute Lorenz curve points.

    Args:
        values: Array of income values.
        weights: Array of corresponding nonnegative weights.
        n_points: Number of evenly spaced points to return.

    Returns:
        Tuple of (x, y) arrays where x is cumulative population share
        and y is cumulative income share. Uses the equality diagonal if total
        weight or total income is nonpositive.
    """
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)

    idx = np.argsort(values)
    values, weights = values[idx], weights[idx]

    x = np.linspace(0, 1, n_points)
    cumw = np.cumsum(weights)
    if not cumw.size or cumw[-1] <= 0:
        return x, x.copy()

    cumwv = np.cumsum(values * weights)
    total_w, total_wv = cumw[-1], cumwv[-1]

    pop_fracs = np.concatenate([[0], cumw / total_w])
    if total_wv > 0:
        income_fracs = np.concatenate([[0], cumwv / total_wv])
    else:
        income_fracs = pop_fracs.copy()

    return x, np.interp(x, pop_fracs, income_fracs)


def result_series(sim, year=YEAR):
    """The weighted series behind ``extract_results``, by name."""

    def household(variable):
        return sim.calculate(variable, map_to="household", period=year)

    return {
        "net_income": sim.calculate("household_net_income", period=year),
        "net_income_including_health_benefits": sim.calculate(
            "household_net_income_including_health_benefits", period=year
        ),
        "market_income": sim.calculate("household_market_income", period=year),
        "income_tax": household("income_tax"),
        "state_income_tax": household("state_income_tax"),
        "healthcare_benefit_value": sim.calculate("healthcare_benefit_value", period=year),
        "medicaid_cost": household("medicaid_cost"),
        "chip_benefit": household("per_capita_chip"),
        "aca_ptc": _calculate_first_available(
            sim, ("assigned_aca_ptc", "aca_ptc"), map_to="household", period=year
        ),
        "in_poverty": sim.calculate("spm_unit_is_in_spm_poverty", map_to="person", period=year),
    }


def _weighted_total(series):
    values, weights = np.asarray(series), np.asarray(series.weights, dtype=float)
    if np.isnan(np.asarray(values, dtype=float)).any():
        # A MicroSeries mean would leave these out without saying so.
        raise ValueError("a household's income or poverty status is missing")
    return float((values * weights).sum())


def result_sums(series):
    """The totals in ``extract_results``, and the parts of its means.

    Every number adds up across simulations that hold different households, so
    ``results`` can take the sum over several of them. ``series`` is
    ``result_series``'s.
    """
    return {
        "fed_revenue": float(series["income_tax"].sum()),
        "state_revenue": float(series["state_income_tax"].sum()),
        "healthcare_benefit_value_total": float(series["healthcare_benefit_value"].sum()),
        "medicaid_cost_total": float(series["medicaid_cost"].sum()),
        "chip_benefit_total": float(series["chip_benefit"].sum()),
        "aca_ptc_total": float(series["aca_ptc"].sum()),
        "net_income_total": _weighted_total(series["net_income"]),
        "net_income_including_health_benefits_total": _weighted_total(
            series["net_income_including_health_benefits"]
        ),
        "market_income_total": _weighted_total(series["market_income"]),
        "households": float(np.asarray(series["net_income"].weights, dtype=float).sum()),
        "people_in_poverty": _weighted_total(series["in_poverty"]),
        "people": float(np.asarray(series["in_poverty"].weights, dtype=float).sum()),
    }


def weighted_series(values, weights):
    """A MicroSeries of plain arrays, for ``distribution_measures``."""
    from microdf import MicroSeries

    return MicroSeries(np.asarray(values), weights=np.asarray(weights, dtype=float))


def distribution_measures(net_income, net_income_including_health_benefits, market_income):
    """The Ginis, decile shares and top shares, which don't add up across households.

    Takes weighted series that each hold every household, in the data file's
    order: a simulation's own, or ``weighted_series`` of arrays pooled from
    several simulations. Uses MicroSeries.gini() from microdf.
    """
    decile_shares = compute_decile_shares(
        np.array(net_income.values), np.array(net_income.weights)
    )
    decile_shares_including_health_benefits = compute_decile_shares(
        np.array(net_income_including_health_benefits.values),
        np.array(net_income_including_health_benefits.weights),
    )
    market_top_shares = compute_top_shares(
        np.array(market_income.values), np.array(market_income.weights)
    )
    net_top_shares = compute_top_shares(
        np.array(net_income.values), np.array(net_income.weights)
    )
    return {
        "market_gini": float(market_income.gini()),
        "net_gini": float(net_income.gini()),
        "net_gini_including_health_benefits": float(
            net_income_including_health_benefits.gini()
        ),
        "decile_shares": decile_shares,
        "decile_shares_including_health_benefits": (
            decile_shares_including_health_benefits
        ),
        "top_1_share": net_top_shares[0.01],
        "top_0_1_share": net_top_shares[0.001],
        "market_top_10_share": market_top_shares[0.10],
        "market_top_1_share": market_top_shares[0.01],
        "market_top_0_1_share": market_top_shares[0.001],
    }


def results(label, sums, distribution):
    """``extract_results``'s numbers from ``result_sums`` and ``distribution_measures``."""
    shares = distribution["decile_shares"]
    health_shares = distribution["decile_shares_including_health_benefits"]
    households = sums["households"]
    return {
        "label": label,
        "mean_net_income": sums["net_income_total"] / households,
        "mean_net_income_including_health_benefits": (
            sums["net_income_including_health_benefits_total"] / households
        ),
        "mean_market_income": sums["market_income_total"] / households,
        "market_gini": distribution["market_gini"],
        "net_gini": distribution["net_gini"],
        "net_gini_including_health_benefits": (
            distribution["net_gini_including_health_benefits"]
        ),
        "spm_poverty_rate": sums["people_in_poverty"] / sums["people"],
        "fed_revenue": sums["fed_revenue"],
        "state_revenue": sums["state_revenue"],
        "total_revenue": sums["fed_revenue"] + sums["state_revenue"],
        "healthcare_benefit_value_total": sums["healthcare_benefit_value_total"],
        "medicaid_cost_total": sums["medicaid_cost_total"],
        "chip_benefit_total": sums["chip_benefit_total"],
        "aca_ptc_total": sums["aca_ptc_total"],
        "decile_shares": shares,
        "decile_shares_including_health_benefits": health_shares,
        "top_10_share": shares[9],
        "top_1_share": distribution["top_1_share"],
        "top_0_1_share": distribution["top_0_1_share"],
        "bottom_10_share": shares[0],
        "top_20_share": shares[8] + shares[9],
        "bottom_20_share": shares[0] + shares[1],
        "market_top_10_share": distribution["market_top_10_share"],
        "market_top_1_share": distribution["market_top_1_share"],
        "market_top_0_1_share": distribution["market_top_0_1_share"],
        "top_10_share_including_health_benefits": health_shares[9],
        "bottom_10_share_including_health_benefits": health_shares[0],
        "top_20_share_including_health_benefits": health_shares[8] + health_shares[9],
        "bottom_20_share_including_health_benefits": health_shares[0] + health_shares[1],
    }


def extract_results(sim, label, year=YEAR):
    """Extract standard metrics from a simulation or branch.

    Returns a dict with core inequality/poverty/revenue metrics plus
    raw MicroSeries for downstream use (charts, state breakdowns).

    Includes both standard post-tax income metrics and a broader household
    resources concept that adds the cash-equivalent value of health coverage
    support (e.g. Medicaid, CHIP, ACA premium tax credits).

    A run in groups of whole states (``run_unit``) adds up ``result_sums`` over
    the groups and pools the households for ``distribution_measures``, so both
    kinds of run share this arithmetic.
    """
    series = result_series(sim, year)
    distribution = distribution_measures(
        series["net_income"],
        series["net_income_including_health_benefits"],
        series["market_income"],
    )
    return {
        **results(label, result_sums(series), distribution),
        # Raw MicroSeries for downstream use (charts, state breakdown)
        "_net_income": series["net_income"],
        "_net_income_including_health_benefits": (
            series["net_income_including_health_benefits"]
        ),
        "_market_income": series["market_income"],
        "_income_tax": series["income_tax"],
        "_state_income_tax": series["state_income_tax"],
        "_healthcare_benefit_value": series["healthcare_benefit_value"],
    }
