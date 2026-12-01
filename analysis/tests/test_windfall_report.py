"""The Windfall note's tables must match the committed run output.

Runs without PolicyEngine: it reads `analysis/outputs/windfall_scenarios.json`
and `analysis/WINDFALL_SCENARIOS.md` and regenerates every marked table.
"""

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
from analysis.windfall_scenarios import WINDFALL_SCENARIOS, windfall_cells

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


def test_output_covers_every_unit(data):
    keys = {row["key"] for row in data["rows"]}
    expected = {f"windfall:{cell.key}" for cell in windfall_cells()}
    expected |= {f"study:{name}" for name in ("Slow", "Moderate", "Rapid")}
    assert keys == expected


def test_output_records_the_windfall_inputs_it_ran(data):
    assert data["metadata"]["windfall"]["scenarios"] == {
        name: {key: list(bounds) for key, bounds in inputs.items()}
        for name, inputs in WINDFALL_SCENARIOS.items()
    }


def test_reruns_reproduce_the_committed_run(data):
    for check in data["metadata"]["rerun_check"].values():
        assert check["within_tolerance"]


def test_revenue_lines_add_up(data):
    for row in data["rows"]:
        total = federal_net(row) + state_net(row) + other_net(row)
        assert total == pytest.approx(row["total_rev_change_b"], abs=1e-9)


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
