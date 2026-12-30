"""Test the UK shift sweep without PolicyEngine or a microsimulation dataset."""

import json
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from analysis import uk_shift_sweep as sweep
from analysis.metrics import compute_top_share


class WeightedValues:
    def __init__(self, values, weights):
        self.values = np.asarray(values)
        self.weights = weights

    def __array__(self, dtype=None, copy=None):
        values = np.asarray(self.values, dtype=dtype)
        return values.copy() if copy else values

    def sum(self):
        return np.dot(self.values, self.weights)

    def mean(self):
        return np.average(self.values, weights=self.weights)

    def gini(self):
        differences = np.abs(self.values[:, None] - self.values)
        weighted_differences = differences * np.outer(self.weights, self.weights)
        return weighted_differences.sum() / (2 * self.weights.sum() * self.sum())


class FakeSimulation:
    """Each person lives in a separate household, so mapping preserves values."""

    def __init__(self, inputs, weights):
        self.inputs = dict(inputs)
        self.weights = np.asarray(weights)

    def calculate(self, variable, *, period, map_to=None):
        assert period == sweep.YEAR
        assert map_to in (None, "household")

        if variable == "household_weight":
            values = self.weights
        elif variable == "household_market_income" and variable not in self.inputs:
            values = sum(
                self.inputs[name]
                for name in sweep.LABOR_INCOME_VARS + sweep.CAPITAL_INCOME_VARS
            )
        elif variable == "household_net_income" and variable not in self.inputs:
            market = self.calculate("household_market_income", period=period)
            values = (
                np.asarray(market)
                - self.inputs["income_tax"]
                - self.inputs["capital_gains_tax"]
                - self.inputs["national_insurance"]
                + self.inputs["household_benefits"]
            )
        else:
            values = self.inputs[variable]

        return WeightedValues(values, self.weights)

    def get_branch(self, name):
        return FakeSimulation(self.inputs, self.weights)

    def set_input(self, variable, period, values):
        assert period == sweep.YEAR
        self.inputs[variable] = np.asarray(values).copy()


@pytest.fixture
def fake_factory():
    def make_simulation():
        i = np.arange(1, 21)
        return FakeSimulation(
            {
                "employment_income": 10 * i,
                "self_employment_income": i - 10,
                "savings_interest_income": i - 2,
                "individual_savings_account_interest_income": 2 * i,
                "dividend_income": 3 * i,
                "property_income": 5 - i,
                "capital_gains": -i,
                "income_tax": i,
                "capital_gains_tax": i // 2,
                "national_insurance": i // 3,
                "ni_class_1_employer": i // 4,
                "household_benefits": i[::-1],
            },
            weights=1 + i % 3,
        )

    return make_simulation


def positive_income(sim, variables):
    return sum(np.maximum(sim.inputs[name], 0) @ sim.weights for name in variables)


@pytest.mark.parametrize("shift", [0.0, 0.1, 0.5, 1.0])
def test_apply_shift_conserves_weighted_market_income(fake_factory, shift):
    baseline = fake_factory()
    branch, freed = sweep._apply_shift(baseline, "shift", shift)

    labor_before = positive_income(baseline, sweep.LABOR_INCOME_VARS)
    labor_after = positive_income(branch, sweep.LABOR_INCOME_VARS)
    capital_before = positive_income(baseline, sweep.CAPITAL_INCOME_VARS)
    capital_after = positive_income(branch, sweep.CAPITAL_INCOME_VARS)
    assert freed == pytest.approx(shift * labor_before)
    assert labor_before - labor_after == pytest.approx(freed)
    assert capital_after - capital_before == pytest.approx(freed)

    for name in sweep.LABOR_INCOME_VARS + sweep.CAPITAL_INCOME_VARS:
        original = baseline.inputs[name]
        unchanged = original <= 0
        np.testing.assert_array_equal(branch.inputs[name][unchanged], original[unchanged])


def test_apply_shift_without_positive_capital_loses_market_income():
    inputs = {
        name: np.zeros(1)
        for name in sweep.LABOR_INCOME_VARS + sweep.CAPITAL_INCOME_VARS
    }
    inputs.update(employment_income=np.array([100]), dividend_income=np.array([-5]))
    baseline = FakeSimulation(inputs, weights=[2])
    branch, freed = sweep._apply_shift(baseline, "no_positive_capital", 0.5)

    for name in sweep.CAPITAL_INCOME_VARS:
        np.testing.assert_array_equal(branch.inputs[name], baseline.inputs[name])
    assert freed == 100
    before = baseline.calculate("household_market_income", period=sweep.YEAR)
    after = branch.calculate("household_market_income", period=sweep.YEAR)
    assert before.sum() - after.sum() == freed


@given(
    records=st.lists(
        st.tuples(st.integers(-1_000, 1_000), st.integers(0, 100)), max_size=50
    ),
    top_fraction=st.floats(0.001, 1.0),
)
def test_weighted_top_share_matches_top_share_when_ranked_by_value(records, top_fraction):
    values = [value for value, _ in records]
    weights = [weight for _, weight in records]
    assert sweep._weighted_top_share_by_rank(
        values, weights, values, top_fraction
    ) == pytest.approx(compute_top_share(values, weights, top_fraction))


@pytest.fixture
def fiscal_components():
    def components(income_tax, cgt, employee_ni, employer_ni, benefits, market, net):
        return {
            "income_tax": income_tax * 1e9,
            "capital_gains_tax": cgt * 1e9,
            "national_insurance": employee_ni * 1e9,
            "ni_class_1_employer": employer_ni * 1e9,
            "household_benefits": benefits * 1e9,
            "household_market_income": market * 1e9,
            "household_net_income": net * 1e9,
        }

    return components(20, 3, 5, 10, 11, 100, 83), components(25, 5, 4, 6, 14, 107, 87)


def test_net_fiscal_impact(fiscal_components):
    baseline, scenario = fiscal_components
    delta = sweep.net_fiscal_impact(scenario, baseline)
    personal_tax_change = (5 + 2 - 1) * 1e9
    assert delta["personal_tax_change"] == personal_tax_change
    assert delta["total_change"] == personal_tax_change - 4e9 - 3e9
    assert delta["_identity_residual"] == 0


def row_identity_gap(row):
    components = (
        row["fed_income_tax_before_refundable_credits_change_b"]
        + row["employer_payroll_change_b"]
        + row["employee_ss_tax_change_b"]
        - row["benefits_change_b"]
    )
    return row["total_rev_change_b"] - components


def test_scenario_row_fiscal_identity_and_zero_baseline(fake_factory, fiscal_components):
    baseline, scenario = fiscal_components
    metrics = sweep._extract_results(fake_factory(), "Baseline")
    baseline_row = sweep._scenario_row(0, "Baseline", metrics, fiscal=baseline)
    for key, value in baseline_row.items():
        if key.endswith("_change_b") or key == "identity_residual_b":
            assert value == 0, key

    delta = sweep.net_fiscal_impact(scenario, baseline)
    row = sweep._scenario_row(
        50, "50% shift", metrics, fiscal_delta=delta, fiscal=scenario
    )
    assert row["fed_income_tax_before_refundable_credits_change_b"] == 7
    assert row["employer_payroll_change_b"] == -4
    assert row["employee_ss_tax_change_b"] == -1
    assert row["benefits_change_b"] == 3
    assert row_identity_gap(row) == 0


@pytest.mark.parametrize("count", [10, 23])
def test_decile_impacts_assign_and_balance_equal_weight_households(count):
    income = np.arange(count, 0, -1)
    baseline = FakeSimulation(
        {"household_market_income": income, "household_net_income": 2 * income},
        weights=np.ones(count),
    )
    rows = sweep._uk_decile_impacts(baseline, {})["baseline_mean_net_by_decile"]
    assert [row["decile"] for row in rows] == list(range(1, 11))
    weights = [row["weight"] for row in rows]
    assert sum(weights) == count
    assert max(weights) - min(weights) <= 1
    if count == 10:
        # Unit weights and distinct means identify each household's assignment.
        assert weights == [1] * 10
        assert [row["mean_net"] for row in rows] == list(range(2, 21, 2))


def test_run_shift_sweep_with_fake_factory(fake_factory, monkeypatch):
    monkeypatch.setattr(sweep, "policyengine_bundle", lambda sim: {})
    result = sweep.run_shift_sweep(microsim_factory=fake_factory)
    assert [row["shift_pct"] for row in result["scenarios"]] == list(range(0, 101, 10))
    assert all(row["federal_mtrs"] == [] for row in result["scenarios"])


def test_committed_sweep_fiscal_identity_and_disabled_mtrs():
    path = Path(__file__).resolve().parents[2] / "src/data/ukShiftSweepData.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["scenarios"]
    assert [row["shift_pct"] for row in rows] == list(range(0, 101, 10))
    assert all(row["federal_mtrs"] == [] for row in rows)
    # GBP billions, allowing less than one penny of floating-point error.
    gaps = {row["shift_pct"]: row_identity_gap(row) for row in rows}
    assert gaps == pytest.approx(dict.fromkeys(gaps, 0), abs=1e-12)
