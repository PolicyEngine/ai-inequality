"""How far sampling alone could move a shift's poverty, revenue and state results.

Resamples survey households, with every record that copies one of them, as one
draw. Each draw takes as many survey households as the file holds, with
replacement, and rescales to the file's population: a rate or total per person,
times the population. It covers sampling only, not imputation, calibration or
model error.

The seed is public, so a published draw would be a known sum of survey
households' totals, and enough draws give the households away. Keep the draws
in the process that makes them and publish this summary alone.
"""

from __future__ import annotations

import numpy as np

DRAWS = 4000
SEED = 20261222
COVERS = (
    "sampling of survey households with their copies; not imputation, calibration or model error"
)


def _spread(draws):
    """The standard error and 95% interval of one measure's draws."""
    return float(draws.std(ddof=1)), [float(x) for x in np.percentile(draws, [2.5, 97.5])]


def _largest(moved):
    size = np.sort(np.abs(moved))[::-1]
    return float(size[0]), float(size[:10].sum())


def summary(columns, draws=DRAWS, seed=SEED):
    """The published block, from one entry per household in the file's order.

    ``columns`` holds ``survey_household`` (numbers from 0), ``state``, the
    weighted counts ``people``, ``poor_before``, ``leave_poverty`` and
    ``enter_poverty``, and the weighted dollars ``revenue_change`` and
    ``state_net_change``. With ``payroll_change``, the change in the state's own
    payroll taxes, the block also holds ``states_with_payroll``.
    """
    survey = np.asarray(columns["survey_household"])
    n = int(survey.max()) + 1

    def by_survey_household(values):
        return np.bincount(survey, np.asarray(values, dtype=float), minlength=n)

    people = by_survey_household(columns["people"])
    entering = np.asarray(columns["enter_poverty"], dtype=float)
    leaving = np.asarray(columns["leave_poverty"], dtype=float)
    poverty = by_survey_household(entering - leaving)
    revenue = by_survey_household(columns["revenue_change"])
    codes, state = np.unique(np.asarray(columns["state"]).astype(str), return_inverse=True)

    def state_totals(values):
        return np.bincount(
            survey * len(codes) + state, values, minlength=n * len(codes)
        ).reshape(n, len(codes))

    net = np.asarray(columns["state_net_change"], dtype=float)
    by_state = state_totals(net)
    with_payroll = "payroll_change" in columns
    if with_payroll:
        combined = state_totals(net + columns["payroll_change"])
        combined_draws = np.empty((draws, len(codes)))

    measures = np.column_stack([people, poverty, revenue, by_state])
    rng = np.random.default_rng(seed)
    drawn = np.empty((draws, measures.shape[1]))
    for i in range(draws):
        times = np.bincount(rng.integers(0, n, n), minlength=n).astype(float)
        drawn[i] = times @ measures
        if with_payroll:
            # A product of its own: in a wider one the other measures round differently.
            combined_draws[i] = times @ combined
    population = people.sum()
    per_person = drawn[:, 1:] / drawn[:, :1]

    points = 100 / population
    poverty_error, poverty_interval = _spread(100 * per_person[:, 0])
    largest_poverty, ten_poverty = _largest(poverty)
    revenue_error, revenue_interval = _spread(per_person[:, 1] * population / 1e9)

    def states(totals, rates, field):
        result = {}
        for j, code in enumerate(codes.tolist()):
            error, interval = _spread(rates[:, j] * population / 1e9)
            result[code] = {
                field: float(totals[:, j].sum()) / 1e9,
                "standard_error_b": error,
                "interval_95_b": interval,
            }
        return result

    result = {
        "draws": draws,
        "seed": seed,
        "clusters": n,
        "covers": COVERS,
        "poverty": {
            "baseline_poverty_percent": float(np.sum(columns["poor_before"])) * points,
            "change_points": float(poverty.sum()) * points,
            "leave_poverty_points": float(leaving.sum()) * points,
            "enter_poverty_points": float(entering.sum()) * points,
            "clusters_that_move": int(
                (by_survey_household((entering + leaving > 0) * 1.0) > 0).sum()
            ),
            "largest_cluster_points": largest_poverty * points,
            "ten_largest_clusters_points": ten_poverty * points,
            "standard_error_points": poverty_error,
            "interval_95_points": poverty_interval,
        },
        "revenue": {
            "total_rev_change_b": float(revenue.sum()) / 1e9,
            "standard_error_b": revenue_error,
            "interval_95_b": revenue_interval,
        },
        "states": states(by_state, per_person[:, 2:], "state_net_change_b"),
    }
    if with_payroll:
        result["states_with_payroll"] = states(
            combined, combined_draws / drawn[:, :1], "state_net_change_with_payroll_b"
        )
    return result
