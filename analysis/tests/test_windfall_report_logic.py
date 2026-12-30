"""Logic tests for analysis/report_windfall_scenarios.py on hand-built rows.

These run without the model output, so CI checks them on every push:

* the note's Revenue, Federal and State lines are `fiscal.net_fiscal_impact`'s
  total and the website's chart functions, for any component changes, and the
  lines plus the taxes outside them leave the run's chart residual;
* Transfers counts the TANF copy in `household_state_benefits` once, and the
  health and transfer signs read "positive: more paid";
* the direction words, bounds and number formats the findings use, and the
  findings sentences themselves on a full hand-built output, including the
  grid's spans, the sensitivities and which centre directions each reverses;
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


POINT_INDEX = {"low": -1, "mid": 0, "high": 1}

#: Capital-scope runs: revenue (Few Winners' reverses its centre's), and decile
#: changes (Few Winners loses in eight deciles, Slow Uptake in all ten).
SCOPE_REVENUE = {"Slow Uptake": -120.0, "Few Winners": -30.0, "Open Competition": 0.2}
SCOPE_DECILES = {
    "Slow Uptake": [
        -0.001,
        -0.004,
        -0.006,
        -0.01,
        -0.012,
        -0.016,
        -0.01,
        -0.008,
        -0.005,
        -0.002,
    ],
    "Few Winners": [
        0.001,
        -0.005,
        -0.01,
        -0.02,
        -0.021,
        -0.01,
        -0.005,
        -0.002,
        -0.001,
        0.05,
    ],
    "Open Competition": [0.01] * 10,
}


def _outcomes(revenue, deciles=None, poverty=0.13, net_gini=0.47, capital=1000.0):
    """One run's outputs. Against `_full_data`'s baseline, poverty and both
    Ginis rise, and the run adds `capital` x 0.1 of new capital income."""
    return {
        "fiscal_delta_b": _fiscal(revenue),
        "total_rev_change_b": revenue,
        "payroll_change_b": -10.0,
        "fed_income_tax_change_b": 20.0,
        "refundable_credits_change_b": 1.0,
        "benefits_change_b": -3.0,
        "spm_poverty_rate": poverty,
        "net_gini": net_gini,
        "net_gini_including_health_benefits": net_gini - 0.02,
        "diagnostics": {
            "baseline_positive_capital": capital,
            "effective_capital_growth": 0.1,
        },
        "household": {
            "decile_impacts": [{"pct_change": d} for d in (deciles or [0.01] * 10)]
        },
    }


def _cell_outcomes(cell):
    """Outcomes for a Windfall cell.

    Grid revenue rises with the labor share and with growth around each
    centre. The plug-in adds $10 billion to each centre and reverses nothing.
    The capital-scope runs add two-fifths less new capital income. The
    compressive spread lowers poverty and both Ginis below the baseline, so it
    reverses those directions; the expansive spread reverses none.
    """
    centre = CENTRE_REVENUE[cell.scenario]
    if cell.family in ("centre", "edge", "corner"):
        revenue = (
            centre
            + 100.0 * POINT_INDEX[cell.share_point]
            + 30.0 * POINT_INDEX[cell.gdp_point]
        )
        deciles = DECILES[cell.scenario] if cell.family == "centre" else None
        return _outcomes(revenue, deciles)
    if cell.family == "plug_in":
        return _outcomes(centre + 10.0)
    if cell.family == "capital_scope":
        return _outcomes(
            SCOPE_REVENUE[cell.scenario], SCOPE_DECILES[cell.scenario], capital=600.0
        )
    if cell.inequality == "compressive":
        return _outcomes(centre, poverty=0.11, net_gini=0.45)
    return _outcomes(centre, poverty=0.14, net_gini=0.48)


def _full_data(grid_revenue=None):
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
        row = _cell_outcomes(cell)
        point = (cell.scenario, cell.gdp_point, cell.share_point)
        if cell.family in ("centre", "edge", "corner") and point in (
            grid_revenue or {}
        ):
            row["fiscal_delta_b"] = _fiscal(grid_revenue[point])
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


def test_findings_span_the_grid_and_say_revenue_rises_with_the_share(findings):
    assert (
        "the revenue change runs: Slow Uptake −231 to +29, Few Winners +106 to "
        "+366 and Open Competition −130 to +130 $B. At each growth rate in every "
        "scenario, revenue rises with the labor share."
    ) in findings


def test_findings_name_the_rows_where_revenue_does_not_rise_with_the_share():
    lines = report.findings_list(
        _full_data(grid_revenue={("Few Winners", "high", "low"): 1000.0})
    )
    assert (
        "Revenue does not rise with the labor share for Few Winners at high growth."
        in lines
    )
    assert "At each growth rate in every scenario" not in lines


def test_findings_split_each_centres_revenue_into_federal_and_state(findings):
    assert (
        "Slow Uptake: Social Security and Medicare tax falls by $10 billion and "
        "federal income tax rises by $20 billion; federal net revenue falls by "
        "$101 billion and state net revenue changes by $0.5 billion or less."
    ) in findings


def test_findings_give_the_plug_in_revenue_and_its_gap_from_the_centre(findings):
    assert (
        "gives revenue changes of Slow Uptake −91 (+10 from the centre), Few "
        "Winners +246 (+10 from the centre) and Open Competition +10 (+10 from "
        "the centre) $B."
    ) in findings


def test_findings_give_the_capital_scope_cut_revenue_and_deciles(findings):
    assert (
        "cuts the new capital income by 40% at every centre and changes the "
        "centres' revenue to Slow Uptake −120 (from −101), Few Winners −30 (from "
        "+236) and Open Competition 0 (from 0) $B."
    ) in findings
    assert (
        "from −1.6% (decile 6) to −0.1% (decile 1) under Slow Uptake, from −2.1% "
        "(decile 5) to +5.0% (decile 10) under Few Winners and from +1.0% (decile "
        "1) to +1.0% (decile 1) under Open Competition; the deciles that lose net "
        "income number 10 under Slow Uptake, 8 under Few Winners and 0 under Open "
        "Competition."
    ) in findings


def test_findings_give_a_range_when_the_capital_scope_cut_differs():
    data = _full_data()
    for row in report.windfall_rows(data, "capital_scope"):
        if row["windfall"]["windfall_scenario"] == "Few Winners":
            row["diagnostics"]["baseline_positive_capital"] = 500.0
    assert "cuts the new capital income by 40% to 50% across the centres" in (
        report.findings_list(data)
    )


def test_findings_list_each_sensitivitys_reversals(findings):
    assert (
        "Against the centres' directions of revenue, poverty, the net Gini and the "
        "net Gini with health coverage: putting the rate straight into the formula "
        "reverses none; leaving pension and IRA distributions out reverses Few "
        "Winners' revenue; the compressive wage spread reverses Few Winners' "
        "poverty, net Gini and net Gini with health coverage, and Open "
        "Competition's poverty, net Gini and net Gini with health coverage; the "
        "expansive wage spread reverses none."
    ) in findings


def test_reversals_ignore_a_zero_change():
    data = _full_data()
    for row in report.windfall_rows(data, "plug_in"):
        row["fiscal_delta_b"] = _fiscal(0.0)
    assert report.reversals(data)["putting the rate straight into the formula"] == []


def test_findings_bound_the_program_moves_from_above(findings):
    assert "TANF and SNAP each move by at most $0.11 billion." in findings
    assert (
        "changes the study's own revenue figures, not counting health coverage "
        "spending, by Slow −0.04, Moderate +0.05 and Rapid −0.14 $B"
    ) in findings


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


@pytest.mark.parametrize(
    ("items", "text"),
    [([], ""), (["a"], "a"), (["a", "b"], "a and b"), (["a", "b", "c"], "a, b and c")],
)
def test_join_reads_as_a_list(items, text):
    assert report._join(items) == text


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
