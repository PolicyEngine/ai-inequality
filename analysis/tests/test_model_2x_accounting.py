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


def test_federal_match_violations_report_each_route():
    status_ok = np.array([True, False, False, False, False, False, True])
    # A citizen; a barred child in the child category; a barred pregnant woman
    # in the standard category (a lawfully residing or postpartum route); a
    # barred woman covered through the unborn-child option; a barred
    # Medicare enrollee; a child California's CCHIP covers; and a permanent
    # resident who passes the Medicaid test.
    category = np.array(
        ["NONE", "CHILD", "PREGNANT_STANDARD", "PREGNANT_FCEP", "NONE", "CHILD_CCHIP", "NONE"]
    )
    clean = health_tanf.federal_match_violations(
        np.array([100.0, 0, 0, 0, 0, 0, 50]),
        np.array([0, 0, 0, 30.0, 0, 0, 0]),  # FCEP coverage keeps its match
        np.array([10.0, 0, 0, 0, 0, 0, 5.0]),
        status_ok, status_ok, category,
    )
    assert all(not values.any() for values in clean.values())
    found = health_tanf.federal_match_violations(
        np.array([0, 40.0, 0, 0, 0, 0, 0]),
        np.array([0, 20.0, 15.0, 30.0, 0, 7.0, 0]),
        np.array([0, 0, 0, 0, 5.0, 0, 0]),
        status_ok, status_ok, category,
    )
    assert found["medicaid"].tolist() == [0, 40.0, 0, 0, 0, 0, 0]
    assert found["chip_child"].tolist() == [0, 20.0, 0, 0, 0, 7.0, 0]
    assert found["chip_pregnant_standard"].tolist() == [0, 0, 15.0, 0, 0, 0, 0]
    assert found["msp"].tolist() == [0, 0, 0, 0, 5.0, 0, 0]


def test_federal_match_violations_follow_the_category_not_unborn_child_eligibility():
    # A pregnant teen eligible for both the unborn-child option and the
    # state-funded child category: chip_category picks CHILD, so a federal
    # share there contradicts the model's own rule.
    found = health_tanf.federal_match_violations(
        np.zeros(1), np.array([25.0]), np.zeros(1),
        np.array([False]), np.array([False]), np.array(["CHILD"]),
    )
    assert found["chip_child"].tolist() == [25.0]


def test_msp_follows_the_medicaid_test_not_the_status_label():
    # A permanent resident in the five-year bar fails the federal Medicaid
    # test QMB, SLMB and QI require; a state share counts as well.
    found = health_tanf.federal_match_violations(
        np.zeros(2), np.zeros(2), np.array([8.0, 3.0]),
        np.array([False, True]), np.array([True, True]), np.array(["NONE", "NONE"]),
    )
    assert found["msp"].tolist() == [8.0, 0.0]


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


def _match_values(**changes):
    values = {
        "medicaid_federal_cost": [100.0, 0.0],
        "chip_federal_cost": [0.0, 0.0],
        "msp_federal_cost": [0.0, 0.0],
        "msp_state_cost": [0.0, 0.0],
        health_tanf.MODEL_FEDERAL_MEDICAID_TEST: [True, False],
        health_tanf.MODEL_FEDERAL_CHIP_TEST: [True, False],
        health_tanf.CHIP_CATEGORY: ["NONE", "NONE"],
        "immigration_status": ["CITIZEN", "UNDOCUMENTED"],
    }
    values.update(changes)
    return values


def test_state_only_accounting_defers_to_a_model_that_applies_the_test():
    for values in (_match_values(), _match_values(medicaid_federal_cost=[100.0, 60.0])):
        out = health_tanf.state_only_accounting(_person_sim(values, MODEL_TESTS), 2026)
        assert set(out) == {"state_only_coverage", "unfunded_federal", "unfunded_state"}
        assert all(not v.any() for v in out.values())


def test_the_match_check_reports_weighted_totals_without_refusing():
    clean = health_tanf.model_federal_match_check(_person_sim(_match_values(), MODEL_TESTS), 2026)
    assert clean == {"medicaid": 0.0, "chip_child": 0.0, "chip_pregnant_standard": 0.0, "msp": 0.0}
    barred = _match_values(
        medicaid_federal_cost=[100.0, 60.0],
        chip_federal_cost=[0.0, 9.0],
        msp_state_cost=[0.0, 2.0],
        **{health_tanf.CHIP_CATEGORY: ["NONE", "PREGNANT_STANDARD"]},
    )
    found = health_tanf.model_federal_match_check(_person_sim(barred, MODEL_TESTS), 2026)
    assert found == {"medicaid": 60.0, "chip_child": 0.0, "chip_pregnant_standard": 9.0, "msp": 2.0}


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
        ("3.32.11rc2", False, False),
        ("3.32.12rc1", False, False),
        ("3.32.12.post1", True, False),
        ("not-a-version", False, False),
    ],
)
def test_branch_sharing_follows_the_core_version(version, native, port):
    assert branch_arrays.core_shares_natively(version) is native
    assert branch_arrays.port_applies(version) is port


@pytest.mark.parametrize(
    "setting, native, port_supported, installs",
    [
        ("auto", True, False, False),
        ("auto", False, True, True),
        (True, True, False, False),
        (True, False, True, True),
        (False, True, False, False),
        (False, False, True, False),
    ],
)
def test_the_sharing_setting_controls_only_the_port(
    monkeypatch, setting, native, port_supported, installs
):
    import contextlib

    sweep = _import_sweep()
    entered = []

    @contextlib.contextmanager
    def port(freeze_sources=True):
        entered.append(freeze_sources)
        yield

    monkeypatch.setattr(branch_arrays, "core_shares_natively", lambda version=None: native)
    monkeypatch.setattr(branch_arrays, "port_applies", lambda version=None: port_supported)
    monkeypatch.setattr(branch_arrays, "shared_branch_arrays", port)
    monkeypatch.setattr(sweep, "_shift_sweep", lambda *args: {"scenarios": []})
    sweep.run_shift_sweep(shift_levels=[0.0], share_branch_arrays=setting)
    assert entered == ([True] if installs else [])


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
    with pytest.raises(ValueError, match="doesn't add household_refundable_local_tax_credits's programs"):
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
    with pytest.raises(ValueError, match="household_benefits doesn't add household_local_benefits's programs"):
        check_local_lines(sim, 2026)


def _benefits_sim(household_benefits, credits=None):
    variables = dict(MODEL_2X_CREDITS)
    variables.update(
        household_benefits=None,
        household_local_benefits="gov.household.household_local_benefits",
        household_state_benefits="gov.household.household_state_benefits",
    )
    if credits is not None:
        variables["household_refundable_tax_credits"] = credits
    parameters = dict(
        PARAMETERS_2X,
        **{
            "gov.household.household_benefits": household_benefits,
            "gov.household.household_local_benefits": ["co_denver_property_tax_relief"],
            "gov.household.household_state_benefits": ["ca_capi"],
        },
    )
    return SimpleNamespace(tax_benefit_system=_stub_system(variables, parameters))


def test_a_run_without_local_lines_takes_a_model_the_local_check_refuses(monkeypatch):
    """policyengine-us 1.764.6's household_benefits leaves out Denver's relief."""
    from analysis import fiscal

    amounts = {
        "household_benefits": 100.0,
        "household_local_benefits": 7.0,
        "household_refundable_tax_credits": 30.0,
        "premium_tax_credit_in_force": 5.0,
    }
    monkeypatch.setattr(fiscal, "_hh_sum", lambda sim, var, year: amounts.get(var, 0.0))
    monkeypatch.setattr(fiscal, "_tu_sum", lambda sim, var, year: 0.0)
    refused = _benefits_sim(["snap"])
    with pytest.raises(ValueError, match="doesn't add household_local_benefits's programs"):
        fiscal.revenue_components(refused, 2026)
    without = fiscal.revenue_components(refused, 2026, local_lines=False)
    assert LOCAL_BENEFITS not in without
    assert LOCAL_REFUNDABLE_CREDITS not in without
    # An omitted line stays missing instead of reading as a measured zero.
    assert "local_transfers_change" not in fiscal.net_fiscal_impact(without, without)
    held_zero = {**without, LOCAL_REFUNDABLE_CREDITS: 0.0, LOCAL_BENEFITS: 0.0}
    assert fiscal.net_fiscal_impact(held_zero, held_zero)["local_transfers_change"] == 0.0
    # On a model the check passes, leaving the lines out changes nothing else.
    passing = _benefits_sim(["snap", "household_local_benefits"])
    held = fiscal.revenue_components(passing, 2026)
    assert held[LOCAL_BENEFITS] == 7.0
    assert fiscal.revenue_components(passing, 2026, local_lines=False) == {
        key: value
        for key, value in held.items()
        if key not in (LOCAL_BENEFITS, LOCAL_REFUNDABLE_CREDITS)
    }


def test_a_run_without_local_lines_keeps_the_premium_tax_credit_checks():
    from analysis import fiscal

    twice = _benefits_sim(
        ["snap"],
        credits=MODEL_2X_CREDITS["household_refundable_tax_credits"]
        + ["premium_tax_credit_in_force"],
    )
    with pytest.raises(ValueError, match="adds premium_tax_credit_in_force 2 times"):
        fiscal.revenue_components(twice, 2026, local_lines=False)


def test_a_repaid_advance_credit_leaves_the_tax_and_credit_lines(monkeypatch):
    """policyengine-us 2.273.0 counts it in federal income tax and as a credit."""
    from analysis import fiscal

    credits = MODEL_2X_CREDITS["household_refundable_tax_credits"]
    tax = "household_tax_before_refundable_credits"
    federal = "fed_income_tax_before_refundable_credits"

    def components(repaid, listed):
        amounts = {
            tax: 200.0 + repaid,
            "household_refundable_tax_credits": 30.0 + repaid,
            "premium_tax_credit_in_force": 5.0,
            "household_net_income": 1_000.0,
            "household_market_income": 1_170.0,
            fiscal.REPAID_ADVANCE_PTC: repaid,
        }
        monkeypatch.setattr(fiscal, "_hh_sum", lambda sim, var, year: amounts.get(var, 0.0))
        monkeypatch.setattr(
            fiscal,
            "_tu_sum",
            lambda sim, var, year: 150.0 + repaid
            if var == "income_tax_before_refundable_credits"
            else 0.0,
        )
        sim = _benefits_sim(
            ["snap", "household_local_benefits"],
            credits=credits + [fiscal.REPAID_ADVANCE_PTC] * listed,
        )
        return fiscal.revenue_components(sim, 2026)

    without, repaid = components(0.0, 1), components(8.0, 1)
    lines = (tax, federal, "household_refundable_tax_credits")
    assert [repaid[line] for line in lines] == [200, 150, 25]
    assert repaid[f"{tax}_model"] == 208
    delta = fiscal.net_fiscal_impact(repaid, without)
    assert delta["total_change"] == delta["_identity_residual"] == 0
    assert f"{tax}_model" not in components(0.0, 0)
    with pytest.raises(ValueError, match="2 times, and the lines net it out once"):
        components(8.0, 2)


def test_the_charts_lines_need_the_local_lines():
    from analysis import fiscal

    with pytest.raises(ValueError, match="pass local_lines=True"):
        fiscal.revenue_components(
            _benefits_sim(["snap", "household_local_benefits"]),
            2026,
            health_frame=object(),
            local_lines=False,
        )


def test_a_run_of_totals_alone_counts_health_without_the_local_lines(monkeypatch):
    """What the 2030 scenarios pass on policyengine-us 1.764.6."""
    from analysis import fiscal

    monkeypatch.setattr(fiscal, "_hh_sum", lambda sim, var, year: 1.0)
    monkeypatch.setattr(fiscal, "_tu_sum", lambda sim, var, year: 0.0)
    totals = dict.fromkeys(health_tanf.TOTAL_KEYS, 0.0)
    monkeypatch.setattr(
        health_tanf, "national_totals", lambda frame: {**totals, "health_total": frame}
    )
    refused = _benefits_sim(["snap"])  # check_local_lines refuses this model
    before, after = (
        fiscal.revenue_components(
            refused, 2026, health_frame=health, local_lines=False, chart_lines=False
        )
        for health in (100.0, 130.0)
    )
    assert LOCAL_BENEFITS not in before
    plain = fiscal.revenue_components(refused, 2026, local_lines=False)
    assert {k: before[k] for k in plain} == plain
    delta = fiscal.net_fiscal_impact(after, before, chart_lines=False)
    assert delta["total_change"] == 0
    assert delta["total_change_with_health_tanf"] == -30
    # No chart line was measured, so none is checked.
    assert "_chart_identity_residual" not in delta
    # Saying so doesn't let a chart run off: the sweep passes neither argument,
    # and its row refuses a delta without the residual.
    assert "_chart_identity_residual" in {key for _, key in _import_sweep()._FISCAL_FIELDS}
    assert "_chart_identity_residual" in fiscal.net_fiscal_impact(after, before)
    # Local lines alone still get their check.
    with pytest.raises(ValueError, match="doesn't add household_local_benefits's programs"):
        fiscal.revenue_components(refused, 2026, health_frame=1.0, chart_lines=False)


def test_local_lines_count_a_program_reached_twice():
    from analysis.fiscal import check_local_lines

    # Denver's relief listed directly and through household_local_benefits
    # counts twice in household_benefits; the federal lines subtract it once.
    sim = _benefits_sim(["snap", "household_local_benefits", "co_denver_property_tax_relief"])
    with pytest.raises(ValueError, match="doesn't add household_local_benefits's programs"):
        check_local_lines(sim, 2026)
    # Listed directly once, without the wrapper, it counts once: that passes.
    check_local_lines(_benefits_sim(["snap", "co_denver_property_tax_relief"]), 2026)


def test_the_premium_tax_credit_counts_once_and_only_in_the_credit_lines():
    from analysis.fiscal import check_local_lines

    check_local_lines(_benefits_sim(["snap", "household_local_benefits"]), 2026)
    in_benefits = _benefits_sim(
        ["snap", "household_local_benefits", "premium_tax_credit_in_force"]
    )
    with pytest.raises(ValueError, match="household_benefits adds premium_tax_credit_in_force"):
        check_local_lines(in_benefits, 2026)
    twice = _benefits_sim(
        ["snap", "household_local_benefits"],
        credits=MODEL_2X_CREDITS["household_refundable_tax_credits"]
        + ["premium_tax_credit_in_force"],
    )
    with pytest.raises(ValueError, match="adds premium_tax_credit_in_force 2 times"):
        check_local_lines(twice, 2026)


@pytest.mark.parametrize(
    "attribute, value",
    [
        ("subtracts", ["co_denver_offset"]),
        ("defined_for", "in_denver"),
        ("formulas", {"2026-01-01": object()}),
    ],
)
def test_a_local_line_core_doesnt_sum_must_be_added_whole(attribute, value):
    from analysis.fiscal import check_local_lines

    # household_local_benefits nets an offset, is masked, or runs a formula:
    # adding Denver's relief directly leaves out what core does to it.
    flattened = _benefits_sim(["snap", "co_denver_property_tax_relief"])
    setattr(flattened.tax_benefit_system.variables["household_local_benefits"], attribute, value)
    with pytest.raises(ValueError, match="doesn't add household_local_benefits's programs"):
        check_local_lines(flattened, 2026)
    # Added whole, through the wrapper, it counts as core computes it.
    whole = _benefits_sim(["snap", "household_local_benefits"])
    setattr(whole.tax_benefit_system.variables["household_local_benefits"], attribute, value)
    check_local_lines(whole, 2026)


def test_the_premium_tax_credit_stays_out_of_state_and_local_credits():
    from analysis.fiscal import check_local_lines

    # Moved from the household list into the state credits, the household
    # still reaches it once, but the state line would pay for it.
    credits = [
        name
        for name in MODEL_2X_CREDITS["household_refundable_tax_credits"]
        if name != "premium_tax_credit_in_force"
    ]
    for wrapper in ("household_refundable_state_tax_credits", "household_refundable_local_tax_credits"):
        sim = _benefits_sim(["snap", "household_local_benefits"], credits=credits)
        variables = sim.tax_benefit_system.variables
        variables[wrapper].adds = list(adds_of(sim, wrapper)) + ["premium_tax_credit_in_force"]
        with pytest.raises(ValueError, match=f"{wrapper} adds premium_tax_credit_in_force"):
            check_local_lines(sim, 2026)


def test_the_premium_tax_credit_moved_to_benefits_is_refused():
    from analysis.fiscal import check_local_lines

    # Out of the credit lines altogether and into benefits.
    credits = [
        name
        for name in MODEL_2X_CREDITS["household_refundable_tax_credits"]
        if name != "premium_tax_credit_in_force"
    ]
    sim = _benefits_sim(
        ["snap", "household_local_benefits", "premium_tax_credit_in_force"], credits=credits
    )
    with pytest.raises(ValueError, match="household_benefits adds premium_tax_credit_in_force"):
        check_local_lines(sim, 2026)


def _with_masked_ny_credits(sim, adds):
    """Put a masked ny_refundable_credits, adding ``adds``, in the state credits."""
    variables = sim.tax_benefit_system.variables
    variables["ny_refundable_credits"] = type(variables["used_aca_ptc"])(adds=adds, defined_for="in_ny")
    state = "household_refundable_state_tax_credits"
    variables[state].adds = list(adds_of(sim, state)) + ["ny_refundable_credits"]
    return sim


def test_a_masked_state_aggregate_still_may_not_reach_a_local_program():
    from analysis.fiscal import check_local_lines

    sim = _with_masked_ny_credits(
        _benefits_sim(["snap", "household_local_benefits"]), ["ny_eitc", "nyc_refundable_credits"]
    )
    with pytest.raises(ValueError, match="both add .*nyc_refundable_credits"):
        check_local_lines(sim, 2026)
    # Without the local credit, the masked wrapper is fine.
    check_local_lines(
        _with_masked_ny_credits(_benefits_sim(["snap", "household_local_benefits"]), ["ny_eitc"]),
        2026,
    )


def test_a_masked_state_aggregate_still_may_not_reach_the_premium_tax_credit():
    from analysis.fiscal import check_local_lines

    # The household also adds the credit directly, once, through plain sums.
    sim = _with_masked_ny_credits(
        _benefits_sim(["snap", "household_local_benefits"]), ["ny_eitc", "premium_tax_credit_in_force"]
    )
    with pytest.raises(
        ValueError, match="household_refundable_state_tax_credits adds premium_tax_credit_in_force"
    ):
        check_local_lines(sim, 2026)


def test_household_benefits_counts_as_a_sum_only_with_its_own_formula():
    from analysis.fiscal import check_local_lines

    def formula_from(path):
        def formula(household, period, parameters):
            return 0

        # Where policyengine-core compiles it from; its __module__ is generated.
        formula.__code__ = formula.__code__.replace(co_filename=path)
        formula.__module__ = "4405_-1234_household_benefits"
        return formula

    own = "/venv/lib/python3.12/site-packages/" + "/".join(health_tanf.FORMULA_FILES["household_benefits"])
    sim = _benefits_sim(["snap", "household_local_benefits"])
    benefits = sim.tax_benefit_system.variables["household_benefits"]
    benefits.formulas = {"2026-01-01": formula_from(own)}
    check_local_lines(sim, 2026)
    # A reform's formula may leave the local benefits out of what it sums.
    benefits.formulas = {
        "2026-01-01": formula_from(own),
        "2027-01-01": formula_from("/work/reforms/household_benefits.py"),
    }
    with pytest.raises(ValueError, match="doesn't add household_local_benefits's programs"):
        check_local_lines(sim, 2026)


def _formula_from(path):
    """A formula policyengine-core would have compiled from ``path``."""

    def formula(household, period, parameters):
        return 0

    formula.__code__ = formula.__code__.replace(co_filename=path)
    formula.__module__ = "4405_-1234_household_benefits"
    return formula


OWN_BENEFITS_FORMULA = "/venv/lib/python3.12/site-packages/" + "/".join(
    health_tanf.FORMULA_FILES["household_benefits"]
)


def test_a_masked_credit_wrapper_may_not_hide_a_second_premium_tax_credit():
    from analysis.fiscal import check_local_lines

    # The credit once directly, and again inside a masked New York wrapper the
    # counts can't open: the lines would net it out once and keep the other.
    credits = list(MODEL_2X_CREDITS["household_refundable_tax_credits"]) + ["ny_health_credits"]
    sim = _benefits_sim(["snap", "household_local_benefits"], credits=credits)
    variables = sim.tax_benefit_system.variables
    variables["ny_health_credits"] = type(variables["used_aca_ptc"])(
        adds=["premium_tax_credit_in_force"], defined_for="in_ny"
    )
    with pytest.raises(ValueError, match="also reaches premium_tax_credit_in_force inside"):
        check_local_lines(sim, 2026)
    # The wrapper without the credit is fine.
    variables["ny_health_credits"].adds = ["ny_eitc"]
    check_local_lines(sim, 2026)


def test_a_masked_benefit_wrapper_may_not_hide_a_local_program():
    from analysis.fiscal import check_local_lines

    sim = _benefits_sim(["snap", "household_local_benefits", "co_masked_relief"])
    variables = sim.tax_benefit_system.variables
    variables["co_masked_relief"] = type(variables["used_aca_ptc"])(
        adds=["co_denver_property_tax_relief"], defined_for="in_co"
    )
    with pytest.raises(ValueError, match="also reaches household_local_benefits's programs inside"):
        check_local_lines(sim, 2026)
    variables["co_masked_relief"].adds = ["co_state_relief"]
    check_local_lines(sim, 2026)


def test_a_masked_household_benefits_is_no_plain_sum_even_with_its_own_formula():
    from analysis.fiscal import check_local_lines

    sim = _benefits_sim(["snap", "household_local_benefits"])
    benefits = sim.tax_benefit_system.variables["household_benefits"]
    benefits.formulas = {"2026-01-01": _formula_from(OWN_BENEFITS_FORMULA)}
    check_local_lines(sim, 2026)
    benefits.defined_for = "in_ny"
    with pytest.raises(ValueError, match="doesn't add household_local_benefits's programs"):
        check_local_lines(sim, 2026)


def test_household_benefits_own_formula_reads_its_parameter_list_not_declared_adds():
    from analysis.fiscal import check_local_lines

    # Core runs the formula, which sums the parameter list, whatever adds says.
    sim = _benefits_sim(["snap"])
    benefits = sim.tax_benefit_system.variables["household_benefits"]
    benefits.formulas = {"2026-01-01": _formula_from(OWN_BENEFITS_FORMULA)}
    benefits.adds = ["snap", "household_local_benefits"]
    assert adds_of(sim, "household_benefits") == ["snap"]
    with pytest.raises(ValueError, match="doesn't add household_local_benefits's programs"):
        check_local_lines(sim, 2026)
    sim = _benefits_sim(["snap", "household_local_benefits"])
    benefits = sim.tax_benefit_system.variables["household_benefits"]
    benefits.formulas = {"2026-01-01": _formula_from(OWN_BENEFITS_FORMULA)}
    benefits.adds = ["snap"]
    check_local_lines(sim, 2026)


def test_a_failed_restore_after_a_failing_payload_keeps_both_errors(monkeypatch):
    import sys

    from analysis import policyengine_runtime as runtime

    limit = sys.getrecursionlimit()
    real = runtime._set_recursion_limit

    def refuse_restore(value):
        if value == limit:
            raise RecursionError("cannot set the recursion limit at this depth")
        real(value)

    def payload():
        raise ValueError("the payload failed")

    monkeypatch.setattr(runtime, "_set_recursion_limit", refuse_restore)
    try:
        with pytest.raises(ValueError, match="the payload failed") as caught:
            runtime.run_with_deep_stack(payload)
        assert any("couldn't restore the recursion limit" in note for note in caught.value.__notes__)
    finally:
        sys.setrecursionlimit(limit)


def adds_of(sim, name):
    return health_tanf.adds(sim, name, 2026)


def test_leaf_counts_count_every_path():
    sim = SimpleNamespace(
        tax_benefit_system=_stub_system({"a": ["b", "c"], "b": ["c"], "c": None})
    )
    assert health_tanf.leaf_counts(sim, "a", 2026) == {"c": 2}
    assert health_tanf.added_names(sim, "a", 2026) == {"b", "c"}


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


def test_a_deep_stack_setup_that_fails_reserves_nothing(monkeypatch):
    import sys
    import threading

    from analysis import policyengine_runtime as runtime

    limit, size = sys.getrecursionlimit(), threading.stack_size()

    def refuse(*args):
        raise ValueError("size not valid")

    with monkeypatch.context() as patch:
        patch.setattr(threading, "stack_size", refuse)
        with pytest.raises(ValueError):
            runtime.run_with_deep_stack(lambda: 1)
    assert (sys.getrecursionlimit(), runtime._deep_stack_users) == (limit, 0)

    def no_thread(self):
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", no_thread)
        with pytest.raises(RuntimeError):
            runtime.run_with_deep_stack(lambda: 1)
    assert (sys.getrecursionlimit(), runtime._deep_stack_users) == (limit, 0)
    assert threading.stack_size() == size


def test_the_deep_stack_limit_lasts_as_long_as_its_worker(monkeypatch):
    import sys
    import threading

    from analysis import policyengine_runtime as runtime

    limit = sys.getrecursionlimit()
    started, finish = threading.Event(), threading.Event()

    def work():
        started.set()
        finish.wait(30)
        return 1

    join = threading.Thread.join

    def interrupted(self, timeout=None):
        if self.name == "deep-stack" and not getattr(self, "_interrupted", False):
            self._interrupted = True
            started.wait(30)
            raise KeyboardInterrupt
        return join(self, timeout)

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "join", interrupted)
        with pytest.raises(KeyboardInterrupt):
            runtime.run_with_deep_stack(work)
    # The caller stopped waiting; the worker still runs on the raised limit.
    worker = next(t for t in threading.enumerate() if t.name == "deep-stack")
    assert sys.getrecursionlimit() >= runtime.DEEP_RECURSION_LIMIT
    finish.set()
    join(worker, 30)
    assert (sys.getrecursionlimit(), runtime._deep_stack_users) == (limit, 0)


def test_an_interrupted_thread_start_leaves_the_worker_its_reservation(monkeypatch):
    import sys
    import threading

    from analysis import policyengine_runtime as runtime

    limit = sys.getrecursionlimit()
    finish = threading.Event()
    start = threading.Thread.start
    workers = []

    def interrupted(self):
        start(self)
        workers.append(self)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", interrupted)
        with pytest.raises(KeyboardInterrupt):
            runtime.run_with_deep_stack(lambda: finish.wait(30))
    # The worker launched before the interrupt and holds its own reservation.
    worker = workers[0]
    finish.set()
    worker.join(30)
    assert (sys.getrecursionlimit(), runtime._deep_stack_users) == (limit, 0)
    assert runtime.run_with_deep_stack(lambda: sys.getrecursionlimit()) >= runtime.DEEP_RECURSION_LIMIT
    assert sys.getrecursionlimit() == limit


def test_a_failed_limit_restore_reaches_the_caller(monkeypatch):
    import sys

    from analysis import policyengine_runtime as runtime

    limit = sys.getrecursionlimit()
    real = runtime._set_recursion_limit

    def refuse_restore(value):
        if value == limit:
            raise RecursionError("cannot set the recursion limit at this depth")
        real(value)

    monkeypatch.setattr(runtime, "_set_recursion_limit", refuse_restore)
    try:
        with pytest.raises(RuntimeError, match="couldn't restore the recursion limit"):
            runtime.run_with_deep_stack(lambda: 1)
        assert runtime._deep_stack_users == 0
    finally:
        sys.setrecursionlimit(limit)


def test_deep_stack_runs_a_nested_call_on_its_own_thread():
    import threading

    from analysis.policyengine_runtime import run_with_deep_stack

    def outer():
        thread = threading.current_thread()
        return thread, run_with_deep_stack(threading.current_thread)

    outer_thread, inner_thread = run_with_deep_stack(outer)
    assert outer_thread.name == "deep-stack"
    assert inner_thread is outer_thread


def test_overlapping_deep_stack_calls_keep_the_limit_until_the_last_ends():
    import sys
    import threading

    from analysis.policyengine_runtime import DEEP_RECURSION_LIMIT, run_with_deep_stack

    limit = sys.getrecursionlimit()
    started, release = threading.Event(), threading.Event()

    def held():
        started.set()
        release.wait(10)

    first = threading.Thread(target=run_with_deep_stack, args=(held,))
    first.start()
    assert started.wait(10)
    assert run_with_deep_stack(sys.getrecursionlimit) >= DEEP_RECURSION_LIMIT
    # The second call has ended and the first hasn't, so the limit stays raised.
    assert sys.getrecursionlimit() >= DEEP_RECURSION_LIMIT
    release.set()
    first.join(10)
    assert sys.getrecursionlimit() == limit


def test_the_limit_an_engine_sets_on_import_outlasts_the_worker(monkeypatch):
    # The engine raises the limit only once, so taking it back would break later runs.
    import sys
    import types

    from analysis.policyengine_runtime import run_with_deep_stack

    limit = sys.getrecursionlimit()
    engine = types.ModuleType("policyengine_us")
    engine._RECURSION_LIMIT_FLOOR = limit + 500
    try:
        monkeypatch.setitem(sys.modules, "policyengine_us", engine)
        run_with_deep_stack(lambda: None)
        assert sys.getrecursionlimit() == limit + 500
        # An earlier limit above the engine's stays.
        engine._RECURSION_LIMIT_FLOOR = 10
        run_with_deep_stack(lambda: None)
        assert sys.getrecursionlimit() == limit + 500
    finally:
        sys.setrecursionlimit(limit)


def test_the_sweep_runs_on_a_deep_stack_however_it_is_called(monkeypatch):
    import threading

    sweep = _import_sweep()
    seen = {}

    def fake(*args):
        seen["thread"] = threading.current_thread().name
        return {"scenarios": []}

    monkeypatch.setattr(sweep, "_run_shift_sweep", fake)
    assert sweep.run_shift_sweep(shift_levels=[0.0]) == {"scenarios": []}
    assert seen["thread"] == "deep-stack"


def _import_sweep():
    """``compute_shift_sweep``, with stand-ins for PolicyEngine where it isn't installed."""
    import importlib
    import sys
    import types

    stubs = {
        "policyengine_us": {"Microsimulation": object},
        "policyengine_core": {},
        "policyengine_core.reforms": {"Reform": object},
    }
    added = []
    for name, attrs in stubs.items():
        try:
            importlib.import_module(name)
        except ImportError:
            module = types.ModuleType(name)
            module.__dict__.update(attrs)
            sys.modules[name] = module
            added.append(name)
    try:
        return importlib.import_module("analysis.compute_shift_sweep")
    finally:
        for name in added:
            sys.modules.pop(name, None)


class _Weighted(np.ndarray):
    """A weighted array: ``sum`` weights, like PolicyEngine's MicroSeries."""

    def __new__(cls, values, weights):
        obj = np.asarray(values, dtype=float).view(cls)
        obj.weights = np.asarray(weights, dtype=float)
        return obj

    def __array_finalize__(self, obj):
        self.weights = getattr(obj, "weights", None)

    def sum(self, *args, **kwargs):
        return float((np.asarray(self) * self.weights).sum())


def _one_household(values):
    """One California household on the 2.x credit model; ``values`` by variable, else zero."""
    variables = dict(MODEL_2X_CREDITS)
    for name in MODEL_TESTS:
        variables[name] = None
    parameters = dict(PARAMETERS_2X, **{"gov.household.household_state_benefits": []})

    def calculate(variable, period=None, map_to=None, decode_enums=False):
        if variable == "state_code_str":
            return np.array(["CA"])
        if variable == "household_weight":
            return _Weighted([1.0], [1.0])
        return _Weighted([values.get(variable, 0.0)], [1.0])

    return SimpleNamespace(
        calculate=calculate, tax_benefit_system=_stub_system(variables, parameters)
    )


def test_the_credit_in_force_flows_from_the_model_to_the_row(monkeypatch):
    """Assigned and in-force credits differ; the row nets and counts the one in force."""
    from analysis import fiscal

    sweep = _import_sweep()
    monkeypatch.setattr(
        health_tanf, "health_programs", lambda sim, year: ((), (health_tanf.PTC_VALUE,), (), ())
    )
    monkeypatch.setattr(health_tanf, "state_tanf_variables", lambda sim: [])
    monkeypatch.setattr(health_tanf, "tanf_programs_in_state_benefits", lambda *args: [])

    def sim(credits, in_force, assigned):
        return _one_household(
            {
                "household_refundable_tax_credits": credits,
                health_tanf.PTC_IN_FORCE: in_force,
                health_tanf.PTC_VALUE: assigned,
                health_tanf.HEALTH_VALUE_VARIABLE: assigned,
            }
        )

    base, shifted = sim(10.0, 3.0, 5.0), sim(14.0, 6.0, 9.0)
    frames = {name: health_tanf.household_frame(s, 2026) for name, s in (("base", base), ("shifted", shifted))}
    assert frames["base"]["premium_tax_credit"].tolist() == [3.0]
    assert frames["base"]["ptc_value_not_in_force"].tolist() == [2.0]
    components = {
        name: fiscal.revenue_components(s, 2026, health_frame=frames[name])
        for name, s in (("base", base), ("shifted", shifted))
    }
    assert components["base"]["household_refundable_tax_credits"] == 7.0
    assert components["base"]["household_refundable_tax_credits_model"] == 10.0
    row = sweep._fiscal_row(fiscal.net_fiscal_impact(components["shifted"], components["base"]))
    # (14 - 6) - (10 - 3): the credit lines move by the other credits only.
    assert row["refundable_credits_change_b"] * 1e9 == pytest.approx(1.0)
    assert row["premium_tax_credit_change_b"] * 1e9 == pytest.approx(3.0)
    assert row["federal_health_change_b"] * 1e9 == pytest.approx(3.0)
    # (9 - 6) - (5 - 3): the assigned credit's value beyond the credit in force.
    assert row["ptc_value_not_in_force_change_b"] * 1e9 == pytest.approx(1.0)


def test_relative_index_drift_reads_both_simulations():
    def sim(index, defined=True):
        return SimpleNamespace(
            calculate=lambda variable, period=None: np.asarray(index, dtype=float),
            tax_benefit_system=SimpleNamespace(
                variables={health_tanf.MEDICAID_RELATIVE_INDEX: None} if defined else {}
            ),
        )

    root = sim([1.0, 0.8, 1.3])
    assert health_tanf.relative_index_drift(root, sim([1.0, 0.8, 1.3]), 2026) == 0.0
    assert health_tanf.relative_index_drift(root, sim([1.0, 0.9, 1.3]), 2026) == pytest.approx(0.1)
    assert health_tanf.relative_index_drift(root, sim([1.0], defined=False), 2026) is None
