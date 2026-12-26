"""Generated checks for AI scenario accounting and positive labor income."""

from dataclasses import replace

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from analysis.ai_scenarios import (
    AIScenario,
    labor_crossover_income,
    labor_transform_constant,
    rescale_labor_income,
)

# Stay within the range where the individual factor growth rates fit in a float.
SHARES = st.floats(1e-300, 1, exclude_max=True)
GROWTH = st.floats(-0.95, 2)
LAMBDAS = st.floats(0.6, 1.5)
WEIGHTS = st.floats(0, 10_000)


@given(baseline=SHARES, target=SHARES, annual_growth=st.floats(-1, 10))
@example(baseline=1e-12, target=1 - 1e-12, annual_growth=10)
def test_factor_growth_accounts_for_gdp(baseline, target, annual_growth):
    scenario = AIScenario(
        "Generated", annual_growth, target, baseline_labor_share=baseline
    )
    gdp_factor = 1 + scenario.gdp_growth
    total = baseline * (1 + scenario.labor_growth) + scenario.baseline_capital_share * (
        1 + scenario.capital_growth
    )
    assert total == pytest.approx(gdp_factor, rel=1e-12, abs=1e-15)

    fixed = replace(scenario, hold_shares_fixed=True)
    assert fixed.labor_growth == fixed.capital_growth == fixed.gdp_growth


@st.composite
def weighted_incomes(draw):
    records = draw(
        st.lists(st.tuples(st.integers(-100_000, 10_000_000), WEIGHTS), max_size=24)
    )
    # Guarantee positive weighted labor income and include both pass-through cases.
    records += [(25_000, draw(st.floats(0.01, 10_000))), (0, 1), (-100, 1)]
    values, weights = zip(*draw(st.permutations(records)))
    return np.array(values, dtype=float), np.array(weights)


def test_log_rescaling_matches_original_level_formulas():
    """Compare all three results where the level formulas are well conditioned."""
    rng = np.random.default_rng(89)
    for _ in range(100):
        values = np.r_[rng.uniform(-100_000, 10_000_000, 64), -500, 0, 25_000]
        weights = np.exp(rng.uniform(-5, 10, values.size))
        weights[0] = 0
        positive = values > 0
        x, w = values[positive], weights[positive]
        growth = rng.uniform(-0.95, 2)
        # The smallest nonzero spread on the scenario grid exceeds 0.005.
        # For infinitesimal spreads rounding C to 1 loses the crossover.
        distance = rng.uniform(0.005, 0.25)
        for lam in (1 - distance, 1.0, 1 + distance):
            args = values, weights, growth, lam
            expected = values.copy()
            if lam == 1:
                expected[positive] = x * (1 + growth)
                assert labor_transform_constant(*args) is None
                assert labor_crossover_income(*args) is None
            else:
                constant = (x * w).sum() * (1 + growth) / (x**lam * w).sum()
                expected[positive] = x**lam * constant
                crossover = float(constant) ** (1 / (1 - lam))
                assert labor_transform_constant(*args) == pytest.approx(
                    constant, rel=1e-9, abs=0
                )
                assert labor_crossover_income(*args) == pytest.approx(
                    crossover, rel=1e-9, abs=0
                )
            np.testing.assert_allclose(
                rescale_labor_income(*args), expected, rtol=1e-9, atol=0
            )


@pytest.mark.parametrize("lam", [1.0, None], ids=["proportional", "generated-spread"])
@given(
    data=weighted_incomes(),
    growth=GROWTH,
    spread=LAMBDAS,
    weight_scale=st.floats(0.01, 1000),
)
def test_rescale_labor_invariants(lam, data, growth, spread, weight_scale):
    if lam is None:
        scenario = AIScenario("Generated", 0, 0.5, "explicit", explicit_lambda=spread)
        lam = scenario.inequality_lambda
        assert lam == spread
    values, weights = data
    original_values, original_weights = values.copy(), weights.copy()
    positive = original_values > 0

    out = rescale_labor_income(values, weights, growth, lam)
    np.testing.assert_array_equal(values, original_values)
    np.testing.assert_array_equal(weights, original_weights)
    np.testing.assert_array_equal(out[~positive], original_values[~positive])
    expected_total = (1 + growth) * np.dot(values[positive], weights[positive])
    assert np.dot(out[positive], original_weights[positive]) == pytest.approx(
        expected_total, rel=1e-12
    )

    order = np.argsort(original_values)
    np.testing.assert_array_equal(
        np.sign(np.diff(out[order])), np.sign(np.diff(original_values[order]))
    )
    np.testing.assert_allclose(
        rescale_labor_income(values, weights * weight_scale, growth, lam),
        out,
        rtol=1e-12,
        atol=0,
    )

    constant = labor_transform_constant(values, weights, growth, lam)
    if lam == 1:
        assert constant is None
        expected = (1 + growth) * values[positive]
    else:
        expected = constant * values[positive] ** lam
        x, y = values[positive], out[positive]
        np.testing.assert_allclose(
            np.diff(np.log(y)), lam * np.diff(np.log(x)), atol=1e-12, rtol=1e-12
        )
        crossover = labor_crossover_income(values, weights, growth, lam)
        if crossover is not None:
            change = (lam - 1) * (np.log(x) - np.log(crossover))
            clear = np.abs(change) > 1e-12
            np.testing.assert_array_equal(
                np.sign(y[clear] - x[clear]), np.sign(change[clear])
            )
    np.testing.assert_allclose(out[positive], expected, rtol=1e-12, atol=0)


@pytest.mark.parametrize("direction", [-1, 1], ids=["compressive", "expansive"])
@given(
    data=weighted_incomes(),
    distance=st.floats(0.005, 0.25),
    neutral_income=st.floats(1_000, 1_000_000),
)
def test_crossover_is_neutral_and_changes_direction(
    direction, data, distance, neutral_income
):
    values, weights = data
    lam = 1 + direction * distance
    positive = values > 0
    x, w = values[positive], weights[positive]

    # Choose growth so that the crossover is in a representable income range.
    growth = neutral_income ** (1 - lam) * np.dot(x**lam, w) / np.dot(x, w) - 1
    crossover = labor_crossover_income(values, weights, growth, lam)
    assert crossover == pytest.approx(neutral_income, rel=1e-11)

    probes = np.array([crossover / 2, crossover, crossover * 2])
    # Zero-weight probes do not move the fitted crossover.
    out = rescale_labor_income(
        np.r_[values, probes], np.r_[weights, 0, 0, 0], growth, lam
    )[-3:]
    assert out[1] == pytest.approx(crossover, rel=1e-12)
    assert direction * (out[0] - probes[0]) < 0
    assert direction * (out[2] - probes[2]) > 0


@pytest.mark.parametrize("share", [-0.01, 1.01])
def test_target_share_must_be_a_fraction(share):
    with pytest.raises(ValueError, match="target_labor_share"):
        AIScenario("Invalid share", 0, share)


@pytest.mark.parametrize("share", [0.0, 1.0])
def test_target_share_allows_boundary_values(share):
    scenario = AIScenario("Boundary share", 0, share)
    assert (scenario.labor_growth if share == 0 else scenario.capital_growth) == -1


def test_zero_weight_positive_incomes_get_proportional_fallback():
    values = [1.0, 4.0, -2.0]
    weights = [0.0, 0.0, 1.0]
    np.testing.assert_array_equal(
        rescale_labor_income(values, weights, 0.5, 2), [1.5, 6.0, -2.0]
    )
    assert labor_transform_constant(values, weights, 0.5, 2) is None
    assert labor_crossover_income(values, weights, 0.5, 2) is None


@pytest.mark.parametrize("lam", [0.75, 1.0, 1.25])
def test_total_labor_loss_keeps_nonpositive_records(lam):
    values = [1.0, 4.0, 0.0, -2.0]
    weights = [1.0, 2.0, 3.0, 4.0]
    np.testing.assert_array_equal(
        rescale_labor_income(values, weights, -1, lam), [0.0, 0.0, 0.0, -2.0]
    )
    assert labor_transform_constant(values, weights, -1, lam) == (
        None if lam == 1 else 0
    )
    assert labor_crossover_income(values, weights, -1, lam) is None


@pytest.mark.parametrize("lam, expected", [(0, [2.5, 2.5]), (-1, [4.0, 1.0])])
def test_nonpositive_lambda_can_flatten_or_reverse_ranks(lam, expected):
    np.testing.assert_allclose(
        rescale_labor_income([1.0, 4.0], [1.0, 1.0], 0, lam), expected
    )


def test_large_incomes_have_finite_rescaling_and_crossover():
    values = np.array([1e-10, 1e200, 2e200])
    weights = [0, 1, 1]
    with np.errstate(over="raise", invalid="raise"):
        out = rescale_labor_income(values, weights, 0, 2)
        constant = labor_transform_constant(values, weights, 0, 2)
        crossover = labor_crossover_income(values, weights, 0, 2)

    # C = (3e200) / (5e400). Evaluate expected values without the raw powers.
    np.testing.assert_allclose(out, [6e-221, 6e199, 2.4e200], rtol=1e-12, atol=0)
    assert constant == pytest.approx(6e-201, rel=1e-12, abs=0)
    assert crossover == pytest.approx(1e200 / 0.6, rel=1e-12)


@pytest.mark.parametrize("lam", [0.9999, 1.0001])
def test_crossover_outside_float_range_has_no_reportable_income(lam):
    assert labor_crossover_income([1.0], [1.0], 1.0, lam) is None


@pytest.mark.parametrize("towards", [0.0, 2.0])
@given(income=st.floats(1, 10_000_000))
def test_smallest_spread_change_has_accurate_single_income_crossover(towards, income):
    lam = np.nextafter(1.0, towards)
    assert labor_crossover_income([income], [1.0], 0, lam) == pytest.approx(
        income, rel=1e-12
    )
