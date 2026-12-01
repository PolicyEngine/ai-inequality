"""The Windfall note's tables must match the committed run output.

Runs without PolicyEngine: it reads `analysis/outputs/windfall_scenarios.json`
and `analysis/WINDFALL_SCENARIOS.md` and regenerates every marked table.
"""

import json
import os

import pytest

from analysis.report_windfall_scenarios import (
    CHART_IDENTITY_TOLERANCE_B,
    NOTE_PATH,
    OUTPUT_PATH,
    TABLES,
    federal_net,
    load,
    note_blocks,
    other_net,
    render,
    revenue,
    state_net,
)
from analysis.windfall_scenarios import (
    CAPITAL_SCOPES,
    STUDY_CAPITAL_SCOPE_RERUN,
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
    """Only the reproduction reruns leave the stored labor inputs unshocked."""
    sweep_sets = set()
    for row in data["rows"]:
        if row["key"].startswith("study:") and not row["key"].endswith("-sweep"):
            assert row["method"] == "study"
            assert row["labor_stored_inputs_set"] == []
        else:
            assert row["method"] == "sweep"
            sweep_sets.add(tuple(row["labor_stored_inputs_set"]))
    assert len(sweep_sets) == 1
    assert sweep_sets.pop()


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
        # The health frame's accounting, as the site's income-shift sweep has it.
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


def test_reruns_and_baseline_reproduce_the_committed_run(data):
    checks = data["metadata"]["rerun_check"]
    assert set(checks) == {
        "study:Slow",
        "study:Moderate",
        "study:Rapid",
        f"study:{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement",
        "Baseline",
    }
    for check in checks.values():
        assert check["within_tolerance"]
        assert check["max_abs_gap"] <= 1e-6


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
    """The method table's "published" columns are the committed study's figures.

    `--merge` checks the reruns' revenue fields; this also checks the TANF and
    SNAP the table labels as published.
    """
    with open(os.path.join(os.path.dirname(OUTPUT_PATH), "ai_scenarios.json")) as f:
        committed = json.load(f)
    published = {
        row["scenario"]["name"]: row
        for row in committed["scenarios"]
        if row["scenario"]["inequality"] == "proportional"
        and not row["scenario"]["hold_shares_fixed"]
    }
    rows = {row["key"]: row for row in data["rows"]}
    for name in ("Slow", "Moderate", "Rapid"):
        rerun = rows[f"study:{name}"]
        for field in ("total_rev_change_b", "tanf_change_b", "snap_change_b"):
            assert rerun[field] == pytest.approx(published[name][field], abs=1e-6)


def test_state_rows_add_up_to_the_state_line(data):
    """Each state's row counts its TANF once and its health share, as the site's state line does."""
    for row in data["rows"]:
        states = row["state_deltas"]
        assert len(states) >= 50
        for state in states.values():
            assert {"tanf_change_b", "state_health_change_b"} <= set(state)
        total = sum(state["state_net_change_b"] for state in states.values())
        assert total == pytest.approx(state_net(row), abs=CHART_IDENTITY_TOLERANCE_B)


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
