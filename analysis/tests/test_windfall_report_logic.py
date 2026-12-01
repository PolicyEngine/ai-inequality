"""Logic tests for analysis/report_windfall_scenarios.py on hand-built rows.

These run without the model output, so CI checks them on every push:

* the note's Revenue, Federal and State lines are `fiscal.net_fiscal_impact`'s
  total and the site's chart functions, for any component changes, and the
  lines plus the taxes outside them leave the run's chart residual;
* Transfers counts the TANF copy in `household_state_benefits` once, and the
  health and transfer signs read "positive: more paid";
* the direction words and number formats the findings use;
* `cell_row` and `centre_row` pick exactly the cell the note describes from
  the full set of Windfall cells.
"""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from analysis import fiscal
from analysis import report_windfall_scenarios as report
from analysis.windfall_scenarios import POINTS, WINDFALL_SCENARIOS, windfall_cells

#: Every component `net_fiscal_impact` and the two chart functions read, plus
#: the taxes the charts leave out.
COMPONENTS = (
    "household_tax_before_refundable_credits",
    "employer_payroll_tax",
    "household_refundable_tax_credits",
    "household_benefits",
    "household_market_income",
    "household_net_income",
    "fed_income_tax_before_refundable_credits",
    "state_refundable_credits",
    "employee_social_security_tax",
    "employee_medicare_tax",
    "self_employment_tax",
    "state_benefits",
    "tanf",
    "tanf_in_state_benefits",
    "tanf_charge",
    "state_tax_before_refundable_credits",
    "health_total",
    "federal_health",
    "state_health",
    *fiscal.OUTSIDE_CHART_TAXES,
)

amounts = st.floats(-1e3, 1e3, allow_nan=False, allow_infinity=False)
component_sets = st.fixed_dictionaries({name: amounts for name in COMPONENTS})


@settings(max_examples=200, deadline=None)
@given(component_sets, component_sets)
def test_revenue_lines_are_the_sweep_accounting(scenario, baseline):
    delta = fiscal.net_fiscal_impact(scenario, baseline)
    row = {"fiscal_delta_b": delta}
    assert report.revenue(row) == delta["total_change_with_health_tanf"]
    assert report.federal_net(row) == pytest.approx(
        fiscal.federal_chart_change(delta), abs=1e-9
    )
    assert report.state_net(row) == pytest.approx(
        fiscal.states_chart_change(delta), abs=1e-9
    )
    lines = report.federal_net(row) + report.state_net(row) + report.other_net(row)
    assert lines + delta["_chart_identity_residual"] == pytest.approx(
        report.revenue(row), abs=1e-9
    )


def test_transfers_count_tanf_once():
    row = {
        "refundable_credits_change_b": 2.0,
        "benefits_change_b": 3.0,
        "fiscal_delta_b": {"tanf_in_state_benefits_change": 1.0},
    }
    assert report.transfers(row) == 4.0


def test_health_signs_read_more_paid_as_positive():
    row = {
        "fiscal_delta_b": {"health_total_change": 5.0},
        "health_b": {"healthcare_benefit_value_total": 105.0},
    }
    baseline = {"health_b": {"healthcare_benefit_value_total": 100.0}}
    assert report.health_spending(row) == 5.0
    assert report.health_change(row, baseline) == 5.0


@pytest.mark.parametrize(
    ("value", "words"),
    [
        (12.4, "rises by $12 billion"),
        (-12.6, "falls by $13 billion"),
        (0.4, "changes by less than $0.5 billion"),
        (-0.4, "changes by less than $0.5 billion"),
    ],
)
def test_moves_names_the_direction(value, words):
    assert report._moves(value) == words


def test_moves_takes_other_verbs():
    assert report._moves(-3.0, "rise", "fall", "change") == "fall by $3 billion"


@pytest.mark.parametrize(
    ("value", "kwargs", "text"),
    [
        (None, {}, "—"),
        (0.1213, {}, "12.1%"),
        (-0.012, {"signed": True}, "−1.2%"),
        (0.012, {"signed": True}, "+1.2%"),
        (-0.0001, {"signed": True}, "0.0%"),
    ],
)
def test_pct_formats(value, kwargs, text):
    assert report.pct(value, **kwargs) == text


def test_billions_drops_the_sign_of_a_rounded_zero():
    assert report.billions(-0.2) == "0"
    assert report.billions(-1234.4) == "−1,234"
    assert report.billions(0.06, 1) == "+0.1"


def _fake_data():
    rows = []
    for cell in windfall_cells():
        rows.append({"key": cell.key, "kind": "windfall", "windfall": cell.to_dict()})
    return {"rows": rows}


def test_cell_row_picks_one_grid_cell():
    data = _fake_data()
    for scenario in WINDFALL_SCENARIOS:
        for gdp_point in POINTS:
            for share_point in POINTS:
                matches = [
                    row
                    for row in report.windfall_rows(data, ("centre", "edge", "corner"))
                    if row["windfall"]["windfall_scenario"] == scenario
                    and row["windfall"]["gdp_point"] == gdp_point
                    and row["windfall"]["share_point"] == share_point
                ]
                assert len(matches) == 1
                assert (
                    report.cell_row(data, scenario, gdp_point, share_point)
                    is (matches[0])
                )


def test_centre_row_is_the_mid_mid_proportional_cell():
    data = _fake_data()
    for scenario in WINDFALL_SCENARIOS:
        cell = report.centre_row(data, scenario)["windfall"]
        assert (cell["gdp_point"], cell["share_point"]) == ("mid", "mid")
        assert cell["inequality"] == "proportional"
        assert cell["growth_mapping"] == "windfall_total"
        assert cell["capital_scope"] == "all"


def test_grid_rows_hold_nine_cells_per_scenario():
    data = _fake_data()
    for scenario in WINDFALL_SCENARIOS:
        assert len(report.grid_rows(data, scenario)) == 9
