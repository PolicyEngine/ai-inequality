"""Invariants for weighted income distributions, using synthetic records."""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from analysis.metrics import (
    compute_decile_shares,
    compute_top_share,
    compute_top_shares,
    lorenz_curve,
)

AUDIT = settings(max_examples=200, derandomize=True)
TOL = 1e-9
FRACTIONS = (0.001, 0.01, 0.10, 0.50, 1.0)
INCOMES = st.integers(-32, 32)
WEIGHTS = st.one_of(st.integers(0, 16), st.sampled_from([0, 0.25, 0.5, 2**20]))


@st.composite
def distributions(draw, incomes=INCOMES):
    records = draw(st.lists(st.tuples(incomes, WEIGHTS), min_size=1, max_size=16))
    values, weights = np.array(records, dtype=float).T
    return values, weights


@AUDIT
@given(distributions(), st.integers(1, 24))
def test_quantile_length_and_normalization(distribution, n):
    values, weights = distribution
    shares = compute_decile_shares(values, weights, n)
    assert len(shares) == n
    if np.dot(values, weights) != 0:
        assert sum(shares) == pytest.approx(1, abs=TOL)


@AUDIT
@given(distributions(st.integers(0, 32)), st.integers(1, 24), st.integers(1, 1000))
def test_shapes_for_nonnegative_income(distribution, n, per_mille):
    values, weights = distribution
    assert np.all(np.diff(compute_decile_shares(values, weights, n)) >= -TOL)

    fractions = sorted({*FRACTIONS, per_mille / 1000})
    top = compute_top_shares(values, weights, fractions)
    assert list(top) == fractions
    assert np.all(np.diff(list(top.values())) >= -TOL)
    if np.dot(values, weights) > 0:
        assert np.all(np.array(list(top.values())) >= np.array(fractions) - TOL)

    x, y = lorenz_curve(values, weights, n_points=101)
    np.testing.assert_allclose(x[[0, -1]], [0, 1], atol=TOL)
    np.testing.assert_allclose(y[[0, -1]], [0, 1], atol=TOL)
    assert np.all(np.diff(y) >= -TOL)
    assert np.all(np.diff(y, n=2) >= -TOL)  # Equally spaced x.


def _shares_and_lorenz(values, weights):
    top = compute_top_shares(values, weights, FRACTIONS)
    _, lorenz = lorenz_curve(values, weights)
    return np.concatenate(
        [compute_decile_shares(values, weights), list(top.values()), lorenz]
    )


@pytest.mark.parametrize(
    "transform", ["permute", "scale_weights", "scale_values", "split", "add_zero"]
)
@AUDIT
@given(distributions(), st.data())
def test_representation_invariance(transform, distribution, data):
    values, weights = distribution
    expected = _shares_and_lorenz(values, weights)
    if transform == "permute":
        order = list(data.draw(st.permutations(range(len(values)))))
        values, weights = values[order], weights[order]
    elif transform == "scale_weights":
        weights = weights * data.draw(st.sampled_from([0.125, 0.5, 2, 3, 16]))
    elif transform == "scale_values":
        values = values * data.draw(st.sampled_from([0.125, 0.5, 2, 3, 16]))
    elif transform == "split":
        index = data.draw(st.integers(0, len(values) - 1))
        part = weights[index] * data.draw(st.sampled_from([0.25, 0.5, 0.75]))
        values = np.append(values, values[index])
        weights = np.append(weights, part)
        weights[index] -= part
    else:
        values = np.append(values, data.draw(INCOMES))
        weights = np.append(weights, 0)
    np.testing.assert_allclose(
        _shares_and_lorenz(values, weights), expected, rtol=TOL, atol=TOL
    )


@AUDIT
@given(distributions())
def test_share_identities(distribution):
    values, weights = distribution
    top = compute_top_shares(values, weights, FRACTIONS)
    ten_percent = compute_top_share(values, weights, 0.10)
    assert top[0.10] == ten_percent
    assert compute_decile_shares(values, weights)[9] == pytest.approx(
        ten_percent, rel=TOL, abs=TOL
    )
    if np.dot(values, weights) != 0:
        assert top[1.0] == pytest.approx(1, abs=TOL)


@AUDIT
@given(distributions())
def test_lorenz_complement(distribution):
    values, weights = distribution
    x, y = lorenz_curve(values, weights, n_points=101)
    if np.dot(values, weights) > 0:
        assert 1 - np.interp(0.9, x, y) == pytest.approx(
            compute_top_share(values, weights, 0.10), rel=TOL, abs=TOL
        )


@AUDIT
@given(distributions(st.integers(0, 32)))
def test_default_lorenz_sampling_error(distribution):
    values, weights = distribution
    if np.dot(values, weights) > 0:
        x, y = lorenz_curve(values, weights)
        right = np.searchsorted(x, 0.9)
        left = right - 1
        # Convexity bounds the slope through x[right] by the slope to (1, 1).
        max_slope = (1 - y[right]) / (1 - x[right])
        error_bound = (0.9 - x[left]) * max_slope
        top = compute_top_share(values, weights, 0.10)
        error = top - (1 - np.interp(0.9, x, y))
        assert -TOL <= error <= error_bound + TOL


@pytest.mark.parametrize("size", [0, 1, 5])
@AUDIT
@given(st.data(), st.integers(2, 30))
def test_empty_population_fallback(size, data, n_points):
    values = data.draw(st.lists(INCOMES, min_size=size, max_size=size))
    weights = np.zeros(size)
    assert compute_decile_shares(values, weights) == [0] * 10
    assert compute_top_shares(values, weights) == dict.fromkeys((0.10, 0.01, 0.001), 0)
    x, y = lorenz_curve(values, weights, n_points=n_points)
    np.testing.assert_array_equal(x, np.linspace(0, 1, n_points))
    np.testing.assert_array_equal(y, x)


@AUDIT
@given(st.integers(1, 32), st.integers(1, 16), st.integers(1, 24))
def test_zero_total_from_cancellation(value, weight, n):
    values, weights = [-value, value], [weight, weight]
    assert compute_decile_shares(values, weights, n) == [0] * n
    assert compute_top_share(values, weights, 1) == 0


@AUDIT
@given(st.integers(1, 32), st.integers(1, 16), st.integers(2, 60))
def test_single_record_and_tiny_top_fraction(value, weight, exponent):
    fraction = 2.0**-exponent
    assert compute_top_share([value], [weight], fraction) == pytest.approx(
        fraction, rel=TOL, abs=0
    )


@pytest.mark.parametrize("metric", [compute_decile_shares, compute_top_share])
@AUDIT
@given(st.integers(48, 60), st.integers(1, 16))
def test_tiny_weight_can_supply_all_income(metric, exponent, value):
    values, weights = [0, value], [2.0**exponent, 1]
    if metric is compute_decile_shares:
        share = metric(values, weights)[9]
    else:
        share = metric(values, weights, 0.10)
    assert share == pytest.approx(1, abs=TOL)
