"""Tests for the mapping from Windfall's 2030 scenarios to the study's inputs.

No PolicyEngine dependency: this is the arithmetic between Windfall's
published ranges and the two `AIScenario` inputs.
"""

import importlib
import math
import os
import sys
import types

import pytest
from hypothesis import given
from hypothesis import strategies as st

from analysis.ai_scenarios import (
    BASELINE_LABOR_SHARE,
    CAPITAL_INCOME_VARS,
    CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    CBO_CUMULATIVE_GROWTH_FACTOR,
    SCENARIO_INPUTS,
    default_scenario_grid,
)
from analysis.windfall_scenarios import (
    CAPITAL_SCOPES,
    CBO_GROWTH_2026,
    CBO_GROWTH_2026_2030,
    POINTS,
    WINDFALL_LATEST,
    WINDFALL_SCENARIOS,
    WindfallCell,
    capital_scope_cells,
    centre_cells,
    corner_cells,
    edge_cells,
    equivalent_annual_growth,
    excess_growth,
    labor_share_change,
    mapped_labor_share,
    range_point,
    windfall_cells,
    windfall_total_growth,
)

GROWTH = st.floats(min_value=-0.05, max_value=0.15, allow_nan=False)
SHARE = st.floats(min_value=0.30, max_value=0.60, allow_nan=False)


@pytest.mark.parametrize("name", list(WINDFALL_SCENARIOS))
def test_four_year_compounding_reproduces_windfalls_printed_totals(name):
    """Windfall prints both rows; compounding four years links them."""
    inputs = WINDFALL_SCENARIOS[name]
    for annual, total in zip(inputs["gdp_growth_annual"], inputs["gdp_growth_total"]):
        assert round(windfall_total_growth(annual), 2) == pytest.approx(total)


def test_five_year_plug_in_overshoots_windfalls_top_total():
    """The reason the mapping matches totals rather than plugging rates in."""
    top = WINDFALL_SCENARIOS["Few Winners"]["gdp_growth_annual"][1]
    assert (1 + top) ** 5 - 1 > 0.33
    assert windfall_total_growth(top) < 0.27


def test_cbos_2026_rate_splits_the_study_factor_along_cbos_path():
    """CBO: 2.2% in 2026, then about 1.8% a year, compounds to the study's G."""
    assert (1 + CBO_GROWTH_2026) * 1.018**4 == pytest.approx(
        CBO_CUMULATIVE_GROWTH_FACTOR, abs=1e-4
    )
    assert (1 + CBO_GROWTH_2026) * CBO_GROWTH_2026_2030 == pytest.approx(
        CBO_CUMULATIVE_GROWTH_FACTOR
    )


def test_cbo_four_year_factor_sits_between_cbos_quarterly_alignments():
    """CBO's quarterly path: Q4 2026-Q4 2030 1.0732, Q2 2026-Q2 2030 1.0744."""
    assert 1.0732 < CBO_GROWTH_2026_2030 < 1.0744


@given(GROWTH)
def test_windfall_total_mapping_is_four_years_over_cbo(rate):
    expected = (1 + rate) ** 4 / (CBO_CUMULATIVE_GROWTH_FACTOR / 1.022) - 1
    assert excess_growth(rate) == pytest.approx(expected, abs=1e-12)


@given(GROWTH, st.sampled_from(["windfall_total", "plug_in"]))
def test_equivalent_rate_round_trips_through_the_study_formula(rate, mapping):
    equivalent = equivalent_annual_growth(rate, mapping)
    via_study = (1 + equivalent) ** 5 / CBO_CUMULATIVE_GROWTH_FACTOR - 1
    assert via_study == pytest.approx(excess_growth(rate, mapping), abs=1e-12)


@given(GROWTH)
def test_plug_in_passes_the_rate_through(rate):
    assert equivalent_annual_growth(rate, "plug_in") == pytest.approx(rate, abs=1e-12)


@given(GROWTH, st.floats(min_value=1e-6, max_value=0.1))
def test_excess_growth_rises_with_windfall_growth(low, step):
    assert excess_growth(low) < excess_growth(low + step)


def test_at_cbos_pace_after_2026_there_is_no_excess_growth():
    cbo_rate = CBO_GROWTH_2026_2030 ** (1 / 4) - 1
    assert excess_growth(cbo_rate) == pytest.approx(0.0, abs=1e-12)


def test_slow_uptake_low_end_runs_below_cbos_path():
    low = WINDFALL_SCENARIOS["Slow Uptake"]["gdp_growth_annual"][0]
    assert excess_growth(low) < 0


@given(SHARE)
def test_labor_share_moves_by_windfalls_points(share):
    assert mapped_labor_share(share) - BASELINE_LABOR_SHARE == pytest.approx(
        share - WINDFALL_LATEST["labor_share"], abs=1e-12
    )


def test_latest_labor_share_maps_to_the_study_base():
    assert mapped_labor_share(WINDFALL_LATEST["labor_share"]) == pytest.approx(
        BASELINE_LABOR_SHARE
    )


def test_every_windfall_range_lowers_the_labor_share():
    for inputs in WINDFALL_SCENARIOS.values():
        for share in inputs["labor_share"]:
            assert labor_share_change(share) < 0


def test_few_winners_centre_inputs():
    cell = WindfallCell("Few Winners")
    assert cell.windfall_gdp_growth == pytest.approx(0.05)
    assert cell.windfall_labor_share == pytest.approx(0.44)
    scenario = cell.ai_scenario()
    assert scenario.target_labor_share == pytest.approx(0.465)
    assert scenario.gdp_growth == pytest.approx(1.05**4 / (1.0976 / 1.022) - 1)


@pytest.mark.parametrize("cell", windfall_cells(), ids=lambda cell: cell.key)
def test_cells_satisfy_the_factor_share_identities(cell):
    """theta1 (1 + g_Y) = theta0 (1 + g) for labor and for capital."""
    scenario = cell.ai_scenario()
    g_y = scenario.gdp_growth
    assert scenario.target_labor_share * (1 + g_y) == pytest.approx(
        scenario.baseline_labor_share * (1 + scenario.labor_growth)
    )
    assert scenario.target_capital_share * (1 + g_y) == pytest.approx(
        scenario.baseline_capital_share * (1 + scenario.capital_growth)
    )


@pytest.mark.parametrize("cell", windfall_cells(), ids=lambda cell: cell.key)
def test_cells_hit_their_mapped_growth(cell):
    scenario = cell.ai_scenario()
    assert scenario.gdp_growth == pytest.approx(
        excess_growth(cell.windfall_gdp_growth, cell.growth_mapping), abs=1e-12
    )


def test_capital_scope_cells_drop_only_retirement_distributions():
    assert CAPITAL_SCOPES["all"] == CAPITAL_INCOME_VARS
    dropped = set(CAPITAL_INCOME_VARS) - set(CAPITAL_INCOME_VARS_EXCL_RETIREMENT)
    assert dropped == {"taxable_pension_income", "taxable_ira_distributions"}
    for cell in capital_scope_cells():
        assert cell.capital_income_vars == CAPITAL_INCOME_VARS_EXCL_RETIREMENT
        centre = WindfallCell(cell.scenario)
        assert cell.ai_scenario().to_dict() | {"name": None, "label": None} == (
            centre.ai_scenario().to_dict() | {"name": None, "label": None}
        )


def test_latest_top_1_share_is_the_charts_unrounded_figure():
    assert WINDFALL_LATEST["top_1_share"] == pytest.approx(0.207)


def test_grid_covers_every_low_mid_high_pair_once():
    grid = centre_cells() + edge_cells() + corner_cells()
    pairs = {(c.scenario, c.gdp_point, c.share_point) for c in grid}
    assert len(grid) == len(pairs) == len(WINDFALL_SCENARIOS) * len(POINTS) ** 2


def test_unit_keys_are_unique():
    keys = [cell.key for cell in windfall_cells()]
    assert len(keys) == len(set(keys))


def test_range_points():
    assert range_point((0.42, 0.46), "low") == 0.42
    assert range_point((0.42, 0.46), "high") == 0.46
    assert math.isclose(range_point((0.42, 0.46), "mid"), 0.44)
    with pytest.raises(ValueError):
        range_point((0.42, 0.46), "centre")


def test_the_sites_scenario_set_is_untouched():
    windfall_cells()
    assert list(SCENARIO_INPUTS) == ["Slow", "Moderate", "Rapid"]
    assert len(default_scenario_grid()) == 12


# ---------------------------------------------------------------------------
# Merge checks (pure helpers in the runner)
# ---------------------------------------------------------------------------


def _runner():
    """The runner, for its pure merge checks.

    CI installs no microdf, which the runner imports for its household
    measures; these checks never touch it, so a stand-in serves for the import.
    The stand-in and every module imported under it leave `sys.modules`
    straight after, so no later test sees a module built on it, and other
    tests' `importorskip("microdf")` still skip. In CI a missing import fails
    rather than skips, so these checks can't drop out unnoticed.
    """
    try:
        import microdf  # noqa: F401
    except ImportError:
        before = set(sys.modules)
        sys.modules["microdf"] = types.SimpleNamespace(MicroSeries=None)
        try:
            return importlib.import_module("analysis.compute_windfall_scenarios")
        except ImportError as error:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"runner needs {error}")
        finally:
            for name in set(sys.modules) - before:
                del sys.modules[name]
    return pytest.importorskip("analysis.compute_windfall_scenarios")


def _records(runner, residuals=None, stored=("employment_income_before_lsr",)):
    units = runner.run_units()
    records = {}
    for index, unit in enumerate(units):
        residual = 0.0 if residuals is None else residuals.get(index, 0.0)
        records[unit["key"]] = {
            "fiscal_delta_b": {"_chart_identity_residual": residual},
            "labor_stored_inputs_set": list(stored)
            if unit["method"] == "sweep"
            else [],
        }
    return units, records


def test_chart_identity_check_allows_float32_noise():
    """The site's sweep recorded residuals up to 1.1e-5 $B on this runtime."""
    runner = _runner()
    units, records = _records(runner, {0: 1.1e-5, 7: -7.6e-6, 20: 3.6e-6})
    assert runner.chart_identity_problems(records, units) == []


@pytest.mark.parametrize("position", [0, 1, 44])
def test_chart_identity_check_refuses_a_nan_or_a_real_gap(position):
    runner = _runner()
    for bad in (math.nan, 0.02, -0.02):
        units, records = _records(runner, {position: bad, 3: 2e-7})
        assert runner.chart_identity_problems(records, units) == [
            units[position]["key"]
        ]


def test_method_check_wants_one_nonempty_set_on_sweep_rows_only():
    runner = _runner()
    units, records = _records(runner)
    assert runner.method_check(records, units) == []
    _, empty = _records(runner, stored=())
    assert runner.method_check(empty, units)
    study = next(u["key"] for u in units if u["method"] == "study")
    records[study]["labor_stored_inputs_set"] = ["employment_income_before_lsr"]
    assert runner.method_check(records, units)
    _, mixed = _records(runner)
    sweep = [u["key"] for u in units if u["method"] == "sweep"]
    mixed[sweep[-1]]["labor_stored_inputs_set"] = ["self_employment_income_before_lsr"]
    assert runner.method_check(mixed, units)


def test_windfall_ranges_match_the_compare_page():
    """Every range, transcribed a second time from Windfall's key-indicators table.

    https://scenarios-2030.windfalltrust.org/scenariosreport5/compare, as of
    1 December 2026, in percent as the page prints them.
    """
    page = {
        "Slow Uptake": {
            "gdp_growth_annual": (1.5, 2.5),
            "gdp_growth_total": (6, 10),
            "labor_share": (50, 52),
            "unemployment_rate": (4, 5),
            "top_1_share": (21, 23),
            "median_real_wage_total": (1, 3),
        },
        "Few Winners": {
            "gdp_growth_annual": (4, 6),
            "gdp_growth_total": (17, 26),
            "labor_share": (42, 46),
            "unemployment_rate": (8, 10),
            "top_1_share": (25, 27),
            "median_real_wage_total": (-3, 1),
        },
        "Open Competition": {
            "gdp_growth_annual": (4, 6),
            "gdp_growth_total": (17, 26),
            "labor_share": (48, 51),
            "unemployment_rate": (5.5, 7.5),
            "top_1_share": (20, 22),
            "median_real_wage_total": (3, 8),
        },
    }
    assert set(WINDFALL_SCENARIOS) == set(page)
    for name, ranges in page.items():
        assert set(WINDFALL_SCENARIOS[name]) == set(ranges)
        for field, (low, high) in ranges.items():
            assert WINDFALL_SCENARIOS[name][field] == pytest.approx(
                (low / 100, high / 100), abs=1e-12
            )


def test_runner_tolerance_matches_the_report():
    from analysis.report_windfall_scenarios import CHART_IDENTITY_TOLERANCE_B

    assert _runner().CHART_IDENTITY_TOLERANCE_B == CHART_IDENTITY_TOLERANCE_B


def _stored_inputs(runner, unit):
    row = {
        "scenario": runner._jsonable(unit["scenario"].to_dict()),
        "capital_income_vars": list(CAPITAL_SCOPES[unit["capital_scope"]]),
        "method": unit["method"],
    }
    if unit["kind"] == "windfall":
        row["windfall"] = runner._jsonable(unit["cell"].to_dict())
    return row


def test_inputs_match_takes_each_units_own_inputs():
    runner = _runner()
    for unit in runner.run_units():
        assert runner.inputs_match(_stored_inputs(runner, unit), unit), unit["key"]


def test_inputs_match_refuses_any_changed_input():
    """A row run on other inputs never stands in for the unit at merge."""
    runner = _runner()
    units = runner.run_units()
    study = next(u for u in units if u["kind"] == "study" and u["method"] == "sweep")
    windfall = next(u for u in units if u["kind"] == "windfall")
    for unit in (study, windfall):
        row = _stored_inputs(runner, unit)
        scenario = dict(row["scenario"])
        scenario["annual_gdp_growth"] += 0.001
        changed = [
            {**row, "scenario": scenario},
            {**row, "capital_income_vars": row["capital_income_vars"][:-1]},
            {**row, "method": "study"},
            {k: v for k, v in row.items() if k != "method"},
        ]
        if unit["kind"] == "windfall":
            cell = dict(row["windfall"])
            cell["labor_share_change"] += 0.01
            changed.append({**row, "windfall": cell})
        for bad in changed:
            assert not runner.inputs_match(bad, unit), unit["key"]
    other = next(
        u for u in units if u["kind"] == "windfall" and u["key"] != windfall["key"]
    )
    assert not runner.inputs_match(_stored_inputs(runner, other), windfall)
