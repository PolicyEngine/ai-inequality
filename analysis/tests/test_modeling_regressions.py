"""Regression tests for analysis helpers that previously mis-modeled scenarios."""

import importlib
import re
import sys
import types

import numpy as np
import pandas as pd
import pytest


def _import_with_policyengine_stubs(monkeypatch, module_name):
    """Import an analysis module without requiring PolicyEngine to be installed.

    The stand-ins leave ``sys.modules`` when the test ends, so a later test that
    loads the real engine still finds it.
    """
    policyengine_us = types.ModuleType("policyengine_us")
    policyengine_us.Microsimulation = object
    monkeypatch.setitem(sys.modules, "policyengine_us", policyengine_us)

    policyengine_core = types.ModuleType("policyengine_core")
    reforms = types.ModuleType("policyengine_core.reforms")

    class DummyReform:
        @staticmethod
        def from_dict(*args, **kwargs):
            return {"args": args, "kwargs": kwargs}

    reforms.Reform = DummyReform
    monkeypatch.setitem(sys.modules, "policyengine_core", policyengine_core)
    monkeypatch.setitem(sys.modules, "policyengine_core.reforms", reforms)

    module = importlib.import_module(module_name)
    return importlib.reload(module)


class FakeSeries:
    """Small stand-in for PolicyEngine's weighted MicroSeries."""

    def __init__(self, values, weights):
        self.values = np.asarray(values, dtype=float)
        self.weights = np.asarray(weights, dtype=float)

    def __array__(self, dtype=None, copy=None):
        array = np.asarray(self.values, dtype=dtype)
        return array.copy() if copy else array

    def sum(self):
        return float((self.values * self.weights).sum())

    def __mul__(self, other):
        return FakeSeries(self.values * other, self.weights)

    __rmul__ = __mul__

    def __sub__(self, other):
        return FakeSeries(self.values - np.asarray(other, dtype=float), self.weights)

    def __rsub__(self, other):
        return FakeSeries(np.asarray(other, dtype=float) - self.values, self.weights)

    def __add__(self, other):
        return FakeSeries(self.values + np.asarray(other, dtype=float), self.weights)

    __radd__ = __add__


class FakeBranch:
    def __init__(self):
        self.inputs = {}

    def set_input(self, var, year, values):
        self.inputs[var] = np.asarray(values, dtype=float)


class FakeSimulation:
    def __init__(self, series_by_var):
        self.series_by_var = series_by_var
        self.branch = FakeBranch()

    def get_branch(self, branch_name):
        return self.branch

    def calculate(self, var, period=None, map_to=None):
        return self.series_by_var[var]


def _capital_series_by_var(weights, overrides=None):
    overrides = overrides or {}
    base = {
        "long_term_capital_gains": FakeSeries([0.0, 0.0, 0.0], weights),
        "short_term_capital_gains": FakeSeries([0.0, 0.0, 0.0], weights),
        "taxable_interest_income": FakeSeries([0.0, 0.0, 0.0], weights),
        "qualified_dividend_income": FakeSeries([0.0, 0.0, 0.0], weights),
        "non_qualified_dividend_income": FakeSeries([0.0, 0.0, 0.0], weights),
        "rental_income": FakeSeries([0.0, 0.0, 0.0], weights),
    }
    base.update(overrides)
    return base


def test_apply_shift_conserves_labor_income_without_payroll_uplift(monkeypatch):
    labor_shift = _import_with_policyengine_stubs(monkeypatch, "analysis.labor_capital_shift")

    weights = np.array([1.0, 2.0, 1.0])
    series = {
        "employment_income": FakeSeries([100.0, 50.0, 0.0], weights),
        "self_employment_income": FakeSeries([20.0, -10.0, 10.0], weights),
        "sstb_self_employment_income": FakeSeries([200.0, 0.0, 40.0], weights),
        **_capital_series_by_var(
            weights,
            overrides={
                "long_term_capital_gains": FakeSeries([10.0, -5.0, 5.0], weights),
                "qualified_dividend_income": FakeSeries([3.0, 1.0, 0.0], weights),
            },
        ),
    }
    baseline = FakeSimulation(series)
    baseline.tax_benefit_system = types.SimpleNamespace(variables=dict.fromkeys(series))

    branch, total_freed = labor_shift._apply_shift(baseline, "shift_50", 0.5)

    labor = ("employment_income", "self_employment_income", "sstb_self_employment_income")
    expected_freed = float(
        (sum(np.maximum(np.array(series[var]), 0) for var in labor) * 0.5 * weights).sum()
    )
    assert total_freed == pytest.approx(expected_freed)
    assert branch.inputs["employment_income"].tolist() == pytest.approx([50.0, 25.0, 0.0])
    assert branch.inputs["self_employment_income"].tolist() == pytest.approx([10.0, -10.0, 5.0])
    # Specified-service self-employment income falls too, and the description
    # that every new sweep saves says so.
    assert branch.inputs["sstb_self_employment_income"].tolist() == pytest.approx(
        [100.0, 0.0, 20.0]
    )
    sweep = _import_with_policyengine_stubs(monkeypatch, "analysis.compute_shift_sweep")
    assert (
        "self-employment income, including income from specified service businesses, fall"
        in sweep.SHIFT_SWEEP_DESCRIPTION
    )

    total_added = 0.0
    for var in labor_shift.CAPITAL_INCOME_VARS:
        original = np.array(series[var])
        shifted = branch.inputs.get(var, original)
        total_added += float(((shifted - original) * weights).sum())
    assert total_added == pytest.approx(total_freed)


def test_apply_shift_sets_the_stored_labor_inputs(monkeypatch):
    # policyengine-us builds each labor variable from a stored *_before_lsr
    # input, and TANF and SNAP formulas read the stored input. The shift sets
    # both to the same values, and refuses when they differ in the baseline,
    # as they do under a labor supply response.
    labor_shift = _import_with_policyengine_stubs(monkeypatch, "analysis.labor_capital_shift")

    weights = np.array([1.0, 2.0, 1.0])
    labor = {
        "employment_income": [100.0, 50.0, 0.0],
        "self_employment_income": [20.0, -10.0, 10.0],
        "sstb_self_employment_income": [0.0, 30.0, -4.0],
    }

    def baseline(responded=0.0):
        series = {
            **_capital_series_by_var(
                weights,
                overrides={"long_term_capital_gains": FakeSeries([10.0, 0.0, 5.0], weights)},
            ),
        }
        for var, values in labor.items():
            series[f"{var}_before_lsr"] = FakeSeries(values, weights)
            series[var] = FakeSeries(np.asarray(values) + responded, weights)
        sim = FakeSimulation(series)
        sim.tax_benefit_system = types.SimpleNamespace(variables=dict.fromkeys(series))
        return sim

    branch, _ = labor_shift._apply_shift(baseline(), "shift_50", 0.5)
    assert branch.inputs["employment_income_before_lsr"].tolist() == [50.0, 25.0, 0.0]
    assert branch.inputs["self_employment_income_before_lsr"].tolist() == [10.0, -10.0, 5.0]
    assert branch.inputs["sstb_self_employment_income_before_lsr"].tolist() == [0.0, 15.0, -4.0]
    for var in labor:
        np.testing.assert_array_equal(branch.inputs[f"{var}_before_lsr"], branch.inputs[var])

    with pytest.raises(ValueError, match="labor supply response"):
        labor_shift._apply_shift(baseline(responded=5.0), "shift_50", 0.5)
    # A response on the service-business income alone refuses too.
    sim = baseline()
    sstb = sim.series_by_var["sstb_self_employment_income"]
    sim.series_by_var["sstb_self_employment_income"] = FakeSeries(sstb.values + 5.0, weights)
    with pytest.raises(ValueError, match="sstb_self_employment_income differs"):
        labor_shift._apply_shift(sim, "shift_50", 0.5)


def test_capital_share_uses_actual_positive_only_totals(monkeypatch):
    capital_sweep = _import_with_policyengine_stubs(monkeypatch, "analysis.capital_share_sweep")

    weights = np.array([1.0, 1.0, 1.0])
    sim = FakeSimulation(
        {
            "household_market_income": FakeSeries([150.0, 100.0, 100.0], weights),
            **_capital_series_by_var(
                weights,
                overrides={
                    "long_term_capital_gains": FakeSeries([100.0, -10.0, 0.0], weights),
                },
            ),
        }
    )

    share = capital_sweep._capital_share(sim)
    assert share == pytest.approx(90.0 / 350.0)


def test_major_exposure_uses_detailed_employment_weights(monkeypatch):
    occupation = _import_with_policyengine_stubs(monkeypatch, "analysis.compute_occupation_shock")

    tasks = pd.DataFrame(
        {
            "Task": ["High exposure task", "Low exposure task"],
            "O*NET-SOC Code": ["11-1011.00", "11-1021.00"],
            "pct": [1.0, 1.0],
        }
    )
    exposure = pd.DataFrame(
        {
            "task_name": ["High exposure task", "Low exposure task"],
            "directive": [0.7, 0.0],
            "feedback_loop": [0.2, 0.1],
        }
    )
    oes = pd.DataFrame(
        {
            "O_GROUP": ["detailed", "detailed", "major"],
            "OCC_CODE": ["11-1011", "11-1021", "11-0000"],
            "TOT_EMP": [10.0, 90.0, 100.0],
        }
    )

    exposures = occupation._build_major_exposure_from_frames(tasks, exposure, oes)
    assert exposures[11] == pytest.approx(0.18)


class ZeroSimulation:
    """Returns zeros for every variable, so ``revenue_components`` lists its keys."""

    def calculate(self, var, period=None, map_to=None):
        return FakeSeries([0.0], [1.0])


def test_shift_sweep_uses_fresh_simulation_for_each_shift_level(monkeypatch):
    sweep = _import_with_policyengine_stubs(monkeypatch, "analysis.compute_shift_sweep")
    from analysis import fiscal

    created = []
    priced = []

    class DummySim:
        policyengine_bundle = {"runtime_dataset_sha256": "a" * 64}

        def __init__(self):
            self.shift_pct = 0.0
            self.kind = "baseline"

    def factory():
        sim = DummySim()
        created.append(sim)
        return sim

    def fake_apply_shift(sim, branch_name, pct):
        sim.shift_pct = pct
        sim.kind = branch_name
        return sim, pct * 1_000

    def fake_extract_results(sim, label):
        pct = sim.shift_pct
        return {
            "net_gini": 0.60 + pct,
            "net_gini_including_health_benefits": 0.55 + pct,
            "market_gini": 0.70 + pct,
            "top_10_share": 0.45 + pct / 10,
            "top_1_share": 0.20 + pct / 20,
            "top_0_1_share": 0.10 + pct / 50,
            "market_top_10_share": 0.55 + pct / 10,
            "market_top_1_share": 0.30 + pct / 20,
            "market_top_0_1_share": 0.15 + pct / 50,
            "spm_poverty_rate": 0.20 + pct / 10,
            "fed_revenue": 2_000_000_000 + pct * 100_000_000,
        }

    # Every key the real revenue_components returns, zero unless set below.
    zero = fiscal.revenue_components(ZeroSimulation())
    health_keys = fiscal.HEALTH_TANF_KEYS

    def fake_revenue_components(sim, health_frame=None):
        assert health_frame == {"frame_of": sim.kind}
        pct = sim.shift_pct
        components = dict.fromkeys(list(zero) + list(health_keys), 0.0)
        components.update(
            {
                "household_tax_before_refundable_credits": 2_000 + pct * 100,
                "household_refundable_tax_credits": 300 + pct * 20,
                "household_benefits": 800 + pct * 20,
                "employer_payroll_tax": 500 - pct * 50,
                # $30 of health spending a 10% shift, $10 of it federal.
                "federal_health": 100 + pct * 100,
                "state_health": 200 + pct * 200,
                "health_total": 300 + pct * 300,
            }
        )
        return components

    def fake_state_revenue_components(sim, health_frame=None):
        assert health_frame == {"frame_of": sim.kind}
        return {}

    class FakeHealthTanf:
        @staticmethod
        def household_frame(sim, year):
            return {"frame_of": sim.kind}

        @staticmethod
        def medicaid_denominator(sim, year):
            assert sim.kind == "baseline"
            return [7.0, 8.0]

        @staticmethod
        def price_medicaid_at_baseline(branch, denominator, year):
            priced.append((branch.kind, list(denominator)))

        @staticmethod
        def programs_metadata(sim, year):
            assert sim.kind == "baseline"
            return {"state": ["co_omnisalud"]}

        # A 1.764.6-style model: no federal immigration tests of its own and
        # no Medicaid relative cost index, so the rows carry neither record.
        @staticmethod
        def model_applies_federal_test(sim):
            return False

        @staticmethod
        def relative_index_drift(root, branch, year):
            return None

    monkeypatch.setattr(sweep, "_apply_shift", fake_apply_shift)
    monkeypatch.setattr(sweep, "_extract_results", fake_extract_results)
    monkeypatch.setattr(sweep, "revenue_components", fake_revenue_components)
    monkeypatch.setattr(sweep, "state_revenue_components", fake_state_revenue_components)
    monkeypatch.setattr(sweep, "health_tanf", FakeHealthTanf)

    result = sweep.run_shift_sweep(
        shift_levels=[0.0, 0.1, 0.2],
        microsim_factory=factory,
        microdata_output_dir=None,
        # The fakes have no policyengine-core to patch.
        share_branch_arrays=False,
    )

    assert len(created) == 3
    assert [scenario["shift_pct"] for scenario in result["scenarios"]] == [0, 10, 20]
    assert [scenario["label"] for scenario in result["scenarios"]] == [
        "Baseline",
        "10% shift",
        "20% shift",
    ]
    assert result["scenarios"][0]["net_gini_including_health_benefits"] == pytest.approx(
        0.55
    )
    assert result["metadata"]["year"] == sweep.YEAR
    assert result["metadata"]["model_url"] == sweep.MODEL_URL
    run_date = result["metadata"]["run_date"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date)
    # The record says what the shift cut, and which code and data ran.
    assert result["metadata"]["labor_income_vars"] == [
        "employment_income",
        "self_employment_income",
        "sstb_self_employment_income",
    ]
    assert {"code_commit", "dataset_sha256"} <= result["metadata"].keys()
    assert result["metadata"]["policyengine_version"]
    assert result["metadata"]["policyengine_us_version"]
    # Without the port, the record says what the installed policyengine-core
    # does: no sharing, or (from 3.47.0) its own sharing.
    from analysis import branch_arrays

    assert result["metadata"]["branch_arrays"] == branch_arrays.metadata()
    if not branch_arrays.core_shares_natively():
        assert result["metadata"]["branch_arrays"] == {"shared_until_first_read": False}
    # The record names the programs the health lines count.
    assert result["metadata"]["health_tanf_programs"] == {"state": ["co_omnisalud"]}
    assert result["scenarios"][0]["total_rev_change_b"] == pytest.approx(0.0)
    # At pct=0.1: Δtax=+10, Δrefundable=+2, Δbenefits=+2, Δemployer=-5, so
    # the total before health is 10 + (-5) - 2 - 2 = +1, and health spending
    # rises 30.
    tenth = result["scenarios"][1]
    assert tenth["household_tax_change_b"] == pytest.approx(10 / 1e9)
    assert tenth["total_rev_change_published_definition_b"] == pytest.approx(1 / 1e9)
    assert tenth["total_rev_change_excluding_health_b"] == pytest.approx(1 / 1e9)
    assert tenth["health_change_b"] == pytest.approx(30 / 1e9)
    assert tenth["total_rev_change_b"] == pytest.approx(-29 / 1e9)
    # At pct=0.2 everything doubles.
    assert result["scenarios"][2]["total_rev_change_b"] == pytest.approx(-58 / 1e9)
    # Legacy aliases still populated.
    assert tenth["revenue_change_b"] == pytest.approx(tenth["total_rev_change_b"])
    assert created[0].kind == "baseline"
    assert created[1].kind == "sweep_10"
    assert created[2].kind == "sweep_20"
    # Every shifted branch takes the baseline's Medicaid denominator.
    assert priced == [("sweep_10", [7.0, 8.0]), ("sweep_20", [7.0, 8.0])]


@pytest.mark.parametrize("inequality", ["compressive", "expansive"])
def test_apply_ai_scenario_preserves_labor_split_and_blends_passthrough(inequality):
    from analysis.ai_scenarios import (
        LABOR_INCOME_VARS,
        PASSTHROUGH_CAPITAL_SHARE,
        PASSTHROUGH_VAR,
        apply_ai_scenario,
        build_scenario,
    )

    weights = np.array([1.0, 3.0, 2.0, 0.5, 1.0])
    employment = np.array([20_000.0, 50_000.0, 100_000.0, 0.0, 0.0])
    self_employment = np.array([10_000.0, -500.0, 100_000.0, 35_000.0, 0.0])
    specified_service = np.array([5_000.0, 40_000.0, 0.0, 15_000.0, -2_000.0])
    passthrough = np.array([500.0, 0.0, 9_000.0, 250.0, -1_000.0])
    labor = {
        "employment_income": employment,
        "self_employment_income": self_employment,
        "sstb_self_employment_income": specified_service,
    }
    assert tuple(labor) == LABOR_INCOME_VARS
    series = {var: FakeSeries(values, weights) for var, values in labor.items()}
    for var in labor:
        series[f"{var}_before_lsr"] = series[var]
    series[PASSTHROUGH_VAR] = FakeSeries(passthrough, weights)
    baseline = FakeSimulation(series)
    baseline.tax_benefit_system = types.SimpleNamespace(variables=dict.fromkeys(series))
    scenario = build_scenario("Rapid", inequality=inequality, realization_rate=0.4)

    branch, diagnostics = apply_ai_scenario(
        baseline, "ai", scenario, capital_income_vars=(PASSTHROUGH_VAR,)
    )

    assert diagnostics["labor_growth_error"] == pytest.approx(0, abs=1e-12)
    wage_after = branch.inputs["employment_income"]
    before = sum(np.maximum(values, 0) for values in labor.values())
    after = sum(np.maximum(branch.inputs[var], 0) for var in labor)
    with_labor = before > 0
    for var, values in labor.items():
        np.testing.assert_allclose(
            np.maximum(branch.inputs[var], 0)[with_labor] / after[with_labor],
            np.maximum(values, 0)[with_labor] / before[with_labor],
        )
    assert np.dot(after, weights) == pytest.approx(
        np.dot(before, weights) * (1 + scenario.labor_growth), rel=1e-12
    )
    np.testing.assert_array_equal(wage_after[employment == 0], 0)
    for var, values in labor.items():
        fixed = values <= 0
        np.testing.assert_array_equal(branch.inputs[var][fixed], values[fixed])

    capital_share = PASSTHROUGH_CAPITAL_SHARE
    blend = (1 - capital_share) * (1 + scenario.labor_growth) + capital_share * (
        1 + scenario.effective_capital_growth
    )
    np.testing.assert_allclose(
        branch.inputs[PASSTHROUGH_VAR],
        np.where(passthrough > 0, passthrough * blend, passthrough),
    )
    for var in labor:
        np.testing.assert_array_equal(
            branch.inputs[f"{var}_before_lsr"], branch.inputs[var]
        )


def test_apply_shift_cuts_every_labor_input_and_what_moves_with_it(monkeypatch):
    # policyengine-us records service-business Schedule C income apart from
    # other self-employment income, and stores tips, the FLSA overtime premium,
    # elective deferrals and pass-through businesses' W-2 wages as inputs
    # apart from the wages they mirror. Left alone, each outlasts the cut: at a
    # full shift, service-business income still pays self-employment tax, the
    # tips and overtime deductions and deferrals offset capital income, and the
    # QBI deduction's wage limit sees the old wage bill.
    labor_shift = _import_with_policyengine_stubs(monkeypatch, "analysis.labor_capital_shift")

    weights = np.array([1.0, 2.0, 1.0])
    series = {
        "employment_income": FakeSeries([100.0, 0.0, -5.0], weights),
        "self_employment_income": FakeSeries([0.0, 40.0, 0.0], weights),
        "sstb_self_employment_income": FakeSeries([0.0, 0.0, 60.0], weights),
        "tip_income": FakeSeries([20.0, 3.0, 4.0], weights),
        "fsla_overtime_premium": FakeSeries([10.0, 0.0, 2.0], weights),
        "traditional_401k_contributions_desired": FakeSeries([8.0, 0.0, 1.0], weights),
        "roth_401k_contributions_desired": FakeSeries([2.0, 0.0, 0.0], weights),
        "traditional_403b_contributions_desired": FakeSeries([4.0, 0.0, 0.0], weights),
        "roth_403b_contributions_desired": FakeSeries([0.0, 6.0, 1.0], weights),
        "w2_wages_from_qualified_business": FakeSeries([0.0, 50.0, 0.0], weights),
        "sstb_w2_wages_from_qualified_business": FakeSeries([0.0, 0.0, 30.0], weights),
        **_capital_series_by_var(
            weights, overrides={"taxable_interest_income": FakeSeries([5.0, 5.0, 5.0], weights)}
        ),
    }
    sim = FakeSimulation(series)
    sim.tax_benefit_system = types.SimpleNamespace(variables=dict.fromkeys(series))

    for pct in (0.1, 1.0):
        sim.branch = FakeBranch()
        branch, freed = labor_shift._apply_shift(sim, f"shift_{pct}", pct)
        got = {var: values.tolist() for var, values in branch.inputs.items()}
        keep = 1 - pct
        # Both kinds of self-employment income are labor income.
        assert got["sstb_self_employment_income"] == pytest.approx([0.0, 0.0, 60.0 * keep])
        assert freed == pytest.approx(pct * (100.0 + 40.0 * 2 + 60.0))
        # Only people with positive wages lose tips, overtime and deferrals, by the wage cut's share.
        assert got["tip_income"] == pytest.approx([20.0 * keep, 3.0, 4.0])
        assert got["fsla_overtime_premium"] == pytest.approx([10.0 * keep, 0.0, 2.0])
        assert got["traditional_401k_contributions_desired"] == pytest.approx([8.0 * keep, 0.0, 1.0])
        assert got["roth_401k_contributions_desired"] == pytest.approx([2.0 * keep, 0.0, 0.0])
        assert got["traditional_403b_contributions_desired"] == pytest.approx([4.0 * keep, 0.0, 0.0])
        assert got["roth_403b_contributions_desired"] == pytest.approx([0.0, 6.0, 1.0])
        # Every business's wage bill falls by the share, whatever its owner earns.
        assert got["w2_wages_from_qualified_business"] == pytest.approx([0.0, 50.0 * keep, 0.0])
        assert got["sstb_w2_wages_from_qualified_business"] == pytest.approx([0.0, 0.0, 30.0 * keep])
        # The freed income all reaches capital income.
        added = (branch.inputs["taxable_interest_income"] - 5.0) @ weights
        assert added == pytest.approx(freed)


def test_the_sweeps_baseline_labor_income_is_what_the_shift_cuts(monkeypatch):
    # The page states this total beside the shift, so it holds the same income.
    labor_shift = _import_with_policyengine_stubs(monkeypatch, "analysis.labor_capital_shift")
    sweep = _import_with_policyengine_stubs(monkeypatch, "analysis.compute_shift_sweep")
    weights = np.array([1.0, 2.0, 1.0])
    series = {
        "household_weight": FakeSeries(weights, weights),
        "employment_income": FakeSeries([100.0, 0.0, -5.0], weights),
        "self_employment_income": FakeSeries([-10.0, 40.0, 0.0], weights),
        "sstb_self_employment_income": FakeSeries([0.0, -7.0, 60.0], weights),
        **_capital_series_by_var(
            weights, overrides={"rental_income": FakeSeries([5.0, -1.0, 0.0], weights)}
        ),
    }
    sim = FakeSimulation(series)
    sim.tax_benefit_system = types.SimpleNamespace(variables=dict.fromkeys(series))
    facts = sweep._baseline_facts(sim)
    _, freed = labor_shift._apply_shift(sim, "shift_100", 1.0)
    assert freed == pytest.approx(100.0 + 40.0 * 2 + 60.0)
    assert facts["positive_labor_income_t"] * 1e12 == pytest.approx(freed)
    assert facts["labor_income_t"] == facts["positive_labor_income_t"]


def test_apply_shift_refuses_a_model_without_service_business_income(monkeypatch):
    # A model that renamed the variable would otherwise drop the income silently.
    labor_shift = _import_with_policyengine_stubs(monkeypatch, "analysis.labor_capital_shift")
    weights = np.array([1.0])
    series = {
        "employment_income": FakeSeries([100.0], weights),
        "self_employment_income": FakeSeries([10.0], weights),
        **{var: FakeSeries([5.0], weights) for var in labor_shift.CAPITAL_INCOME_VARS},
    }
    sim = FakeSimulation(series)
    sim.tax_benefit_system = types.SimpleNamespace(variables=dict.fromkeys(series))
    with pytest.raises(ValueError, match="defines no sstb_self_employment_income"):
        labor_shift._apply_shift(sim, "shift_10", 0.1)


def test_every_input_that_moves_with_wages_exists_in_the_model():
    # cut_labor skips an input the model doesn't define, so a renamed one would
    # keep its baseline value. The installed model must define them all.
    model = pytest.importorskip("policyengine_us.system")
    from analysis import labor_inputs

    moved = (
        *labor_inputs.LABOR_VARS,
        *labor_inputs.WAGE_COMPONENTS,
        *labor_inputs.WAGE_DEFERRALS,
        *labor_inputs.BUSINESS_WAGE_BILLS,
    )
    assert [var for var in moved if var not in model.system.variables] == []


def test_apply_shift_refuses_when_no_capital_income_can_receive_the_freed_labor(monkeypatch):
    labor_shift = _import_with_policyengine_stubs(monkeypatch, "analysis.labor_capital_shift")
    weights = np.array([1.0, 1.0, 1.0])
    sim = FakeSimulation(
        {
            "employment_income": FakeSeries([100.0, 0.0, 0.0], weights),
            "self_employment_income": FakeSeries([0.0, 0.0, 0.0], weights),
            **_capital_series_by_var(
                weights, overrides={"rental_income": FakeSeries([0.0, -10.0, 0.0], weights)}
            ),
        }
    )
    with pytest.raises(ValueError, match="no positive capital income"):
        labor_shift._apply_shift(sim, "shift_10", 0.1)
