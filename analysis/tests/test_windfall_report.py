"""The Windfall note's tables must match the committed run output.

Runs without PolicyEngine: it reads `analysis/outputs/windfall_scenarios.json`
and `analysis/WINDFALL_SCENARIOS.md` and regenerates every marked table.
"""

import json
import os

import pytest

from analysis.report_windfall_scenarios import (
    NOTE_PATH,
    OUTPUT_PATH,
    TABLES,
    federal_net,
    load,
    note_blocks,
    other_net,
    render,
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
    expected |= {f"study:{name}" for name in ("Slow", "Moderate", "Rapid")}
    expected.add(f"study:{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement")
    assert len(keys) == len(set(keys))
    assert set(keys) == expected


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
        assert "taxes_outside_charts_change" in row["fiscal_delta_b"]
        assert row["fiscal_delta_b"]["total_change"] == pytest.approx(
            row["total_rev_change_b"], abs=1e-9
        )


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
    for scenario in study_scenarios():
        row = rows[f"study:{scenario.name}"]
        assert row["scenario"] == _jsonable(scenario.to_dict())
        assert row["capital_income_vars"] == list(CAPITAL_SCOPES["all"])
    row = rows[f"study:{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement"]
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
    """Other taxes are carried from the run, so this is not true by definition."""
    for row in data["rows"]:
        total = federal_net(row) + state_net(row) + other_net(row)
        assert total == pytest.approx(row["total_rev_change_b"], abs=1e-6)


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
