"""Tests for the mapping from Windfall's 2030 scenarios to the study's inputs.

No PolicyEngine dependency: this is the arithmetic between Windfall's
published ranges and the two `AIScenario` inputs, plus the runner's merge
checks and its guard on where the record-level household arrays may go.
"""

import copy
import importlib
import json
import math
import os
import stat
import sys
import types

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from analysis.ai_scenarios import (
    BASELINE_LABOR_SHARE,
    CAPITAL_INCOME_VARS,
    CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    JULY_CBO_GROWTH_FACTOR,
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
    study_scenarios,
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
    """The July study rounded the five-year CBO factor to four decimals."""
    assert round((1 + CBO_GROWTH_2026) * 1.018**4, 4) == JULY_CBO_GROWTH_FACTOR
    assert (1 + CBO_GROWTH_2026) * CBO_GROWTH_2026_2030 == pytest.approx(
        JULY_CBO_GROWTH_FACTOR, abs=1e-15
    )


def test_cbo_four_year_factor_sits_between_cbos_quarterly_alignments():
    """CBO's quarterly path: Q4 2026-Q4 2030 1.0732, Q2 2026-Q2 2030 1.0744."""
    assert 1.0732 < CBO_GROWTH_2026_2030 < 1.0744


@given(GROWTH)
def test_windfall_total_mapping_is_four_years_over_cbo(rate):
    expected = (1 + rate) ** 4 / (JULY_CBO_GROWTH_FACTOR / 1.022) - 1
    assert excess_growth(rate) == pytest.approx(expected, abs=1e-12)


@given(GROWTH, st.sampled_from(["windfall_total", "plug_in"]))
def test_equivalent_rate_round_trips_through_the_study_formula(rate, mapping):
    equivalent = equivalent_annual_growth(rate, mapping)
    via_study = (1 + equivalent) ** 5 / JULY_CBO_GROWTH_FACTOR - 1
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
    assert scenario.gdp_growth == pytest.approx(
        1.05**4 / (1.0976 / 1.022) - 1, abs=1e-12
    )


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


def test_windfall_keeps_july_inputs_when_the_main_study_changes(monkeypatch):
    study = study_scenarios()
    cells = windfall_cells()
    scenarios = [cell.ai_scenario() for cell in cells]
    assert {s.name: s.target_labor_share for s in study} == {
        "Slow": 0.550,
        "Moderate": 0.538,
        "Rapid": 0.513,
    }
    for cell, scenario in zip(cells, scenarios):
        assert scenario.target_labor_share == pytest.approx(
            0.555 + (cell.windfall_labor_share - 0.530)
        )
    assert all(s.cbo_growth_factor == 1.0976 for s in study + scenarios)

    for inputs in SCENARIO_INPUTS.values():
        monkeypatch.setitem(inputs, "annual_gdp_growth", 0.08)
        monkeypatch.setitem(inputs, "target_labor_share", 0.45)
    assert study_scenarios() == study
    assert [cell.ai_scenario() for cell in windfall_cells()] == scenarios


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


def _zero_fiscal_delta(residual=0.0):
    return {
        "fed_income_tax_before_refundable_credits_change": 0.0,
        "household_refundable_tax_credits_change": 0.0,
        "state_refundable_credits_change": 0.0,
        "employee_social_security_tax_change": 0.0,
        "employee_medicare_tax_change": 0.0,
        "self_employment_tax_change": 0.0,
        "employer_payroll_tax_change": 0.0,
        "household_benefits_change": 0.0,
        "state_benefits_change": 0.0,
        "tanf_change": 0.0,
        "federal_health_change": 0.0,
        "state_tax_before_refundable_credits_change": 0.0,
        "tanf_charge_change": 0.0,
        "state_health_change": 0.0,
        "taxes_outside_charts_change": 0.0,
        "total_change_with_health_tanf": residual,
        "_chart_identity_residual": residual,
    }


def _records(
    runner,
    residuals=None,
    stored=("employment_income_before_lsr", "self_employment_income_before_lsr"),
):
    units = runner.run_units()
    records = {}
    for index, unit in enumerate(units):
        residual = 0.0 if residuals is None else residuals.get(index, 0.0)
        records[unit["key"]] = {
            "fiscal_delta_b": _zero_fiscal_delta(residual),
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
    for bad in (math.nan, 0.007, -0.007, 0.02, -0.02):
        units, records = _records(runner, {position: bad, 3: 2e-7})
        assert runner.chart_identity_problems(records, units) == [
            units[position]["key"]
        ]


def test_chart_identity_check_recomputes_from_serialized_components():
    """Mutating a chart component while leaving _chart_identity_residual intact fails."""
    runner = _runner()
    units, records = _records(runner)
    target_key = units[10]["key"]
    records[target_key]["fiscal_delta_b"]["federal_health_change"] += 50.0
    assert runner.chart_identity_problems(records, units) == [target_key]


def test_method_check_wants_both_stored_inputs_on_sweep_rows_only():
    runner = _runner()
    units, records = _records(runner)
    assert runner.method_check(records, units) == []
    _, empty = _records(runner, stored=())
    assert runner.method_check(empty, units)
    _, omitted_se = _records(runner, stored=("employment_income_before_lsr",))
    assert runner.method_check(omitted_se, units)
    study = next(u["key"] for u in units if u["method"] == "study")
    records[study]["labor_stored_inputs_set"] = ["employment_income_before_lsr"]
    assert runner.method_check(records, units)
    _, mixed = _records(runner)
    sweep = [u["key"] for u in units if u["method"] == "sweep"]
    mixed[sweep[-1]]["labor_stored_inputs_set"] = ["self_employment_income_before_lsr"]
    assert runner.method_check(mixed, units)


@pytest.mark.parametrize("method", ["study", "sweep"])
def test_windfall_methods_record_only_the_stored_inputs_they_set(method):
    from analysis.tests.test_modeling_regressions import FakeSeries, FakeSimulation

    runner = _runner()
    unit = next(u for u in runner.run_units() if u["method"] == method)
    labor = ("employment_income", "self_employment_income")
    series = {var: FakeSeries([25_000, 50_000], [1, 2]) for var in labor}
    for var in labor:
        series[f"{var}_before_lsr"] = series[var]
    sim = FakeSimulation(series)
    sim.tax_benefit_system = types.SimpleNamespace(variables=dict.fromkeys(series))
    branch, diagnostics = runner._apply_unit_shock(sim, unit, 2030, ())
    expected = [f"{var}_before_lsr" for var in labor] if method == "sweep" else []
    assert diagnostics["labor_stored_inputs_set"] == expected
    assert set(branch.inputs) == set(labor) | set(expected)
    for var in labor:
        assert not np.array_equal(branch.inputs[var], series[var].values)
        if method == "sweep":
            np.testing.assert_array_equal(
                branch.inputs[f"{var}_before_lsr"], branch.inputs[var]
            )


@pytest.mark.parametrize("revision, suffix", [(None, ""), (1, "-sweep")])
def test_rerun_check_compares_the_committed_labor_method(revision, suffix):
    runner = _runner()
    committed = runner.committed_run()
    committed["metadata"].pop("shock_revision", None)
    if revision is not None:
        committed["metadata"]["shock_revision"] = revision
    references = runner._committed_reference_rows(committed)
    assert set(references) == {
        f"study:{name}{suffix}"
        for name in ("Slow", "Moderate", "Rapid", "Rapid-excl_retirement")
    }
    checks = runner.rerun_check(references, committed)
    assert all(check["within_tolerance"] for check in checks.values())
    key = f"study:Slow{suffix}"
    rows = {**references, key: {**references[key], "total_rev_change_b": math.nan}}
    assert not runner.rerun_check(rows, committed)[key]["within_tolerance"]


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


# ---------------------------------------------------------------------------
# Merge, end to end, on a checkpoint rebuilt from the committed output
#
# The output holds every checkpoint payload: each row is its unit's payload,
# and the baseline row plus its household summary is the baseline's. So the
# checkpoint can be rebuilt without PolicyEngine, and `merge` must write the
# committed output back from it, and refuse each kind of bad checkpoint.
# These tests write only under pytest's tmp_path.
# ---------------------------------------------------------------------------

#: Metadata `merge` adds on top of the baseline's own.
MERGE_METADATA = (
    "description",
    "windfall",
    "code_digest",
    "methods",
    "rerun_check",
    "committed_run",
)


def _committed_output(runner):
    if not os.path.exists(runner.OUTPUT_PATH):
        pytest.skip("windfall_scenarios.json not built")
    with open(runner.OUTPUT_PATH) as handle:
        return json.load(handle)


def _checkpoint_records(runner, output):
    """(key, payload) pairs that reproduce `output`, baseline first."""
    baseline_row = {k: v for k, v in output["baseline"].items() if k != "household"}
    metadata = {k: v for k, v in output["metadata"].items() if k not in MERGE_METADATA}
    baseline = {
        "code_digest": output["metadata"]["code_digest"],
        "household": output["baseline"]["household"],
        "metadata": metadata,
        "row": baseline_row,
    }
    return [(runner.BASELINE_KEY, baseline)] + [
        (row["key"], row) for row in output["rows"]
    ]


def _write_checkpoint(path, records, fingerprint, fingerprints=None):
    with open(path, "w") as handle:
        for key, payload in records:
            record = {
                "key": key,
                "payload": payload,
                "fingerprint": (fingerprints or {}).get(key, fingerprint),
            }
            handle.write(json.dumps(record, separators=(",", ":")) + "\n")


@pytest.fixture(scope="module")
def merge_inputs():
    runner = _runner()
    output = _committed_output(runner)
    fingerprint = runner.expected_runtime(runner.committed_run())["runtime_digest"]
    return runner, output, fingerprint


def _merge(merge_inputs, tmp_path, monkeypatch, change=None, fingerprints=None):
    runner, output, fingerprint = merge_inputs
    records = copy.deepcopy(_checkpoint_records(runner, output))
    if change is not None:
        records = change(dict(records)) or records
        if isinstance(records, dict):
            records = list(records.items())
    checkpoint = tmp_path / "checkpoint.jsonl"
    _write_checkpoint(checkpoint, records, fingerprint, fingerprints)
    monkeypatch.setattr(runner, "STAGE_CHECKPOINT", str(checkpoint))
    out = tmp_path / "out.json"
    return runner, out, lambda: runner.merge(str(out), runner.COMMITTED_RUN_PATH)


def test_merge_writes_the_committed_output_back(merge_inputs, tmp_path, monkeypatch):
    _, out, merge = _merge(merge_inputs, tmp_path, monkeypatch)
    merge()
    with open(out) as handle:
        assert json.load(handle) == merge_inputs[1]


def _set(key, *path, value):
    """A change that sets one field of one record's payload."""

    def change(records):
        target = records[key]
        for step in path[:-1]:
            target = target[step]
        target[path[-1]] = value(target[path[-1]]) if callable(value) else value
        return records

    return change


def _drop(key):
    def change(records):
        del records[key]
        return records

    return change


SLOW = "study:Slow"
CELL = "windfall:few_winners-gdp_mid-ls_mid"


def _set_checked_slow(field, value):
    def change(records):
        revised = _runner().committed_run()["metadata"].get("shock_revision", 0) >= 1
        return _set(SLOW + ("-sweep" if revised else ""), field, value=value)(records)

    return change


MERGE_REFUSALS = {
    "no baseline": (_drop("baseline"), "No baseline"),
    "missing unit": (_drop(CELL), "not run yet"),
    "other runtime's data": (
        _set("baseline", "metadata", "certified_data_artifact_sha256", value="0" * 64),
        "Runtime does not match",
    ),
    "two code versions": (
        _set(CELL, "code_digest", value="0" * 64),
        "more than one code",
    ),
    "stale inputs": (
        _set(CELL, "scenario", "annual_gdp_growth", value=lambda v: v + 0.001),
        "no longer gives",
    ),
    "rerun gap": (
        _set_checked_slow("total_rev_change_b", value=lambda v: v + 2e-6),
        "do not reproduce",
    ),
    "rerun NaN": (_set_checked_slow("net_gini", value=math.nan), "do not reproduce"),
    "baseline gap": (
        _set("baseline", "row", "spm_poverty_rate", value=lambda v: v + 1e-5),
        "do not reproduce",
    ),
    "study row with stored inputs": (
        _set(SLOW, "labor_stored_inputs_set", value=["employment_income_before_lsr"]),
        "method check",
    ),
    "chart residual": (
        _set(CELL, "fiscal_delta_b", "_chart_identity_residual", value=0.02),
        "miss the health-inclusive total",
    ),
    "mutated chart component with intact residual": (
        _set(CELL, "fiscal_delta_b", "federal_health_change", value=lambda v: v + 50.0),
        "miss the health-inclusive total",
    ),
    "uniformly omitted stored self-employment input": (
        lambda records: {
            k: (
                {**v, "labor_stored_inputs_set": ["employment_income_before_lsr"]}
                if k != "baseline" and v.get("method") == "sweep"
                else v
            )
            for k, v in records.items()
        },
        "method check",
    ),
}


@pytest.mark.parametrize("case", list(MERGE_REFUSALS))
def test_merge_refuses_a_bad_checkpoint(case, merge_inputs, tmp_path, monkeypatch):
    change, message = MERGE_REFUSALS[case]
    _, out, merge = _merge(merge_inputs, tmp_path, monkeypatch, change)
    with pytest.raises(SystemExit, match=message):
        merge()
    assert not out.exists()


def test_merge_skips_a_row_another_runtime_wrote(merge_inputs, tmp_path, monkeypatch):
    _, out, merge = _merge(
        merge_inputs, tmp_path, monkeypatch, fingerprints={CELL: "another-runtime"}
    )
    with (
        pytest.warns(UserWarning, match="another runtime"),
        pytest.raises(SystemExit, match="not run yet"),
    ):
        merge()
    assert not out.exists()


def test_gap_summary_fails_a_nan():
    summary = _runner()._gap_summary({"a": math.nan, "b": 0.0})
    assert not summary["within_tolerance"]
    assert math.isnan(summary["max_abs_gap"])


# ---------------------------------------------------------------------------
# The record-level household arrays stay outside every git checkout
# ---------------------------------------------------------------------------


@pytest.fixture
def outside(tmp_path):
    runner = _runner()
    if runner._inside_a_git_tree(str(tmp_path / "probe")):
        pytest.skip("pytest's tmp_path sits inside a git checkout here")
    return runner, tmp_path


def test_outside_repo_refuses_a_path_in_this_checkout(outside):
    runner, _ = outside
    with pytest.raises(SystemExit, match="inside a git checkout"):
        runner._outside_repo(os.path.join(runner.REPO_ROOT, "households.npz"))


def test_outside_repo_refuses_any_other_checkout(outside):
    runner, tmp_path = outside
    (tmp_path / "other" / ".git").mkdir(parents=True)
    with pytest.raises(SystemExit, match="inside a git checkout"):
        runner._outside_repo(str(tmp_path / "other" / "deep" / "households.npz"))


def test_outside_repo_follows_a_symlink_into_the_checkout(outside):
    runner, tmp_path = outside
    link = tmp_path / "link"
    link.symlink_to(runner.REPO_ROOT, target_is_directory=True)
    with pytest.raises(SystemExit, match="inside a git checkout"):
        runner._outside_repo(str(link / "households.npz"))


def test_outside_repo_wants_an_npz(outside):
    runner, tmp_path = outside
    with pytest.raises(SystemExit, match="must end in .npz"):
        runner._outside_repo(str(tmp_path / "households.npy"))


def test_outside_repo_accepts_an_npz_outside_every_checkout(outside):
    runner, tmp_path = outside
    path = tmp_path / "households.npz"
    assert runner._outside_repo(str(path)) == os.path.realpath(path)


def test_load_households_checks_the_checksum_before_reading(outside):
    runner, tmp_path = outside
    path = tmp_path / "households.npz"
    path.write_bytes(b"not an npz")
    with pytest.raises(SystemExit, match="checksum"):
        runner.load_households(str(path), "0" * 64)


def test_save_households_writes_mode_0600_atomically(outside):
    """Record-level household archives must be mode 0600 even under umask 022."""
    runner, tmp_path = outside
    path = tmp_path / "sub" / "households.npz"

    class _WeightedArray:
        def __init__(self, values, weights):
            self._values = np.asarray(values, dtype=float)
            self.weights = np.asarray(weights, dtype=float)

        def __array__(self, dtype=None, copy=None):
            return np.asarray(self._values, dtype=dtype)

    base = {
        "household_id": np.array([1, 2], dtype=np.int64),
        "net": _WeightedArray([100.0, 200.0], [10.0, 20.0]),
        "net_with_health": np.array([120.0, 210.0]),
        "decile": np.array([1, 10]),
        "labor_earners": 30.0,
        "unemployment_compensation": 0.0,
        "person_id": np.array([11, 22], dtype=np.int64),
        "medicaid_denominator": np.array([1.0, 2.0]),
    }

    old_umask = os.umask(0o022)
    try:
        digest = runner.save_households(str(path), base)
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        assert digest == runner.file_sha256(str(path))
        assert [p.name for p in path.parent.iterdir()] == ["households.npz"]

        # Atomic replacement of an existing archive preserves mode 0600.
        base["labor_earners"] = 45.0
        digest2 = runner.save_households(str(path), base)
        assert digest2 != digest
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        assert [p.name for p in path.parent.iterdir()] == ["households.npz"]
        with np.load(path, allow_pickle=False) as loaded:
            assert float(loaded["labor_earners"]) == 45.0
    finally:
        os.umask(old_umask)


def test_load_households_hashes_and_loads_from_the_same_handle(outside, monkeypatch):
    """Swapping the path after checksum verification must not swap loaded arrays."""
    runner, tmp_path = outside
    path = tmp_path / "households.npz"

    class _WeightedArray:
        def __init__(self, values, weights):
            self._values = np.asarray(values, dtype=float)
            self.weights = np.asarray(weights, dtype=float)

        def __array__(self, dtype=None, copy=None):
            return np.asarray(self._values, dtype=dtype)

    def _make_base(earners):
        return {
            "household_id": np.array([1, 2], dtype=np.int64),
            "net": _WeightedArray([100.0, 200.0], [10.0, 20.0]),
            "net_with_health": np.array([120.0, 210.0]),
            "decile": np.array([1, 10]),
            "labor_earners": earners,
            "unemployment_compensation": 0.0,
            "person_id": np.array([11, 22], dtype=np.int64),
            "medicaid_denominator": np.array([1.0, 2.0]),
        }

    digest = runner.save_households(str(path), _make_base(30.0))
    replacement = tmp_path / "replacement.npz"
    runner.save_households(str(replacement), _make_base(999.0))

    real_stream_sha256 = runner._stream_sha256

    def _swap_after_hash(handle):
        hashed = real_stream_sha256(handle)
        os.replace(replacement, path)
        return hashed

    monkeypatch.setattr(runner, "_stream_sha256", _swap_after_hash)
    monkeypatch.setattr(runner, "MicroSeries", _WeightedArray)

    loaded = runner.load_households(str(path), digest)
    assert loaded["labor_earners"] == 30.0


@pytest.mark.parametrize("inequality", ["proportional", "compressive", "expansive"])
@pytest.mark.parametrize("scenario_name", ["Slow Uptake", "Few Winners", "Open Competition"])
def test_labor_shock_preserves_positive_earnings_mask_person_by_person(
    inequality, scenario_name
):
    """Positive wages/ordinary SE stay positive; zeros and SE losses stay fixed."""
    from analysis.ai_scenarios import apply_ai_scenario

    cell = WindfallCell(scenario_name, inequality=inequality)
    scenario = cell.ai_scenario()

    emp = np.array([50_000.0, 0.0, 40_000.0, 0.0, 0.0, 120_000.0])
    se = np.array([0.0, 30_000.0, -10_000.0, -5_000.0, 0.0, 25_000.0])
    weights = np.array([10.0, 10.0, 10.0, 10.0, 10.0, 10.0])

    class _Series:
        def __init__(self, vals):
            self._vals = np.asarray(vals, dtype=float)
            self.weights = weights

        def __array__(self, dtype=None, copy=None):
            return np.asarray(self._vals, dtype=dtype)

    class _FakeBranch:
        def __init__(self):
            self.inputs = {}

        def set_input(self, var, year, values):
            self.inputs[var] = np.asarray(values, dtype=float)

    class _FakeBaseline:
        def __init__(self):
            self.branch = _FakeBranch()
            self.data = {
                "employment_income": emp,
                "self_employment_income": se,
            }

        def get_branch(self, name):
            return self.branch

        def calculate(self, var, period=None):
            return _Series(self.data.get(var, np.zeros_like(emp)))

    baseline = _FakeBaseline()
    branch, _ = apply_ai_scenario(
        baseline, "test", scenario, year=2030, capital_income_vars=()
    )
    new_emp = branch.inputs["employment_income"]
    new_se = branch.inputs["self_employment_income"]

    before_mask = (np.clip(emp, 0, None) + np.clip(se, 0, None)) > 0
    after_mask = (np.clip(new_emp, 0, None) + np.clip(new_se, 0, None)) > 0
    assert np.array_equal(before_mask, after_mask)

    # Zero components stay zero; negative self-employment losses stay untouched.
    assert np.array_equal(new_emp[emp <= 0], emp[emp <= 0])
    assert np.array_equal(new_se[se <= 0], se[se <= 0])
    # Under proportional scaling, an earner with positive wages and a fixed SE
    # loss does not see combined net earnings move by exactly g_L.
    if inequality == "proportional":
        combined_before = emp[2] + se[2]
        combined_after = new_emp[2] + new_se[2]
        assert not math.isclose(
            combined_after / combined_before - 1, scenario.labor_growth, rel_tol=1e-3
        )
