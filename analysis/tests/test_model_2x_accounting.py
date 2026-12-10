"""The accounting the December 2026 rerun adds for policyengine-us 2.x.

policyengine-us 2.x adds the premium tax credit to
``household_refundable_tax_credits`` (#10773) and dependents' income tax to
``household_tax_before_refundable_credits``, keeps local refundable credits and
benefits in the household aggregates, applies the federal immigration test to
Medicaid and CHIP shares itself, and prices Medicaid enrollees from fixed
per-enrollee amounts that a branch reads at the baseline (#11843). These tests
check the revenue lines count each dollar once and put it in the right
government's line, without the engine.
"""

from types import SimpleNamespace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from analysis import branch_arrays, health_tanf, revenue_lines
from analysis.fiscal import (
    DEPENDENT_INCOME_TAX,
    HEALTH_TANF_KEYS,
    LOCAL_BENEFITS,
    LOCAL_REFUNDABLE_CREDITS,
    OUTSIDE_CHART_TAXES,
    federal_chart_change,
    net_fiscal_impact,
    states_chart_change,
)

AMOUNTS = st.floats(-1e9, 1e10, allow_nan=False, allow_infinity=False)
SHARES = st.floats(0, 1, allow_nan=False)

#: The parts policyengine-us 2.x adds into household_tax_before_refundable_credits.
HOUSEHOLD_TAX_PARTS = (
    "employee_social_security_tax",
    "employee_medicare_tax",
    "additional_medicare_tax",
    "employee_state_payroll_tax",
    "self_employment_tax",
    "fed_income_tax_before_refundable_credits",
    DEPENDENT_INCOME_TAX,
    "flat_tax",
    "state_tax_before_refundable_credits",
    "local_income_tax_before_refundable_credits",
    "local_occupational_tax",
)


@st.composite
def components_2x(draw):
    """Components as ``revenue_components`` builds them on policyengine-us 2.x."""
    c = {key: draw(AMOUNTS) for key in HOUSEHOLD_TAX_PARTS}
    for key in (
        "employer_payroll_tax",
        "income_tax_refundable_credits",
        "state_refundable_credits",
        LOCAL_REFUNDABLE_CREDITS,
        LOCAL_BENEFITS,
        "federal_benefits_outside_state_lists",
        "state_benefits",
        "household_market_income",
        "federal_health_other_than_ptc",
        "state_health",
    ):
        c[key] = draw(AMOUNTS)
    c["premium_tax_credit_in_force"] = draw(st.floats(0, 1e10, allow_nan=False))
    c["tanf"] = draw(st.floats(0, 1e10, allow_nan=False))
    c["tanf_in_state_benefits"] = c["tanf"] * draw(SHARES)
    c["household_tax_before_refundable_credits"] = sum(c[k] for k in HOUSEHOLD_TAX_PARTS)
    # The model's credits hold the premium tax credit; the lines net it out.
    c["household_refundable_tax_credits_model"] = (
        c["income_tax_refundable_credits"]
        + c["premium_tax_credit_in_force"]
        + c["state_refundable_credits"]
        + c[LOCAL_REFUNDABLE_CREDITS]
    )
    c["household_refundable_tax_credits"] = (
        c["household_refundable_tax_credits_model"] - c["premium_tax_credit_in_force"]
    )
    c["household_benefits"] = (
        c["federal_benefits_outside_state_lists"]
        + c["tanf"]
        + c["state_benefits"]
        + c[LOCAL_BENEFITS]
    )
    c["household_net_income"] = (
        c["household_market_income"]
        + c["household_benefits"]
        + c["household_refundable_tax_credits_model"]
        - c["household_tax_before_refundable_credits"]
    )
    # The federal health line counts the credit in force.
    c["federal_health"] = c["federal_health_other_than_ptc"] + c["premium_tax_credit_in_force"]
    c["health_total"] = c["federal_health"] + c["state_health"]
    c["tanf_charge"] = c["tanf"] - c["tanf_in_state_benefits"]
    for key in HEALTH_TANF_KEYS:
        c.setdefault(key, 0.0)
    return c


def _scale(*values):
    return sum(abs(v) for v in values) + 1.0


@settings(max_examples=500, deadline=None)
@given(components_2x(), components_2x())
def test_each_dollar_counts_once_in_its_own_line(scenario, baseline):
    delta = net_fiscal_impact(scenario, baseline)

    def change(key):
        return scenario[key] - baseline[key]

    tol = 1e-9 * _scale(*scenario.values(), *baseline.values())
    # The net-income identity holds on the model's own aggregates.
    assert delta["_identity_residual"] == pytest.approx(0.0, abs=tol)
    # The total counts the premium tax credit once, through health spending.
    assert delta["total_change_with_health_tanf"] == pytest.approx(
        change("household_tax_before_refundable_credits")
        + change("employer_payroll_tax")
        - change("household_refundable_tax_credits_model")
        - change("household_benefits")
        + change("tanf_in_state_benefits")
        - change("federal_health_other_than_ptc")
        - change("state_health"),
        abs=tol,
    )
    # The charts, the taxes outside them and the local transfers hold it all.
    assert delta["_chart_identity_residual"] == pytest.approx(0.0, abs=tol)
    assert delta["local_transfers_change"] == pytest.approx(
        change(LOCAL_REFUNDABLE_CREDITS) + change(LOCAL_BENEFITS), abs=tol
    )
    # The federal chart holds dependents' income tax and no local amounts.
    assert federal_chart_change(delta) == pytest.approx(
        change("fed_income_tax_before_refundable_credits")
        + change(DEPENDENT_INCOME_TAX)
        - change("income_tax_refundable_credits")
        + change("employer_payroll_tax")
        + change("employee_social_security_tax")
        + change("employee_medicare_tax")
        + change("self_employment_tax")
        - change("federal_benefits_outside_state_lists")
        - change("federal_health"),
        abs=tol,
    )
    assert states_chart_change(delta) == pytest.approx(
        change("state_tax_before_refundable_credits")
        - change("state_refundable_credits")
        - change("state_benefits")
        - change("tanf_charge")
        - change("state_health"),
        abs=tol,
    )
    assert delta["taxes_outside_charts_change"] == pytest.approx(
        sum(change(v) for v in OUTSIDE_CHART_TAXES), abs=tol
    )


def test_counting_the_credit_in_both_lines_would_open_the_identity():
    """The identity reads the model's credits, so only the netting keeps the credit out of the total."""
    base = {k: 0.0 for k in (
        "household_tax_before_refundable_credits", "household_refundable_tax_credits",
        "household_refundable_tax_credits_model", "household_benefits",
        "employer_payroll_tax", "household_market_income", "household_net_income",
        *OUTSIDE_CHART_TAXES,
    )}
    netted = dict(base, household_refundable_tax_credits_model=7.0, household_net_income=7.0)
    delta = net_fiscal_impact(netted, base)
    assert delta["_identity_residual"] == 0.0
    # The credit lines net the credit out, so the total without health doesn't move.
    assert delta["total_change"] == 0.0
    unnetted = dict(netted, household_refundable_tax_credits=7.0)
    assert net_fiscal_impact(unnetted, base)["total_change"] == -7.0


class _Variable(SimpleNamespace):
    pass


def _stub_system(variables, parameters=None):
    """A model with ``variables`` ({name: adds}) and parameter lists ({path: names})."""
    parameters = parameters or {}

    def node(path):
        out = SimpleNamespace()
        for full, names in parameters.items():
            parts = full.split(".")
            cursor = out
            for part in parts[:-1]:
                if not hasattr(cursor, part):
                    setattr(cursor, part, SimpleNamespace())
                cursor = getattr(cursor, part)
            setattr(cursor, parts[-1], names)
        return out

    return SimpleNamespace(
        variables={name: _Variable(adds=adds) for name, adds in variables.items()},
        parameters=node,
    )


MODEL_2X_CREDITS = {
    "household_refundable_tax_credits": [
        "income_tax_refundable_credits_in_force",
        "premium_tax_credit_in_force",
        "household_refundable_state_tax_credits",
        "household_refundable_local_tax_credits",
    ],
    "income_tax_refundable_credits_in_force": ["income_tax_refundable_credits"],
    "income_tax_refundable_credits": "gov.irs.credits.refundable",
    "premium_tax_credit_in_force": ["used_aca_ptc"],
    "household_refundable_state_tax_credits": "gov.household.household_refundable_state_credits",
    "household_refundable_local_tax_credits": ["nyc_refundable_credits"],
    "used_aca_ptc": None,
}
PARAMETERS_2X = {
    "gov.irs.credits.refundable": ["eitc", "refundable_ctc"],
    "gov.household.household_refundable_state_credits": ["ca_eitc"],
}


def test_the_credit_walk_finds_the_premium_tax_credit_and_stops_there():
    sim = SimpleNamespace(tax_benefit_system=_stub_system(MODEL_2X_CREDITS, PARAMETERS_2X))
    names = health_tanf.credit_line_names(sim, 2026)
    assert "premium_tax_credit_in_force" in names
    assert {"eitc", "refundable_ctc", "ca_eitc", "nyc_refundable_credits"} <= names
    # It stops at the credit, so the guard never sees used_aca_ptc through it.
    assert "used_aca_ptc" not in names
    assert health_tanf.ptc_in_credit_lines(sim, 2026)


def test_a_model_without_the_credit_in_its_credit_lines():
    variables = dict(MODEL_2X_CREDITS)
    variables["household_refundable_tax_credits"] = ["income_tax_refundable_credits"]
    sim = SimpleNamespace(tax_benefit_system=_stub_system(variables, PARAMETERS_2X))
    assert not health_tanf.ptc_in_credit_lines(sim, 2026)
    # A stand-in without a model reads as one without the credit.
    assert not health_tanf.ptc_in_credit_lines(SimpleNamespace(), 2026)


def test_the_guard_refuses_a_credit_list_that_names_the_credit_another_way():
    adds = list(health_tanf.FMAP_SPLIT_HEALTH + health_tanf.FEDERAL_HEALTH)
    for name in ("used_aca_ptc", "aca_ptc", "assigned_aca_ptc"):
        with pytest.raises(ValueError, match="twice"):
            health_tanf.classify_health_programs(
                adds, [], health_tanf.FEDERAL_SHARE_COSTS, health_tanf.STATE_SHARE_COSTS,
                ["eitc", name], False,
            )
    # The credit in force passes: the revenue lines net it out.
    health_tanf.classify_health_programs(
        adds, [], health_tanf.FEDERAL_SHARE_COSTS, health_tanf.STATE_SHARE_COSTS,
        ["eitc", "premium_tax_credit_in_force"], False,
    )


def test_the_new_state_programs_are_classified_as_state_paid():
    new = (
        "assigned_ct_temporary_premium_assistance",
        "assigned_nm_puente_health_premium_assistance",
        "assigned_ri_rimap",
    )
    adds = list(health_tanf.FMAP_SPLIT_HEALTH + health_tanf.FEDERAL_HEALTH) + list(new)
    _, _, state, _ = health_tanf.classify_health_programs(
        adds, [], health_tanf.FEDERAL_SHARE_COSTS, health_tanf.STATE_SHARE_COSTS, [], False
    )
    assert state == new


def test_federal_match_violations_find_only_barred_shares():
    status = np.array(["CITIZEN", "UNDOCUMENTED", "DACA", "UNDOCUMENTED", "LEGAL_PERMANENT_RESIDENT"])
    medicaid_federal = np.array([True, False, False, False, True])
    chip_federal = np.array([True, False, False, False, True])
    fcep = np.array([False, False, False, True, False])
    clean = health_tanf.federal_match_violations(
        np.array([100.0, 0, 0, 0, 50]),
        np.array([0, 0, 0, 30.0, 0]),  # FCEP coverage keeps its match
        np.array([10.0, 0, 0, 0, 0]),
        medicaid_federal, chip_federal, fcep, status,
    )
    assert all(not values.any() for values in clean.values())
    found = health_tanf.federal_match_violations(
        np.array([0, 40.0, 0, 0, 0]),
        np.array([0, 0, 20.0, 0, 0]),
        np.array([0, 0, 5.0, 0, 0]),
        medicaid_federal, chip_federal, fcep, status,
    )
    assert found["medicaid"].tolist() == [0, 40.0, 0, 0, 0]
    assert found["chip"].tolist() == [0, 0, 20.0, 0, 0]
    assert found["msp"].tolist() == [0, 0, 5.0, 0, 0]


def _person_sim(values, defined=()):
    weight = np.ones(len(next(iter(values.values()))))

    def calculate(variable, period=None, decode_enums=False, map_to=None):
        if variable == "person_weight":
            return weight
        if variable == "household_weight":
            return np.ones(2)
        return np.asarray(values[variable])

    return SimpleNamespace(
        calculate=calculate,
        tax_benefit_system=SimpleNamespace(variables={name: None for name in defined}),
    )


MODEL_TESTS = (
    health_tanf.MODEL_FEDERAL_MEDICAID_TEST,
    health_tanf.MODEL_FEDERAL_CHIP_TEST,
)


def test_state_only_accounting_defers_to_a_model_that_applies_the_test():
    values = {
        "medicaid_federal_cost": [100.0, 0.0],
        "chip_federal_cost": [0.0, 0.0],
        "msp_federal_cost": [0.0, 0.0],
        health_tanf.MODEL_FEDERAL_MEDICAID_TEST: [True, False],
        health_tanf.MODEL_FEDERAL_CHIP_TEST: [True, False],
        health_tanf.FCEP_ELIGIBLE: [False, False],
        health_tanf.CHIP_ENROLLED: [False, False],
        "immigration_status": ["CITIZEN", "UNDOCUMENTED"],
    }
    out = health_tanf.state_only_accounting(_person_sim(values, MODEL_TESTS), 2026)
    assert set(out) == {"state_only_coverage", "unfunded_federal", "unfunded_state"}
    assert all(not v.any() for v in out.values())
    barred = dict(values, medicaid_federal_cost=[100.0, 60.0])
    with pytest.raises(ValueError, match="immigration tests bar"):
        health_tanf.state_only_accounting(_person_sim(barred, MODEL_TESTS), 2026)


class _Holder:
    def get_known_periods(self):
        return []


class _Branch:
    def __init__(self, defined):
        self.tax_benefit_system = SimpleNamespace(variables={name: None for name in defined})
        self.inputs = {}

    def get_holder(self, variable):
        return _Holder()

    def set_input(self, variable, period, values):
        self.inputs[variable] = values


def test_medicaid_pricing_is_the_model_s_own_from_2_180_1():
    new_model = _Branch([health_tanf.MEDICAID_RELATIVE_INDEX])
    assert health_tanf.prices_medicaid_at_baseline_itself(new_model)
    assert health_tanf.medicaid_denominator(new_model, 2026) is None
    health_tanf.price_medicaid_at_baseline(new_model, None, 2026)
    assert new_model.inputs == {}
    old_model = _Branch([])
    with pytest.raises(ValueError, match="baseline's medicaid_denominator"):
        health_tanf.price_medicaid_at_baseline(old_model, None, 2026)
    health_tanf.price_medicaid_at_baseline(old_model, np.ones(3), 2026)
    assert health_tanf.MEDICAID_DENOMINATOR in old_model.inputs


@pytest.mark.parametrize(
    "version, native, port",
    [
        ("3.30.3", False, True),
        ("3.32.11", False, False),
        ("3.32.12", True, False),
        ("3.47.0", True, False),
        ("4.0.0rc1", True, False),
    ],
)
def test_branch_sharing_follows_the_core_version(version, native, port):
    assert branch_arrays.core_shares_natively(version) is native
    assert branch_arrays.port_applies(version) is port


def _federal_row(**extra):
    row = {key: 0.0 for key in revenue_lines.FEDERAL_FIELDS}
    row.update(extra)
    return row


def test_revenue_lines_read_the_2x_fields_and_default_them_to_zero():
    old_row = _federal_row(fed_income_tax_before_refundable_credits_change_b=10.0)
    assert revenue_lines.federal_counting(old_row, "10%") == 10.0
    new_row = _federal_row(
        fed_income_tax_before_refundable_credits_change_b=10.0,
        dependent_income_tax_change_b=1.0,
        refundable_credits_change_b=3.0,
        local_refundable_credits_change_b=0.5,
        benefits_change_b=2.0,
        local_benefits_change_b=0.25,
    )
    # 10 + 1 - (3 - 0.5) - (2 - 0.25)
    assert revenue_lines.federal_counting(new_row, "10%") == pytest.approx(6.75)
    with pytest.raises(revenue_lines.SweepError, match="dependent_income_tax_change_b"):
        revenue_lines.federal_counting(
            _federal_row(dependent_income_tax_change_b=None), "10%"
        )


def _local_sim(**overrides):
    variables = dict(MODEL_2X_CREDITS)
    variables["household_refundable_local_tax_credits"] = [
        "nyc_refundable_credits",
        "md_montgomery_eitc",
    ]
    variables.update(overrides)
    return SimpleNamespace(tax_benefit_system=_stub_system(variables, PARAMETERS_2X))


def test_local_lines_pass_when_disjoint_from_the_states():
    from analysis.fiscal import check_local_lines

    check_local_lines(_local_sim(), 2026)
    # A stand-in without a model passes.
    check_local_lines(SimpleNamespace(), 2026)


def test_local_lines_refuse_a_credit_in_both_local_and_state_lists():
    from analysis.fiscal import check_local_lines

    sim = _local_sim(
        household_refundable_local_tax_credits=["nyc_refundable_credits", "ca_eitc"]
    )
    with pytest.raises(ValueError, match="count twice"):
        check_local_lines(sim, 2026)


def test_local_lines_refuse_a_local_aggregate_outside_the_household_one():
    from analysis.fiscal import check_local_lines

    sim = _local_sim(
        household_refundable_tax_credits=[
            "income_tax_refundable_credits_in_force",
            "premium_tax_credit_in_force",
            "household_refundable_state_tax_credits",
        ]
    )
    with pytest.raises(ValueError, match="doesn't add household_refundable_local_tax_credits"):
        check_local_lines(sim, 2026)


def test_branch_metadata_without_an_installed_core(monkeypatch):
    def missing(name):
        raise branch_arrays.importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(branch_arrays.importlib.metadata, "version", missing)
    assert not branch_arrays.core_shares_natively()
    assert not branch_arrays.port_applies()
    if not branch_arrays.installed():
        assert branch_arrays.metadata() == {"shared_until_first_read": False}


def test_local_lines_read_household_benefits_through_its_parameter_list():
    """household_benefits sums gov.household.household_benefits in a formula."""
    from analysis.fiscal import check_local_lines

    variables = dict(MODEL_2X_CREDITS)
    variables.update(
        household_refundable_local_tax_credits=["nyc_refundable_credits"],
        household_benefits=None,
        household_local_benefits="gov.household.household_local_benefits",
        household_state_benefits="gov.household.household_state_benefits",
    )
    parameters = dict(
        PARAMETERS_2X,
        **{
            "gov.household.household_benefits": ["snap", "household_local_benefits"],
            "gov.household.household_local_benefits": ["co_denver_property_tax_relief"],
            "gov.household.household_state_benefits": ["ca_capi"],
        },
    )
    sim = SimpleNamespace(tax_benefit_system=_stub_system(variables, parameters))
    check_local_lines(sim, 2026)
    parameters["gov.household.household_benefits"] = ["snap"]
    sim = SimpleNamespace(tax_benefit_system=_stub_system(variables, parameters))
    with pytest.raises(ValueError, match="household_benefits doesn't add household_local_benefits"):
        check_local_lines(sim, 2026)


def test_deep_stack_runs_past_the_default_limit_and_restores_it():
    import sys

    from analysis.policyengine_runtime import run_with_deep_stack

    def depth(n):
        return 0 if n == 0 else 1 + depth(n - 1)

    limit = sys.getrecursionlimit()
    assert run_with_deep_stack(depth, 5_000) == 5_000
    assert sys.getrecursionlimit() == limit

    def fails():
        raise KeyError("x")

    with pytest.raises(KeyError):
        run_with_deep_stack(fails)
    assert sys.getrecursionlimit() == limit
