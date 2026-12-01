"""Logic tests for analysis/report_windfall_scenarios.py on hand-built rows.

These run without the model output, so CI checks them on every push:

* the note's Revenue, Federal and State lines are `fiscal.net_fiscal_impact`'s
  total and the site's chart functions, for any component changes, and the
  lines plus the taxes outside them leave the run's chart residual;
* Transfers counts the TANF copy in `household_state_benefits` once, and the
  health and transfer signs read "positive: more paid";
* the direction words, bounds and number formats the findings use, and the
  findings sentences themselves on a full hand-built output;
* `cell_row`, `centre_row` and `grid_rows` pick exactly the cells the note
  describes from the full set of Windfall cells, in either row order;
* the baseline line names the data as Microcosm's, never by its frozen key.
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
        (0.6, "rises by $1 billion"),
        (-0.6, "falls by $1 billion"),
        (0.5, "changes by $0.5 billion or less"),
        (-0.5, "changes by $0.5 billion or less"),
        (0.4, "changes by $0.5 billion or less"),
        (-0.4, "changes by $0.5 billion or less"),
        (0.0, "changes by $0.5 billion or less"),
    ],
)
def test_moves_names_the_direction(value, words):
    assert report._moves(value) == words


def test_moves_takes_other_verbs():
    assert report._moves(-3.0, "rise", "fall", "change") == "fall by $3 billion"


@pytest.mark.parametrize(
    ("value", "bound"),
    [(0.104604, 0.11), (0.07, 0.07), (0.1, 0.1), (0.0, 0.0), (0.0301, 0.04)],
)
def test_upper_cents_never_rounds_a_bound_down(value, bound):
    assert report._upper_cents(value) == bound
    assert report._upper_cents(value) >= value - 1e-12


@pytest.mark.parametrize(
    ("value", "kwargs", "text"),
    [
        (None, {}, "—"),
        (0.1213, {}, "12.1%"),
        (-0.012, {"signed": True}, "−1.2%"),
        (0.012, {"signed": True}, "+1.2%"),
        (-0.0001, {"signed": True}, "0.0%"),
        (0.0001, {"signed": True}, "0.0%"),
    ],
)
def test_pct_formats(value, kwargs, text):
    assert report.pct(value, **kwargs) == text


def test_billions_drops_the_sign_of_a_rounded_zero():
    assert report.billions(-0.2) == "0"
    assert report.billions(0.2) == "0"
    assert report.billions(-1234.4) == "−1,234"
    assert report.billions(0.06, 1) == "+0.1"


# ---------------------------------------------------------------------------
# Row lookups, on the full set of Windfall cells in both orders
# ---------------------------------------------------------------------------

GRID_FAMILIES = ("centre", "edge", "corner")


def _fake_data(reverse=False):
    cells = windfall_cells()
    if reverse:
        cells = cells[::-1]
    return {
        "rows": [
            {"key": cell.key, "kind": "windfall", "windfall": cell.to_dict()}
            for cell in cells
        ]
    }


@pytest.mark.parametrize("reverse", [False, True])
def test_cell_row_picks_one_grid_cell(reverse):
    data = _fake_data(reverse)
    for scenario in WINDFALL_SCENARIOS:
        for gdp_point in POINTS:
            for share_point in POINTS:
                cell = report.cell_row(data, scenario, gdp_point, share_point)[
                    "windfall"
                ]
                assert cell["family"] in GRID_FAMILIES
                assert cell["windfall_scenario"] == scenario
                assert (cell["gdp_point"], cell["share_point"]) == (
                    gdp_point,
                    share_point,
                )
                assert cell["inequality"] == "proportional"
                assert cell["growth_mapping"] == "windfall_total"
                assert cell["capital_scope"] == "all"


@pytest.mark.parametrize("reverse", [False, True])
def test_centre_row_is_the_scenarios_mid_mid_cell(reverse):
    data = _fake_data(reverse)
    for scenario in WINDFALL_SCENARIOS:
        cell = report.centre_row(data, scenario)["windfall"]
        assert cell["windfall_scenario"] == scenario
        assert cell["family"] == "centre"
        assert (cell["gdp_point"], cell["share_point"]) == ("mid", "mid")
        assert cell["inequality"] == "proportional"
        assert cell["growth_mapping"] == "windfall_total"
        assert cell["capital_scope"] == "all"


@pytest.mark.parametrize("reverse", [False, True])
def test_grid_rows_are_the_scenarios_nine_cells(reverse):
    data = _fake_data(reverse)
    for scenario in WINDFALL_SCENARIOS:
        cells = [row["windfall"] for row in report.grid_rows(data, scenario)]
        assert {cell["windfall_scenario"] for cell in cells} == {scenario}
        assert {cell["family"] for cell in cells} <= set(GRID_FAMILIES)
        assert sorted((c["gdp_point"], c["share_point"]) for c in cells) == sorted(
            (g, s) for g in POINTS for s in POINTS
        )


# ---------------------------------------------------------------------------
# The findings sentences on a full hand-built output
# ---------------------------------------------------------------------------

CENTRE_REVENUE = {"Slow Uptake": -100.6, "Few Winners": 236.4, "Open Competition": 0.3}

#: Published and stored-input TANF and SNAP for the study's reruns, $B. Rapid's
#: SNAP gap, 0.104604, is the largest and must not print as "at most $0.10".
#: Each rerun's revenue change from the published figure when the shock also
#: reaches the stored inputs, $B.
METHOD_SHIFT = {"Slow": -0.036, "Moderate": 0.046, "Rapid": -0.137}

PROGRAMS = {
    "Slow": {"tanf": (0.01, 0.02), "snap": (0.05, 0.075)},
    "Moderate": {"tanf": (0.02, 0.03), "snap": (0.1, 0.1322)},
    "Rapid": {"tanf": (0.03, 0.0611), "snap": (0.193169, 0.297773)},
}

DECILES = {
    "Slow Uptake": [
        None,
        0.005,
        -0.004,
        -0.006,
        -0.012,
        -0.012,
        -0.003,
        0.0,
        0.001,
        0.002,
    ],
    "Few Winners": [
        0.0119,
        0.0099,
        0.0183,
        0.0118,
        0.0069,
        0.0092,
        0.0205,
        0.0267,
        0.0385,
        0.0721,
    ],
    "Open Competition": [None] * 10,
}


def _fiscal(revenue):
    """A fiscal split whose Revenue and Federal line are both `revenue`."""
    delta = dict.fromkeys(
        (
            "fed_income_tax_before_refundable_credits_change",
            "household_refundable_tax_credits_change",
            "state_refundable_credits_change",
            "employee_social_security_tax_change",
            "employee_medicare_tax_change",
            "self_employment_tax_change",
            "employer_payroll_tax_change",
            "household_benefits_change",
            "state_benefits_change",
            "tanf_change",
            "federal_health_change",
            "state_tax_before_refundable_credits_change",
            "tanf_charge_change",
            "state_health_change",
            "taxes_outside_charts_change",
            "tanf_in_state_benefits_change",
            "health_total_change",
            "_chart_identity_residual",
        ),
        0.0,
    )
    delta["fed_income_tax_before_refundable_credits_change"] = revenue
    delta["total_change_with_health_tanf"] = revenue
    return delta


def _outcomes(revenue, deciles=None):
    return {
        "fiscal_delta_b": _fiscal(revenue),
        "total_rev_change_b": revenue,
        "payroll_change_b": -10.0,
        "fed_income_tax_change_b": 20.0,
        "refundable_credits_change_b": 1.0,
        "benefits_change_b": -3.0,
        "spm_poverty_rate": 0.13,
        "net_gini": 0.47,
        "net_gini_including_health_benefits": 0.45,
        "household": {
            "decile_impacts": [{"pct_change": d} for d in (deciles or [0.01] * 10)]
        },
    }


def _full_data():
    rows = []
    for name, programs in PROGRAMS.items():
        for suffix, at in (("", 0), ("-sweep", 1)):
            row = _outcomes(5.0)
            row.update(
                total_rev_change_b=10.0 + (METHOD_SHIFT[name] if at else 0.0),
                key=f"study:{name}{suffix}",
                kind="study",
                tanf_change_b=programs["tanf"][at],
                snap_change_b=programs["snap"][at],
            )
            rows.append(row)
    for cell in windfall_cells():
        centre = cell.family == "centre"
        row = _outcomes(
            CENTRE_REVENUE[cell.scenario] if centre else 50.0,
            DECILES[cell.scenario] if centre else None,
        )
        row.update(key=cell.key, kind="windfall", windfall=cell.to_dict())
        rows.append(row)
    baseline = {
        "spm_poverty_rate": 0.12,
        "net_gini": 0.46,
        "net_gini_including_health_benefits": 0.44,
    }
    return {"baseline": baseline, "rows": rows}


@pytest.fixture(scope="module")
def findings():
    return report.findings_list(_full_data())


def test_findings_name_each_centres_revenue_direction(findings):
    assert "falls by $101 billion under Slow Uptake" in findings
    assert "rises by $236 billion under Few Winners" in findings
    assert "changes by $0.5 billion or less under Open Competition" in findings


def test_findings_bound_the_program_moves_from_above(findings):
    assert "TANF and SNAP each move by at most $0.11 billion." in findings
    assert "Slow −0.04, Moderate +0.05 and Rapid −0.14 $B" in findings


def test_findings_give_each_centres_decile_extremes(findings):
    assert (
        "from −1.2% (decile 5) to +0.5% (decile 2) under Slow Uptake, leaving out "
        "decile 1, whose baseline net income is not positive"
    ) in findings
    assert "from +0.7% (decile 5) to +7.2% (decile 10) under Few Winners" in findings
    assert "no decile has positive baseline income under Open Competition" in findings


def test_findings_read_transfers_and_health_as_more_paid(findings):
    # transfers = refundable 1 + benefits -3 - TANF copy 0 = -2, so they fall
    assert "Transfers fall by $2 billion" in findings
    assert "health coverage spending changes by $0.5 billion or less" in findings


# ---------------------------------------------------------------------------
# Naming
# ---------------------------------------------------------------------------

BUILD_ID = "populace-us-2024-buildp-sparse-rmloss100-cae8640-20260728T011454Z"


def test_baseline_line_names_the_data_as_microcosms():
    data = {
        "baseline": {
            "spm_poverty_rate": 0.1213,
            "net_gini": 0.4678,
            "market_top_1_share": 0.1195,
            "household": {"labor_earners": 180e6},
            "health_b": {"healthcare_benefit_value_total": 1200.0},
        },
        "metadata": {
            "country_model_package": "policyengine-us",
            "country_model_version": "1.764.6",
            "policyengine_version": "5.0.1",
            "dataset_name": "populace_us_2024",
            "certified_data_build_id": BUILD_ID,
        },
    }
    line = report.baseline_line(data)
    assert "Microcosm's US 2024 build p (commit `cae8640`)" in line
    assert "populace" not in line.lower()


def test_microcosm_build_refuses_an_unknown_id():
    with pytest.raises(ValueError):
        report.microcosm_build("some-other-release")
