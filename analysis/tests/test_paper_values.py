"""The paper's generated values say what its text says they do.

Most tests cover the mechanism sweep, whose net revenue the paper reads under
its own definition.

The paper's methodology section defines net government revenue as taxes less
refundable credits and benefit outlays. Sweeps that count health coverage and
TANF move that measure to ``total_rev_change_published_definition_b``, so
regenerating the paper from such a sweep keeps the paper's definition until the
paper itself changes it.
"""

import importlib
import json
import math
import os
import re
import sys
from unittest import mock

import pytest

from analysis.compare_sweep_vintages import revenue
from analysis.emit_paper_values import (
    OUT,
    PAPER,
    ROOT,
    sweep_federal_income_tax,
    sweep_net_revenue,
    sweep_table,
)

#: A sweep row from before the site counted health coverage and TANF.
OLD_ROW = {"shift_pct": 10, "total_rev_change_b": -880.0, "revenue_change_b": -880.0}
#: A sweep row that counts them.
NEW_ROW = {
    "shift_pct": 10,
    "total_rev_change_b": -1_250.0,
    "revenue_change_b": -1_250.0,
    "total_rev_change_excluding_health_b": -868.0,
    "total_rev_change_published_definition_b": -870.0,
}


@pytest.fixture(scope="module")
def sweep_rows():
    with open(os.path.join(ROOT, "src", "data", "shiftSweepData.json")) as fh:
        rows = json.load(fh)["scenarios"]
    rows = {row["shift_pct"]: row for row in rows}
    assert sorted(rows) == list(range(0, 101, 10))
    return rows


def test_sweep_net_revenue_keeps_the_papers_definition():
    assert sweep_net_revenue(OLD_ROW) == -880.0
    assert sweep_net_revenue(NEW_ROW) == -870.0


def test_the_sweep_table_prints_the_papers_definition():
    for row, revenue_cell in ((OLD_ROW, "-880"), (NEW_ROW, "-870")):
        sw = {
            pct: {
                **row,
                "shift_pct": pct,
                "income_tax_change_b": 12.0,
                "spm_poverty_rate": 0.125,
                "net_gini": 0.4321,
            }
            for pct in range(0, 101, 10)
        }
        table = sweep_table(sw)
        assert table[0] == r"\newcommand{\tabSweep}{%"
        assert f"10\\% & {revenue_cell} & +12 & 12.5\\% & 0.432 \\\\" in table
        # The redefined total, which counts health coverage, stays out.
        assert not any("-1250" in line for line in table)


def test_sweep_federal_income_tax_adds_dependents_own_tax():
    assert sweep_federal_income_tax({"income_tax_change_b": 12.0}) == 12.0
    row = {"income_tax_change_b": 12.0, "dependent_income_tax_change_b": 3.0}
    assert sweep_federal_income_tax(row) == 15.0


def test_the_sweeps_income_tax_column_sums_its_parts_and_dependents_tax(sweep_rows):
    table = "\n".join(sweep_table(sweep_rows))
    for pct, row in sweep_rows.items():
        before_credits = math.fsum(
            [
                row["fed_main_rates_change_b"],
                row["fed_capital_gains_tax_change_b"],
                row["fed_amt_change_b"],
                row["fed_niit_change_b"],
                row["fed_other_income_tax_items_change_b"],
                -row["fed_nonrefundable_credits_change_b"],
            ]
        )
        # The model stores amounts in single precision, so the sums differ by up
        # to about $16,000. The tolerance is $100,000.
        assert before_credits == pytest.approx(
            row["fed_income_tax_before_refundable_credits_change_b"], abs=1e-4
        )
        printed = before_credits + row["dependent_income_tax_change_b"]
        assert f"\n{pct}\\% & {sweep_net_revenue(row):+.0f} & {printed:+.0f} & " in table
    # Dependents' own tax moves the last cell, so the check above covers it.
    assert "& +1238 &" in table and "& +1226 &" not in table


def test_the_sweeps_income_tax_parts_follow_the_pattern_the_paper_states(sweep_rows):
    def steps(field):
        levels = [sweep_rows[pct][field] for pct in range(0, 101, 10)]
        return [after - before for before, after in zip(levels, levels[1:])]

    # Tax at ordinary rates falls by less at each step, then rises at the last.
    ordinary = steps("fed_main_rates_change_b")
    assert ordinary == sorted(ordinary)
    assert all(step < 0 for step in ordinary[:-1]) and ordinary[-1] > 0
    # Capital gains tax and the net investment income tax add about the same
    # amount at each step: within 5% of the first.
    gains = steps("fed_capital_gains_tax_change_b")
    niit = steps("fed_niit_change_b")
    assert gains == pytest.approx([gains[0]] * 10, rel=0.05)
    assert niit == pytest.approx([niit[0]] * 10, rel=0.05)
    # At the first step the ordinary-rate fall and the gains tax rise nearly
    # cancel, and the net investment income tax is most of the rise. Each later
    # step adds more income tax than the one before.
    levels = [sweep_federal_income_tax(sweep_rows[pct]) for pct in range(0, 101, 10)]
    total = [after - before for before, after in zip(levels, levels[1:])]
    assert abs(ordinary[0] + gains[0]) < 0.01 * gains[0]
    assert 0.5 * total[0] < niit[0] < total[0]
    assert 0 < total[0] and total == sorted(total)


def test_the_first_steps_macros_come_from_the_ten_percent_row(sweep_rows):
    with open(os.path.join(PAPER, "values_generated.tex")) as fh:
        values = dict(re.findall(r"\\newcommand\{\\gen(\w+)\}\{(.*)\}", fh.read()))
    ten = sweep_rows[10]
    for macro, amount in (
        ("SweepTenIIT", sweep_federal_income_tax(ten)),
        ("SweepTenOrdinaryRate", ten["fed_main_rates_change_b"]),
        ("SweepTenGainsRate", ten["fed_capital_gains_tax_change_b"]),
        ("SweepTenNiit", ten["fed_niit_change_b"]),
    ):
        assert values[macro] == f"{amount:+.0f}", macro


def test_figures_draw_the_combined_income_tax_and_carry_no_date(
    tmp_path, monkeypatch, sweep_rows
):
    # A stand-in for matplotlib, which CI doesn't install, records the calls.
    pytest.importorskip("openpyxl")
    pyplot = mock.MagicMock()
    figures = []

    def subplots(*args, **kwargs):
        figures.append((mock.MagicMock(), mock.MagicMock()))
        return figures[-1]

    pyplot.subplots.side_effect = subplots
    monkeypatch.setitem(sys.modules, "matplotlib", mock.MagicMock(pyplot=pyplot))
    monkeypatch.setitem(sys.modules, "matplotlib.pyplot", pyplot)
    monkeypatch.delitem(sys.modules, "analysis.paper_figures", raising=False)
    paper_figures = importlib.import_module("analysis.paper_figures")
    monkeypatch.delitem(sys.modules, "analysis.paper_figures")
    monkeypatch.setattr(paper_figures, "FIG", str(tmp_path))
    paper_figures.main()

    lines = {
        call.kwargs.get("label"): call.args[1]
        for call in figures[0][1].plot.call_args_list
    }
    assert lines["Federal income tax"] == [
        sweep_federal_income_tax(sweep_rows[pct]) for pct in range(0, 101, 10)
    ]
    # paper_inputs.py hashes the figures, so a redraw of the same data must
    # give the same bytes. Matplotlib stamps the time unless told not to.
    assert len(figures) == 6
    for fig, _ in figures:
        assert fig.savefig.call_args.kwargs["metadata"] == {"CreationDate": None}


def test_labor_income_lands_within_three_parts_per_billion_of_its_target():
    with open(os.path.join(OUT, "ai_scenarios.json")) as fh:
        doc = json.load(fh)
    baseline = doc["baseline"]["context"]["positive_labor_income_t"] * 1e12
    errors = [
        row["factor_shares"]["positive_labor_income"]
        / (baseline * (1 + row["scenario"]["labor_growth"]))
        - 1
        for row in doc["scenarios"]
    ]
    assert len(errors) == 12
    assert max(map(abs, errors)) < 3e-9
    with open(os.path.join(PAPER, "sections", "appendix.tex")) as fh:
        appendix = " ".join(fh.read().split())
    assert (
        "In every scenario, total labor income lands within three parts per billion"
        " of its target."
    ) in appendix


def test_main_writes_the_table_sweep_table_builds(tmp_path, monkeypatch):
    # main() reads the replication workbook through openpyxl. CI installs it;
    # the skip covers local runs without it.
    pytest.importorskip("openpyxl")
    from analysis import emit_paper_values as emit

    monkeypatch.setattr(emit, "PAPER", str(tmp_path))
    emit.main()
    with open(os.path.join(emit.ROOT, "src", "data", "shiftSweepData.json")) as fh:
        sweep = json.load(fh)
    sw = {row["shift_pct"]: row for row in sweep["scenarios"]}
    tables = (tmp_path / "tables_generated.tex").read_text()
    assert "\n".join(sweep_table(sw)) in tables


def test_vintage_comparison_reads_the_same_measure():
    for row in (OLD_ROW, NEW_ROW):
        assert revenue(row) == sweep_net_revenue(row)


def test_realization_breakeven_is_optional():
    from analysis.emit_paper_values import realization_breakeven

    assert realization_breakeven([(0, -60), (0.25, 5), (1, 205)]) == pytest.approx(
        0.25 * 60 / 65
    )
    assert realization_breakeven([(0, 26), (0.25, 87), (1, 272)]) is None
    assert realization_breakeven([(0, 0), (1, 10)]) == 0
