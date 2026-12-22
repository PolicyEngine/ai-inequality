"""The memo's tables must be the committed run, to the digit they print.

``ai-scenarios-memo.md`` (published at /budget-lab through
``src/data/memoContent.js``) is written by hand, unlike the paper. Its tables
are checked here against ``analysis/outputs/ai_scenarios.json`` at the
precision each column prints, so a rerun that changes a cell fails CI until the
memo is updated. The memo's generated copy must also match its source.
"""

import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from analysis import reconcile_budget_lab as bridge
from analysis.ai_scenarios import (
    CBO_CUMULATIVE_GROWTH_FACTOR,
    CBO_GROWTH_2026,
    CBO_GROWTH_2027_ON,
    LABOR_INCOME_VARS,
    rescale_labor_income,
)

ROOT = Path(__file__).resolve().parents[2]
MEMO = ROOT / "ai-scenarios-memo.md"
MEMO_JS = ROOT / "src" / "data" / "memoContent.js"
RUN = ROOT / "analysis" / "outputs" / "ai_scenarios.json"
#: The run behind the memo's previous version, whose figures the revision note
#: quotes, and the July-inputs run on the current code.
EARLIER_RUN = ROOT / "analysis" / "outputs" / "ai_scenarios_buildp_corrected.json"
JULY_RUN = ROOT / "analysis" / "outputs" / "ai_scenarios_v1_0_0_inputs.json"
#: The two data builds the limits section compares.
BUILD_O_RUN = ROOT / "analysis" / "outputs" / "ai_scenarios_buildo.json"
BUILD_P_RUN = ROOT / "analysis" / "outputs" / "ai_scenarios_buildp_published.json"
#: Every scenario rerun with the SEP withdrawals scaled down (microcosm#2134).
SEP_TEST = ROOT / "analysis" / "outputs" / "sep_sensitivity.json"
DATA_TEST = ROOT / "analysis" / "outputs" / "data_sensitivity.json"
VALUES = ROOT / "paper" / "values_generated.tex"

HELD_BANNER = (
    "*Draft — HELD, not sent.*\n\n"
    "*PolicyEngine · prepared with the AV Tax Policy Roundtable of 30 July 2026 in mind*"
)
BYLINE = "*July 30, 2026 · Updated December 22, 2026 · Max Ghenis*"


def _num(text):
    """Parse '+$47B', '−0.14', '12.13%', '$118,287' and the like."""
    cleaned = (
        text.replace("−", "-").replace("$", "").replace(",", "").replace("B", "")
    )
    cleaned = cleaned.replace("%", "").strip()
    return float(cleaned)


def _table(section_heading_or_header):
    """Rows of the first markdown table whose header contains the text."""
    lines = MEMO.read_text().splitlines()
    for start, line in enumerate(lines):
        if line.startswith("|") and section_heading_or_header in line:
            rows = []
            for row in lines[start + 2 :]:
                if not row.startswith("|"):
                    break
                rows.append([cell.strip() for cell in row.strip("|").split("|")])
            return rows
    raise AssertionError(f"no table with header {section_heading_or_header!r}")


@pytest.fixture(scope="module")
def run():
    return json.loads(RUN.read_text())


def _grid_row(run, label):
    for row in run["scenarios"]:
        if row["scenario"]["label"] == label:
            return row
    raise KeyError(label)


def test_baseline_line(run):
    text = MEMO.read_text()
    match = re.search(
        r"In\s+the\s+baseline,\s+we\s+estimate\s+SPM\s+poverty\s+of\s+([\d.]+)%\s+and\s+a\s+"
        r"net\s+Gini\s+of\s+([\d.]+)\.",
        text,
    )
    assert match
    assert float(match.group(1)) == round(100 * run["baseline"]["spm_poverty_rate"], 2)
    assert float(match.group(2)) == round(run["baseline"]["net_gini"], 4)


def test_scenario_results_table(run):
    rows = _table("| Scenario | Revenue | Income tax |")
    assert [r[0] for r in rows] == [r["scenario"]["label"] for r in run["scenarios"]]
    base = run["baseline"]
    for cells in rows:
        label, revenue, income_tax, payroll, state, poverty, pp, gini = cells
        row = _grid_row(run, label)
        assert _num(revenue) == round(row["total_rev_change_b"]), label
        assert _num(income_tax) == round(row["fed_income_tax_change_b"]), label
        assert _num(payroll) == round(row["payroll_change_b"]), label
        assert _num(state) == round(row["state_tax_change_b"]), label
        assert _num(poverty) == round(100 * row["spm_poverty_rate"], 2), label
        assert _num(pp) == round(
            100 * (row["spm_poverty_rate"] - base["spm_poverty_rate"]), 2
        ), label
        assert _num(gini) == round(row["net_gini"], 4), label


def test_tilt_table(run):
    rows = _table("| Scenario | Shares fixed | As forecast | Share kept |")
    assert [r[0] for r in rows] == ["Slow", "Moderate", "Rapid"]
    for name, fixed, forecast, kept in rows:
        f = _grid_row(run, f"{name} / shares fixed")["total_rev_change_b"]
        p = _grid_row(run, f"{name} / proportional")["total_rev_change_b"]
        assert _num(fixed) == round(f), name
        assert _num(forecast) == round(p), name
        assert _num(kept) == round(100 * p / f), name


def test_realization_table(run):
    rows = _table("| Realized share | Revenue |")
    by_rate = {
        r["scenario"]["realization_rate"]: r["total_rev_change_b"]
        for r in run["sensitivities"]["realization"]
    }
    assert [_num(share.split("(")[0]) / 100 for share, _ in rows] == sorted(by_rate)
    for share, revenue in rows:
        rate = _num(share.split("(")[0]) / 100
        assert _num(revenue) == round(by_rate[rate]), share


def test_capital_scope_table(run):
    rows = _table("| Scenario | Full capital set | Excl. retirement |")
    scope = {
        r["scenario"]["name"]: r["total_rev_change_b"]
        for r in run["sensitivities"]["capital_scope_excluding_retirement"]
    }
    assert [r[0] for r in rows] == list(scope)
    for name, full, excluded, difference in rows:
        f = _grid_row(run, f"{name} / proportional")["total_rev_change_b"]
        assert _num(full) == round(f), name
        assert _num(excluded) == round(scope[name]), name
        assert _num(difference.split(",")[0]) == round(scope[name] - f), name


def test_crossover_table(run):
    rows = _table("| Rapid variant | λ | Crossover | Workers below it |")
    assert [r[0] for r in rows] == ["Compressive", "Expansive"]
    for variant, lam, crossover, below in rows:
        row = _grid_row(run, f"Rapid / {variant.lower()}")
        exponent = row["diagnostics"]["inequality_lambda"]
        assert float(lam) == round(exponent, 3)
        assert _num(crossover) == round(row["diagnostics"]["labor_crossover_income"])
        # Y1 / Y0 = (Y0 / crossover) ** (lambda - 1): above 1 below the
        # crossover exactly when lambda is below 1.
        assert below == ("gain" if exponent < 1 else "lose")


def test_site_copy_is_generated_from_the_memo():
    source = MEMO.read_text()
    assert HELD_BANNER in source
    expected = source.replace(HELD_BANNER, BYLINE)
    js = MEMO_JS.read_text()
    _, marker, payload = js.partition("export const memoMarkdown = ")
    assert marker
    assert json.loads(payload.rstrip().rstrip(";")) == expected


@pytest.fixture(scope="module")
def paper():
    text = VALUES.read_text()
    return dict(re.findall(r"\\newcommand\{\\gen(\w+)\}\{([^}]*)\}", text))


def _memo_has(pattern):
    """Groups of the one match in the memo, read with its line breaks as spaces."""
    text = re.sub(r"\s+", " ", MEMO.read_text())
    matches = list(re.finditer(pattern, text))
    assert len(matches) == 1, (len(matches), pattern)
    return matches[0].groups()


def _pnum(paper, name):
    return float(paper[name].replace(",", ""))


def _pov_pp(run, row):
    return 100 * (row["spm_poverty_rate"] - run["baseline"]["spm_poverty_rate"])


def test_headline_findings_match_the_paper(paper):
    """The three numbered findings: directions as well as amounts."""
    revenue, poverty = _memo_has(
        r"If Rapid growth raised labor and capital income equally, we estimate that "
        r"governments would collect \$(\d+)B more in 2030, net of benefits and "
        r"refundable credits, and poverty would fall ([\d.]+) percentage points"
    )
    assert float(revenue) == _pnum(paper, "RapidFixedRev")
    assert -float(poverty) == _pnum(paper, "RapidFixedPovPp")
    revenue, poverty, kept, poverty_kept = _memo_has(
        r"governments collect \$(\d+)B more and poverty falls ([\d.]+) points\. That "
        r"keeps (\d+)% of the revenue gain and (\d+)% of the poverty reduction"
    )
    assert float(revenue) == _pnum(paper, "RapidPropRev")
    assert -float(poverty) == _pnum(paper, "RapidPropPovPp")
    assert kept == paper["RapidShareKeptPct"]
    assert poverty_kept == paper["RapidPovGainKeptPct"]
    _memo_has(
        r"\*\*1\. The shift toward capital takes back about half of Rapid growth's "
        r"revenue gain and most of its poverty reduction\.\*\*"
    )
    assert 45 <= _pnum(paper, "RapidShareKeptPct") <= 55
    assert 0 < _pnum(paper, "RapidPovGainKeptPct") < 50

    _memo_has(
        r"\*\*2\. In Rapid, poverty falls if AI narrows the wage distribution and rises "
        r"if AI widens it\.\*\*"
    )
    assert _pnum(paper, "RapidCompPovPp") < 0 < _pnum(paper, "RapidExpPovPp")
    low, high, spread, fall, rise = _memo_has(
        r"revenue rises \$(\d+)B if wages compress and \$(\d+)B if they spread, a "
        r"(\d+)% difference\. Poverty falls ([\d.]+) points in the first case and "
        r"rises ([\d.]+) points in the second"
    )
    assert float(low) == _pnum(paper, "RapidCompRev")
    assert float(high) == _pnum(paper, "RapidExpRev")
    assert spread == paper["RapidRevRelMovePct"]
    assert -float(fall) == _pnum(paper, "RapidCompPovPp")
    assert float(rise) == _pnum(paper, "RapidExpPovPp")

    none, full, full_again, span, scenarios = _memo_has(
        r"\*\*3\. If households realized none of AI's new capital income and the spread "
        r"of wages held, governments would collect \$(\d+)B more in Rapid, not \$(\d+)B\.\*\* Our \$(\d+)B estimate "
        r"assumes that households realize new capital income at today's rate\. Lowering "
        r"that rate to zero cuts the estimate by about \$(\d+)B\. By comparison, "
        r"\$(\d+)B separates the Slow and Rapid estimates, which differ in both growth "
        r"and the shift toward capital"
    )
    assert float(none) == _pnum(paper, "RealZeroRev")
    assert float(full) == float(full_again) == _pnum(paper, "RealFullRev")
    assert span == paper["RealFullLessZeroB"]
    assert scenarios == paper["ScenarioSpanB"]
    # Slow and Rapid differ in growth and in the size of the shift.
    assert _pnum(paper, "InputSlowGrowthPct") < _pnum(paper, "InputRapidGrowthPct")
    assert _pnum(paper, "InputSlowLaborSharePct") > _pnum(
        paper, "InputRapidLaborSharePct"
    )


def test_opening_paragraph(paper):
    growth, revenue, baseline, poverty, wider, narrower = _memo_has(
        r"If AI speeds real GDP growth to ([\d.]+)% a year, the fastest of the three "
        r"scenarios we run, and shifts income toward capital as economists forecast, we "
        r"estimate that governments would collect \$(\d+)B more in 2030 than on the "
        r"Congressional Budget Office's \(CBO\) growth path of about ([\d.]+)% a year\. "
        r"That total counts household and payroll taxes net of benefits and refundable "
        r"credits, and leaves out corporate tax\. Poverty would fall ([\d.]+) percentage "
        r"points\. If AI also widens the spread of wages, poverty would instead rise "
        r"([\d.]+) points, and if AI narrows it, poverty would fall ([\d.]+) points\."
    )
    assert growth == paper["InputRapidGrowthPct"]
    assert float(growth) > _pnum(paper, "InputModGrowthPct")
    assert float(revenue) == _pnum(paper, "RapidPropRev")
    assert -float(poverty) == _pnum(paper, "RapidPropPovPp")
    assert float(wider) == _pnum(paper, "RapidExpPovPp")
    assert -float(narrower) == _pnum(paper, "RapidCompPovPp")
    average = CBO_CUMULATIVE_GROWTH_FACTOR ** (1 / 5) - 1
    assert float(baseline) == round(100 * average, 1)
    path = _memo_has(r"CBO's real GDP path of ([\d.]+)% in 2026 and ([\d.]+)% a year after")
    assert [float(p) / 100 for p in path] == pytest.approx(
        [CBO_GROWTH_2026, CBO_GROWTH_2027_ON]
    )


def _revision_figures(run, bridge_ours, bridge_theirs):
    """The revision table's rows, from one run."""

    def revenue(label):
        return round(_grid_row(run, label)["total_rev_change_b"])

    def poverty(label):
        return round(_pov_pp(run, _grid_row(run, label)), 2)

    prop = _grid_row(run, "Rapid / proportional")
    fixed = _grid_row(run, "Rapid / shares fixed")
    (none_realized,) = [
        r["total_rev_change_b"]
        for r in run["sensitivities"]["realization"]
        if r["scenario"]["realization_rate"] == 0
    ]
    (excluding_retirement,) = [
        r["total_rev_change_b"]
        for r in run["sensitivities"]["capital_scope_excluding_retirement"]
        if r["scenario"]["name"] == "Rapid"
    ]
    return {
        "Rapid / proportional: revenue": revenue("Rapid / proportional"),
        "Rapid / proportional: poverty, points": poverty("Rapid / proportional"),
        "Rapid: aggregate labor income": round(
            100 * prop["scenario"]["labor_growth"], 2
        ),
        "Rapid: share of shares-fixed revenue kept": round(
            100 * prop["total_rev_change_b"] / fixed["total_rev_change_b"]
        ),
        "Rapid / compressive: revenue": revenue("Rapid / compressive"),
        "Rapid / expansive: revenue": revenue("Rapid / expansive"),
        "Rapid / compressive: poverty, points": poverty("Rapid / compressive"),
        "Rapid / expansive: poverty, points": poverty("Rapid / expansive"),
        "Rapid, no new capital income realized: revenue": round(none_realized),
        "Rapid, excluding retirement income: revenue": round(excluding_retirement),
        "Moderate / proportional: revenue": revenue("Moderate / proportional"),
        "Rapid / expansive, Budget Lab accounting: ours": bridge_ours,
        "Rapid / expansive, Budget Lab accounting: theirs": bridge_theirs,
    }


def test_revision_table(run, paper):
    """Earlier figures are the ones the previous version printed; current ones
    are this run's."""
    earlier = json.loads(EARLIER_RUN.read_text())
    before = _revision_figures(
        earlier, _pnum(paper, "RevBridgeOursOld"), _pnum(paper, "RevBridgeTheirsOld")
    )
    after = _revision_figures(
        run, _pnum(paper, "BridgeOursTotal"), _pnum(paper, "BridgeTheirsTotal")
    )
    rows = _table("| Estimate | Earlier version | Now |")
    assert [r[0] for r in rows] == list(after)
    _memo_has(r"Rows that name no wage case keep the spread of wages unchanged\.")
    for doc in (earlier, run):
        kinds = doc["sensitivities"]
        for kind in ("realization", "capital_scope_excluding_retirement"):
            assert all(r["scenario"]["inequality_lambda"] == 1 for r in kinds[kind])
    for label, old, new in rows:
        assert _num(old) == before[label], label
        assert _num(new) == after[label], label

    spreads = _memo_has(
        r"the revenue gain with wider wages now exceeds the gain with compressed wages "
        r"by (\d+)%, down from (\d+)%"
    )
    for text, doc in zip(spreads, (run, earlier)):
        wide = _grid_row(doc, "Rapid / expansive")["total_rev_change_b"]
        narrow = _grid_row(doc, "Rapid / compressive")["total_rev_change_b"]
        assert float(text) == round(100 * (wide / narrow - 1))


def test_changed_conclusions(run, paper):
    """Each conclusion the revision note says changed did change."""
    earlier = json.loads(EARLIER_RUN.read_text())
    prop = "Rapid / proportional"
    _memo_has(
        r"Four conclusions changed, all for Rapid with the spread of wages unchanged:"
    )
    assert _pov_pp(earlier, _grid_row(earlier, prop)) > 0
    # A small reduction: under a quarter of a point, now as then.
    _memo_has(
        r"The shift toward capital now leaves a small poverty reduction in Rapid\. We "
        r"had reported a small increase\."
    )
    assert -0.25 < _pov_pp(run, _grid_row(run, prop)) < 0
    assert _pov_pp(earlier, _grid_row(earlier, prop)) < 0.25

    (reported,) = _memo_has(
        r"Rapid raises revenue at every realized share\. We had reported a loss below "
        r"a ([\d.]+)% share"
    )
    grid = sorted(
        (r["scenario"]["realization_rate"], r["total_rev_change_b"])
        for r in earlier["sensitivities"]["realization"]
    )
    (breakeven,) = [
        x0 - y0 * (x1 - x0) / (y1 - y0)
        for (x0, y0), (x1, y1) in zip(grid, grid[1:])
        if y0 < 0 <= y1
    ]
    assert float(reported) == round(100 * breakeven, 1)
    assert all(
        r["total_rev_change_b"] > 0 for r in run["sensitivities"]["realization"]
    )

    _memo_has(
        r"The realized share no longer moves revenue more than the choice between Slow "
        r"and Rapid\."
    )
    for doc, outweighs in ((earlier, True), (run, False)):
        rapid = _grid_row(doc, prop)["total_rev_change_b"]
        rows = doc["sensitivities"]["realization"]
        assert {(r["scenario"]["name"], r["scenario"]["inequality"]) for r in rows} == {
            ("Rapid", "proportional")
        }
        realized = [rapid] + [r["total_rev_change_b"] for r in rows]
        # Leaving retirement income out as well stays inside that range.
        cases = realized + [
            r["total_rev_change_b"]
            for r in doc["sensitivities"]["capital_scope_excluding_retirement"]
            if r["scenario"]["name"] == "Rapid"
        ]
        scenarios = rapid - _grid_row(doc, "Slow / proportional")["total_rev_change_b"]
        for tested in (realized, cases):
            assert (max(tested) - min(tested) > scenarios) is outweighs

    (cut,) = _memo_has(
        r"Excluding retirement income cuts the Rapid estimate by (\d+)%\. We had "
        r"reported half"
    )
    assert cut == paper["RapidScopeCutPct"]
    (old_scope,) = [
        r["total_rev_change_b"]
        for r in earlier["sensitivities"]["capital_scope_excluding_retirement"]
        if r["scenario"]["name"] == "Rapid"
    ]
    assert round(old_scope / _grid_row(earlier, prop)["total_rev_change_b"], 1) == 0.5


def test_revision_note_sizes_the_stored_input_fix():
    """On the July inputs, the previous code and this one differ only by it."""
    revenue, poverty = _memo_has(
        r"that fix alone moves revenue by up to \$([\d.]+)B and poverty changes by up "
        r"to ([\d.]+) points"
    )
    earlier = json.loads(EARLIER_RUN.read_text())
    july = json.loads(JULY_RUN.read_text())
    pairs = [
        (_grid_row(earlier, r["scenario"]["label"]), r) for r in july["scenarios"]
    ]
    assert len(pairs) == 12
    revenue_moves = [
        abs(b["total_rev_change_b"] - a["total_rev_change_b"]) for a, b in pairs
    ]
    poverty_moves = [abs(_pov_pp(july, b) - _pov_pp(earlier, a)) for a, b in pairs]
    assert float(revenue) == round(max(revenue_moves), 1)
    assert float(poverty) == round(max(poverty_moves), 2)


def test_head_start_correction_figures(paper):
    amount, low, high = _memo_has(
        r"as enrolled and so added \$(\d+)B to 2030 baseline income\. That correction "
        r"moved six of the twelve revenue estimates by \$(\d+)B to \$(\d+)B and no "
        r"poverty estimate"
    )
    assert amount == paper["PubEarlyHeadStartB"]
    before = json.loads(BUILD_P_RUN.read_text())
    after = json.loads(EARLIER_RUN.read_text())
    moves = []
    for row in after["scenarios"]:
        old = _grid_row(before, row["scenario"]["label"])
        moves.append(abs(row["total_rev_change_b"] - old["total_rev_change_b"]))
        assert abs(_pov_pp(after, row) - _pov_pp(before, old)) < 1e-9
    moved = [m for m in moves if m > 0.5]
    assert len(moves) == 12 and len(moved) == 6
    assert float(low) == round(min(moved))
    assert float(high) == round(max(moved)) == _pnum(paper, "CorrMaxRevMoveB")


def test_july_builds_state_sensitivity(paper):
    ny_old, ny_new = _memo_has(
        r"changing from the 22 July build of our microdata to the 28 July build, along "
        r"with a newer version of the policyengine package, raised New York's gain in "
        r"Rapid with the spread of wages unchanged from \$([\d.]+)B to \$([\d.]+)B"
    )
    old = json.loads(BUILD_O_RUN.read_text())
    new = json.loads(BUILD_P_RUN.read_text())
    assert ny_old == paper["StabNYOld"]
    assert ny_new == paper["StabNYNew"]
    assert 100 * (float(ny_new) / float(ny_old) - 1) > _pnum(paper, "StabMaxRelPct")
    # The two build dates the memo gives.
    assert "20260722T" in old["metadata"]["certified_data_build_id"]
    assert "20260728T" in new["metadata"]["certified_data_build_id"]


def test_realization_step(run):
    low, high = _memo_has(r"Each additional quarter adds \$(\d+)B to \$(\d+)B")
    grid = sorted(
        (r["scenario"]["realization_rate"], r["total_rev_change_b"])
        for r in run["sensitivities"]["realization"]
    )
    steps = [b[1] - a[1] for a, b in zip(grid, grid[1:])]
    assert len(steps) == 4
    assert float(low) == round(min(steps))
    assert float(high) == round(max(steps))


def test_realized_share_scales_the_growth_in_capital_income(run):
    _memo_has(
        r"scale the increase in the capital income that households report\. At 100%, "
        r"households realize capital income at today's rate\. At 0%, the capital income "
        r"they report doesn't grow\."
    )
    for row in run["sensitivities"]["realization"]:
        s = row["scenario"]
        scaled = s["realization_rate"] * s["capital_growth"]
        assert s["effective_capital_growth"] == pytest.approx(scaled, abs=1e-12)


def test_every_estimate_falls_without_retirement_income(run):
    _memo_has(
        r"With the spread of wages unchanged, leaving them out lowers every estimate"
    )
    for r in run["sensitivities"]["capital_scope_excluding_retirement"]:
        full = _grid_row(run, f"{r['scenario']['name']} / proportional")
        assert r["total_rev_change_b"] < full["total_rev_change_b"]


def test_bridge_table_and_ratio_match_the_paper(paper):
    ours, theirs = _table("| Rapid + expansive | Fed income tax (net) |")
    for source, row in (("Ours", ours), ("Theirs", theirs)):
        assert row[0] == source.lower()
        assert [_num(c.strip("*")) for c in row[1:]] == [
            _pnum(paper, f"Bridge{source}IIT"),
            _pnum(paper, f"Bridge{source}Payroll"),
            _pnum(paper, "BridgeWedge"),
            _pnum(paper, f"Bridge{source}Total"),
        ], source
    excess, ours_pct, theirs_pct = _memo_has(
        r"Our total exceeds theirs by (\d+)%, and equals ([\d.]+)% of CBO's projected "
        r"2030 revenue against their ([\d.]+)%"
    )
    assert float(excess) == round(100 * (_pnum(paper, "BridgeRatio") - 1))
    assert ours_pct == paper["BridgeOursCboPct"]
    assert theirs_pct == paper["BridgeTheirsCboPct"]


def test_states_named_match_the_run(run, paper):
    """The five largest gains, in order, and the seven zeros."""
    groups = _memo_has(
        r"Five states collect (\d+)% of the net state gain when the spread holds: "
        r"California \(\$([\d.]+)B\), New York \(\$([\d.]+)B\), New Jersey "
        r"\(\$([\d.]+)B\), Massachusetts \(\$([\d.]+)B\) and Maryland "
        r"\(\$([\d.]+)B\)"
    )
    assert groups[0] == paper["StateTopFiveSharePct"]
    named = zip(("CA", "NY", "NJ", "MA", "MD"), groups[1:])
    assert [f"{code} +{amount}" for code, amount in named] == [
        paper[f"State{n}"] for n in ("First", "Second", "Third", "Fourth", "Fifth")
    ]
    (zeros,) = _memo_has(r"and collect nothing more: (.*?)\. Alaska")
    assert sorted(re.split(r", | and ", zeros)) == sorted(
        re.split(r", | and ", paper["ZeroStatesList"])
    )
    alaska = _grid_row(run, "Rapid / proportional")["state_deltas"]["AK"]
    assert abs(alaska["state_net_change_b"]) < 0.05


def test_run_details_match_the_metadata(run, paper):
    date, version, runner, commit = _memo_has(
        r"We ran these scenarios on (\d+ \w+ \d{4}) \(UTC\) with policyengine-us "
        r"\[([\d.]+)\]\(.*?\), policyengine ([\d.]+) and Microcosm's US 2024 build p "
        r"\(commit `(\w+)`"
    )
    assert datetime.strptime(date, "%d %B %Y").date().isoformat() == (
        run["metadata"]["run_date"]
    )
    assert version == paper["ModelVersion"]
    assert runner == paper["RunnerVersion"]
    assert commit == paper["DataBuildShort"]


#: Each memo sentence that quotes a figure, as a regex whose groups are the
#: figures, and the paper macro each group must equal (signs and dollar signs
#: are normalized; the memo prints what the macro rounds to).
PROSE = [
    (
        r"labor share rises from ([\d.]+)% to ([\d.]+)% in Moderate and from ([\d.]+)% "
        r"to ([\d.]+)% in Rapid",
        ["RevModLaborShareOld", "RevModLaborShareNew", "RevRapidLaborShareOld",
         "RevRapidLaborShareNew"],
    ),
    (
        r"annual real GDP growth of ([\d.]+)%, ([\d.]+)% and ([\d.]+)% through 2030 and "
        r"labor shares of ([\d.]+)%, ([\d.]+)% and ([\d.]+)% in 2030",
        ["InputSlowGrowthPct", "InputModGrowthPct", "InputRapidGrowthPct",
         "InputSlowLaborSharePct", "InputModLaborSharePct", "InputRapidLaborSharePct"],
    ),
    (
        r"labor income ends ([\d.]+)% above the baseline path and capital income "
        r"([\d.]+)% above it",
        ["RevRapidLaborGrowthNew", "RevRapidCapGrowthNew"],
    ),
    (
        r"Security cap \(\$([\d,]+) in 2030\)\. In the baseline, ([\d.]+)% of workers "
        r"earn more than the cap, and ([\d.]+)% of wages fall above it",
        ["SSCap", "ShareWorkersAboveCapPct", "ShareWagesAboveCapPct"],
    ),
    (
        r"grows by the same ([\d.]+)% in Rapid whichever way the spread moves, yet "
        r"payroll receipts rise \$(\d+)B when wages compress, rise \$(\d+)B when the "
        r"spread holds and fall \$(\d+)B when wages spread",
        ["RapidCompLaborPct", "RapidCompPayroll", "RapidPropPayroll",
         "-RapidExpPayroll"],
    ),
    (
        r"holding shares fixed multiplies the gain by ([\d.]+) in Slow, ([\d.]+) in "
        r"Moderate and ([\d.]+) in Rapid in our estimates, against ([\d.]+), ([\d.]+) "
        r"and ([\d.]+) in theirs",
        ["TiltOursMatchedSlow", "TiltOursMatchedMod", "TiltOursMatchedRapid",
         "TiltTheirsSlow", "TiltTheirsMod", "TiltTheirsRapid"],
    ),
    (
        r"holding shares fixed multiplies our Rapid gain by ([\d.]+)\.",
        ["TiltOursHouseholdRapid"],
    ),
    (
        r"households' market income rises \$(\d+)B with the forecast shift and "
        r"\$([\d,]+)B with shares fixed",
        ["RapidPropMarketDelta", "RapidFixedMarketDelta"],
    ),
    (
        r"average tax rate on Rapid's added income between (\d+)% and (\d+)%",
        ["AtrTheirs0", "AtrTheirs2"],
    ),
    (
        r"we estimate (\d+)% when wages compress, (\d+)% when the spread holds and "
        r"(\d+)% when wages spread, against their (\d+)%, (\d+)% and (\d+)%",
        ["AtrOurs0", "AtrOurs1", "AtrOurs2", "AtrTheirs0", "AtrTheirs1", "AtrTheirs2"],
    ),
    (
        r"would add about \$(\d+)B at any realized share and bring the total at 0% to "
        r"about (\$\d+B)",
        ["TheirRapidCit", "RealZeroAllIn"],
    ),
    (
        r"Poverty stays between ([\d.]+)% and ([\d.]+)% throughout",
        ["RealPovMinPct", "RealPovMaxPct"],
    ),
    (
        r"gross tax collections rise by \$(\d+)B\. Benefits and refundable credits also "
        r"rise, by \$(\d+)B, and absorb (\d+)% of that difference",
        ["GrossTaxSwing", "TransferSwing", "TransferAbsorbPct"],
    ),
    (
        r"Benefit programs account for \$(\d+)B of the \$(\d+)B\. Their spending falls "
        r"\$(\d+)B when wages compress, which raises low earners' incomes, and rises "
        r"\$(\d+)B when wages spread",
        ["BenefitSwing", "TransferSwing", "-RapidCompBenefits", "RapidExpBenefits"],
    ),
    (
        r"SNAP accounts for \$(\d+)B of that range \((−\$\d+B) to (\+\$\d+B)\) and SSI "
        r"for \$(\d+)B\. In Moderate, benefit spending ranges from (−\$\d+B) to "
        r"(\+\$\d+B)",
        ["SnapSwing", "RapidCompSnap", "RapidExpSnap", "SsiSwing", "ModCompBenefits",
         "ModExpBenefits"],
    ),
    (r"Refundable credits account for the other \$(\d+)B", ["CreditSwing"]),
    (
        r"states collect (\$\d+B) more in Rapid when the spread of wages holds\. Their "
        r"gain nearly doubles from (\$\d+B) when wages compress to (\$\d+B) when wages "
        r"spread",
        ["RapidPropState", "RapidCompState", "RapidExpState"],
    ),
    # Washington's modeled receipts also include its tax on millionaires.
    (r"Washington collects (\$[\d.]+B) more from the two", ["WAState"]),
    (
        r"by the \$([\d.]+)B of corporate tax that CBO projects for 2030",
        ["TheirCitAnchorB"],
    ),
    (
        r"In Rapid, we estimate that payroll tax rises \$(\d+)B when wages compress, "
        r"rises \$(\d+)B when the spread holds and falls \$(\d+)B when wages spread\. The "
        r"Budget Lab estimates a \$(\d+)B rise, a \$(\d+)B rise and a \$(\d+)B fall",
        ["PayrollOurs0", "PayrollOurs1", "-PayrollOurs2", "PayrollTheirs0",
         "PayrollTheirs1", "-PayrollTheirs2"],
    ),
    (
        r"our \$(\d+)B Rapid payroll gain exceeds their \$(\d+)B by",
        ["PayrollFixedRapidOurs", "PayrollFixedRapidTheirs"],
    ),
    (
        r"Our Rapid income tax estimates exceed theirs by \$(\d+)B when wages "
        r"compress, \$(\d+)B when the spread holds and \$(\d+)B when wages spread",
        ["IITGap0", "IITGap1", "IITGap2"],
    ),
    (
        r"taxable capital income, (\d+)% more than their \$([\d.]+)T",
        ["BaseGapPct", "TheirYZeroKT"],
    ),
]

TRIPLETS = {
    "AtrTheirs": "AtrTheirsTriplet",
    "AtrOurs": "AtrOursMatchedTriplet",
    "IITGap": "IITGapTriplet",
    "PayrollOurs": "PayrollTripletOurs",
    "PayrollTheirs": "PayrollTripletTheirs",
}


def _expected(paper, name):
    sign = -1 if name.startswith("-") else 1
    name = name.lstrip("-")
    if name[:-1] in TRIPLETS and name[-1].isdigit():
        return sign * float(paper[TRIPLETS[name[:-1]]].split("/")[int(name[-1])])
    return sign * float(paper[name].replace(",", ""))


@pytest.mark.parametrize("pattern,names", PROSE, ids=[n[0] for _, n in PROSE])
def test_memo_prose_figures_match_the_paper(paper, pattern, names):
    groups = _memo_has(pattern)
    assert len(groups) == len(names)
    for text, name in zip(groups, names):
        assert _num(text) == _expected(paper, name), name


def test_baseline_shares_and_capital_base(run):
    """Two figures the paper's macros print at another precision."""
    (labor_share,) = _memo_has(r"in 2030, down from ([\d.]+)%")
    scenario = _grid_row(run, "Rapid / proportional")["scenario"]
    assert float(labor_share) == round(100 * scenario["baseline_labor_share"], 1)
    (capital,) = _memo_has(r"We start from \$([\d.]+)T of taxable capital income")
    assert float(capital) == round(
        run["baseline"]["context"]["positive_capital_income_t"], 2
    )


def test_payroll_agreement_claim(paper):
    (gap,) = _memo_has(r"agree within about \$(\d+)B in all nine cases")
    assert float(gap) == round(_pnum(paper, "PayrollMaxCellGap"))


@pytest.fixture(scope="module")
def theirs():
    return bridge.load_theirs(bridge.THEIRS_PATH)


def test_tilt_channels(run):
    """Why the shift toward capital costs revenue: less income, taxed less."""
    _memo_has(r"Most of Rapid's loss arises because household income grows less\.")
    national, modelled = _memo_has(
        r"labor earns ([\d.]+)% of income\. In our microdata labor earns (\d+)%, three "
        r"times what capital does"
    )
    prop = _grid_row(run, "Rapid / proportional")
    fixed = _grid_row(run, "Rapid / shares fixed")
    context = run["baseline"]["context"]
    assert float(national) == round(100 * prop["scenario"]["baseline_labor_share"], 1)
    assert float(modelled) == round(100 * context["modelled_labor_share"])
    assert (
        round(
            context["positive_labor_income_t"] / context["positive_capital_income_t"], 1
        )
        == 3.0
    )

    takes = _memo_has(
        r"collect less of each added dollar, (\d+)% against (\d+)%, mainly because"
    )
    rates = [r["total_rev_change_b"] / r["market_income_change_b"] for r in (prop, fixed)]
    assert [float(t) for t in takes] == [round(100 * rate) for rate in rates]
    # "Most": the income gap explains over half at either case's average take.
    income_gap = fixed["market_income_change_b"] - prop["market_income_change_b"]
    loss = fixed["total_rev_change_b"] - prop["total_rev_change_b"]
    assert all(0.5 < rate * income_gap / loss < 1 for rate in rates)


def test_slow_compressive_loss_on_the_budget_lab_basis(run, theirs):
    """Both figures cover federal tax, theirs and ours, with their corporate tax."""
    ours_pct, theirs_pct = _memo_has(
        r"In Slow with compressed wages, where the shift takes the largest share of the "
        r"gain, the gain falls (\d+)% below the shares-fixed case in our estimates and "
        r"(\d+)% in theirs"
    )
    ours_lower, theirs_lower = {}, {}
    for name, code in bridge.VARIANT.items():
        fixed_id = f"ai_{code}_F_S0_V1"
        fixed = (
            bridge.our_side(bridge.our_row(run, name, "none", shares_fixed=True))[
                "microsim_total"
            ]
            + theirs.loc[fixed_id, "macro_cit_delta"]
        )
        for variant, labor in bridge.LABOR.items():
            cell_id = f"ai_{code}_R_{labor}_V1"
            total = (
                bridge.our_side(bridge.our_row(run, name, variant))["microsim_total"]
                + theirs.loc[cell_id, "macro_cit_delta"]
            )
            ours_lower[name, variant] = 100 * (1 - total / fixed)
            theirs_lower[name, variant] = 100 * (
                1
                - theirs.loc[cell_id, "total_with_macro_cit"]
                / theirs.loc[fixed_id, "total_with_macro_cit"]
            )
    slow = ("Slow", "compressive")
    assert float(ours_pct) == round(ours_lower[slow])
    assert float(theirs_pct) == round(theirs_lower[slow])
    assert max(ours_lower, key=ours_lower.get) == slow
    assert max(theirs_lower, key=theirs_lower.get) == slow


def test_payroll_and_income_tax_excess(run, theirs):
    (payroll,) = _memo_has(r"Rapid payroll gain exceeds their \$\d+B by (\d+)%")
    fixed = bridge.our_side(bridge.our_row(run, "Rapid", "none", shares_fixed=True))
    ratio = fixed["payroll"] / theirs.loc["ai_R_F_S0_V1", "revenues_payroll_tax"]
    assert float(payroll) == round(100 * (ratio - 1))

    (income_tax,) = _memo_has(r"When the spread holds, ours exceeds theirs by (\d+)%")
    ours = bridge.our_side(bridge.our_row(run, "Rapid", "proportional"))["iit_net"]
    them = bridge.their_side(theirs.loc["ai_R_R_S0_V1"])["iit_net"]
    assert float(income_tax) == round(100 * (ours / them - 1))


def test_income_tax_explains_the_gap_between_totals(run, theirs):
    _memo_has(r"Income tax explains nearly all of the gap between our totals\.")
    for variant, labor in bridge.LABOR.items():
        ours = bridge.our_side(bridge.our_row(run, "Rapid", variant))
        them = bridge.their_side(theirs.loc[f"ai_R_R_{labor}_V1"])
        gap = ours["microsim_total"] - them["microsim_total"]
        assert (ours["iit_net"] - them["iit_net"]) / gap > 0.9, variant


def test_job_losses_limit():
    """The spread change moves no worker to zero earnings."""
    _memo_has(
        r"We change what workers earn and keep every worker employed, so our poverty "
        r"estimates leave out job losses\."
    )
    values = [1.0, 20_000.0, 90_000.0, 1_000_000.0]
    for lam in (0.928, 1.0, 1.072):
        assert (rescale_labor_income(values, [1.0] * 4, 0.0041, lam) > 0).all()


def test_household_ratio_gap_is_the_corporate_tax(paper):
    """Our household ratio exceeds the matched one because of corporate tax;
    without it, the federal keep-rate is close to the household one."""
    _memo_has(
        r"includes state taxes and benefits, which barely change the ratio\. It leaves "
        r"out corporate tax"
    )
    household = _pnum(paper, "KeptHouseholdRapidPct")
    assert abs(_pnum(paper, "KeptFederalNoWedgeRapidPct") - household) <= 1
    assert _pnum(paper, "KeptMatchedRapidPct") - household >= 5


def test_report_figure_for_slow_compressive(theirs):
    """Their report prints 82%: its grid against the compressed shares-fixed cell."""
    (printed,) = _memo_has(
        r"Their report prints (\d+)%, measured against a shares-fixed case that also "
        r"compresses wages"
    )
    totals = theirs["total_with_macro_cit"]
    assert float(printed) == round(
        100 * (1 - totals["ai_S_R_S2_V1"] / totals["ai_S_F_S2_V1"])
    )


def test_revision_note_untouched_cells_claim(paper):
    _memo_has(r"Slow and the shares-fixed counterfactuals move by less than \$0\.1B")
    assert float(paper["RevUntouchedMaxMoveB"]) < 0.1


PROP = "Rapid / proportional"
#: Every text that quotes the data tests.
DATA_TEXTS = (
    "ai-scenarios-memo.md",
    "paper/sections/discussion.tex",
    "analysis/AI_SCENARIOS.md",
    "src/components/AIScenarios.jsx",
)
WRITE_UPS = DATA_TEXTS[:3]


def _plain(path):
    """A text on one line, without LaTeX's num macro, escapes or ties."""
    text = " ".join((ROOT / path).read_text().split())
    text = re.sub(r"\\num\{([^}]*)\}", r"\1", text)
    return text.replace("\\", "").replace("~", " ").replace("&apos;", "'")


def _changes(rows):
    """{label: (net revenue change in $B, poverty change in points)}."""
    return {
        r["label"]: (r["total_rev_change_b"], r["spm_poverty_change_points"])
        for r in rows
    }


@pytest.fixture(scope="module")
def data_tests(run):
    """The three data tests, checked to share this run's model and baseline."""
    sep = json.loads(SEP_TEST.read_text())
    data = json.loads(DATA_TEST.read_text())
    base = run["baseline"]["spm_poverty_rate"]
    published = {
        r["scenario"]["label"]: (
            r["total_rev_change_b"],
            100 * (r["spm_poverty_rate"] - base),
        )
        for r in run["scenarios"]
    }
    assert len(published) == 12
    for label, pair in _changes(sep["as_published"]["scenarios"]).items():
        assert pair == pytest.approx(published[label], abs=1e-6)
    model = run["metadata"]["country_model_version"]
    assert sep["policyengine_us"] == data["policyengine_us"] == model
    assert sep["data_build"] == run["metadata"]["certified_data_build_id"]
    assert data["sampling"]["change_points"] == pytest.approx(
        published[PROP][1], abs=1e-6
    )
    return published, sep, data


def _moves(published, rows):
    """The largest move in net revenue and in a poverty change."""
    pairs = [(published[label], new) for label, new in _changes(rows).items()]
    return tuple(max(abs(new[k] - old[k]) for old, new in pairs) for k in (0, 1))


def _cut(data, kind):
    """The later build with rental income, gains or both cut to July's level."""
    return data["later_build"]["scaled_to_july"][kind]


def test_every_change_keeps_its_direction_in_every_data_test(run, data_tests):
    published, sep, data = data_tests
    later = data["later_build"]["scenarios"]
    cuts = [_cut(data, k)["scenarios"] for k in ("rent", "gains", "rent_and_gains")]
    assert {len(rows) for rows in cuts} == {5}
    assert len(sep["withdrawals_scaled"]["scenarios"]) == len(later) == 12
    versions = data["dependents_income"]["versions"].values()
    assert len(versions) == 5 and {len(v["scenarios"]) for v in versions} == {5}
    tests = [sep["withdrawals_scaled"]["scenarios"], later]
    tests += [v["scenarios"] for v in versions] + cuts
    for rows in tests:
        for label, new in _changes(rows).items():
            assert all(a * b > 0 for a, b in zip(published[label], new, strict=True))
    _memo_has(r"Every revenue and poverty change kept its direction")
    for path in DATA_TEXTS[1:]:
        assert "scenario's revenue and poverty change keeps its direction" in _plain(path)
    _memo_has(r"every scenario's revenue and poverty change keeps its direction")


def test_data_tests_table(run, data_tests):
    published, sep, data = data_tests
    moved = data["dependents_income"]["versions"]["survey_cap"]
    tests = (sep["withdrawals_scaled"], moved, data["later_build"], _cut(data, "rent"))
    names = (
        "This memo: 28 July 2026 build",
        "July build, simplified employee pension (SEP) withdrawals cut",
        "July build, dependents' tax-record income above their survey answers moved to the filer",
        "16 December 2026 build",
        "December build, rental income cut to July's level",
    )
    expected = [
        (published[PROP], run["baseline"]["spm_poverty_rate"]),
        *(
            (_changes(t["scenarios"])[PROP], t["baseline_spm_poverty_rate"])
            for t in tests
        ),
    ]
    rows = _table("Baseline poverty")
    assert tuple(cells[0] for cells in rows) == names
    for cells, ((revenue, poverty), baseline) in zip(rows, expected, strict=True):
        assert _num(cells[1]) == round(revenue)
        assert _num(cells[2]) == round(poverty, 2)
        assert cells[3] == f"{baseline:.1%}"


@pytest.mark.parametrize("path", DATA_TEXTS)
def test_later_build_figures(path, data_tests):
    published, _, data = data_tests
    text, later = _plain(path), data["later_build"]
    assert "20261216T" in later["build"]
    new = _changes(later["scenarios"])
    was, now = published[PROP][0], new[PROP][0]
    assert re.search(rf"\${was:.0f}B (rises )?to \${now:.0f}B", text)
    if path == "src/components/AIScenarios.jsx":
        return
    assert "16 December 2026" in text
    held = later["income_2024_b"]["long_term_capital_gains"]
    pair = rf"\${held['dec16']:,.0f}B[^$]*against \${held['july']:,.0f}B"
    (sentence,) = re.findall(rf"[^.]*{pair}", text)
    assert "long-term capital gains in 2024" in sentence
    ours = later["budget_lab_accounting_rapid_expansive_b"]
    assert f"${ours['july']:.0f}B to ${ours['dec16']:.0f}B" in text
    (bound,) = re.findall(r"by less than (0\.2) points", text)
    assert float(bound) - 0.01 < _moves(published, later["scenarios"])[1] < float(bound)
    if path != "analysis/AI_SCENARIOS.md":
        shifted = [
            100 * (new[f"Rapid / {v}"][0] / published[f"Rapid / {v}"][0] - 1)
            for v in ("compressive", "proportional", "expansive")
        ]
        assert f"by {min(shifted):.0f}% to {max(shifted):.0f}%" in text.replace(
            "rise by", "by"
        )


def test_later_build_against_the_budget_lab(paper, data_tests):
    ours = data_tests[2]["later_build"]["budget_lab_accounting_rapid_expansive_b"]
    assert round(ours["july"]) == _pnum(paper, "BridgeOursTotal")
    assert round(ours["theirs"]) == _pnum(paper, "BridgeTheirsTotal")
    total, excess = _memo_has(
        r"our total rises to \$(\d+)B and exceeds theirs by (\d+)%"
    )
    assert float(total) == round(ours["dec16"])
    assert float(excess) == round(100 * (ours["dec16"] / ours["theirs"] - 1))
    cut = _cut(data_tests[2], "rent")["budget_lab_accounting_rapid_expansive_b"]
    total, excess = _memo_has(
        r"our total comes to \$(\d+)B and exceeds theirs by (\d+)%"
    )
    assert float(total) == round(cut)
    assert float(excess) == round(100 * (cut / ours["theirs"] - 1))


@pytest.mark.parametrize("path", DATA_TEXTS)
def test_rental_income_share_of_the_gap(path, data_tests):
    published, _, data = data_tests
    text, later = _plain(path), _changes(data["later_build"]["scenarios"])
    cut = _changes(_cut(data, "rent")["scenarios"])
    share = {
        label: (later[label][0] - revenue) / (later[label][0] - published[label][0])
        for label, (revenue, _) in cut.items()
    }
    assert 0.63 < share[PROP] < 0.7 and min(share.values()) > 0.5
    assert "wo-thirds of" in text and "microcosm/issues/2254" in text
    if path == "src/components/AIScenarios.jsx":
        return
    assert "more than half of the gap in each" in text
    held = data["later_build"]["rental_and_royalty_2024_net_b"]
    assert 2.8 < held["dec16"] / held["irs_target"] < 3
    assert "nearly three times" in text
    if path == "ai-scenarios-memo.md":
        (gap,) = _memo_has(r"two-thirds of the \$(\d+)B gap between the builds")
        assert float(gap) == round(later[PROP][0] - published[PROP][0])
    else:
        assert f"falls to ${cut[PROP][0]:.0f}B" in text
        basis = _cut(data, "rent")["budget_lab_accounting_rapid_expansive_b"]
        assert f"on the Budget Lab's accounting falls to ${basis:.0f}B" in text
    both = _changes(_cut(data, "rent_and_gains")["scenarios"])[PROP][0]
    assert re.search(rf"brings [^.]* to \${both:.0f}B", text)


def test_method_notes_rental_test_details(data_tests):
    data, text = data_tests[2], _plain("analysis/AI_SCENARIOS.md")
    held = data["later_build"]["income_2024_b"]["rental_income"]
    scaled = _cut(data, "rent")["scaled_2024_net_b"]["rental_income"]
    assert f"nets to July's ${scaled['after_b']:.0f}B" in text
    assert (
        f"from ${held['dec16']:.0f}B to ${held['dec16'] * scaled['factor']:.0f}B in that "
        f"test, against ${held['july']:.0f}B" in text
    )
    both = _changes(_cut(data, "rent_and_gains")["scenarios"])[PROP][0]
    assert f"brings Rapid / proportional to ${both:.0f}B" in text


def test_opening_says_the_rental_cut_removes_two_thirds_of_the_increase(data_tests):
    published, _, data = data_tests
    later = _changes(data["later_build"]["scenarios"])[PROP][0]
    cut = _changes(_cut(data, "rent")["scenarios"])[PROP][0]
    assert round((later - cut) / (later - published[PROP][0]) * 3) == 2
    _memo_has(
        r"The later version overstates rental income\. When we cut it to the level in "
        r"the version we use, we remove about two-thirds of that increase\. Both versions "
        r"contain other errors, which we list under Limits\."
    )


@pytest.mark.parametrize("path", WRITE_UPS)
def test_december_withdrawals(path, data_tests):
    held = data_tests[2]["later_build"]["taxable_sep_withdrawals_2024_b"]
    text = _plain(path)
    assert re.search(
        rf"holds \${held['dec16']:.1f}B of (these|taxable SEP) withdrawals", text
    )
    ratio = (held["july"] + held["july_ira"]) / held["irs_ira_and_sep_2023"]
    assert f"they come to {ratio:.2f} times the IRS total for 2023" in text


def test_baseline_poverty_in_the_prose(data_tests):
    _, sep, data = data_tests
    cut = sep["withdrawals_scaled"]["baseline_spm_poverty_rate"]
    later = data["later_build"]["baseline_spm_poverty_rate"]
    rises, gives = _memo_has(
        r"Baseline poverty rises to ([\d.]+%) in that test, .*? of these withdrawals, "
        r"gives ([\d.]+%)\."
    )
    assert (rises, gives) == (f"{cut:.1%}", f"{later:.1%}")
    text = _plain("paper/sections/discussion.tex")
    assert f"its baseline SPM poverty rate is {later:.1%}." in text


@pytest.mark.parametrize("path", WRITE_UPS[1:])
def test_budget_lab_total_beside_ours(path, data_tests):
    ours = data_tests[2]["later_build"]["budget_lab_accounting_rapid_expansive_b"]
    assert f"to ${ours['dec16']:.0f}B, against its ${ours['theirs']:.0f}B" in _plain(path)


@pytest.mark.parametrize("path", WRITE_UPS[:2])
def test_net_capital_gains_against_cbo(path, data_tests):
    gains = data_tests[2]["later_build"]["net_capital_gains_2024_b"]
    off = [abs(gains[k] / gains["cbo"] - 1) for k in ("july", "dec16")]
    (bound,) = re.findall(
        r"within (\d+)% of (?:CBO|the Congressional Budget Office)'s 2024 figure",
        _plain(path),
    )
    assert float(bound) - 1 < 100 * max(off) < float(bound)


def test_larger_base_explains_about_a_fifth_of_the_gap(paper):
    _memo_has(r"our larger starting base explains about a fifth of the gap\.")
    sheet = pd.read_excel(
        bridge.THEIRS_PATH, sheet_name="revenue_decomp", engine="openpyxl"
    )
    (tax_on_capital,) = sheet.loc[
        (sheet["scenario_id"] == "ai_R_R_S0_V1")
        & (sheet["instrument"] == "revenues_income_tax"),
        "delta_capital",
    ]
    explained = tax_on_capital * _pnum(paper, "BaseGapPct") / 100
    assert explained / _expected(paper, "IITGap1") == pytest.approx(0.2, abs=0.04)


@pytest.mark.parametrize("path", WRITE_UPS)
def test_july_rental_income_matches_the_irs_total(path, data_tests):
    held = data_tests[2]["later_build"]["rental_and_royalty_2024_net_b"]
    assert abs(held["july"] / held["irs_target"] - 1) < 0.01
    assert re.search(r"while the July build matches (it|that total)", _plain(path))


@pytest.mark.parametrize("path", WRITE_UPS)
def test_case_counts(path, data_tests):
    data, text = data_tests[2], _plain(path)
    assert len(data["later_build"]["scenarios"]) == 12
    assert len(_cut(data, "rent")["scenarios"]) == 5
    assert re.search(r"changes across the twelve cases move by less than", text)
    assert re.search(
        r"in each of the five cases we reran|reran five of the twelve cases\.", text
    )


@pytest.mark.parametrize("path", WRITE_UPS)
def test_top_income_sentences(path):
    text = _plain(path)
    assert re.search(
        r"holds? almost no tax returns with adjusted gross income above \$10 million\. "
        r"The IRS counted about 30,400 for 2023",
        text,
    )
    assert "too many returns between $200,000 and $2 million" in text
    assert re.search(r"build includes returns above \$10 million", text)


def test_method_notes_draws_and_build_date(run, data_tests):
    text = _plain("analysis/AI_SCENARIOS.md")
    assert f"its copies, {data_tests[2]['sampling']['draws']:,} times" in text
    assert "20260728T" in run["metadata"]["certified_data_build_id"]
    assert "The build we use, of 28 July 2026," in text


@pytest.mark.parametrize("path", WRITE_UPS)
def test_issue_labels_match_their_links(path):
    text = _plain(path)
    links = re.findall(
        r"#(\d+)\]\(https://github\.com/PolicyEngine/microcosm/issues/(\d+)\)", text
    )
    links += [
        (label, number)
        for number, label in re.findall(
            r"microcosm/issues/(\d+)\}\{[^}]*?#(\d+)\}", text
        )
    ]
    assert len(links) == 6 and all(a == b for a, b in links)


def test_tax_on_each_added_dollar(run):
    """The shift cuts the payroll share of added income, not the income tax share."""
    fixed = _grid_row(run, "Rapid / shares fixed")
    shifted = _grid_row(run, PROP)

    def share(row, key):
        return round(100 * row[key] / row["market_income_change_b"])

    groups = _memo_has(
        r"Governments also collect less of each added dollar, (\d+)% against (\d+)%, "
        r"mainly because added capital income pays no payroll tax\. Federal income tax "
        r"takes slightly more of each added dollar with the shift, (\d+)% against (\d+)%"
    )
    assert [int(g) for g in groups] == [
        share(row, key)
        for key in ("total_rev_change_b", "fed_income_tax_change_b")
        for row in (shifted, fixed)
    ]
    text = _plain("paper/sections/results.tex")
    assert f"with the tilt, {groups[2]}% against {groups[3]}%" in text


def test_specified_service_income_is_not_shocked(data_tests):
    assert "sstb_self_employment_income" not in LABOR_INCOME_VARS
    held = data_tests[2]["later_build"]["self_employment_2024"]
    assert min(held["specified_service_share_pct"].values()) > 40
    for path in WRITE_UPS:
        assert re.search(r"leave income from specified service businesses.*? more than 40%", _plain(path))


@pytest.mark.parametrize("path", DATA_TEXTS)
def test_known_errors_are_named(path, data_tests):
    text = _plain(path)
    issues = {"958", "2105", "2134", "2254"}
    if path != "src/components/AIScenarios.jsx":
        issues |= {"1228", "1388"}
        excess = data_tests[2]["later_build"]["self_employment_2024"]
        assert f"at least {excess['over_irs_by_at_least_pct']}% more" in text
        assert "1.84 times the IRS total for 2023" in text
        assert "within 0.3% of its target" in text
        assert "about 30,400 for 2023, with $908B of income" in text
    assert "at least 75%" in text
    assert re.search(r"(haven't|have not) measured", text.replace("&apos;", "'"))
    assert issues <= set(re.findall(r"microcosm/issues/(\d+)", text))
    assert "above $10 million" in text
    assert "working to correct" in text


@pytest.mark.parametrize("path", WRITE_UPS)
def test_sep_and_dependents_figures(path, run, data_tests):
    published, sep, data = data_tests
    text, held = _plain(path), sep["withdrawals"]
    assert f"${held['survey_half_b'] + held['copied_half_b']:.0f}B of taxable" in text
    assert re.search(r"which covers both\. Our 27 November( 2026)? build holds only \$2\.4B", text)
    assert f"build holds only ${held['total_b']:.1f}B" in text
    assert re.search(rf"cuts? them to \${held['total_b']:.1f}B", text)

    revenue, poverty = _moves(published, sep["withdrawals_scaled"]["scenarios"])
    (bound, up_to), = re.findall(
        r"by less than \$([\d.]+)B and poverty changes by up to ([\d.]+) points", text
    )
    assert float(bound) - 0.1 < revenue < float(bound)
    assert float(up_to) == round(poverty, 2) and poverty <= float(up_to)

    moves = [
        _moves(published, v["scenarios"])
        for v in data["dependents_income"]["versions"].values()
    ]
    (bound, below), = re.findall(
        r"by less than \$([\d.]+)B and poverty changes by less than ([\d.]+) points", text
    )
    assert float(bound) - 1 < max(m[0] for m in moves) < float(bound)
    assert float(below) - 0.01 < max(m[1] for m in moves) < float(below)
    assert re.search(r"[Ff]ive approximate fixes[^.]* five of the twelve", text)
    assert "95% interval" in text

    if path != "ai-scenarios-memo.md":  # the memo's table gives these two
        rates = (
            run["baseline"]["spm_poverty_rate"],
            sep["withdrawals_scaled"]["baseline_spm_poverty_rate"],
        )
        assert "from {:.1%} to {:.1%}".format(*rates) in text


def test_page_bounds_cover_both_errors(data_tests):
    published, sep, data = data_tests
    text = _plain("src/components/AIScenarios.jsx")
    tests = [sep["withdrawals_scaled"], *data["dependents_income"]["versions"].values()]
    moves = [_moves(published, t["scenarios"]) for t in tests]
    (bound, up_to), = re.findall(
        r"by less than \$([\d.]+)B and poverty changes by up to ([\d.]+) points", text
    )
    assert float(bound) - 1 < max(m[0] for m in moves) < float(bound)
    assert float(up_to) == round(max(m[1] for m in moves), 2)


@pytest.mark.parametrize("path", WRITE_UPS)
def test_sampling_interval(path, data_tests):
    sampling, text = data_tests[2]["sampling"], _plain(path)
    low, high = sampling["interval_95_points"]
    assert high < 0
    assert f"{-high:.2f} to {-low:.2f} points" in text
    assert f"{-sampling['change_points']:.2f}-point fall" in text
    moved, groups = sampling["clusters_that_move"], sampling["clusters"]
    assert re.search(rf"only {moved} of the {groups:,} groups", text)
