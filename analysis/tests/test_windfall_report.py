"""The Windfall note's tables and prose must match the committed run output.

Runs without PolicyEngine: it reads `analysis/outputs/windfall_scenarios.json`
and `analysis/WINDFALL_SCENARIOS.md`, regenerates every marked table, and
checks each direction, ratio and figure the hand-written prose states against
the output.
"""

import json
import math
import os

import pytest

from analysis.report_windfall_scenarios import (
    CHART_IDENTITY_TOLERANCE_B,
    NOTE_PATH,
    OUTPUT_PATH,
    TABLES,
    WINDFALL_ORDER,
    cell_row,
    centre_row,
    committed_references,
    family_row,
    federal_net,
    grid_rows,
    health_spending,
    load,
    new_capital_income,
    note_blocks,
    other_net,
    pct,
    render,
    revenue,
    reversals,
    state_net,
    study_row,
    transfers,
)
from analysis.ai_scenarios import BASELINE_LABOR_SHARE
from analysis.windfall_scenarios import (
    CAPITAL_SCOPES,
    STUDY_CAPITAL_SCOPE_RERUN,
    WINDFALL_LATEST,
    WINDFALL_SCENARIOS,
    study_scenarios,
    windfall_cells,
)

#: Placeholders the note carries while results are pending.
PLACEHOLDERS = ("FINDINGS", "LIMITS", "SCENARIO_PEAK", "TOP1_BASELINE")

pytestmark = pytest.mark.skipif(
    not os.path.exists(OUTPUT_PATH), reason="windfall_scenarios.json not built"
)


@pytest.fixture(scope="module")
def data():
    return load()


def test_note_tables_match_the_output(data):
    with open(NOTE_PATH) as handle:
        blocks = note_blocks(handle.read())
    rendered = render(data)
    assert set(blocks) == set(TABLES)
    for name, body in rendered.items():
        assert blocks[name] == body, f"{name} table is stale; run --write"


def test_note_has_no_placeholders_left():
    with open(NOTE_PATH) as handle:
        text = handle.read()
    for placeholder in PLACEHOLDERS:
        assert placeholder not in text


def test_output_covers_every_unit(data):
    keys = [row["key"] for row in data["rows"]]
    expected = {f"windfall:{cell.key}" for cell in windfall_cells()}
    for suffix in ("", "-sweep"):
        expected |= {f"study:{name}{suffix}" for name in ("Slow", "Moderate", "Rapid")}
        expected.add(f"study:{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement{suffix}")
    assert len(keys) == len(set(keys))
    assert set(keys) == expected


def test_each_row_applied_its_labor_shock_method(data):
    """Only the original-method controls leave the stored labor inputs unshocked."""
    sweep_sets = set()
    for row in data["rows"]:
        if row["key"].startswith("study:") and not row["key"].endswith("-sweep"):
            assert row["method"] == "study"
            assert row["labor_stored_inputs_set"] == []
        else:
            assert row["method"] == "sweep"
            sweep_sets.add(tuple(row["labor_stored_inputs_set"]))
    assert sweep_sets == {
        ("employment_income_before_lsr", "self_employment_income_before_lsr")
    }


def test_rows_come_from_one_code_version(data):
    digests = {row["code_digest"] for row in data["rows"]}
    assert digests == {data["metadata"]["code_digest"]}


def test_rows_carry_health_and_the_full_fiscal_split(data):
    for row in [data["baseline"], *data["rows"]]:
        assert set(row["health_b"]) == {
            "healthcare_benefit_value_total",
            "medicaid_cost_total",
            "chip_benefit_total",
            "aca_ptc_total",
        }
    assert data["baseline"]["health_b"]["healthcare_benefit_value_total"] > 0
    for row in data["rows"]:
        delta = row["fiscal_delta_b"]
        assert "taxes_outside_charts_change" in delta
        assert delta["total_change"] == pytest.approx(
            row["total_rev_change_b"], abs=1e-9
        )
        # The health frame's accounting, as the website's income-shift sweep has it.
        assert delta["total_change_with_health_tanf"] == pytest.approx(
            delta["total_change"]
            + delta["tanf_in_state_benefits_change"]
            - delta["health_total_change"],
            abs=1e-9,
        )
        assert len(row["household"]["decile_impacts_including_health"]) == 10


def test_output_records_the_windfall_inputs_it_ran(data):
    assert data["metadata"]["windfall"]["scenarios"] == {
        name: {key: list(bounds) for key, bounds in inputs.items()}
        for name, inputs in WINDFALL_SCENARIOS.items()
    }


def _jsonable(value):
    return json.loads(json.dumps(value, default=float))


def test_rows_ran_the_inputs_the_current_code_gives(data):
    """A mapping change after the run would leave the output stale."""
    rows = {row["key"]: row for row in data["rows"]}
    for suffix in ("", "-sweep"):
        for scenario in study_scenarios():
            row = rows[f"study:{scenario.name}{suffix}"]
            assert row["scenario"] == _jsonable(scenario.to_dict())
            assert row["capital_income_vars"] == list(CAPITAL_SCOPES["all"])
        row = rows[f"study:{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement{suffix}"]
        assert row["capital_income_vars"] == list(CAPITAL_SCOPES["excl_retirement"])
    for cell in windfall_cells():
        row = rows[f"windfall:{cell.key}"]
        assert row["scenario"] == _jsonable(cell.ai_scenario().to_dict())
        assert row["windfall"] == _jsonable(cell.to_dict())
        assert row["capital_income_vars"] == list(cell.capital_income_vars)


#: The fields `--merge` compares between each rerun and the committed run
#: (`compute_windfall_scenarios.RERUN_CHECK_FIELDS`).
RERUN_CHECK_FIELDS = (
    "total_rev_change_b",
    "fed_income_tax_change_b",
    "payroll_change_b",
    "state_tax_change_b",
    "benefits_change_b",
    "spm_poverty_rate",
    "net_gini",
    "market_gini",
)


JULY_RUN = "ai_scenarios_buildp_corrected.json"


def _committed():
    with open(os.path.join(os.path.dirname(OUTPUT_PATH), JULY_RUN)) as f:
        return json.load(f)


def test_reruns_and_baseline_reproduce_the_committed_run(data):
    """The recorded check covers the four reruns and the baseline, and the
    figures themselves match the committed run, not just the record."""
    assert data["metadata"]["committed_run"] == f"analysis/outputs/{JULY_RUN}"
    checks = data["metadata"]["rerun_check"]
    suffix = "-sweep" if _committed()["metadata"].get("shock_revision", 0) >= 1 else ""
    assert set(checks) == {
        f"study:Slow{suffix}",
        f"study:Moderate{suffix}",
        f"study:Rapid{suffix}",
        f"study:{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement{suffix}",
        "Baseline",
    }
    for check in checks.values():
        assert check["within_tolerance"]
        assert check["max_abs_gap"] <= 1e-6
    rows = {row["key"]: row for row in data["rows"]}
    references = committed_references(data)
    assert set(references) == set(checks) - {"Baseline"}
    for key, reference in references.items():
        assert set(checks[key]["gaps"]) == set(RERUN_CHECK_FIELDS)
        for field in RERUN_CHECK_FIELDS:
            assert rows[key][field] == pytest.approx(reference[field], abs=1e-6), (
                key,
                field,
            )
    committed_baseline = _committed()["baseline"]
    numeric = [
        field
        for field, value in committed_baseline.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    assert set(checks["Baseline"]["gaps"]) == set(numeric)
    with open(NOTE_PATH) as handle:
        assert f"committed baseline's {len(numeric)} summary measures" in " ".join(
            handle.read().split()
        )
    for field in numeric:
        assert data["baseline"][field] == pytest.approx(
            committed_baseline[field], abs=1e-6
        ), field
    # Beyond what `--merge` checks: the decile shares and the context figures.
    assert data["baseline"]["decile_shares"] == pytest.approx(
        committed_baseline["decile_shares"], abs=1e-6
    )
    assert data["baseline"]["context"] == pytest.approx(
        committed_baseline["context"], abs=1e-6
    )


def test_reruns_health_gini_gap_stays_small(data):
    """Pricing Medicaid per enrollee moves only the health-inclusive Gini, and
    only slightly; the checks table reports the gap."""
    rows = {row["key"]: row for row in data["rows"]}
    field = "net_gini_including_health_benefits"
    gaps = [
        abs(rows[key][field] - reference[field])
        for key, reference in committed_references(data).items()
    ]
    assert max(gaps) < 1e-3


def test_revenue_lines_add_up(data):
    """The report's lines are the run's chart lines, which add up to Revenue.

    The lines rebuild `fiscal.federal_chart_change` and `states_chart_change`
    in float64, so with the run's residual they give the total exactly. The
    residual itself is float32 rounding in the engine's aggregates, which
    `--merge` caps at `CHART_IDENTITY_TOLERANCE_B`.
    """
    for row in data["rows"]:
        d = row["fiscal_delta_b"]
        lines = federal_net(row) + state_net(row) + other_net(row)
        assert lines + d["_chart_identity_residual"] == pytest.approx(
            revenue(row), abs=1e-9
        )
        assert abs(d["_chart_identity_residual"]) <= CHART_IDENTITY_TOLERANCE_B


def test_published_columns_are_the_committed_run(data):
    """The method table must reproduce the study using the same labor shock.

    `--merge` checks the reruns' revenue fields; this also checks the TANF and
    SNAP amounts.
    """
    committed = _committed()
    published = {
        row["scenario"]["name"]: row
        for row in committed["scenarios"]
        if row["scenario"]["inequality"] == "proportional"
        and not row["scenario"]["hold_shares_fixed"]
    }
    method = "sweep" if committed["metadata"].get("shock_revision", 0) >= 1 else "study"
    for name in ("Slow", "Moderate", "Rapid"):
        rerun = study_row(data, name, method=method)
        for field in ("total_rev_change_b", "tanf_change_b", "snap_change_b"):
            assert rerun[field] == pytest.approx(published[name][field], abs=1e-6)


def test_state_rows_add_up_to_the_state_line(data):
    """Each state's row counts its TANF once and its health share, as the
    website's state line does (`stateDeltaRow(delta, true)`), and the rows add
    up to the State line. Both sides sum the same float64 household values, so
    the gaps are rounding, far below any component that could slip."""
    for row in data["rows"]:
        states = row["state_deltas"]
        assert len(states) >= 50
        for state in states.values():
            line = (
                (
                    state["state_tax_before_refundable_credits_change_b"]
                    - state["state_refundable_credits_change_b"]
                )
                - (
                    state["state_benefits_change_b"]
                    - state["tanf_in_state_benefits_change_b"]
                )
                - state["tanf_change_b"]
                - state["state_health_change_b"]
            )
            assert state["state_net_change_b"] == pytest.approx(line, abs=1e-9)
        total = math.fsum(state["state_net_change_b"] for state in states.values())
        assert total == pytest.approx(state_net(row), abs=1e-9)


def test_labor_shock_moves_no_one_in_or_out_of_work(data):
    """The shock scales positive earnings; it never sets any to zero."""
    for row in data["rows"]:
        assert row["household"]["labor_earners_change"] == pytest.approx(0, abs=1)


def test_no_scenario_changes_unemployment_compensation(data):
    for row in data["rows"]:
        assert row["household"]["unemployment_compensation_change_b"] == pytest.approx(
            0, abs=1e-9
        )


def test_net_income_identity_closes(data):
    for row in data["rows"]:
        assert abs(row["identity_residual_b"]) < 1e-3


# ---------------------------------------------------------------------------
# The hand-written prose, against the output
#
# Each test names the note's words and checks them against the rows, so a
# rerun that changes a direction or ratio fails here until the prose changes.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def prose():
    with open(NOTE_PATH) as handle:
        return " ".join(handle.read().split())


def _scenario(row):
    return row["scenario"]


def _poverty(row, data):
    return row["spm_poverty_rate"] - data["baseline"]["spm_poverty_rate"]


def _net_gini(row, data):
    return row["net_gini"] - data["baseline"]["net_gini"]


def _spread(data, name, variant):
    return family_row(data, "wage_spread", name, inequality=variant)


def test_slow_uptake_lowers_revenue_and_the_fast_growth_centres_raise_it(data, prose):
    assert (
        "At the centres of their ranges, Slow Uptake lowers revenue and the two "
        "fast-growth scenarios raise it." in prose
    )
    centres = {name: centre_row(data, name) for name in WINDFALL_ORDER}
    growth = {name: _scenario(row)["gdp_growth"] for name, row in centres.items()}
    share = {
        name: _scenario(row)["target_labor_share"] for name, row in centres.items()
    }
    assert revenue(centres["Slow Uptake"]) < 0
    assert revenue(centres["Few Winners"]) > 0
    assert revenue(centres["Open Competition"]) > 0
    # The two that raise revenue are the fast-growth ones, though Few Winners
    # cuts the labor share furthest.
    assert growth["Slow Uptake"] < min(
        growth["Few Winners"], growth["Open Competition"]
    )
    assert share["Few Winners"] < share["Slow Uptake"]
    assert "Few Winners and Open Competition both put 2030 output 13% above" in prose
    for name in ("Few Winners", "Open Competition"):
        assert round(growth[name] * 100) == 13


def test_slow_uptakes_centre_loses_pay_and_both_taxes(data, prose):
    assert (
        "so labor income falls, payroll and income taxes fall with it, and revenue falls"
        in prose
    )
    row = centre_row(data, "Slow Uptake")
    assert _scenario(row)["labor_growth"] < 0
    assert row["payroll_change_b"] < 0
    assert row["fed_income_tax_change_b"] < 0
    assert revenue(row) < 0


def test_revenue_rises_with_the_labor_share_at_every_growth_rate(data, prose):
    assert (
        "at each growth rate in every scenario, a lower labor share means less revenue"
        in prose
    )
    for name in WINDFALL_ORDER:
        for gdp_point in ("low", "mid", "high"):
            low, mid, high = (
                revenue(cell_row(data, name, gdp_point, share))
                for share in ("low", "mid", "high")
            )
            assert low < mid < high, (name, gdp_point)


def test_few_winners_moves_capital_up_and_pay_down(data, prose):
    assert "Few Winners lowers it by 9 points" in prose
    assert "Capital income grows by over a third while labor income falls" in prose
    row = centre_row(data, "Few Winners")
    scenario = _scenario(row)
    assert (
        scenario["baseline_labor_share"] - scenario["target_labor_share"]
    ) * 100 == (pytest.approx(9.0))
    assert scenario["capital_growth"] > 1 / 3
    assert scenario["labor_growth"] < 0
    assert row["fed_income_tax_change_b"] > 0
    assert row["payroll_change_b"] < 0


def test_open_competition_raises_revenue_most(data, prose):
    assert "Open Competition lowers it by 3.5 points" in prose
    assert "nearly four times as much as under the study's Rapid scenario" in prose
    row = centre_row(data, "Open Competition")
    scenario = _scenario(row)
    assert (
        scenario["baseline_labor_share"] - scenario["target_labor_share"]
    ) * 100 == (pytest.approx(3.5))
    assert scenario["labor_growth"] > 0
    assert scenario["capital_growth"] > 0
    assert revenue(row) == max(revenue(centre_row(data, n)) for n in WINDFALL_ORDER)
    assert 3.5 < revenue(row) / revenue(study_row(data, "Rapid")) < 4


def test_net_gini_and_poverty_directions_at_the_centres(data, prose):
    assert (
        "The net Gini rises in all three, most under Few Winners, by more than twice"
        in prose
    )
    gini = {n: _net_gini(centre_row(data, n), data) for n in WINDFALL_ORDER}
    assert min(gini.values()) > 0
    assert max(gini, key=gini.get) == "Few Winners"
    assert gini["Few Winners"] > 2 * _net_gini(study_row(data, "Rapid"), data)
    assert (
        "poverty rate rises under Slow Uptake and Few Winners and falls under Open "
        "Competition" in prose
    )
    assert _poverty(centre_row(data, "Slow Uptake"), data) > 0
    assert _poverty(centre_row(data, "Few Winners"), data) > 0
    assert _poverty(centre_row(data, "Open Competition"), data) < 0


def test_few_winners_top_decile_grows_several_times_as_fast(data, prose):
    assert (
        "grows several times as fast, in percentage terms, as the bottom two" in prose
    )
    impacts = [
        d["pct_change"]
        for d in centre_row(data, "Few Winners")["household"]["decile_impacts"]
    ]
    assert min(impacts[:2]) > 0
    assert impacts[9] > 3 * max(impacts[:2])


def test_which_scenarios_change_sign_across_their_cells(data, prose):
    assert (
        "Revenue changes sign across the cells of Slow Uptake and of Few Winners; "
        "only Open Competition raises revenue in every cell. Poverty changes sign "
        "across the cells of all three." in prose
    )
    for name in WINDFALL_ORDER:
        cells = grid_rows(data, name)
        revenues = [revenue(r) for r in cells]
        poverty = [_poverty(r, data) for r in cells]
        if name == "Open Competition":
            assert min(revenues) > 0
        else:
            assert min(revenues) < 0 < max(revenues)
        assert min(poverty) < 0 < max(poverty), name


def test_which_sensitivities_reverse_which_directions(data, prose):
    assert "Two assumptions can reverse a centre's direction." in prose
    assert (
        "reverses none of the four headline directions (revenue, poverty, the "
        "net Gini and the net Gini with health coverage)" in prose
    )
    found = {
        label: {name: set(measures) for name, measures in entries}
        for label, entries in reversals(data).items()
    }
    assert found["putting the rate straight into the formula"] == {}
    assert found["leaving pension and IRA distributions out"] == {
        "Few Winners": {"revenue"}
    }
    assert {"poverty", "net Gini"} <= found["the compressive wage spread"][
        "Few Winners"
    ]
    assert "net Gini" in found["the compressive wage spread"]["Open Competition"]
    assert "poverty" in found["the expansive wage spread"]["Open Competition"]


def test_capital_scope_cuts_about_two_fifths_and_hurts_most_deciles(data, prose):
    assert "the new capital income shrinks by about two-fifths" in prose
    assert "about two-fifths less new capital income than the centre" in prose
    for name in WINDFALL_ORDER:
        cut = 1 - new_capital_income(
            family_row(data, "capital_scope", name)
        ) / new_capital_income(centre_row(data, name))
        assert 0.35 < cut < 0.45, name
    assert (
        "revenue falls instead, and most deciles below the top lose net income" in prose
    )
    scope = family_row(data, "capital_scope", "Few Winners")
    assert revenue(scope) < 0
    below_top = [d["pct_change"] for d in scope["household"]["decile_impacts"][:9]]
    assert sum(1 for d in below_top if d is not None and d < 0) > len(below_top) / 2


def test_few_winners_capital_growth_is_about_twice_rapids(data, prose):
    assert "Few Winners' `g_K` is about twice Rapid's" in prose
    ratio = (
        _scenario(centre_row(data, "Few Winners"))["capital_growth"]
        / study_row(data, "Rapid")["scenario"]["capital_growth"]
    )
    assert 1.8 < ratio < 2.2


def test_wage_spreads_move_poverty_and_the_net_gini_as_stated(data, prose):
    assert "With the study's compressive wage spread both fall" in prose
    assert "with its expansive spread both rise by more than twice as much" in prose
    centre = centre_row(data, "Few Winners")
    compressive = _spread(data, "Few Winners", "compressive")
    expansive = _spread(data, "Few Winners", "expansive")
    for measure in (_poverty, _net_gini):
        assert measure(centre, data) > 0
        assert measure(compressive, data) < 0
        assert measure(expansive, data) > 2 * measure(centre, data)
    assert "the compressive spread turns the rise in the net Gini into a fall" in prose
    assert "the expansive spread turns the fall in poverty into a rise" in prose
    centre = centre_row(data, "Open Competition")
    assert (
        _net_gini(centre, data)
        > 0
        > _net_gini(_spread(data, "Open Competition", "compressive"), data)
    )
    assert (
        _poverty(centre, data)
        < 0
        < _poverty(_spread(data, "Open Competition", "expansive"), data)
    )


def test_plug_in_moves_revenue_more_than_either_assumption(data, prose):
    assert (
        "moves Few Winners' and Open Competition's revenue further than either "
        "assumption" in prose
    )
    for name in ("Few Winners", "Open Competition"):
        centre = revenue(centre_row(data, name))
        plug_in = abs(revenue(family_row(data, "plug_in", name)) - centre)
        others = [
            family_row(data, "capital_scope", name),
            _spread(data, name, "compressive"),
            _spread(data, name, "expansive"),
        ]
        assert all(plug_in > abs(revenue(row) - centre) for row in others), name


def test_slow_uptake_can_fall_below_cbo_and_cuts_the_share_more(data, prose):
    assert (
        "Slow Uptake can fall below CBO's path and cuts the labor share more" in prose
    )
    assert (
        "Its labor share falls 1 to 3 points, against 0.5 points in the study's Slow "
        "and 1.7 in Moderate." in prose
    )
    assert _scenario(cell_row(data, "Slow Uptake", "low", "mid"))["gdp_growth"] < 0
    falls = {
        round(
            (_scenario(r)["baseline_labor_share"] - _scenario(r)["target_labor_share"])
            * 100,
            1,
        )
        for r in grid_rows(data, "Slow Uptake")
    }
    assert (min(falls), max(falls)) == (1.0, 3.0)
    for name, fall in (("Slow", 0.5), ("Moderate", 1.7)):
        scenario = study_row(data, name)["scenario"]
        assert (
            round(
                (scenario["baseline_labor_share"] - scenario["target_labor_share"])
                * 100,
                1,
            )
            == fall
        )


def test_unemployment_rises_most_in_few_winners(data, prose):
    assert "Windfall's higher unemployment, 8–10% in 2030 under Few Winners" in prose
    assert (
        "Windfall's unemployment rate exceeds its October 2026 level of 4.1% "
        "at the centre of all three scenarios, most in Few Winners" in prose
    )
    assert "leaves both the direction and amount" in prose
    windfall = data["metadata"]["windfall"]
    centres = {
        name: sum(inputs["unemployment_rate"]) / 2
        for name, inputs in windfall["scenarios"].items()
    }
    assert min(centres.values()) > windfall["latest"]["unemployment_rate"]
    assert max(centres, key=centres.get) == "Few Winners"
    assert windfall["scenarios"]["Few Winners"]["unemployment_rate"] == [0.08, 0.10]
    assert windfall["latest"]["unemployment_rate"] == pytest.approx(0.041)


def test_pay_directions_in_the_relative_line_inference(data, prose):
    assert "where pay rises, as in Open Competition" in prose
    assert "in Slow Uptake, where pay falls and capital income grows little" in prose
    assert "in Few Winners, where pay falls while capital income grows" in prose
    assert _scenario(centre_row(data, "Open Competition"))["labor_growth"] > 0
    slow = _scenario(centre_row(data, "Slow Uptake"))
    assert slow["labor_growth"] < 0
    assert (
        slow["capital_growth"] < study_row(data, "Rapid")["scenario"]["capital_growth"]
    )
    few = _scenario(centre_row(data, "Few Winners"))
    assert few["labor_growth"] < 0 < few["capital_growth"]


def test_public_finance_comparison_directions(data, prose):
    assert (
        "revenue falls under Slow Uptake; under Few Winners, Social Security and "
        "Medicare tax falls while transfers and health coverage spending rise; under "
        "Open Competition, transfers and health coverage spending fall rather than "
        "rise." in prose
    )
    assert revenue(centre_row(data, "Slow Uptake")) < 0
    few = centre_row(data, "Few Winners")
    assert few["payroll_change_b"] < 0
    assert transfers(few) > 0
    assert health_spending(few) > 0
    open_competition = centre_row(data, "Open Competition")
    assert transfers(open_competition) < 0
    assert health_spending(open_competition) < 0


def test_top_1_share_baseline_figure(data, prose):
    share = pct(data["baseline"]["market_top_1_share"], 2)
    assert share == "11.95%"
    assert f"({share} in the 2030 baseline)" in prose


def test_city_taxes_and_the_flat_tax_never_change(data, prose):
    assert "In these runs the city taxes and the flat tax show zero aggregate change" in prose
    for row in data["rows"]:
        delta = row["fiscal_delta_b"]
        assert delta["flat_tax_change"] == 0
        assert delta["local_income_tax_before_refundable_credits_change"] == 0


def test_prose_labor_share_and_employment_reference_figures(prose):
    """Guard the prose figures not emitted by the generated tables."""
    windfall_2025_labor_share = 0.546
    latest_share = WINDFALL_LATEST["labor_share"]
    gap_pp = round((windfall_2025_labor_share - latest_share) * 100, 1)
    assert gap_pp == 1.6
    assert (
        f"Windfall's own series averaged {windfall_2025_labor_share * 100:.1f}% "
        f"over 2025 and fell to {latest_share * 100:.1f}%" in prose
    )
    assert f"by {gap_pp:.1f} points more, which we infer from the sampled grid" in prose
    assert f"add about {gap_pp:.1f} points to every fall" in prose

    relative_pct = round((BASELINE_LABOR_SHARE / latest_share - 1) * 100)
    assert relative_pct == 5
    assert (
        f"({BASELINE_LABOR_SHARE * 100:.1f} / {latest_share * 100:.1f}) would "
        f"make each fall about {relative_pct}% larger" in prose
    )

    assert (
        "share of adults aged 25–54 with a job falls from 80.7% to 75–77% in "
        "Few Winners" in prose
    )
