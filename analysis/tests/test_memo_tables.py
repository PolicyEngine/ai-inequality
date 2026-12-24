"""The memo's tables must be the committed run, to the digit they print.

``ai-scenarios-memo.md`` (published at /budget-lab through
``src/data/memoContent.js``) is written by hand, unlike the paper. Its tables
are checked here against ``analysis/outputs/ai_scenarios.json`` at the
precision each column prints, so a rerun that changes a cell fails CI until the
memo is updated. The memo's generated copy must also match its source.

These tests compare published text with saved results, never with the code that
makes the next ones. A fix to that code changes no page until someone reruns it,
so don't import its constants here.
"""

import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from analysis import reconcile_budget_lab as bridge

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
#: How far each fix to our code moves the scenarios (see _fix).
FIX_SIZES = ROOT / "analysis" / "outputs" / "fix_sizes.json"
VALUES = ROOT / "paper" / "values_generated.tex"
#: The live income-shift sweep and the live state results.
SWEEP = ROOT / "src" / "data" / "shiftSweepData.json"
STATES = ROOT / "src" / "data" / "stateExposureData.json"


def _num(text):
    """Parse '+$47B', '−0.14', '12.13%', '$118,287' and the like."""
    cleaned = (
        text.replace("−", "-").replace("$", "").replace(",", "").rstrip("BT")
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


#: CBO's real GDP growth in the saved run's inputs, in percent: 2026, then each year after.
CBO_GROWTH_PCT = (2.2, 1.8)


def _cbo_growth_factor(run):
    """CBO's five-year growth factor, from the growth each saved scenario adds to it."""
    factors = [
        (1 + s["annual_gdp_growth"]) ** 5 / (1 + s["gdp_growth"])
        for s in (row["scenario"] for row in run["scenarios"])
    ]
    assert factors == pytest.approx([factors[0]] * 12, rel=1e-12)
    first, later = (1 + rate / 100 for rate in CBO_GROWTH_PCT)
    assert factors[0] == pytest.approx(first * later**4, rel=1e-12)
    return factors[0]


def _taxes_beyond_the_columns(row):
    """The household tax change that the income, payroll and state columns leave out."""
    columns = (
        "fed_income_tax",
        "employee_ss_tax",
        "employee_medicare_tax",
        "self_employment_tax",
        "state_tax",
    )
    return row["household_tax_change_b"] - sum(row[f"{c}_change_b"] for c in columns)


def _revenue_counts_the_additional_medicare_tax(run):
    """Whether the saved revenue holds that tax, which a separate run measured.

    In every Rapid case, taking it out of the taxes beyond the columns must leave
    less than was there. If revenue left it out, taking it out would leave more.
    """
    medicare = bridge.load_additional_medicare(run)
    assert medicare.keys() == {f"Rapid / {case}" for case in bridge.CASES}
    beyond = {label: _taxes_beyond_the_columns(_grid_row(run, label)) for label in medicare}
    return all(abs(beyond[label] - tax) < abs(beyond[label]) for label, tax in medicare.items())


def test_baseline_line(run):
    poverty, gini = _memo_has(
        r"In the baseline, we estimate SPM poverty of ([\d.]+)% and a Gini index of "
        r"([\d.]+) for household net income, the \"net Gini\" in the table\."
    )
    assert float(poverty) == round(100 * run["baseline"]["spm_poverty_rate"], 2)
    assert float(gini) == round(run["baseline"]["net_gini"], 4)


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


def test_what_the_payroll_column_leaves_out(run):
    """What revenue holds that the three tax columns don't, and that they miss it."""
    _memo_has(
        r"The income tax column covers federal income tax\. We show it and the state "
        r"column before refundable credits\. The payroll column covers Social Security, "
        r"Medicare and self-employment taxes\. Revenue also includes the Additional Medicare "
        r"Tax, unemployment taxes and state payroll taxes, and it subtracts refundable "
        r"credits and benefits, so the three tax columns don't add up to it\."
    )
    _says(
        "paper/sections/results.tex",
        r"Payroll'' covers Social Security, Medicare and self-employment taxes\. ``Revenue'' "
        r"also includes the Additional Medicare Tax, unemployment taxes and state payroll "
        r"taxes, and it subtracts refundable credits and benefits\.",
    )
    assert _revenue_counts_the_additional_medicare_tax(run)
    parts = ("employee_ss", "employee_medicare", "employer_ss", "employer_medicare")
    keys = [f"{part}_tax_change_b" for part in parts] + ["self_employment_tax_change_b"]
    for row in run["scenarios"]:
        assert row["payroll_change_b"] == pytest.approx(sum(row[k] for k in keys), abs=1e-6)
        # Revenue is the household's taxes less what it receives, plus the
        # employer's payroll tax.
        paid_out = row["refundable_credits_change_b"] + row["benefits_change_b"]
        assert row["total_rev_change_b"] == pytest.approx(
            row["household_tax_change_b"] + row["employer_payroll_change_b"] - paid_out,
            abs=1e-6,
        )
    fixed = _grid_row(run, "Rapid / shares fixed")
    columns = sum(fixed[f"{k}_change_b"] for k in ("fed_income_tax", "payroll", "state_tax"))
    paid_out = fixed["refundable_credits_change_b"] + fixed["benefits_change_b"]
    # Every worker earns more there, so the taxes left out add revenue.
    assert fixed["total_rev_change_b"] > columns - paid_out
    # Workers' state payroll taxes add some beyond the Additional Medicare Tax.
    medicare = bridge.load_additional_medicare(run)["Rapid / shares fixed"]
    assert _taxes_beyond_the_columns(fixed) > medicare > 0
    # Employers owe more than the two federal taxes that the column counts.
    federal = fixed["employer_ss_tax_change_b"] + fixed["employer_medicare_tax_change_b"]
    assert fixed["employer_payroll_change_b"] > federal
    # Rounding alone doesn't explain the gap in these rows.
    for label in ("Rapid / shares fixed", "Rapid / compressive", "Rapid / expansive"):
        row = _grid_row(run, label)
        total = sum(row[f"{k}_change_b"] for k in ("fed_income_tax", "payroll", "state_tax"))
        assert abs(row["total_rev_change_b"] - total) > 2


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
    rows = _table("| Realization, as a percentage of today's rate | Revenue |")
    by_rate = {
        r["scenario"]["realization_rate"]: r["total_rev_change_b"]
        for r in run["sensitivities"]["realization"]
    }
    assert [_num(share.split("(")[0]) / 100 for share, _ in rows] == sorted(by_rate)
    assert [share for share, _ in rows if "(" in share] == [
        "100% (the Budget Lab's assumption)"
    ]
    for share, revenue in rows:
        rate = _num(share.split("(")[0]) / 100
        assert _num(revenue) == round(by_rate[rate]), share


def test_capital_scope_table(run):
    rows = _table(
        "| Scenario | Counting retirement income as capital | Leaving it out | Difference |"
    )
    scope = {
        r["scenario"]["name"]: r["total_rev_change_b"]
        for r in run["sensitivities"]["capital_scope_excluding_retirement"]
    }
    assert [r[0] for r in rows] == list(scope)
    full = {n: _grid_row(run, f"{n} / proportional")["total_rev_change_b"] for n in scope}
    for name, counted, excluded, difference in rows:
        assert _num(counted) == round(full[name]), name
        assert _num(excluded) == round(scope[name]), name
        assert _num(difference) == round(scope[name] - full[name]), name
    assert [name for name in scope if full[name] > 0 > scope[name]] == ["Slow"]


def test_crossover_table(run):
    rows = _table("| Rapid variant | λ | Crossover | Earnings below it, in our runs |")
    assert [r[0] for r in rows] == ["Compressive", "Expansive"]
    for variant, lam, crossover, below in rows:
        row = _grid_row(run, f"Rapid / {variant.lower()}")
        exponent = row["diagnostics"]["inequality_lambda"]
        assert float(lam) == round(exponent, 3)
        assert _num(crossover) == round(row["diagnostics"]["labor_crossover_income"])
        # Y1 / Y0 = (Y0 / crossover) ** (lambda - 1): above 1 below the
        # crossover exactly when lambda is below 1.
        assert below == ("rise" if exponent < 1 else "fall")


def test_lambda_is_one_less_or_plus_rapids_added_growth(run):
    (printed,) = _memo_has(
        r"In the compressive case, λ is one minus the scenario's added GDP growth through "
        r"2030, and in the expansive case it is one plus that growth, which is ([\d.]+)% in "
        r"Rapid\."
    )
    compressive, expansive = (
        _grid_row(run, f"Rapid / {case}")["scenario"] for case in ("compressive", "expansive")
    )
    added = compressive["gdp_growth"]
    assert float(printed) == round(100 * added, 1)
    assert compressive["inequality_lambda"] == pytest.approx(1 - added, abs=1e-12)
    assert expansive["inequality_lambda"] == pytest.approx(1 + added, abs=1e-12)


def _scaled_earnings(row, incomes):
    """Earnings after a saved scenario's change: one factor when wages all scale
    alike, and Y1 = Y0 * (Y0 / crossover) ** (lambda - 1) when their spread changes."""
    exponent = row["diagnostics"]["inequality_lambda"]
    assert exponent == row["scenario"]["inequality_lambda"]
    if exponent == 1:
        return incomes * (1 + row["scenario"]["labor_growth"])
    crossover = row["diagnostics"]["labor_crossover_income"]
    return incomes * (incomes / crossover) ** (exponent - 1)


def test_what_lambda_does_to_low_and_high_incomes(run):
    """The run's own exponents and crossovers, on incomes either side of them."""
    _memo_has(
        r"We count a worker's wages and nonfarm self-employment income as earnings, positive "
        r"amounts only\."
    )
    _memo_has(
        r"A λ below one raises low earnings and lowers high ones, and a λ above one does "
        r"the reverse\. At one level, the crossover, a worker's earnings don't change\."
    )
    incomes = pd.Series([5_000.0, 20_000.0, 60_000.0, 140_000.0, 400_000.0, 2_000_000.0])
    for case, below in (("compressive", 1), ("expansive", -1)):
        row = _grid_row(run, f"Rapid / {case}")
        assert (row["scenario"]["inequality_lambda"] < 1) is (below == 1)
        change = below * (_scaled_earnings(row, incomes) - incomes).to_numpy()
        assert change[0] > 0 > change[-1]
        # The change crosses zero once.
        assert sum((a > 0) != (b > 0) for a, b in zip(change, change[1:])) == 1


def test_calibration_inputs_written_in_the_method_texts(run, paper):
    """The method note and the paper's method and limits print the inputs by hand."""
    note, method = "analysis/AI_SCENARIOS.md", "paper/sections/methodology.tex"
    total = _cbo_growth_factor(run)
    share = _grid_row(run, "Rapid / proportional")["scenario"]["baseline_labor_share"]
    growth = r"CBO growth of ([\d.]+)% in 2026 and ([\d.]+)% a year after that, "
    for path, rest in ((note, "or"), (method, "which compounds")):
        _prints(_says(path, growth + rest), CBO_GROWTH_PCT, 1)
    _prints(_says(note, r"or ([\d.]+)% over five years"), [100 * (total - 1)], 2)
    _prints(_says(method, r"G_\{mathrm\{CBO\}\} approx ([\d.]+)\$, and"), [total], 4)
    _prints(_says(note, r"BASELINE_LABOR_SHARE = ([\d.]+)`"), [share], 3)
    _prints(_says(method, r"theta\^0_L = ([\d.]+)\$"), [share], 3)
    _prints(_says(note, r"starting labor share of ([\d.]+)% describes"), [100 * share], 1)
    _prints(
        _says("paper/sections/discussion.tex", r"business labor share, ([\d.]+)%"),
        [100 * share],
        1,
    )
    july = json.loads(JULY_RUN.read_text())
    shares = [
        100 * _grid_row(july, f"{name} / proportional")["scenario"]["target_labor_share"]
        for name in ("Moderate", "Rapid")
    ]
    _prints(_says(note, r"pooled: ([\d.]+)% in Moderate and ([\d.]+)% in Rapid"), shares, 1)
    fixed = [_grid_row(r, "Rapid / shares fixed")["total_rev_change_b"] for r in (run, july)]
    moved = _says(note, r"The difference moves Rapid / shares fixed by (\$[\d.]+B)\.")
    _prints(moved, [abs(fixed[0] - fixed[1])], 2)
    anchors = [bridge.their_anchors(p)["cit_b"] for p in (bridge.THEIRS_PATH, bridge.JULY_WORKBOOK)]
    _prints(_says(note, r"at (\$[\d.]+B) in v1\.0\.1 \((\$[\d.]+B) in v1\.0\.0\)"), anchors, 1)
    programs = _says(
        note, r"would add \$(\d+)B of Early Head Start and \$(\d+)B of Head Start to 2030"
    )
    assert programs == (paper["PubEarlyHeadStartB"], paper["PubHeadStartB"])


def test_site_copy_is_generated_from_the_memo():
    source = MEMO.read_text()
    js = MEMO_JS.read_text()
    _, marker, payload = js.partition("export const memoMarkdown = ")
    assert marker
    assert json.loads(payload.rstrip().rstrip(";")) == source


def test_memo_carries_its_byline_and_no_draft_banner(run):
    """The page prints the memo unchanged, so the memo must be fit to publish."""
    title, byline, opening = MEMO.read_text().split("\n\n")[:3]
    assert title == "# AI, the tax system, and the bottom of the distribution"
    first, updated = re.fullmatch(
        r"\*(\w+ \d+, \d{4}) · Updated (\w+ \d+, \d{4}) · Max Ghenis\*", byline
    ).groups()
    first, updated = (datetime.strptime(d, "%B %d, %Y").date() for d in (first, updated))
    assert first.isoformat() == "2026-07-30"
    assert opening.startswith("If AI speeds real GDP growth")
    # The revision carries the run's date, which is UTC. The byline carries the
    # day the page changed, which can come later.
    (revised,) = _memo_has(r"## Revision, (\d+ \w+ \d{4}) ")
    revised = datetime.strptime(revised, "%d %B %Y").date()
    assert revised.isoformat() == run["metadata"]["run_date"][:10]
    assert updated >= revised
    for draft in ("HELD", "not sent", "Draft", "Roundtable"):
        assert draft not in MEMO.read_text(), draft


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


#: The memo and the paper section that compare us with the Budget Lab.
COMPARISONS = ("ai-scenarios-memo.md", "paper/sections/reconciliation.tex")
#: The wage cases, in the order every comparison gives them.
SPREADS = ("compressive", "proportional", "expansive")


@pytest.fixture(scope="module")
def theirs():
    return bridge.load_theirs(bridge.THEIRS_PATH)


@pytest.fixture(scope="module")
def their_inputs():
    """Their Rapid / proportional calibration: capital base, flow and labor, $B."""
    sheet = pd.read_excel(
        bridge.THEIRS_PATH, sheet_name="cell_params", engine="openpyxl"
    )
    assert sheet["y0_k_B"].nunique() == 1
    key = ["variant", "share_mode", "labor_scenario"]
    return sheet.set_index(key).loc[("R", "R", "S0")]


@pytest.fixture(scope="module")
def cases(run, theirs):
    """Every case on both sides, ours and theirs, for the full year. Theirs also
    holds the fiscal-year receipts they publish."""
    return _cases(run, theirs)


def _cases(run, grid):
    return {
        (name, case): bridge.compare(run, grid, name, case)
        for name in bridge.VARIANT
        for case in bridge.CASES
    }


def _rapid(cases, side, item):
    """One side's Rapid amounts, from compressed to wider wages."""
    return [cases["Rapid", case][side][item] for case in SPREADS]


def _gaps(cases, item, side="full_year"):
    """Ours less theirs in each Rapid wage case."""
    pairs = zip(_rapid(cases, "ours", item), _rapid(cases, side, item))
    return [ours - them for ours, them in pairs]


def _tilt(cases, side):
    """Shares-fixed revenue over as-forecast revenue in each scenario."""
    return [
        bridge.ratio(
            cases[name, "shares fixed"][side], cases[name, "proportional"][side], "total"
        )
        for name in bridge.VARIANT
    ]


def _prints(texts, values, digits=0):
    """Each printed figure is its value at the precision the text uses."""
    texts, values = list(texts), list(values)
    assert len(texts) == len(values), (texts, values)
    for text, value in zip(texts, values):
        assert _num(text) == round(value, digits), (text, value)


def _pov_pp(run, row):
    return 100 * (row["spm_poverty_rate"] - run["baseline"]["spm_poverty_rate"])


def _sizes(run, labels):
    """({label: net revenue change, $B}, {label: poverty change, points})."""
    rows = {label: _grid_row(run, label) for label in labels}
    return (
        {label: row["total_rev_change_b"] for label, row in rows.items()},
        {label: _pov_pp(run, row) for label, row in rows.items()},
    )


def test_headline_findings_match_the_paper(run, paper, data_tests):
    """The three numbered findings: directions as well as amounts."""
    _memo_has(
        r"\*\*1\. The shift toward capital takes back about half of Rapid growth's "
        r"revenue gain and most of its poverty reduction\.\*\*"
    )
    kept, *falls, poverty_kept, fall, low, high, again, shifted, fixed = _memo_has(
        r"With the spread of wages unchanged, (\d+)% of the revenue gain remains\. Poverty "
        r"falls ([\d.]+) points instead of ([\d.]+), or (\d+)% as much\. The ([\d.]+) has a "
        r"95% sampling interval of ([\d.]+) to ([\d.]+) points, so that (\d+)% is "
        r"approximate\. Most of the lost revenue reflects slower growth in the "
        r"income that households report, which rises (\$[\d,]+B) with the shift and "
        r"(\$[\d,]+B) without it\."
    )
    fixed_row, prop_row = (_grid_row(run, x) for x in ("Rapid / shares fixed", PROP))
    remain = [
        100 * prop_row["total_rev_change_b"] / fixed_row["total_rev_change_b"],
        100 * _pov_pp(run, prop_row) / _pov_pp(run, fixed_row),
    ]
    _prints((kept, poverty_kept), remain)
    _prints(falls, [-_pov_pp(run, row) for row in (prop_row, fixed_row)], 2)
    interval = data_tests[2]["sampling"]["interval_95_points"]
    _prints((low, high), sorted(-x for x in interval), 2)
    assert fall == falls[0] and again == poverty_kept
    printed = _says(
        "paper/sections/intro.tex",
        r"The cut in poverty has a 95% sampling interval of ([\d.]+) to ([\d.]+) points, so "
        r"that share is approximate\. Most of the lost revenue reflects slower growth in the "
        r"income that households report, which rises \S+ with the tilt and \S+ without it\.",
    )
    assert printed == (low, high)
    assert (kept, poverty_kept) == (
        paper["RapidShareKeptPct"],
        paper["RapidPovGainKeptPct"],
    )
    assert 45 <= remain[0] <= 55 and 0 < remain[1] < 50
    context = run["baseline"]["context"]
    assert context["modelled_labor_share"] > prop_row["scenario"]["baseline_labor_share"]
    income = [row["market_income_change_b"] for row in (prop_row, fixed_row)]
    _prints((shifted, fixed), income)
    assert income[0] < income[1]
    growth = {row["scenario"]["annual_gdp_growth"] for row in (prop_row, fixed_row)}
    assert len(growth) == 1

    _memo_has(
        r"\*\*2\. In Rapid, poverty falls if AI narrows the wage distribution and rises "
        r"if AI widens it\.\*\*"
    )
    assert _pnum(paper, "RapidCompPovPp") < 0 < _pnum(paper, "RapidExpPovPp")
    low, high, spread, fall, rise = _memo_has(
        r"We estimate that net revenue rises \$(\d+)B if the spread of wages narrows and "
        r"\$(\d+)B if it widens\. The second gain exceeds the first by (\d+)%\. Poverty "
        r"falls ([\d.]+) points in the first case and rises ([\d.]+) points in the second"
    )
    revenue, poverty = _sizes(run, ("Rapid / compressive", "Rapid / expansive"))
    narrow, wide = revenue.values()
    _prints((low, high, spread), (narrow, wide, 100 * (wide / narrow - 1)))
    assert 0 < narrow < wide
    assert spread == paper["RapidRevRelMovePct"]
    _prints(
        (fall, rise), (-poverty["Rapid / compressive"], poverty["Rapid / expansive"]), 2
    )

    none, full, full_again, span, span_again, scenarios = _memo_has(
        r"\*\*3\. If households realized none of AI's new capital income and the spread "
        r"of wages held, governments' net revenue would rise \$(\d+)B in Rapid, not "
        r"\$(\d+)B\.\*\* Our \$(\d+)B estimate assumes that households realize the same "
        r"share of new capital income as they do of capital income today\. When we lower that share to zero, the estimate falls by about \$(\d+)B\. We don't expect a share that low, "
        r"because owners owe tax on pass-through profits whether or not the business pays them out, and retirees "
        r"generally owe tax on what they withdraw from pensions and traditional retirement accounts\. The \$(\d+)B nearly matches the \$(\d+)B between our Rapid and Slow estimates, which differ in both growth and "
        r"the shift toward capital\."
    )
    assert float(none) == _pnum(paper, "RealZeroRev")
    assert float(full) == float(full_again) == _pnum(paper, "RealFullRev")
    assert span == span_again == paper["RealFullLessZeroB"]
    assert scenarios == paper["ScenarioSpanB"]
    (zero,) = [
        r["total_rev_change_b"]
        for r in run["sensitivities"]["realization"]
        if r["scenario"]["realization_rate"] == 0
    ]
    slow = _grid_row(run, "Slow / proportional")
    moves = [prop_row["total_rev_change_b"] - x for x in (zero, slow["total_rev_change_b"])]
    _prints((none, span, scenarios), (zero, *moves))
    # "Nearly matches": less, by under 15%.
    assert 0.85 < moves[0] / moves[1] < 1
    # Slow and Rapid differ in growth and in the size of the shift.
    slow, rapid = slow["scenario"], prop_row["scenario"]
    assert slow["annual_gdp_growth"] < rapid["annual_gdp_growth"]
    assert slow["target_labor_share"] > rapid["target_labor_share"]


def test_opening_paragraph(run, paper):
    """Revenue and poverty in the four Rapid cases, each with its direction."""
    growth, equal, shifted, rate, first, second, wider, narrower = _memo_has(
        r"If AI speeds real GDP growth to ([\d.]+)% a year and raises labor and capital "
        r"income at the same rate, we estimate that governments' net revenue in 2030 would exceed its level on the Congressional Budget Office's \(CBO's\) growth path, about 1\.9% a year, by (\$\d+B)\. If income also shifts toward capital, as economists expect "
        r"under rapid AI progress, the gain falls to (\$\d+B)\. On CBO's path, we estimate a poverty rate of ([\d.]+%) by the Supplemental Poverty "
        r"Measure \(SPM\)\. It falls ([\d.]+) percentage points in the first case and "
        r"([\d.]+) points in the second\. The spread of wages can matter more for poverty\. "
        r"The Budget Lab at Yale assumes how far AI might widen or narrow that spread, and notes how "
        r"little evidence bears on the size\. With those assumed changes and the shift toward capital, "
        r"poverty rises ([\d.]+) points if AI widens the spread and falls ([\d.]+) points if AI narrows it\."
    )
    labels = ("Rapid / shares fixed", PROP, "Rapid / expansive", "Rapid / compressive")
    revenue, poverty = _sizes(run, labels)
    _prints((equal, shifted), (revenue[labels[0]], revenue[PROP]))
    assert 0 < revenue[PROP] < revenue[labels[0]]
    assert rate == f"{run['baseline']['spm_poverty_rate']:.1%}"
    printed = [float(x) for x in (first, second, wider, narrower)]
    moves = [sign * poverty[label] for sign, label in zip((-1, -1, 1, -1), labels)]
    assert min(moves) > 0
    assert printed == [round(move, 2) for move in moves]
    # "Can matter more": the wage cases lie further apart than the first two cases.
    assert moves[2] + moves[3] > moves[0] - moves[1] > 0
    # The first case moves both kinds of income at one rate.
    both = _grid_row(run, labels[0])["scenario"]
    assert both["labor_growth"] == pytest.approx(both["capital_growth"], abs=1e-12)

    (baseline,) = _memo_has(r"growth path, about ([\d.]+)% a year, by")
    (fastest,) = _memo_has(
        r"CBO's path already includes a small effect from AI\. Growth of ([\d.]+)% is the "
        r"fastest of the three scenarios we run, which we call Rapid\. Net revenue counts "
        r"income and payroll taxes, less refundable credits and benefits\. It leaves out corporate, sales and property taxes, and health programs such as Medicaid\. "
        r"We keep every worker employed and hold poverty thresholds at their baseline values, so our "
        r"poverty estimates leave out job losses and any rise in the poverty line\."
    )
    assert growth == fastest == paper["InputRapidGrowthPct"]
    speeds = [row["scenario"]["annual_gdp_growth"] for row in run["scenarios"]]
    assert float(growth) == round(100 * max(speeds), 1)
    assert all(_grid_row(run, x)["scenario"]["annual_gdp_growth"] == max(speeds) for x in labels)
    total = _cbo_growth_factor(run)
    average = total ** (1 / 5) - 1
    assert float(baseline) == round(100 * average, 1)
    path = _memo_has(r"CBO's real GDP path of ([\d.]+)% in 2026 and ([\d.]+)% a year after")
    _prints(path, CBO_GROWTH_PCT, 1)


def _excess_without_corporate(cases):
    """The same, leaving out the corporate estimate that both totals share."""
    rapid = [cases["Rapid", case] for case in SPREADS]
    return [
        100 * (bridge.ratio(both["ours"], both["full_year"], "microsim_total") - 1)
        for both in rapid
    ]


def _less_the_corporate_estimate(cases, totals):
    """Excesses in percent for totals that hold the shared corporate estimate."""
    sides = {case: cases["Rapid", case]["full_year"] for case in SPREADS}
    return [
        100 * ((totals[case] - side["cit"]) / (side["total"] - side["cit"]) - 1)
        for case, side in sides.items()
    ]


def test_openings_compare_the_models_with_and_without_corporate_tax(run, theirs, cases):
    """Each opening gives our three excesses over the Budget Lab first on the taxes
    both models calculate, then with the corporate estimate that both totals share."""
    without, both = _excess_without_corporate(cases), _excess(cases)
    assert all(0 < b < a for a, b in zip(without, both))
    *printed, x, y, z = _memo_has(
        r"we count federal income and payroll tax over the same twelve months\. In Rapid "
        r"with the shift toward capital, our totals exceed the Budget Lab's by (\d+)% when "
        r"wages compress, (\d+)% when the spread holds and (\d+)% when wages spread\. The "
        r"Budget Lab's payroll tax includes the Additional Medicare Tax, which ours leaves "
        r"out here\. If we added it to ours, the gaps would be (\d+)%, (\d+)% and (\d+)%\. The "
        r"Budget Lab also estimates corporate tax, which our model leaves out\. When we add its (\$\d+B) to both totals, the (\d+)%, (\d+)% and (\d+)% narrow to (\d+)%, (\d+)% "
        r"and (\d+)%\."
    )
    medicare = bridge.load_additional_medicare(run)
    with_medicare = [
        100
        * (
            bridge.ratio(
                case["ours_with_additional_medicare"], case["full_year"], "microsim_total"
            )
            - 1
        )
        for case in (
            bridge.compare(run, theirs, "Rapid", spread, medicare) for spread in SPREADS
        )
    ]
    assert all(abs(a - b) < 4 for a, b in zip(without, with_medicare))
    wedge = printed.pop(6)
    _prints(printed, without + with_medicare + without)
    _prints(
        _says(
            "analysis/AI_SCENARIOS.md",
            r"our Rapid totals exceed the Budget Lab's by (\d+)% \(compressive\), (\d+)% "
            r"\(proportional\) and (\d+)% \(expansive\), or by (\d+)%, (\d+)% and (\d+)% with "
            r"that tax added to ours\.",
        ),
        without + with_medicare,
    )
    _prints((x, y, z), both)
    wedges = {cases["Rapid", c][side]["cit"] for c in SPREADS for side in ("ours", "full_year")}
    assert {round(w) for w in wedges} == {_num(wedge)}
    printed = _says(
        "paper/sections/intro.tex",
        r"count federal income and payroll tax on both sides\. Our totals in Rapid with the "
        r"forecast tilt exceed the Budget Lab's by (\d+)% when wages compress, (\d+)% when "
        r"they scale proportionally and (\d+)% when they spread out\. The Budget Lab's "
        r"payroll tax includes the Additional Medicare Tax, which ours leaves out\. Adding "
        r"it to ours would move each gap by less than 4 points\. Adding the Budget "
        r"Lab's corporate tax estimate to both totals narrows the gaps to (\d+)%, (\d+)% "
        r"and (\d+)%\.",
    )
    _prints(printed, without + both)
    printed = _says(
        "paper/main.tex",
        r"When we count federal income and payroll tax over the same full year, our totals in "
        r"Rapid with the tilt exceed the Budget Lab's by (\d+)% when wages compress, (\d+)% "
        r"when every wage grows at the same rate and (\d+)% when wages spread out\. Its "
        r"payroll tax includes the Additional Medicare Tax, and adding that tax to ours would "
        r"move each gap by less than 4 points\. Adding "
        r"the Budget Lab's corporate tax estimate to both totals narrows the gaps to "
        r"(\d+)%, (\d+)% and (\d+)%\.",
    )
    _prints(printed, without + both)
    # Their payroll line holds the Additional Medicare Tax and ours doesn't.
    for path in (*COMPARISONS, "paper/main.tex", "paper/sections/intro.tex"):
        assert "same federal taxes" not in _plain(path), path
    _says(
        "analysis/AI_SCENARIOS.md",
        r"Because both use one calibration, any difference that remains once we count the "
        r"same taxes over the same period comes from the models, their data and how each spreads "
        r"the added income across people\.",
    )


def test_the_abstracts_figures_and_directions(run, data_tests):
    """Recalculated from the run, so a wrong macro fails as a wrong digit would."""
    rows = {
        case: _grid_row(run, f"Rapid / {case}") for case in (*SPREADS, "shares fixed")
    }
    revenue = {case: row["total_rev_change_b"] for case, row in rows.items()}
    poverty = {case: _pov_pp(run, row) for case, row in rows.items()}
    paid_out = {
        case: row["refundable_credits_change_b"] + row["benefits_change_b"]
        for case, row in rows.items()
    }
    cut, fall = _says(
        "paper/main.tex",
        r"Rapid growth raises net revenue by (\S+B) and cuts Supplemental Poverty Measure "
        r"\(SPM\) poverty by ([\d.]+) percentage points\.",
    )
    _prints([cut], [revenue["shares fixed"]])
    _prints([fall], [-poverty["shares fixed"]], 2)
    kept = _says(
        "paper/main.tex",
        r"When income tilts toward capital as forecast and every wage grows at the same "
        r"rate, (\d+)% of that revenue gain remains, and SPM poverty falls ([\d.]+) points "
        r"\(95% sampling interval ([\d.]+) to ([\d.]+)\)\. Most of the lost revenue reflects "
        r"slower growth in the income that households report\.",
    )
    _prints(kept[:1], [100 * revenue["proportional"] / revenue["shares fixed"]])
    interval = data_tests[2]["sampling"]["interval_95_points"]
    _prints(kept[1:], (-poverty["proportional"], *sorted(-x for x in interval)), 2)
    # "Most": the income that never appears, taxed at the lower of the two rates.
    income = {case: row["market_income_change_b"] for case, row in rows.items()}
    lower = min(revenue[c] / income[c] for c in ("proportional", "shares fixed"))
    lost = revenue["shares fixed"] - revenue["proportional"]
    assert lower * (income["shares fixed"] - income["proportional"]) > lost / 2
    (once,) = _says(
        "paper/main.tex",
        r"The model version we use counts population growth twice\. Counting it once lowers "
        r"the \S+B to (\S+B)\.",
    )
    _prints([once], [_fix("population_growth", run)[1][PROP][0]])
    falls, low, rises, high = _says(
        "paper/main.tex",
        r"With the same tilt toward capital, SPM poverty falls ([\d.]+) points and revenue "
        r"rises (\S+B) if AI narrows the spread of wages\. If AI widens it, poverty rises "
        r"([\d.]+) points and revenue rises (\S+B)\.",
    )
    _prints((falls, rises), (-poverty["compressive"], poverty["expansive"]), 2)
    _prints((low, high), (revenue["compressive"], revenue["expansive"]))
    (share,) = _says(
        "paper/main.tex",
        r"Between those two cases, governments pay out (\d+)% of the difference in tax "
        r"collections as benefits and refundable credits, and the state tax gain nearly "
        r"doubles\.",
    )
    transfers, net = (x["expansive"] - x["compressive"] for x in (paid_out, revenue))
    _prints([share], [100 * transfers / (transfers + net)])
    # The December build's figure, typed by hand.
    was, becomes = _says(
        "paper/main.tex",
        r"Our microdata, built in July 2026, hold almost no tax returns with income above "
        r"\$10 million\. On our December 2026 build, which includes such returns but "
        r"overstates rental income, the (\S+B) gain in Rapid with every wage growing at the same rate becomes (\S+B), and every "
        r"revenue and poverty change keeps its direction in all twelve cases, four for each scenario\.",
    )
    published, _, data = data_tests
    later = _changes(data["later_build"]["scenarios"])
    _prints((was, becomes), (published[PROP][0], later[PROP][0]))
    assert len(later) == 12 and _keeps_direction(published, later)
    rent = data["later_build"]["rental_and_royalty_2024_net_b"]
    assert rent["dec16"] > 1.5 * rent["irs_target"]
    none, full = _says(
        "paper/main.tex",
        r"if every wage grows at the same rate, Rapid raises (\S+B) when they realize none "
        r"of it and (\S+B) when they realize it at today's rate\.",
    )
    (zero,) = [
        r["total_rev_change_b"]
        for r in run["sensitivities"]["realization"]
        if r["scenario"]["realization_rate"] == 0
    ]
    _prints((none, full), (zero, revenue["proportional"]))


def test_the_papers_revision_notes(run):
    """Each figure in the paper's two notes, recalculated from the run it describes."""
    path = "paper/main.tex"
    july, earlier, published = (
        json.loads(source.read_text()) for source in (JULY_RUN, EARLIER_RUN, BUILD_P_RUN)
    )
    (date,) = _says(path, r"every scenario on the corrected inputs on (\d+ \w+ \d{4}) \(UTC\)\.")
    ran = datetime.strptime(date, "%d %B %Y").date().isoformat()
    assert ran == run["metadata"]["run_date"]
    _says(
        path,
        r"In the compressive cases AI narrows the spread of wages, in the expansive cases it "
        r"widens it, and in the proportional cases every wage grows at the same rate\. "
        r"Holding the model, data and code fixed, the new inputs change these results for "
        r"Rapid with a proportional wage spread:",
    )
    now, then = (_grid_row(doc, PROP) for doc in (run, july))
    labor = [100 * row["scenario"]["labor_growth"] for row in (now, then)]
    printed = _says(
        path, r"Labor income grows ([\d.]+)%; it fell ([\d.]+)% on the July inputs\."
    )
    _prints(printed, (labor[0], -labor[1]), 2)
    revenue = [row["total_rev_change_b"] for row in (now, then)]
    kept = [
        100 * amount / _grid_row(doc, "Rapid / shares fixed")["total_rev_change_b"]
        for amount, doc in zip(revenue, (run, july))
    ]
    printed = _says(
        path,
        r"Net revenue rises (\S+B), up from (\S+B), so (\d+)% of the gain with shares fixed "
        r"remains, up from (\d+)%\.",
    )
    _prints(printed, (*revenue, *kept))
    assert revenue[0] > revenue[1] and kept[0] > kept[1]
    printed = _says(
        path, r"SPM poverty falls ([\d.]+) points; it rose ([\d.]+) points on the July inputs\."
    )
    _prints(printed, (-_pov_pp(run, now), _pov_pp(july, then)), 2)
    zero = [
        r["total_rev_change_b"]
        for doc in (run, july)
        for r in doc["sensitivities"]["realization"]
        if r["scenario"]["realization_rate"] == 0
    ]
    printed = _says(
        path,
        r"Revenue rises (\S+B) even if households realize none of the added capital income\. "
        r"On the July inputs it fell (\S+B) in that case",
    )
    _prints(printed, (zero[0], -zero[1]))

    def paid_out(doc):
        """Transfers' share of the gap in gross taxes between the Rapid wage cases."""
        low, high = (_grid_row(doc, f"Rapid / {c}") for c in ("compressive", "expansive"))
        transfers, net = (
            sum(high[k] - low[k] for k in keys)
            for keys in (
                ("refundable_credits_change_b", "benefits_change_b"),
                ("total_rev_change_b",),
            )
        )
        assert transfers + net > 0
        return 100 * transfers / (transfers + net)

    printed = _says(
        path,
        r"Gross taxes are higher in the expansive Rapid case than in the compressive one\. "
        r"With these fixes and the new inputs, governments pay out (\d+)% of that difference "
        r"as benefits and refundable credits, against (\d+)% before\.",
    )
    _prints(printed, (paid_out(run), paid_out(earlier)))
    printed = _says(
        path,
        r"cut the share of the difference in gross taxes between the compressive and "
        r"expansive Rapid cases that governments pay out in transfers from (\d+)% to (\d+)%\.",
    )
    _prints(printed, (paid_out(published), paid_out(earlier)))
    assert paid_out(earlier) < paid_out(published)


def _revision_figures(run, workbook, period):
    """The revision table's rows, from one run and the grid with its inputs."""
    headline = bridge.compare(run, bridge.load_theirs(workbook), "Rapid", "expansive")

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
        "Rapid / proportional: revenue as a percentage of the shares-fixed case": round(
            100 * prop["total_rev_change_b"] / fixed["total_rev_change_b"]
        ),
        "Rapid / compressive: revenue": revenue("Rapid / compressive"),
        "Rapid / expansive: revenue": revenue("Rapid / expansive"),
        "Rapid / compressive: poverty, points": poverty("Rapid / compressive"),
        "Rapid / expansive: poverty, points": poverty("Rapid / expansive"),
        "Rapid, no new capital income realized: revenue": round(none_realized),
        "Rapid, excluding retirement income: revenue": round(excluding_retirement),
        "Moderate / proportional: revenue": revenue("Moderate / proportional"),
        "Rapid / expansive, Budget Lab accounting: our total": round(
            headline["ours"]["total"]
        ),
        "Rapid / expansive, Budget Lab accounting: the Budget Lab's total": round(
            headline[period]["total"]
        ),
    }


def test_revision_table(run):
    """Our earlier figures are the ones the previous version printed; current ones
    are this run's. The previous version printed the Budget Lab's fiscal-year
    receipts and this one prints a full year, and each cell says which it holds."""
    earlier = json.loads(EARLIER_RUN.read_text())
    before = _revision_figures(earlier, bridge.JULY_WORKBOOK, "fiscal_year")
    after = _revision_figures(run, bridge.THEIRS_PATH, "full_year")
    rows = _table("| Estimate | Earlier version | Now |")
    assert [r[0] for r in rows] == list(after)
    _memo_has(r"Rows that name no wage case keep the spread of wages unchanged\.")
    for doc in (earlier, run):
        kinds = doc["sensitivities"]
        for kind in ("realization", "capital_scope_excluding_retirement"):
            assert all(r["scenario"]["inequality_lambda"] == 1 for r in kinds[kind])
    for label, old, new in rows:
        periods = ("", "")
        if label.endswith("the Budget Lab's total"):
            periods = (" (fiscal-year receipts)", " (full year)")
        for cell, expected, period in zip((old, new), (before, after), periods):
            amount, bracket, rest = cell.partition(" (")
            assert bracket + rest == period, label
            assert _num(amount) == expected[label], label

    spreads = _memo_has(
        r"In Rapid, the revenue gain with wider wages now exceeds the gain with "
        r"compressed wages by (\d+)%, down from (\d+)%"
    )
    assert float(spreads[0]) < float(spreads[1])
    for text, doc in zip(spreads, (run, earlier)):
        wide = _grid_row(doc, "Rapid / expansive")["total_rev_change_b"]
        narrow = _grid_row(doc, "Rapid / compressive")["total_rev_change_b"]
        assert float(text) == round(100 * (wide / narrow - 1))


def test_changed_conclusions(run, paper):
    """Each conclusion the revision note says changed did change."""
    earlier = json.loads(EARLIER_RUN.read_text())
    prop = "Rapid / proportional"
    _memo_has(
        r"Four conclusions changed, all with the spread of wages unchanged:"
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
        r"Rapid raises revenue even if households realize none of the new capital "
        r"income\. We had reported a loss if they realized less than ([\d.]+)% of "
        r"today's share\."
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
        r"The choice between Slow and Rapid now moves revenue more than the choice "
        r"between full and zero realization\. We had reported the reverse\."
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
        r"When we leave taxable pensions and IRA withdrawals out of capital income, the Rapid estimate falls by (\d+)%\. We had reported half\."
    )
    assert cut == paper["RapidScopeCutPct"]

    def kept(doc):
        (scope,) = [
            r["total_rev_change_b"]
            for r in doc["sensitivities"]["capital_scope_excluding_retirement"]
            if r["scenario"]["name"] == "Rapid"
        ]
        return scope / _grid_row(doc, prop)["total_rev_change_b"]

    assert float(cut) == round(100 * (1 - kept(run)))
    assert round(kept(earlier), 1) == 0.5


def _fix(name, run):
    """One fix from fix_sizes.json, with its largest moves recalculated.

    The file maps each fix to the runs compared and the largest moves:

        {"what": ..., "fixes": {
            "code_errors": {
                "what": ..., "before": <run>, "after": <run>,
                "largest_moves": {"revenue_b": ..., "poverty_points": ...}},
            "population_growth": {
                ..., "income_excess_pct": ...}}}

    A <run> is the path of a committed scenario run, or an uncommitted one's
    totals: {"run": <url>, "metadata": {<bridge.RUN_FIELDS>}, "scenarios": [
    {"label": ..., "total_rev_change_b": ..., "spm_poverty_change_points": ...}]}.
    """
    if not FIX_SIZES.exists():
        pytest.skip(f"no {FIX_SIZES.name}")
    fix = json.loads(FIX_SIZES.read_text())["fixes"][name]

    def totals(source):
        if isinstance(source, str):
            doc = json.loads((ROOT / source).read_text())
            return {
                r["scenario"]["label"]: (r["total_rev_change_b"], _pov_pp(doc, r))
                for r in doc["scenarios"]
            }
        assert source["run"].startswith("https://github.com/PolicyEngine/")
        for field in bridge.RUN_FIELDS:
            assert source["metadata"][field] == run["metadata"][field], field
        return _changes(source["scenarios"])

    before, after = totals(fix["before"]), totals(fix["after"])
    assert PROP in after and after.keys() <= before.keys()
    moves = [
        max(abs(after[label][k] - before[label][k]) for label in after) for k in (0, 1)
    ]
    stated = fix["largest_moves"]
    assert [stated["revenue_b"], stated["poverty_points"]] == pytest.approx(
        moves, abs=1e-6
    )
    return fix, after


def test_revision_note_sizes_the_code_fixes(run):
    """On the July inputs, the previous code and this one differ only by them. The
    note gives the largest revenue move with shares fixed and in the other cases."""
    _memo_has(
        r"We kept the same model version and microdata, and we fixed three errors in our "
        r"scenario code, which we list below the table\."
    )
    _memo_has(r"These are the three errors we fixed in our scenario code\.")
    _says("paper/main.tex", r"We fixed three errors in our 2030 scenario code\.")
    fix, after = _fix("code_errors", run)
    assert len(after) == 12
    assert [ROOT / fix[k] for k in ("before", "after")] == [EARLIER_RUN, JULY_RUN]
    before = json.loads(EARLIER_RUN.read_text())
    before = {r["scenario"]["label"]: r["total_rev_change_b"] for r in before["scenarios"]}
    moves = {True: [], False: []}
    for label, (revenue, _) in after.items():
        moves[label.endswith("shares fixed")].append(abs(revenue - before[label]))
    assert len(moves[True]) == 3 and len(moves[False]) == 9
    *printed, poverty = _memo_has(
        r"On the Budget Lab's inputs before its correction, the three fixes together "
        r"move revenue estimates by up to \$([\d.]+)B with shares fixed and up to "
        r"\$([\d.]+)B in the other cases, and poverty changes by up to ([\d.]+) points\."
    )
    for text, largest in zip(printed, (max(moves[True]), max(moves[False])), strict=True):
        # A move of $10B or more prints in whole billions.
        assert float(text) == round(largest, 0 if largest >= 9.5 else 1)
        assert ("." in text) is (largest < 9.5)
    assert max(moves[True] + moves[False]) == pytest.approx(
        fix["largest_moves"]["revenue_b"], abs=1e-6
    )
    assert float(poverty) == round(fix["largest_moves"]["poverty_points"], 2)


def test_population_growth_size(run):
    """Every text prints the measured excess. The memo and the paper print the
    rerun that removes it beside the estimate it replaces."""
    fix, after = _fix("population_growth", run)
    assert ROOT / fix["before"] == RUN and len(after) == 12
    excess = fix["income_excess_pct"]
    # The rerun's capital income shows the same excess as the stated one.
    bases = [
        run["baseline"]["context"]["positive_capital_income_t"],
        fix["after"]["positive_capital_income_t"],
    ]
    assert bases[0] / bases[1] == pytest.approx(1 + excess / 100, rel=5e-4)
    for path in (*WRITE_UPS, "paper/sections/methodology.tex"):
        text = _plain(path)
        assert re.search(
            r"(version we use|1\.764\.6|model version),? counts population growth twice", text
        ), path
        (printed,) = _says(
            path,
            r"Total income in (?:the 2030 baseline|2030) (?:is )?therefore (?:exceeds the level that CBO's growth rates would give by )?([\d.]+)%(?: higher than CBO's growth rates would make it|\.)",
        )
        assert float(printed) == round(excess, 1) > 0, path
    revenue, poverty = after[PROP]
    assert poverty < 0 < revenue
    published = _grid_row(run, PROP)["total_rev_change_b"]
    for path, here, digits in zip(
        WRITE_UPS[:2], ("in this memo", "here"), (1, 2), strict=True
    ):
        printed = _says(
            path,
            r"count population growth once.*?When we counted it once [^.]*?, every "
            r"revenue and poverty change in (?:our|the) (?:12|twelve) cases kept its direction, "
            r"and baseline (?:SPM )?poverty rose from ([\d.]+)% to ([\d.]+)%\. .*?raised "
            rf"(\$\d+B), against (\$\d+B) {here}, and cut poverty by ([\d.]+) points, "
            r"against ([\d.]+)\.",
        )
        rates = run["baseline"]["spm_poverty_rate"], fix["after"]["baseline_spm_poverty_rate"]
        assert rates[0] < rates[1]
        _prints(printed[:2], [100 * rate for rate in rates], digits)
        _prints(printed[2:4], (revenue, published))
        _prints(printed[4:], (-poverty, -_pov_pp(run, _grid_row(run, PROP))), 2)


def test_population_growth_moves_every_case(run):
    """The write-ups say that no change turns round, and they give the two largest
    moves, which come in other cases than the headline one."""
    _, after = _fix("population_growth", run)
    before = {
        label: (_grid_row(run, label)["total_rev_change_b"], _pov_pp(run, _grid_row(run, label)))
        for label in after
    }
    assert all(a * b > 0 for label in after for a, b in zip(before[label], after[label]))
    moves = [
        {label: abs(after[label][k] - before[label][k]) for label in after} for k in (0, 1)
    ]
    fixed, compressed = "Rapid / shares fixed", "Rapid / compressive"
    assert [max(m, key=m.get) for m in moves] == [fixed, compressed]
    largest = [max(m.values()) for m in moves]
    for path, revenue, poverty in (
        (
            "ai-scenarios-memo.md",
            r"Other Rapid cases moved more\. With shares fixed, revenue rose (\$\d+B), against "
            r"(\$\d+B)\.",
            r"With compressed wages, poverty fell ([\d.]+) points, against ([\d.]+)\.",
        ),
        (
            "paper/sections/discussion.tex",
            r"The largest moves came in other Rapid cases\. Revenue with shares fixed rose "
            r"(\$\d+B), against (\$\d+B),",
            r"poverty in Rapid/compressive fell ([\d.]+) points, against ([\d.]+)\.",
        ),
    ):
        _prints(_says(path, revenue), (after[fixed][0], before[fixed][0]))
        _prints(_says(path, poverty), (-after[compressed][1], -before[compressed][1]), 2)
    for path, pattern in (
        (
            "analysis/AI_SCENARIOS.md",
            r"with population counted once, every revenue and poverty change in the 12 cases "
            r"keeps its direction, revenue changes move by up to (\$\d+B) \(Rapid / shares "
            r"fixed\), and poverty changes move by up to ([\d.]+) points \(Rapid / compressive\)",
        ),
    ):
        revenue, poverty = _says(path, pattern)
        assert (_num(revenue), _num(poverty)) == (round(largest[0]), round(largest[1], 2)), path
    assert all(0 < after[label][0] < before[label][0] for label in after)
    rates = [f"{x:.1%}" for x in (
        run["baseline"]["spm_poverty_rate"],
        _fix("population_growth", run)[0]["after"]["baseline_spm_poverty_rate"],
    )]
    most, was, now, poverty, *printed = _says(
        "src/components/AIScenarios.jsx",
        r"When we counted it once, every scenario's revenue gain fell, by up to (\$\d+B), and "
        r"our Rapid estimate if all wages change proportionally fell from (\$\d+B) to (\$\d+B)\. "
        r"Poverty changes moved by up to ([\d.]+) points, and baseline poverty rose from "
        r"([\d.]+%) to ([\d.]+%)\. Every revenue and poverty change kept its direction\.",
    )
    assert (_num(most), _num(poverty)) == (round(largest[0]), round(largest[1], 2))
    _prints((was, now), (before[PROP][0], after[PROP][0]))
    assert printed == rates
    *revenue, was, now, fell, deeper = _memo_has(
        r"The model version we use also counts population growth twice, which later versions "
        r"fix\. When we count it once, the (\$\d+B) falls to (\$\d+B) and the (\$\d+B) to (\$\d+B), baseline poverty rises from ([\d.]+%) to ([\d.]+%), and the ([\d.]+)-point fall in poverty deepens to ([\d.]+) points\."
    )
    _prints(revenue, (before[fixed][0], after[fixed][0], before[PROP][0], after[PROP][0]))
    assert [was, now] == rates
    _prints((fell, deeper), (-before[compressed][1], -after[compressed][1]), 2)


def test_page_states_the_income_excess(run):
    fix, _ = _fix("population_growth", run)
    (printed,) = _says(
        "src/components/AIScenarios.jsx", r"makes total income in 2030 ([\d.]+)% too high"
    )
    assert float(printed) == round(fix["income_excess_pct"], 1)


def test_comparison_with_population_counted_once(run, theirs, cases):
    """Our Rapid totals still exceed the Budget Lab's, by less in every wage case.
    Neither set of percentages includes the Additional Medicare Tax."""
    fix, _ = _fix("population_growth", run)
    totals = fix["budget_lab_accounting_rapid_b"]
    assert totals["period"] == bridge.FULL_YEAR
    here, once = [], []
    for case in ("compressive", "proportional", "expansive"):
        sides = bridge.compare(run, theirs, "Rapid", case)
        assert totals["before"][case] == pytest.approx(sides["ours"]["total"], abs=1e-6)
        assert totals["theirs"][case] == pytest.approx(sides["full_year"]["total"], abs=1e-6)
        here.append(100 * (totals["before"][case] / totals["theirs"][case] - 1))
        once.append(100 * (totals["after"][case] / totals["theirs"][case] - 1))
    assert all(0 < a < b for a, b in zip(once, here))
    three = r"(\d+)%, (\d+)% and (\d+)%"
    start = r"more than the Budget Lab's, and our Rapid totals exceed its totals by "
    without = _less_the_corporate_estimate(cases, totals["after"])
    published = _excess_without_corporate(cases)
    assert published == pytest.approx(_less_the_corporate_estimate(cases, totals["before"]))
    assert all(0 < a < b for a, b in zip(without, published))
    memo = _says(
        "ai-scenarios-memo.md",
        rf"{start}{three} without the corporate estimate, instead of {three}\. With that "
        rf"estimate they exceed its totals by {three}, instead of {three}\.",
    )
    _prints(memo, without + published + once + here)
    paper = _says(
        "paper/sections/reconciliation.tex",
        rf"{start}{three} without the corporate tax estimate, and by {three} with it\.",
    )
    _prints(paper, without + once)


def test_revision_note_withdraws_what_the_mixed_periods_showed(cases):
    """Set beside fiscal-year receipts, the previous version's estimates gave each
    of the three statements. Over the full year, none holds."""
    mixed, same, corrected = _memo_has(
        r"We had compared our full-year estimates with the Budget Lab's "
        r"fiscal-year receipts\. We put our total for Rapid with wider wages, corporate "
        r"estimate included, (\d+)% above "
        r"theirs\. On the same inputs, a full-year comparison gives (\d+)%, and on the "
        r"corrected inputs it gives (\d+)%\. Because of the same mismatch, we said that the two "
        r"models nearly matched on payroll tax, agreed on what the shift toward capital "
        r"costs, and differed on income tax by a nearly constant amount\. Full-year figures "
        r"support none of those findings\."
    )
    _says(
        "paper/main.tex",
        r"Earlier versions set our full-year estimates beside the Budget Lab's "
        r"fiscal-year receipts\. We therefore withdraw three findings: that the two "
        r"models agree on payroll tax, that they agree on what the tilt costs, and that "
        r"their income tax gap stays nearly constant across the wage cases",
    )
    earlier = _cases(
        json.loads(EARLIER_RUN.read_text()), bridge.load_theirs(bridge.JULY_WORKBOOK)
    )
    headline = {k: side["total"] for k, side in earlier["Rapid", "expansive"].items()}
    # The first difference is the one the earlier version printed, so it mixes the
    # periods that bridge.ratio refuses to mix.
    for printed, period in ((mixed, "fiscal_year"), (same, "full_year")):
        assert float(printed) == round(100 * (headline["ours"] / headline[period] - 1))
    _prints([corrected], [_excess(cases)[2]])
    for both, side, held in (
        (earlier, "fiscal_year", True),
        (earlier, "full_year", False),
        (cases, "full_year", False),
    ):
        payroll = max(
            abs(case["ours"]["payroll"] - case[side]["payroll"])
            for (_, spread), case in both.items()
            if spread != "shares fixed"
        )
        gaps = _gaps(both, "iit_net", side)
        tilts = [t / o for o, t in zip(_tilt(both, "ours"), _tilt(both, side))]
        assert (payroll < 10) is held, payroll
        assert ((max(gaps) - min(gaps)) / max(gaps) < 0.15) is held, gaps
        assert (max(tilts) < 1.2) is held, tilts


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
        r"State estimates can move by a larger share than national ones\. For example, "
        r"moving from our 22 July build to the 28 July build, with a software update, "
        r"raised New York's gain in Rapid from \$([\d.]+)B to \$([\d.]+)B\. Both runs held "
        r"the spread of wages unchanged and used the Budget Lab's inputs before its "
        r"correction\."
    )
    old = json.loads(BUILD_O_RUN.read_text())
    new = json.loads(BUILD_P_RUN.read_text())
    assert ny_old == paper["StabNYOld"]
    assert ny_new == paper["StabNYNew"]
    rows = [_grid_row(doc, PROP) for doc in (old, new)]
    for printed, row in zip((ny_old, ny_new), rows):
        assert float(printed) == round(row["state_deltas"]["NY"]["state_net_change_b"], 1)
        assert row["scenario"]["target_labor_share"] == 0.513  # AI-Fiscal v1.0.0
    assert 100 * (float(ny_new) / float(ny_old) - 1) > _pnum(paper, "StabMaxRelPct")
    # The two build dates the memo gives, and the software update.
    old, new = old["metadata"], new["metadata"]
    assert "20260722T" in old["certified_data_build_id"]
    assert "20260728T" in new["certified_data_build_id"]
    assert old["policyengine_version"] != new["policyengine_version"]


def test_revenue_rises_almost_in_a_straight_line(run):
    """No point on the grid lies over 1% of the range from the line."""
    _memo_has(r"Revenue rises almost in a straight line with the realized share\.")
    grid = sorted(
        (r["scenario"]["realization_rate"], r["total_rev_change_b"])
        for r in run["sensitivities"]["realization"]
    )
    assert [rate for rate, _ in grid] == [0, 0.25, 0.5, 0.75, 1]
    revenue = [amount for _, amount in grid]
    assert revenue == sorted(revenue)
    span = revenue[-1] - revenue[0]
    for rate, amount in grid:
        assert abs(amount - (revenue[0] + rate * span)) < 0.01 * span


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
        r"With the spread of wages unchanged, every estimate falls when we leave them out"
    )
    for r in run["sensitivities"]["capital_scope_excluding_retirement"]:
        full = _grid_row(run, f"{r['scenario']['name']} / proportional")
        assert r["total_rev_change_b"] < full["total_rev_change_b"]


def test_comparison_table_and_excess(cases):
    """Rapid's three wage cases, ours above theirs, over the same full year."""
    (heading, corporate) = _memo_has(
        r"\| ([^|]+) \| Fed income tax \(net\) \| Payroll \| ([^|]+) \| Total \|"
    )
    assert "full year 2030" in heading and corporate == "Corporate tax (Budget Lab)"
    rows = iter(_table("| Fed income tax (net) |"))
    for case in SPREADS:
        for who, side in (("PolicyEngine", "ours"), ("Budget Lab", "full_year")):
            label, *cells = next(rows)
            assert label == f"{case.capitalize()}, {who}"
            amounts = cases["Rapid", case][side]
            _prints(
                (c.strip("*") for c in cells),
                (amounts[k] for k in ("iit_net", "payroll", "cit", "total")),
            )
    assert next(rows, None) is None

    excess = _excess(cases)
    assert min(excess) > 0
    _prints(
        _memo_has(
            r"Our total exceeds the Budget Lab's by (\d+)% when wages compress, (\d+)% "
            r"when the spread holds and (\d+)% when wages spread\."
        ),
        excess,
    )
    published = _memo_has(
        r"The Budget Lab's own report gives (\S+B), (\S+B) and (\S+B) for the three "
        r"cases with the shift, as fiscal-year receipts\."
    )
    _prints(published, _rapid(cases, "fiscal_year", "total"))
    fixed = cases["Rapid", "shares fixed"]
    ours, them = (fixed[side]["total"] for side in ("ours", "full_year"))
    *without, a, b, more = _memo_has(
        r"Without the corporate estimate that both totals share, the gaps are (\d+)%, (\d+)% "
        r"and (\d+)%\. With shares fixed, our total, corporate estimate included, "
        r"is (\$\d+B) against the Budget Lab's "
        r"(\$\d+B), (\d+)% more\."
    )
    _prints(without, _excess_without_corporate(cases))
    _prints((a, b, more), (ours, them, 100 * (ours / them - 1)))
    *without, more = _says(
        "paper/sections/reconciliation.tex",
        r"Without the corporate tax estimate that both totals share, the gaps are (\d+)%, "
        r"(\d+)% and (\d+)%\. With factor shares fixed, our total with that estimate exceeds the Budget Lab's by "
        r"(\d+)%\.",
    )
    _prints(without, _excess_without_corporate(cases))
    _prints([more], [100 * (ours / them - 1)])


@pytest.mark.parametrize("path", [*COMPARISONS, "analysis/AI_SCENARIOS.md"])
def test_texts_say_how_the_periods_are_matched(path, cases, theirs):
    """The factor behind each full-year payroll figure is the one the texts give."""
    text = _plain(path)
    assert "receipts for fiscal year 2030" in text
    assert bridge.WITHHELD_SHARE == 0.75
    if path == "analysis/AI_SCENARIOS.md":
        _says(
            path,
            r"takes three-quarters of the fiscal year's payroll tax and withheld income "
            r"tax from 2030 and a quarter from 2029\.",
        )
    else:
        _says(
            path,
            r"takes a quarter of the fiscal year's payroll tax and withheld income tax "
            r"from 2029\. The Budget Lab's runs change incomes only in 2030, so its receipts "
            r"count three-quarters of the change in those taxes\.",
        )
    (share,) = _says(path, r"payroll (?:tax )?change by ([\d.]+\d)")
    assert float(share) == bridge.WITHHELD_SHARE
    for cell in theirs.itertuples():
        side = bridge.their_side(cell)
        assert side["fiscal_year"]["payroll"] == pytest.approx(
            float(share) * side["full_year"]["payroll"], abs=1e-9
        )
    # The corporate estimate is the same amount for either period.
    _says(path, r"corporate estimate needs no conversion")
    for case in cases.values():
        assert case["full_year"]["cit"] == case["fiscal_year"]["cit"] == case["ours"]["cit"]


def _excess(cases):
    """How far our Rapid total exceeds theirs in each wage case, in percent."""
    rapid = [cases["Rapid", case] for case in SPREADS]
    return [
        100 * (bridge.ratio(both["ours"], both["full_year"], "total") - 1) for both in rapid
    ]


def test_paper_excess_over_the_budget_lab(cases):
    printed = _says(
        "paper/sections/reconciliation.tex",
        r"Our totals in Rapid exceed the Budget Lab's by (\d+)% when wages compress, (\d+)% "
        r"when they scale proportionally and (\d+)% when they spread out",
    )
    _prints(printed, _excess(cases))


def test_the_papers_headline_case(cases):
    """Rapid/expansive raises the most of the Budget Lab's as-forecast cases."""
    case = cases["Rapid", "expansive"]
    _prints(
        _says(
            "paper/sections/reconciliation.tex",
            r"In Rapid/expansive, we estimate (\S+B) against the Budget Lab's (\S+B) ",
        ),
        (case["ours"]["total"], case["full_year"]["total"]),
    )
    _says(
        "paper/sections/reconciliation.tex",
        r"Rapid/expansive, the Budget Lab's highest-revenue case with the forecast tilt",
    )
    for side in ("full_year", "fiscal_year"):
        totals = {k: c[side]["total"] for k, c in cases.items() if k[1] != "shares fixed"}
        assert len(totals) == 9
        assert max(totals, key=totals.get) == ("Rapid", "expansive")


NO_INCOME_TAX = {  # the states without a personal income tax in 2030
    "Alaska": "AK",
    "Florida": "FL",
    "Nevada": "NV",
    "New Hampshire": "NH",
    "South Dakota": "SD",
    "Tennessee": "TN",
    "Texas": "TX",
    "Wyoming": "WY",
}


def test_states_named_match_the_run(run, paper):
    """The five largest gains, in order, and the eight states without an income
    tax. In Alaska only state-funded benefits move, by an amount that rounds to zero."""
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
    count, zeros = _memo_has(
        r"(\w+) states levy no personal income tax in 2030\. In the taxes this state total counts, we estimate no change for (.*?)\."
    )
    untaxed_states = re.split(r", | and ", zeros)
    assert sorted(untaxed_states) == sorted(NO_INCOME_TAX)
    assert count == {7: "Seven", 8: "Eight", 9: "Nine"}[len(untaxed_states)]
    zeros = [state for state in untaxed_states if state != "Alaska"]
    assert sorted(zeros) == sorted(re.split(r", | and ", paper["ZeroStatesList"]))
    # No scenario moves state tax in those eight, and each moves it in the rest.
    for row in run["scenarios"]:
        deltas = row["state_deltas"]
        untaxed = {s for s, d in deltas.items() if d["state_tax_change_b"] == 0}
        assert untaxed == set(NO_INCOME_TAX.values()), row["scenario"]["label"]
    deltas = _grid_row(run, "Rapid / proportional")["state_deltas"]
    assert all(deltas[NO_INCOME_TAX[z]]["state_net_change_b"] == 0 for z in zeros)
    assert abs(deltas["AK"]["state_net_change_b"]) < 0.05


def test_every_text_says_the_data_hold_no_capital_losses():
    """The IRS counted $29.355B of deductible net capital losses on 13,833,037
    returns for 2023 (Publication 1304, Table 1.4)."""
    amount, returns = f"${29.355:.1f}B", f"{13_833_037 / 1e6:.1f} million returns"
    for path, holds in (
        ("ai-scenarios-memo.md", "The July build holds no capital losses."),
        ("analysis/AI_SCENARIOS.md", "The build holds no capital losses,"),
        ("paper/sections/discussion.tex", "The microdata hold no capital losses."),
    ):
        text = (ROOT / path).read_text().replace("\\$", "$").replace("~", " ")
        text = " ".join(text.split()).replace("haven't", "have not")
        start = text.index(holds)
        passage = text[start : start + 420]
        assert f"{amount} of deductible net capital losses on {returns}" in passage, path
        assert "2023" in passage and "at most $3,000 of net losses a year" in passage
        assert "have not measured how leaving them out affects" in passage, path
    panel = (ROOT / "src/components/AIScenarios.jsx").read_text()
    assert "of capital losses, which our microdata leave out," in " ".join(panel.split())


def test_run_details_match_the_metadata(run, paper):
    date, version, runner, commit, built = _memo_has(
        r"We ran these scenarios on (\d+ \w+ \d{4}) \(UTC\) with policyengine-us "
        r"\[([\d.]+)\]\(.*?\), policyengine ([\d.]+) and Microcosm's US 2024 build p "
        r"\(commit `(\w+)`, (\d+ \w+ \d{4})\)"
    )
    assert datetime.strptime(date, "%d %B %Y").date().isoformat() == (
        run["metadata"]["run_date"]
    )
    assert version == paper["ModelVersion"]
    assert runner == paper["RunnerVersion"]
    assert commit == paper["DataBuildShort"]
    assert built == paper["DataBuildDate"]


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
        r"Security cap \(\$([\d,]+) in 2030\)\. In the baseline, ([\d.]+)% of people "
        r"with wages have wages above the cap, and ([\d.]+)% of wages fall above it",
        ["SSCap", "ShareWorkersAboveCapPct", "ShareWagesAboveCapPct"],
    ),
    (
        r"grows by the same ([\d.]+)% in all three Rapid cases that follow the forecast "
        r"shift, so the move in payroll tax from (\S+B) to (\S+B) comes from",
        ["RapidCompLaborPct", "RapidCompPayroll", "RapidExpPayroll"],
    ),
    (
        r"On our own measure of net revenue, (\d+)% of the Rapid gain remains, against "
        r"(\d+)% in the table\.",
        ["KeptHouseholdRapidPct", "KeptMatchedRapidPct"],
    ),
    (
        r"households' market income rises \$(\d+)B with the forecast shift and "
        r"\$([\d,]+)B with shares fixed",
        ["RapidPropMarketDelta", "RapidFixedMarketDelta"],
    ),
    (
        r"would add about \$(\d+)B at any realized share and bring the total at 0% to "
        r"about (\$\d+B)",
        ["TheirRapidCit", "RealZeroAllIn"],
    ),
    (
        r"Poverty stays between ([\d.]+)% and ([\d.]+)% at every share, so the added",
        ["RealPovMinPct", "RealPovMaxPct"],
    ),
    (
        r"gross tax collections rise by \$(\d+)B\. Benefits and refundable credits also "
        r"rise, by \$(\d+)B, and absorb (\d+)% of that difference",
        ["GrossTaxSwing", "TransferSwing", "TransferAbsorbPct"],
    ),
    (
        r"Benefit programs, which the Budget Lab doesn't model, account for \$(\d+)B of the \$(\d+)B\. Governments spend "
        r"\$(\d+)B less on them when wages compress, because low earners earn more, and "
        r"\$(\d+)B more when wages spread, because low earners earn less\.",
        ["BenefitSwing", "TransferSwing", "-RapidCompBenefits", "RapidExpBenefits"],
    ),
    (
        r"SNAP accounts for \$(\d+)B of that range \((−\$\d+B) to (\+\$\d+B)\) and SSI "
        r"for \$(\d+)B\. In Moderate, benefit spending ranges from (−\$\d+B) to "
        r"(\+\$\d+B)",
        ["SnapSwing", "RapidCompSnap", "RapidExpSnap", "SsiSwing", "ModCompBenefits",
         "ModExpBenefits"],
    ),
    (r"Refundable credits, which the Budget Lab models at the federal level, account for the other \$(\d+)B", ["CreditSwing"]),
    (
        r"states collect (\$\d+B) more in Rapid when the spread of wages holds, counting income "
        r"and use taxes and Washington's tax on capital gains\. We count no sales, property, corporate "
        r"or severance taxes, so we leave out any change in what states collect through them\. Our net revenue also counts state payroll taxes, which this state total leaves out\. The states' "
        r"gain nearly doubles from (\$\d+B) when wages compress to (\$\d+B) when wages "
        r"spread",
        ["RapidPropState", "RapidCompState", "RapidExpState"],
    ),
    # Washington's modeled receipts also include its tax on millionaires.
    (r"Washington collects (\$[\d.]+B) more from the two", ["WAState"]),
    (
        r"to the \$([\d.]+)B of corporate tax that CBO projects for 2030\. That gives "
        r"\$(\d+)B in the three Rapid cases with the shift toward capital and ",
        ["TheirCitAnchorB", "TheirRapidCit"],
    ),
]


def _expected(paper, name):
    sign = -1 if name.startswith("-") else 1
    return sign * float(paper[name.lstrip("-")].replace(",", ""))


@pytest.mark.parametrize("pattern,names", PROSE, ids=[n[0] for _, n in PROSE])
def test_memo_prose_figures_match_the_paper(paper, pattern, names):
    groups = _memo_has(pattern)
    assert len(groups) == len(names)
    for text, name in zip(groups, names):
        assert _num(text) == _expected(paper, name), name


def test_the_three_rapid_cases_share_one_labor_total(run):
    """So the move in payroll tax between them comes from the spread alone."""
    _memo_has(
        r"so the move in payroll tax from \S+B to \S+B comes from the spread of wages "
        r"alone\."
    )
    growth = [
        _grid_row(run, f"Rapid / {case}")["diagnostics"]["achieved_labor_growth"]
        for case in SPREADS
    ]
    assert max(growth) - min(growth) < 1e-8


def test_baseline_shares_and_capital_base(run):
    """Two figures the paper's macros print at another precision."""
    (labor_share,) = _memo_has(r"in 2030, down from ([\d.]+)%")
    scenario = _grid_row(run, "Rapid / proportional")["scenario"]
    assert float(labor_share) == round(100 * scenario["baseline_labor_share"], 1)


def test_starting_capital_income(run, their_inputs):
    """Our base is larger than theirs, with and without the population growth that
    our baseline counts twice, and every text gives the same excess."""
    fix, _ = _fix("population_growth", run)
    their_base = their_inputs["y0_k_B"] / 1000
    ours = run["baseline"]["context"]["positive_capital_income_t"]
    once = fix["after"]["positive_capital_income_t"]
    excess, smaller = (100 * (base / their_base - 1) for base in (ours, once))
    # The double count explains part of the excess, and not all of it.
    assert 0 < smaller < excess
    for path, digits, pattern in (
        (
            "ai-scenarios-memo.md",
            2,
            r"We start from more capital income,.*?Our baseline holds (\$[\d.]+T) of capital "
            r"income before losses, (\d+)% more than the Budget Lab's (\$[\d.]+T), which nets "
            r"out some losses\. Part of that difference comes from an error in our baseline, "
            r"which counts population growth twice, as we describe under Limits\. Without "
            r"it, our base falls to (\$[\d.]+T), (\d+)% more than the Budget Lab's, and",
        ),
        (
            "paper/sections/reconciliation.tex",
            1,
            r"We start from more capital income\. Our 2030 baseline holds (\$[\d.]+T) before "
            r"losses, (\d+)% more than the Budget Lab's (\$[\d.]+T), which nets out some "
            r"losses\. Our baseline counts population growth twice \(Section [^)]*\)\. "
            r"Without that error, our base falls to (\$[\d.]+T), (\d+)% more than the Budget "
            r"Lab's, and",
        ),
        (
            "analysis/AI_SCENARIOS.md",
            2,
            r"Our baseline capital income is (\$[\d.]+T) before losses\."
            r"(?=.*?so ours is (\d+)% larger\.) The Budget Lab's is (\$[\d.]+T) net of some "
            r"losses .*?Counting population growth once would cut ours to (\$[\d.]+T), (\d+)% "
            r"more\.",
        ),
    ):
        base, more, them, without, still_more = _says(path, pattern)
        assert _num(base) == round(ours, digits), path
        assert _num(without) == round(once, 2), path
        _prints((more, still_more), (excess, smaller))
        assert _num(them) == round(their_base, 2), path
    (more,) = _says(
        "paper/sections/intro.tex",
        r"Our capital base is (\d+)% larger, partly because we measure it before losses while "
        r"the Budget Lab nets some out, and partly because our baseline counts population "
        r"growth twice\. We also estimate more tax on each added dollar\.",
    )
    _prints([more], [excess])
    # The two write-ups that set the base beside our labor income.
    labor = run["baseline"]["context"]["positive_labor_income_t"]
    for path in WRITE_UPS[1:]:
        printed = _says(
            path, r"record (\$[\d.]+T) of labor income and (\$[\d.]+T) of capital income"
        )
        _prints(printed, (labor, ours), 1)


@pytest.mark.parametrize("path", [*COMPARISONS, "analysis/AI_SCENARIOS.md"])
def test_payroll_moves_less_in_ours_as_wages_spread(path, run, cases):
    """The claim holds with and without the Additional Medicare Tax in ours."""
    text = _plain(path)
    assert re.search(
        r"[Pp]ayroll tax falls (as the spread of wages widens, and it falls )?by less in "
        r"our estimates than in the Budget Lab's",
        text,
    )
    ours, them = (_rapid(cases, side, "payroll") for side in ("ours", "full_year"))
    for amounts in (ours, them):
        assert amounts == sorted(amounts, reverse=True)
    assert 0 < ours[0] - ours[2] < them[0] - them[2]
    assert re.search(
        r"Budget Lab's payroll (figures|line) includes? the Additional Medicare Tax"
        r"(\. Our payroll figures and totals in this section leave it out|, and ours leaves "
        r"it out)",
        text,
    )
    medicare = bridge.load_additional_medicare(run)
    assert medicare is not None, "every text prints amounts with that tax added"
    added = [o + medicare[f"Rapid / {c}"] for o, c in zip(ours, SPREADS)]
    assert 0 < added[0] - added[2] < them[0] - them[2]

    # With labor income growing faster, ours is the larger.
    labor = [
        _grid_row(run, f"Rapid / {c}")["scenario"]["labor_growth"]
        for c in ("proportional", "shares fixed")
    ]
    assert labor[0] < labor[1]
    fixed = [
        cases["Rapid", "shares fixed"][side]["payroll"] for side in ("ours", "full_year")
    ]
    with_tax = fixed[0] + medicare["Rapid / shares fixed"]
    excess = [100 * (amount / fixed[1] - 1) for amount in (fixed[0], with_tax)]
    pattern = {
        "ai-scenarios-memo.md": (
            r"With shares fixed, where labor income grows faster, our (\S+B) exceeds the "
            r"Budget Lab's (\S+B) by (\d+)%"
        ),
        "paper/sections/reconciliation.tex": (
            r"in Rapid with shares fixed, our (\S+B) payroll gain exceeds the Budget Lab's "
            r"(\S+B) by (\d+)%"
        ),
        "analysis/AI_SCENARIOS.md": (
            r"With factor shares fixed in Rapid, our payroll gain exceeds the Budget Lab's by (\d+)%"
        ),
    }[path]
    pattern += r", or by (\d+)% (?:when we add that tax to ours|with that tax added)\."
    assert min(excess) > 0
    amounts = [] if path == "analysis/AI_SCENARIOS.md" else fixed
    _prints(_says(path, pattern), [*amounts, *excess])
    if path == "ai-scenarios-memo.md":
        return
    largest = max(
        abs(bridge.gap(case["ours"], case["full_year"], "payroll"))
        for (_, spread), case in cases.items()
        if spread != "shares fixed"
    )
    (gap,) = _says(
        path, r"largest .*?difference in .*? as-forecast (?:case|cells) is \$([\d.]+)B"
    )
    assert float(gap) == round(largest, 1)


def test_totals_with_the_additional_medicare_tax(run, theirs, cases):
    """The memo's payroll figures and its three excesses with that tax in ours."""
    medicare = bridge.load_additional_medicare(run)
    # "For the Rapid cases only."
    assert medicare.keys() == {f"Rapid / {case}" for case in bridge.CASES}
    assert _revenue_counts_the_additional_medicare_tax(run)
    headline, low, high, *excesses = _memo_has(
        r"though our net revenue estimates, such as the (\S+B) for Rapid, include it\. We "
        r"measured it separately, for the Rapid cases only\. With it, our payroll figures "
        r"would be (\S+B) with compressed wages and (\S+B) with wider wages, slightly "
        r"further from the Budget Lab's\. Our totals, corporate estimate included, would then exceed the Budget Lab's by (\d+)%, (\d+)% and (\d+)%, instead of (\d+)%, "
        r"(\d+)% and (\d+)%\."
    )
    _prints(excesses[3:], _excess(cases))
    excesses = excesses[:3]
    _prints([headline], [_grid_row(run, PROP)["total_rev_change_b"]])
    both = [bridge.compare(run, theirs, "Rapid", case, medicare) for case in SPREADS]
    added = [case["ours_with_additional_medicare"] for case in both]
    _prints((low, high), (added[0]["payroll"], added[2]["payroll"]))
    for case, with_tax in zip(both[::2], added[::2]):
        further = abs(bridge.gap(with_tax, case["full_year"], "payroll")) - abs(
            bridge.gap(case["ours"], case["full_year"], "payroll")
        )
        assert 0 < further < 10
    excess = [
        100 * (bridge.ratio(with_tax, case["full_year"], "total") - 1)
        for with_tax, case in zip(added, both)
    ]
    assert min(excess) > 0
    _prints(excesses, excess)
    # The table prints the totals without it.
    assert [case["ours"] for case in both] == [cases["Rapid", c]["ours"] for c in SPREADS]


def test_tilt_channels(run):
    """Why the shift toward capital costs revenue: less income, taxed less."""
    national, modelled = _memo_has(
        r"The shift costs revenue in Rapid mostly because household income grows less\. "
        r"The forecasts start from a labor share of ([\d.]+)%, measured in the nonfarm "
        r"business sector\. In our microdata, labor earns (\d+)% of the income that the "
        r"scenarios change, about three times what capital earns"
    )
    prop = _grid_row(run, "Rapid / proportional")
    fixed = _grid_row(run, "Rapid / shares fixed")
    context = run["baseline"]["context"]
    assert float(national) == round(100 * prop["scenario"]["baseline_labor_share"], 1)
    assert float(modelled) == round(100 * context["modelled_labor_share"])
    # "About three times", within 10%.
    assert context["positive_labor_income_t"] / context[
        "positive_capital_income_t"
    ] == pytest.approx(3, rel=0.1)
    rates = [r["total_rev_change_b"] / r["market_income_change_b"] for r in (prop, fixed)]
    # "Mostly": the income gap explains over half at either case's average take.
    income_gap = fixed["market_income_change_b"] - prop["market_income_change_b"]
    loss = fixed["total_rev_change_b"] - prop["total_rev_change_b"]
    assert all(0.5 < rate * income_gap / loss < 1 for rate in rates)


@pytest.mark.parametrize("path", COMPARISONS)
def test_the_shift_takes_a_larger_share_of_theirs_in_every_scenario(path, cases):
    """The memo prints the share that remains, the paper the inverse multiple."""
    ours, them = (_tilt(cases, side) for side in ("ours", "full_year"))
    assert all(t > o > 1 for o, t in zip(ours, them))
    if path == "ai-scenarios-memo.md":
        _says(
            path,
            r"The table shows what share of the gain remains after the shift, with the spread "
            r"of wages unchanged\. Less of it remains in the Budget Lab's estimates in every "
            r"scenario\.",
        )
        rows = _table(
            "| Share of the shares-fixed gain that remains | PolicyEngine | Budget Lab |"
        )
        assert [r[0] for r in rows] == list(bridge.VARIANT)
        for column, multiples in ((1, ours), (2, them)):
            _prints((r[column] for r in rows), [100 / m for m in multiples])
        assert all(_num(r[1]) > _num(r[2]) for r in rows)
        return
    _says(
        path,
        r"The tilt therefore takes a larger share of the gain in the Budget Lab's model in "
        r"every scenario\.",
    )
    ratios = _says(
        path,
        r"the revenue gain with shares fixed is ([\d.]+) times the as-forecast gain in Slow, "
        r"([\d.]+) times in Moderate and ([\d.]+) times in Rapid in our estimates\. In the "
        r"Budget Lab's, it is ([\d.]+), ([\d.]+) and ([\d.]+) times\.",
    )
    _prints(ratios, ours + them, 2)


def test_share_of_the_gain_kept_beside_theirs(run, cases):
    """The federal share kept in Rapid, ours and theirs, and our own measure's."""
    kept = _says(
        "paper/sections/intro.tex",
        r"we estimate that (\d+)% of the revenue gain remains\. The Budget Lab's results, "
        r"converted to the full year that ours cover, give (\d+)%\.",
    )
    ours, them = (100 / _tilt(cases, side)[2] for side in ("ours", "full_year"))
    _prints(kept, (ours, them))
    household = _says(
        "paper/sections/discussion.tex",
        r"If every wage changes by the same proportion in Rapid, (\d+)% of the all-government "
        r"gain remains, or (\d+)% on the Budget Lab's federal basis, and about \d+% of the "
        r"poverty reduction remains\.",
    )
    prop, fixed = (
        _grid_row(run, label)["total_rev_change_b"] for label in (PROP, "Rapid / shares fixed")
    )
    _prints(household, (100 * prop / fixed, ours))


def test_their_report_says_nearly_twice(cases):
    """The report's own words, about its fiscal-year receipts. The method note
    gives the multiple for each period."""
    _memo_has(r"gain would be nearly twice as large with factor shares fixed\.")
    receipts = _tilt(cases, "fiscal_year")[2]
    assert 1.7 < receipts < 2
    printed = _says(
        "analysis/AI_SCENARIOS.md",
        r"its Rapid revenue gain is ([\d.]+) times as large with shares fixed over the "
        r"full year, and ([\d.]+) times in the fiscal-year receipts it publishes\.",
    )
    _prints(printed, (_tilt(cases, "full_year")[2], receipts), 2)


@pytest.mark.parametrize("path", COMPARISONS)
def test_slow_compressive_loss_on_the_budget_lab_basis(path, cases):
    """Both figures cover federal tax, theirs and ours, with their corporate tax."""
    lower = {
        side: {
            (name, case): 100
            * (1 - bridge.ratio(both[side], cases[name, "shares fixed"][side], "total"))
            for (name, case), both in cases.items()
            if case != "shares fixed"
        }
        for side in ("ours", "full_year")
    }
    slow = ("Slow", "compressive")
    assert all(max(losses, key=losses.get) == slow for losses in lower.values())
    if path == "ai-scenarios-memo.md":
        printed = _says(
            path,
            r"On the Budget Lab's accounting over the full year, the gain shrinks most in Slow when income shifts toward "
            r"capital and the spread of wages also narrows\. It falls short of the gain with shares and the spread unchanged by (\d+)% in our estimates and (\d+)% in the Budget Lab's\.",
        )
    else:
        printed = _says(
            path,
            r"The gain shrinks most in Slow/compressive, where wages compress as income "
            r"tilts\. Revenue there rises (\d+)% less than in Slow with shares and the wage "
            r"spread unchanged in our estimates, and (\d+)% less in the Budget Lab's\.",
        )
    _prints(printed, (lower["ours"][slow], lower["full_year"][slow]))


@pytest.mark.parametrize("path", COMPARISONS)
def test_income_tax_gap_narrows_as_wages_spread(path, cases):
    gaps = _gaps(cases, "iit_net")
    assert gaps[0] > gaps[1] > gaps[2] > 0
    ours, them = (_rapid(cases, side, "iit_net") for side in ("ours", "full_year"))
    assert 0 < ours[2] - ours[0] < them[2] - them[0]
    if path == "ai-scenarios-memo.md":
        printed = _says(
            path,
            r"Our estimates exceed the Budget Lab's by (\S+B) when wages compress, (\S+B) "
            r"when the spread holds and (\S+B) when wages spread\.",
        )
        rises = _says(
            path,
            r"The gap narrows because the Budget Lab's estimate rises by more as wages "
            r"spread: by (\S+B) from compressed to wider wages, against (\S+B) in ours\.",
        )
        _prints(rises, (them[2] - them[0], ours[2] - ours[0]))
    else:
        printed = _says(
            path,
            r"Our income tax response in Rapid exceeds the Budget Lab's by (\S+B) when wages "
            r"compress, (\S+B) when they scale proportionally and (\S+B) when they spread "
            r"out\. The gap narrows as wages spread out, because the Budget Lab's income tax "
            r"estimate rises by more than ours\.",
        )
    _prints(printed, gaps)


def test_the_split_of_their_income_tax_matches_what_they_publish():
    """The fit behind the full-year split predicts their own split of receipts."""
    cells = bridge.their_proportional_cells()
    sheet = pd.read_excel(
        bridge.THEIRS_PATH, sheet_name="revenue_decomp", engine="openpyxl"
    )
    parts = sheet[sheet["scenario_id"] == "ai_R_R_S0_V1"].set_index("instrument")
    published = {
        part: parts.loc["revenues_income_tax", f"delta_{part}"]
        - parts.loc["outlays_tax_credits", f"delta_{part}"]
        for part in ("labor", "capital")
    }
    rapid = cells[(cells["g_k"] - 0.155955).abs() < 1e-5].iloc[0]
    labor, receipts_error = bridge.their_labor_tax(cells, rapid["g_l"], "fiscal_year")
    _, error = bridge.their_labor_tax(cells, rapid["g_l"])
    assert abs(labor - published["labor"]) < 0.05
    assert abs(rapid["fiscal_year"] - labor - published["capital"]) < 0.1
    assert max(error, receipts_error) < 0.05
    notes = "analysis/AI_SCENARIOS.md"
    printed = _says(
        notes,
        r"the (\w+) distinct proportional cases .*? The largest error is (\S+B)\. The same "
        r"fit to its receipts gives (\S+B) from Rapid's labor income alone, against "
        r"(\S+B) in its workbook\.",
    )
    assert printed[0] == "eight" and len(cells) == 8
    _prints(printed[1:], (error, labor, published["labor"]), 2)
    paper = _says(
        "paper/sections/reconciliation.tex",
        r"fits those (\w+) cases to within (\S+B)\. The same fit to its receipts puts the "
        r"tax on Rapid's labor income alone within (\S+B) of the amount in its workbook\.",
    )
    assert paper == ("eight", "$0.05B", "$0.05B")
    _memo_has(
        r"the eight distinct cases with proportional wages in its two releases"
    )


CAPITAL_TAX_CLAIMS = [
    ("ai-scenarios-memo.md", r"When the spread holds, we estimate that nearly all of the gap comes from income tax on added capital income\."),
    ("ai-scenarios-memo.md", r"When the spread holds, we estimate that tax on added capital income makes up nearly all of the gap in our totals\."),
    ("paper/sections/intro.tex", r"When wages scale proportionally, we estimate that nearly all of the gap comes from the income tax on added capital income\."),
    ("paper/sections/reconciliation.tex", r"When wages scale proportionally, we estimate that the tax on added capital income makes up nearly all of the gap in the totals\."),
    ("analysis/AI_SCENARIOS.md", r"In Rapid/proportional, we estimate that nearly all of the gap in the totals comes from the income tax on added capital income\."),
]


def test_capital_income_explains_the_proportional_gap(run, theirs, cases):
    """Nearly all: over nine-tenths of the gap, in income tax and in the totals.
    The texts make the claim for this case alone."""
    for path in {path for path, _ in CAPITAL_TAX_CLAIMS}:
        claims = [claim for where, claim in CAPITAL_TAX_CLAIMS if where == path]
        assert _plain(path).count("nearly all of the gap") == len(claims), path
        for claim in claims:
            _says(path, claim)
    added = bridge.tax_on_added_capital(run, theirs)
    difference = added["ours"]["tax"] - added["theirs"]["tax"]
    case = cases["Rapid", "proportional"]
    for item in ("iit_net", "total"):
        gap = bridge.gap(case["ours"], case["full_year"], item)
        assert 0.9 < difference / gap < 1, item


@pytest.mark.parametrize("path", COMPARISONS)
def test_tax_on_each_added_dollar_of_capital_income(path, run, theirs):
    """Our larger base leaves most of the gap: we also tax each dollar more."""
    added = bridge.tax_on_added_capital(run, theirs)
    them, us = added["theirs"], added["ours"]
    end = r"\s*(?:, or |\()(\d+)%\)?"
    printed = _says(
        path,
        r"(?:On that estimate, the Budget Lab collects|By that split, the Budget Lab's model puts) "
        r"(\S+B) (?:of tax )?on (\S+B) of added capital income" + end
        + r"[.,] (?:We estimate|and we collect) (\S+B) (?:of tax )?on (\S+B)" + end,
    )
    assert us["tax"] / us["income"] > them["tax"] / them["income"]
    _prints(
        printed,
        (
            them["tax"],
            them["income"],
            100 * them["tax"] / them["income"],
            us["tax"],
            us["income"],
            100 * us["tax"] / us["income"],
        ),
    )
    says_more = {
        "ai-scenarios-memo.md": "we estimate more tax on each added dollar of it.",
        "paper/sections/reconciliation.tex": "We also estimate a higher tax on each added dollar",
        "analysis/AI_SCENARIOS.md": "We also estimate a higher tax on each added dollar",
    }
    assert says_more[path] in _plain(path)
    assert "estimate more tax on each added dollar" in _plain("paper/sections/intro.tex")


@pytest.mark.parametrize("path", COMPARISONS)
def test_average_tax_rates(path, run, cases, their_inputs):
    """Added tax over added income, both for the full year. The report's range
    puts fiscal-year receipts over the same income."""
    income = their_inputs["X_B"] + their_inputs["y1_l_B"] - their_inputs["y0_l_B"]
    ours = [
        100
        * cases["Rapid", c]["ours"]["total"]
        / _grid_row(run, f"Rapid / {c}")["market_income_change_b"]
        for c in SPREADS
    ]
    them = [100 * total / income for total in _rapid(cases, "full_year", "total")]
    printed = _says(
        path,
        r"the federal tax that each model adds over the full year, corporate tax included, "
        r"(?:as a share of|by) the income it adds\. We estimate (\d+)% when wages compress, "
        r"(\d+)% when (?:the spread holds|they scale proportionally) and (\d+)% when (?:wages "
        r"spread|they spread out)\. The Budget Lab's results give (\d+)%, (\d+)% and (\d+)%\. "
        r"Its report gives a range of (\d+)% to (\d+)%, because it counts fiscal-year "
        r"receipts\.",
    )
    published = [100 * total / income for total in _rapid(cases, "fiscal_year", "total")]
    assert published == sorted(published)
    _prints(printed, [*ours, *them, published[0], published[2]])
    # "Because": the same results over a full year lie above the report's range.
    assert all(full > receipts for full, receipts in zip(them, published))
    # "Differ": by more than rounding in at least one case.
    assert max(abs(o - t) for o, t in zip(ours, them)) > 1


def test_job_losses_limit(run):
    """No saved scenario moves a worker to zero earnings."""
    _memo_has(
        r"We change what workers earn and keep every worker employed, so our poverty "
        r"estimates leave out job losses\."
    )
    incomes = pd.Series([1.0, 20_000.0, 90_000.0, 1_000_000.0])
    for row in run["scenarios"]:
        assert (_scaled_earnings(row, incomes) > 0).all(), row["scenario"]["label"]


def test_household_ratio_gap_is_the_corporate_tax(run, paper, cases):
    """We keep a smaller share on our own measure because of corporate tax;
    without it, the federal share is close to the household one."""
    household, matched = _memo_has(
        r"On our own measure of net revenue, (\d+)% of the Rapid gain remains, against "
        r"(\d+)% in the table\. Our measure leaves out corporate tax, which grows with "
        r"capital income and so offsets part of what the shift costs\. It adds state taxes "
        r"and benefits, which barely change that share\."
    )
    (in_paper,) = _says(
        "paper/sections/reconciliation.tex",
        r"On our own all-government measure, the Rapid gain with shares fixed is ([\d.]+) "
        r"times the as-forecast gain, mainly because that measure leaves out corporate tax, "
        r"which grows with capital income\.",
    )
    fixed, prop = (_grid_row(run, x) for x in ("Rapid / shares fixed", PROP))
    own = fixed["total_rev_change_b"] / prop["total_rev_change_b"]
    federal, without = (
        bridge.ratio(
            cases["Rapid", "shares fixed"]["ours"],
            cases["Rapid", "proportional"]["ours"],
            item,
        )
        for item in ("total", "microsim_total")
    )
    _prints((household, matched), (100 / own, 100 / federal))
    _prints([in_paper], [own], 2)
    assert federal < own and abs(without - own) < 0.1 * (own - federal)
    # Corporate tax grows with capital income: it rises by more with the shift.
    assert (
        cases["Rapid", "shares fixed"]["ours"]["cit"]
        < cases["Rapid", "proportional"]["ours"]["cit"]
    )
    kept = _pnum(paper, "KeptHouseholdRapidPct")
    assert abs(_pnum(paper, "KeptFederalNoWedgeRapidPct") - kept) <= 1
    assert _pnum(paper, "KeptMatchedRapidPct") - kept >= 5


@pytest.mark.parametrize("path", COMPARISONS)
def test_report_figure_for_slow_compressive(path, theirs, cases):
    """Their report prints 82%, which their workbook gives against the compressed shares-fixed cell.
    Each of the two differences that the texts name lowers the figure."""
    totals = theirs["total_with_macro_cit"]
    report = 1 - totals["ai_S_R_S2_V1"] / totals["ai_S_F_S2_V1"]
    if path == "ai-scenarios-memo.md":
        printed = _says(
            path,
            r"The Budget Lab's report gives (\d+)%, based on fiscal-year receipts\. From the same "
            r"receipts in its workbook, we calculate (\d+)% against the case with shares and the spread unchanged, and (\d+)% against a "
            r"shares-fixed case in which the spread narrows too\.",
        )
    else:
        printed = _says(
            path,
            r"The Budget Lab's report gives (\d+)%, counting fiscal-year receipts\. On that "
            r"basis, its workbook gives (\d+)% against the case with shares and the wage "
            r"spread unchanged, and (\d+)% against a shares-fixed case in which wages compress "
            r"too\.",
        )
    slow = [cases["Slow", case] for case in ("compressive", "shares fixed")]
    full, receipts = (
        1 - bridge.ratio(slow[0][side], slow[1][side], "total")
        for side in ("full_year", "fiscal_year")
    )
    assert full > receipts > report
    assert [int(x) for x in printed] == [round(100 * x) for x in (report, receipts, report)]


PROP = "Rapid / proportional"
#: Every text that quotes the data tests.
DATA_TEXTS = (
    "ai-scenarios-memo.md",
    "paper/sections/discussion.tex",
    "analysis/AI_SCENARIOS.md",
    "src/components/AIScenarios.jsx",
)
WRITE_UPS = DATA_TEXTS[:3]
PAPER_SECTIONS = sorted(
    str(p.relative_to(ROOT))
    for p in (ROOT / "paper" / "sections").glob("*.tex")
    if p.name != "discussion.tex"
)


def _written_out(text):
    """The paper's prose with its generated values and amount macros written out,
    as main.tex defines them: \\triplet sets \\tripA to \\tripC for what follows."""
    text = text.partition(r"\begin{document}")[2] or text
    values = dict(re.findall(r"\\newcommand\{\\gen(\w+)\}\{(.*)\}", VALUES.read_text()))
    triplet = {}

    def value(match):
        setter, letter, name = match.groups()
        if setter:
            triplet.update(zip("ABC", values[setter].split("/"), strict=True))
            return ""
        return triplet[letter] if letter else values[name]

    text = re.sub(
        r"\\triplet\{\\gen([A-Za-z]+)\}|\\(?:trip([ABC])|gen([A-Za-z]+))(?:\{\}| +)?",
        value,
        text,
    )

    def amount(match):
        macro, sign, digits = match.groups()
        if "," not in digits:
            whole, dot, rest = digits.partition(".")
            digits = f"{int(whole):,}{dot}{rest}"
        if macro == "absval":
            return digits
        return f"{'−' if sign == '-' else ''}${digits}B"

    return re.sub(r"\\(amt|absval)\{([+-]?)([\d.,]+)\}", amount, text)


def _plain(path):
    """A text on one line, without LaTeX's num macro, escapes or ties."""
    text = " ".join((ROOT / path).read_text().split())
    if path.endswith(".tex"):
        text = _written_out(text)
    text = re.sub(r"\\num\{([^}]*)\}", r"\1", text)
    return text.replace("\\", "").replace("~", " ").replace("&apos;", "'")


def _says(path, pattern):
    """Groups of the pattern's one match in a text."""
    matches = list(re.finditer(pattern, _plain(path)))
    assert len(matches) == 1, (path, len(matches), pattern)
    return matches[0].groups()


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


def _keeps_direction(published, new):
    """Every net revenue and poverty change has the sign it has in the memo."""
    return all(
        a * b > 0
        for label, pair in new.items()
        for a, b in zip(published[label], pair, strict=True)
    )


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
        assert _keeps_direction(published, _changes(rows))
    # The counts asserted above, and the direction.
    _memo_has(
        r"We reran the scenarios, with the same model, on the December build and on edited "
        r"copies of both builds\. We ran all twelve cases on the December build and on the "
        r"copy with SEP withdrawals cut, and five cases on each of the others\. In every "
        r"run, each revenue and poverty change kept its direction, though some moved in "
        r"size\."
    )
    _memo_has(
        r"We run four cases in each of the three scenarios, and the revenue and poverty changes "
        r"in all twelve keep their direction\."
    )
    for path in DATA_TEXTS[1:]:
        assert "scenario's revenue and poverty change keeps its direction" in _plain(path)


def test_data_tests_table(run, data_tests):
    published, sep, data = data_tests
    moved = data["dependents_income"]["versions"]["survey_cap"]
    tests = (sep["withdrawals_scaled"], moved, data["later_build"], _cut(data, "rent"))
    names = (
        "This memo: 28 July 2026 build",
        "July build, simplified employee pension (SEP) withdrawals cut",
        "July build, some of dependents' income and deductions moved to the head of the tax unit",
        "16 December 2026 build",
        "December build, net rental income cut to July's level",
    )
    # The third row's edit, as the text below the table describes it.
    _memo_has(
        r"In the one that the table shows, each dependent keeps no more than they reported "
        r"in the survey, and the rest moves to the head of the tax unit\. We moved most "
        r"deductions too, and left wages alone\."
    )
    assert moved["edit"] == (
        "each dependent keeps no more than their survey answer; the rest, most deductions "
        "included, moves to the head of the tax unit; wages stay"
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
    # The lowest bound that holds at the precision the texts print.
    (bound,) = _says(path, r"across the twelve cases move by less than (0\.\d) points")
    assert float(bound) - 0.1 <= _moves(published, later["scenarios"])[1] < float(bound)
    if path != "analysis/AI_SCENARIOS.md":
        shifted = [
            100 * (new[f"Rapid / {v}"][0] / published[f"Rapid / {v}"][0] - 1)
            for v in ("compressive", "proportional", "expansive")
        ]
        assert f"by {min(shifted):.0f}% to {max(shifted):.0f}%" in text.replace(
            "rise by", "by"
        )


def test_later_build_against_the_budget_lab(cases, data_tests):
    ours = data_tests[2]["later_build"]["budget_lab_accounting_rapid_expansive_b"]
    case = cases["Rapid", "expansive"]
    assert ours["period"] == bridge.FULL_YEAR
    assert ours["july"] == pytest.approx(case["ours"]["total"], abs=1e-6)
    assert ours["theirs"] == pytest.approx(case["full_year"]["total"], abs=1e-6)
    cut = _cut(data_tests[2], "rent")["budget_lab_accounting_rapid_expansive_b"]
    excess = [100 * (amount / ours["theirs"] - 1) for amount in (ours["dec16"], cut)]
    assert excess[0] > excess[1] > 0
    later = data_tests[2]["later_build"]["budget_lab_accounting_rapid_b"]
    rent = _cut(data_tests[2], "rent")["budget_lab_accounting_rapid_b"]
    assert (later["expansive"], rent["expansive"]) == (ours["dec16"], cut)
    excess = [
        [100 * (x[c] / cases["Rapid", c]["full_year"]["total"] - 1) for c in SPREADS]
        for x in (later, rent)
    ]
    assert all(0 < b < a for a, b in zip(*excess))
    without = [_less_the_corporate_estimate(cases, x) for x in (later, rent)]
    _prints(
        _memo_has(
            r"On the December build of our microdata, described under Limits, the gaps in "
            r"those three cases are wider: (\d+)%, (\d+)% and (\d+)% without the corporate estimate, and (\d+)%, "
            r"(\d+)% and (\d+)% with it\. Once we cut that build's rental income, net of losses, to July's "
            r"level, they are (\d+)%, (\d+)% and (\d+)% without it and (\d+)%, (\d+)% and "
            r"(\d+)% with it\."
        ),
        without[0] + excess[0] + without[1] + excess[1],
    )
    # "Wider" than on the July build, on both bases.
    assert all(a > b for a, b in zip(without[0] + excess[0], _excess_without_corporate(cases) + _excess(cases)))
    _prints(
        _says(
            "paper/sections/discussion.tex",
            r"With that build, our Rapid totals exceed the Budget Lab's by (\d+)% when wages "
            r"compress, (\d+)% when they scale proportionally and (\d+)% when they spread out\. "
            r"Without the corporate tax estimate that both totals share, the gaps are (\d+)%, "
            r"(\d+)% and (\d+)%\.",
        ),
        excess[0] + without[0],
    )
    _prints(
        _memo_has(
            r"On the Budget Lab's accounting, our total for Rapid with wider wages goes from "
            r"(\S+B) to (\S+B), or to (\S+B) with net rental income cut to July's level\."
        ),
        (ours["july"], ours["dec16"], cut),
    )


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
    assert re.search(rf"(?:brings [^.]*|falls) to \${both:.0f}B", text)


@pytest.mark.parametrize("path", ["ai-scenarios-memo.md", "paper/sections/discussion.tex"])
def test_later_build_moves_moderate_and_slow_too(path, data_tests):
    published, _, data = data_tests
    later = _changes(data["later_build"]["scenarios"])
    pair = {
        name: [(published[f"{name} / {c}"][0], later[f"{name} / {c}"][0]) for c in SPREADS]
        for name in ("Slow", "Moderate")
    }
    memo = path.endswith(".md")
    printed = _says(
        path,
        r"and by (\d+)% to (\d+)% in Moderate\. In Slow they rise by (\S+B) to (\S+B) from a "
        r"small base, so the estimate with the spread of wages unchanged goes from (\S+B) to "
        r"(\S+B)\."
        if memo
        else r"Moderate estimates with the tilt rise by (\d+)% to (\d+)%\. Slow estimates with "
        r"the tilt rise by (\S+B) to (\S+B) from a small base, and Slow/proportional goes from "
        r"(\S+B) to (\S+B)\.",
    )
    share = [100 * (b / a - 1) for a, b in pair["Moderate"]]
    rise = [b - a for a, b in pair["Slow"]]
    _prints(printed, (min(share), max(share), min(rise), max(rise), *pair["Slow"][1]))


@pytest.mark.parametrize("path", ["ai-scenarios-memo.md", "paper/sections/discussion.tex"])
def test_ira_withdrawals_exceed_the_irs_total(path, run, data_tests):
    held = data_tests[2]["later_build"]["taxable_sep_withdrawals_2024_b"]
    printed = _says(
        path,
        r"The scenarios do raise IRA withdrawals\. (?:The July build holds|Our microdata hold) "
        r"(\S+B) of taxable IRA withdrawals in 2024, (\d+)% more than the IRS total for "
        r"taxable withdrawals from IRAs and SEPs together in 2023, and we (?:haven't|have not) measured how that affects our estimates\.",
    )
    _prints(printed, (held["july_ira"], 100 * (held["july_ira"] / held["irs_ira_and_sep_2023"] - 1)))
    assert "taxable_ira_distributions" in run["metadata"]["capital_income_vars"]


def test_statements_about_method_match_the_runs(run):
    """Sentences without a figure, each tied to what the run records or the code does."""
    metadata = run["metadata"]
    _memo_has(
        r"Benefits exclude Medicaid, CHIP, Affordable Care Act subsidies, Head Start and "
        r"Early Head Start\."
    )
    assert metadata["net_income_excluded_benefits"] == ["early_head_start", "head_start"]
    _memo_has(
        r"We had calculated a few benefits, such as TANF, from workers' earnings before the "
        r"scenario changed them\."
    )
    stored = {
        "employment_income_before_lsr",
        "self_employment_income_before_lsr",
        "sstb_self_employment_income_before_lsr",
    }
    for row in run["scenarios"]:
        assert set(row["diagnostics"]["labor_stored_inputs_set"]) == stored
    _memo_has(
        r"We had held self-employment income from specified service businesses, such as law "
        r"and medical practices, at its baseline level, and we now change it with other "
        r"labor income\."
    )
    assert any(v.startswith("sstb_self_employment") for v in metadata["labor_income_vars"])
    _memo_has(
        r"We had counted Massachusetts's cash assistance twice, once as TANF and once as a "
        r"state benefit\."
    )
    assert metadata["tanf_counted_once"]["programs_removed"] == ["ma_tafdc"]
    # What the Budget Lab's v1.0.1 release notes say it corrected.
    level = _memo_has(
        r"It had taken GDP growth from the economists in the survey but the labor share from "
        r"all respondents, and it now takes both from the economists\. It had also rounded "
        r"CBO's ratio of corporate tax to GDP, and the exact ratio lowers 2030 corporate tax "
        r"from (\S+B) to (\S+B)\."
    )
    _says("analysis/AI_SCENARIOS.md", rf"at \{level[1]} in v1\.0\.1 \(\{level[0]} in v1\.0\.0\)")
    for sentence in (
        r"Neither our runs nor the Budget Lab's include changes in work, saving, tax "
        r"avoidance or enforcement\.",
        r"We hold SPM thresholds at their baseline values\. If thresholds rose with incomes, "
        r"poverty would fall by less or rise by more than we show\.",
        r"We allocate new capital income only to people who already report some\.",
        r"It grows each person's income at the rate CBO projects for the national total, "
        r"which already includes population growth, and it also grows the number of people\.",
        # GitHub records #9526's merge at 18:33 UTC on this date.
        r"Later versions \[count population growth once\]\(https://github\.com/PolicyEngine/"
        r"policyengine-us/pull/9526\), after a fix on 18 September 2026\.",
        r"New York's figure includes New York City's income tax, and Maryland's includes its "
        r"counties' income taxes\.",
        
        r"taxable pensions and IRA withdrawals, which face ordinary income tax rates\.",
    ):
        _memo_has(sentence)
    _says("src/components/AIScenarios.jsx", r"We change what workers earn and keep every worker "
          r"employed, so our poverty estimates leave out job losses\.")


@pytest.mark.parametrize("path", ["ai-scenarios-memo.md", "paper/sections/results.tex"])
def test_three_states_account_for_the_difference_across_wage_cases(path, run):
    """Rapid with compressed wages against Rapid with a wider spread, state by state."""
    narrow, wide = (
        _grid_row(run, f"Rapid / {case}")["state_deltas"] for case in ("compressive", "expansive")
    )
    added = {s: wide[s]["state_tax_change_b"] - narrow[s]["state_tax_change_b"] for s in narrow}
    top = sorted(added, key=added.get, reverse=True)[:3]
    assert top == ["CA", "NY", "NJ"]
    total = sum(added.values())
    totals = [_grid_row(run, f"Rapid / {c}")["state_tax_change_b"] for c in ("compressive", "expansive")]
    assert total == pytest.approx(totals[1] - totals[0], abs=1e-6)
    # Where people earn the income matters too: in many states, revenue falls.
    assert sum(change < 0 for change in added.values()) == 28
    (share,) = _says(
        path,
        r"California, New York and New Jersey account for (\d+)% of the difference\. "
        r"Two things could explain it: those states tax higher incomes at higher rates, and a "
        r"wider spread of wages changes how much people earn in each state\. We (?:haven't|have "
        r"not) measured how much of the difference comes from each explanation\.",
    )
    assert int(share) == round(100 * sum(added[s] for s in top) / total)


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
    # One factor on gains and losses leaves gains below July's, so the test cuts too much.
    left = held["dec16"] * scaled["factor"]
    assert left < held["july"]
    for path, pattern in (
        ("ai-scenarios-memo.md", r"That leaves (\S+B) of rental gains in 2024, against (\S+B) in the July build\."),
        ("paper/sections/discussion.tex", r"then total (\S+B), against (\S+B) in the July build\."),
    ):
        _prints(_says(path, pattern + r" Our scenarios raise gains and leave losses unchanged, so the test may overstate how much of the gap comes from rental income\."), (left, held["july"]))


def test_corporate_estimate_with_shares_fixed(theirs):
    """The corporate estimate follows capital income, so it is smaller without the shift."""
    cit = theirs["macro_cit_delta"]
    (fixed,) = _memo_has(
        r"in the three Rapid cases with the shift toward capital and (\$\d+B) in Rapid with "
        r"shares fixed\. We add the same amounts to our own totals\."
    )
    _prints((fixed,), (cit["ai_R_F_S0_V1"],))
    shifted = [cit[f"ai_R_R_{s}_V1"] for s in ("S0", "S2", "S3")]
    assert max(shifted) - min(shifted) < 1e-6 and shifted[0] > cit["ai_R_F_S0_V1"]


def test_panel_prints_the_sampling_interval(run, data_tests):
    fall, low, high = _says(
        "src/components/AIScenarios.jsx",
        r"In Rapid, if all wages change proportionally, the ([\d.]+)-point fall in poverty has a "
        r"95% sampling interval of ([\d.]+) to ([\d.]+) points\.",
    )
    fell = 100 * (run["baseline"]["spm_poverty_rate"] - _grid_row(run, PROP)["spm_poverty_rate"])
    interval = sorted(-x for x in data_tests[2]["sampling"]["interval_95_points"])
    _prints((fall, low, high), (fell, *interval), 2)


#: What the live sweep says about its own run, beside the published sentences
#: that say the same. A rerun that saves another description fails here until its
#: texts are read again.
SWEEP_DESCRIPTION = (
    (
        "Positive employment income and positive nonfarm self-employment income outside "
        "specified service businesses fall by the selected share,",
        (
            ("ai-scenarios-memo.md", r"That experiment leaves out self-employment income from specified service businesses\."),
            ("paper/main.tex", r"The sweep still leaves out self-employment income from specified service businesses\."),
            ("paper/sections/methodology.tex", r"the sweep cuts every person's positive wages and ordinary nonfarm self-employment income by the step share"),
            ("paper/sections/methodology.tex", r"The sweep leaves self-employment income from specified service businesses, such as law and medical practices, at its baseline level\."),
            ("analysis/AI_SCENARIOS.md", r"It leaves `sstb_self_employment_income`, the self-employment income of specified service businesses, at its baseline level;"),
            ("src/utils/countryConfig.js", r"The US run leaves out self-employment income from specified service businesses"),
            ("src/utils/routeMetadata.js", r"If AI shifted 10% of US wages and 10% of most self-employment income to capital income"),
            ("src/utils/routeMetadata.js", r"by share of wages and most self-employment income shifted to capital income"),
        ),
    ),
    (
        "and the same weighted total goes to positive capital income: long- and short-term "
        "capital gains, taxable interest, qualified and non-qualified dividends, and rental "
        "income.",
        (
            ("paper/sections/methodology.tex", r"adds the same weighted total to positive capital income, in proportion to what each person already receives\."),
            ("paper/sections/methodology.tex", r"Capital income in the sweep means six flows that households hold directly: long- and short-term capital gains, taxable interest, qualified and non-qualified dividends, and rental income\."),
            ("src/views/IncomeShift.jsx", r"then add the same weighted total to positive capital income\."),
            ("src/views/PolicyAnalysis.jsx", r"then add the same weighted total to positive capital income\."),
        ),
    ),
    (
        "We scale every positive amount by one common factor, so each person gains in "
        "proportion to the capital income they already receive, and losses stay as they are.",
        (
            ("src/views/IncomeShift.jsx", r"We scale every positive amount by one common factor, so each person gains in proportion to the capital income they already receive\."),
            ("src/views/PolicyAnalysis.jsx", r"We scale every positive amount by one common factor, so each person gains in proportion to the capital income they already receive\."),
        ),
    ),
    (
        "We simulate current law with no behavioral responses.",
        (("src/utils/countryConfig.js", r"and we model no behavioral responses\."),),
    ),
)

#: The same for the live state results and the scope note they carry.
STATE_SCOPE = (
    (
        "Net = state income and use tax − refundable state credits − state-paid benefits.",
        (
            ("ai-scenarios-memo.md", r"counting income and use taxes and Washington's tax on capital gains\."),
            ("paper/sections/results.tex", r"We count income and use taxes and Washington's tax on capital gains\."),
        ),
    ),
    (
        "Washington's tax base is narrow: we count its excise tax on capital gains and its "
        "tax on income above about $1 million per individual or couple, which is due to "
        "start in 2028.",
        (
            ("ai-scenarios-memo.md", r"The model applies its tax on capital gains and its 9\.9% tax on income above about \$1 million per individual or couple, which is due to start in 2028"),
            ("paper/sections/results.tex", r"through its excise tax on long-term capital gains and its 9\.9% tax on income above about \$1 million per individual or couple, which is due to start in 2028"),
        ),
    ),
    (
        "We count state supplements to SSI, child care subsidies and other programs, such "
        "as New Jersey's property tax relief, as state-paid.",
        (),
    ),
    (
        "New York's and Maryland's figures include New York City's income tax and refundable "
        "credits, Maryland's county income taxes and Montgomery County's earned income "
        "credit. California's include San Francisco's Working Families Tax Credit.",
        (
            ("ai-scenarios-memo.md", r"New York's figure includes New York City's income tax, and Maryland's includes its counties' income taxes\."),
            ("paper/sections/results.tex", r"New York's figure includes New York City's income tax, and Maryland's includes its counties' income taxes\."),
            ("src/components/AIScenarios.jsx", r"Those state taxes include New York City's income tax and Maryland's county income taxes\."),
        ),
    ),
    (
        "We leave out Medicaid, CHIP and TANF.",
        (),
    ),
    (
        "We count no sales, property, corporate or severance taxes, so we measure no "
        "exposure through them.",
        (
            ("ai-scenarios-memo.md", r"We count no sales, property, corporate or severance taxes, so we leave out any change in what states collect through them\."),
            ("paper/sections/results.tex", r"We count no sales, property, corporate or severance taxes, so we leave out any change in what states collect through them\."),
            ("paper/sections/discussion.tex", r"leaves out corporate, sales, property and severance taxes\."),
            ("paper/sections/methodology.tex", r"leaves out corporate, sales, property and severance taxes\."),
            ("src/components/AIScenarios.jsx", r"but no sales, property, corporate or severance taxes,"),
        ),
    ),
)


@pytest.mark.parametrize(
    "path, keys, statements",
    [
        (SWEEP, ("metadata", "description"), SWEEP_DESCRIPTION),
        (STATES, ("scope_note",), STATE_SCOPE),
    ],
    ids=["sweep", "states"],
)
def test_texts_describe_the_saved_runs_as_the_runs_do(path, keys, statements):
    held = json.loads(path.read_text())
    for key in keys:
        held = held[key]
    assert held == " ".join(statement for statement, _ in statements)
    for _, texts in statements:
        for text, sentence in texts:
            _says(text, sentence)


def test_texts_name_the_taxes_we_leave_out():
    """The totals leave out most of what the state results leave out too."""
    _memo_has(r"It leaves out corporate, sales and property taxes, and health programs such as Medicaid\.")
    _says("paper/main.tex", r"leaves out corporate, sales and property taxes\.")


def test_opening_says_the_rental_cut_removes_two_thirds_of_the_increase(run, data_tests):
    published, _, data = data_tests
    later = _changes(data["later_build"]["scenarios"])[PROP][0]
    cut = _changes(_cut(data, "rent")["scenarios"])[PROP][0]
    assert round((later - cut) / (later - published[PROP][0]) * 3) == 2
    july, december, *printed = _memo_has(
        r"We use the build of (\d+ \w+ \d{4}) \(the July build\)\. On the build of "
        r"(\d+ \w+ \d{4}) \(the December build\), the (\S+B) rises to (\S+B)\. We run "
        r"four cases in each of the three scenarios, and the "
        r"revenue and poverty changes in all twelve keep their direction\. The "
        r"December build overstates rental income\. When we cut its rental income, net of losses, to the "
        r"July build's level, about two-thirds of the increase goes away\. The July build "
        r"holds almost no tax returns with income above \$10 million, and we haven't "
        r"measured how that affects our estimates\."
    )
    assert published[PROP][0] < later
    _prints(printed, (published[PROP][0], later))
    for date, build in (
        (july, run["metadata"]["certified_data_build_id"]),
        (december, data["later_build"]["build"]),
    ):
        assert f"{datetime.strptime(date, '%d %B %Y'):%Y%m%dT}" in build


@pytest.mark.parametrize("path", WRITE_UPS)
def test_cutting_rent_and_gains_in_the_later_build(path, data_tests):
    """The memo and the paper add that the result lies just below July's."""
    published, _, data = data_tests
    later = _changes(data["later_build"]["scenarios"])[PROP][0]
    both = _changes(_cut(data, "rent_and_gains")["scenarios"])[PROP][0]
    july = published[PROP][0]
    if path == "ai-scenarios-memo.md":
        printed = _says(
            path,
            r"When we cut those to July's level as well as net rental income, the (\S+B) falls to (\S+B), just below July's (\S+B)\.",
        )
        _prints(printed, (later, both, july))
    elif path == "paper/sections/discussion.tex":
        printed = _says(
            path,
            r"Cutting those to July's level as well brings Rapid/proportional to (\S+B), "
            r"just below July's (\S+B)\.",
        )
        _prints(printed, (both, july))
    else:
        printed = _says(
            path,
            r"Cutting those to July's level as well brings Rapid / proportional to (\S+B)\.",
        )
        _prints(printed, [both])
        return
    assert 0 < july - both < 5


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
    assert cut > sep["as_published"]["baseline_spm_poverty_rate"]
    (rises,) = _memo_has(
        r"Baseline poverty rises to ([\d.]+%) in that test, because the cut removes income "
        r"and leaves the survey weights unchanged\."
    )
    assert rises == f"{cut:.1%}"
    text = _plain("paper/sections/discussion.tex")
    assert f"its baseline SPM poverty rate is {later:.1%}." in text


@pytest.mark.parametrize("path", WRITE_UPS[1:])
def test_budget_lab_total_beside_ours(path, cases, data_tests):
    later = data_tests[2]["later_build"]["budget_lab_accounting_rapid_expansive_b"]
    case = cases["Rapid", "expansive"]
    _prints(
        _says(
            path,
            r"On the Budget Lab's accounting, (?:our )?Rapid ?/ ?expansive (?:total )?goes "
            r"from (\S+B) to (\S+B)\. The Budget Lab's own total, over the same full year, "
            r"is (\S+B)\.",
        ),
        (case["ours"]["total"], later["dec16"], case["full_year"]["total"]),
    )


@pytest.mark.parametrize(
    "path", [*DATA_TEXTS, "paper/main.tex", *PAPER_SECTIONS]
)
def test_published_receipts_say_they_are_fiscal_year(path, cases):
    """The Budget Lab's published amounts are fiscal-year receipts and ours are
    full-year tax, so a sentence or table row that gives one of theirs says so.

    An amount counts as published if it matches a Rapid receipt over $60B and no
    full-year amount in the comparison, theirs or ours. Smaller receipts round to
    too many other figures.
    """

    def amounts(side):
        return {
            f"{abs(cases['Rapid', case][side][item]):.0f}"
            for case in bridge.CASES
            for item in ("iit_net", "payroll", "microsim_total", "total")
        }

    published = amounts("fiscal_year") - amounts("full_year") - amounts("ours")
    published = {amount for amount in published if int(amount) > 60}
    assert len(published) > 5
    for sentence in re.split(r"(?<=[.?!)]) |\| \|", _plain(path)):
        if not re.search(r"Budget Lab|[Tt]heirs?\b|\bits \$", sentence):
            continue
        printed = set(re.findall(r"\$(\d+)B", sentence)) & published
        assert not printed or re.search("fiscal[- ]year", sentence), sentence


@pytest.mark.parametrize("path", WRITE_UPS[:2])
def test_net_capital_gains_against_cbo(path, data_tests):
    gains = data_tests[2]["later_build"]["net_capital_gains_2024_b"]
    off = [abs(gains[k] / gains["cbo"] - 1) for k in ("july", "dec16")]
    (bound,) = re.findall(
        r"within (\d+)% of (?:CBO|the Congressional Budget Office)'s 2024 figure",
        _plain(path),
    )
    assert float(bound) - 1 < 100 * max(off) < float(bound)


@pytest.mark.parametrize("path", WRITE_UPS)
def test_july_rental_income_matches_the_irs_total(path, data_tests):
    held = data_tests[2]["later_build"]["rental_and_royalty_2024_net_b"]
    assert abs(held["july"] / held["irs_target"] - 1) < 0.01
    assert "The July build matches that total" in _plain(path)
    # Each figure cites a record that holds it: July's release has its own.
    build = "populace-us-2024-buildp-sparse-rmloss100-cae8640-20260728T011454Z"
    record = f"{build}/releases/{build}/calibration_diagnostics.json"
    assert held["july_source"].endswith(record)
    # The site shows the memo, where the release's retired dataset name can't appear,
    # so the memo links to the notes, which link to the record.
    memo = path == "ai-scenarios-memo.md"
    link = "blob/main/analysis/AI_SCENARIOS.md" if memo else held["july_source"]
    sentence = (ROOT / path).read_text().split("The July build matches that total")[1][:400]
    assert link in sentence
    assert held["dec16_source"] in (ROOT / path).read_text()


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
    # The missing returns would tend to lower our tax on each added dollar, so they
    # can't be offered as a reason that it is higher.
    assert "almost no tax returns" not in _plain("paper/sections/reconciliation.tex")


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
        return 100 * row[key] / row["market_income_change_b"]

    takes = _memo_has(
        r"Governments also collect less of each added dollar\. Net revenue rises by (\d+)% "
        r"of households' added market income with the shift and (\d+)% with shares fixed, "
        r"mainly because households owe no payroll tax on capital income\."
    )
    income_tax = _memo_has(
        r"Federal income tax rises by (\d+)% of that added income with the shift and (\d+)% "
        r"with shares fixed\."
    )
    total, federal, payroll = (
        [share(row, f"{key}_change_b") for row in (shifted, fixed)]
        for key in ("total_rev", "fed_income_tax", "payroll")
    )
    _prints(takes, total)
    _prints(income_tax, federal)
    assert total[0] < total[1] and 0 < federal[0] - federal[1] < 2
    # "Mainly": payroll tax makes up over half of the drop.
    assert 0.5 < (payroll[1] - payroll[0]) / (total[1] - total[0])
    text = _plain("paper/sections/results.tex")
    assert (
        "Federal income tax takes slightly more of each added dollar with the tilt, "
        f"{income_tax[0]}% against {income_tax[1]}%." in text
    )


def test_specified_service_income_moves_with_labor_income(run):
    """The run's own record of the labor income it moved, and what the texts say."""
    moved = ["employment_income", "self_employment_income", "sstb_self_employment_income"]
    assert run["metadata"]["labor_income_vars"] == moved
    for row in run["scenarios"]:
        assert row["diagnostics"]["labor_income_vars"] == moved, row["scenario"]["label"]
    _memo_has(
        r"Labor income means wages, nonfarm self-employment income and three-quarters of "
        r"partnership and S-corporation profits\."
    )
    _memo_has(
        r"We had held self-employment income from specified service businesses, .*? at its "
        r"baseline level, and we now change it with other labor income\."
    )
    _says(
        "analysis/AI_SCENARIOS.md",
        r"specified service businesses, takes the same labor shock as wages, including the "
        r"change in spread\.",
    )
    # The appendix lists that income in one row with other self-employment income.
    _says(
        "paper/sections/appendix.tex",
        r"self-employment income, including(?: from)? & listed source & listed source +"
        r"quad specified service businesses & & ",
    )
    for path in WRITE_UPS:
        text = _plain(path)
        assert re.search(
            r"change (it|self-employment income along) with other labor income|shock it as "
            r"labor income",
            text,
        )
        assert not re.search(r"leave (income from )?specified service|more than 40%", text)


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
    total = f"{held['survey_half_b'] + held['copied_half_b']:.0f}"
    if path == "ai-scenarios-memo.md":
        printed = _says(
            path,
            r"The July build overstates withdrawals from simplified employee pensions "
            r"\(SEPs\)\. It holds \$(\d+)B of them in 2024\.",
        )
        cut = _says(
            path,
            r"As a test, we cut them to \$([\d.]+)B, the amount in a build of 27 November, "
            r"and reran every scenario\. We haven't checked that amount against an outside "
            r"source\.",
        )
    else:
        printed = _says(
            path,
            r"overstates? withdrawals from simplified employee pensions \(SEPs\)\. (?:It "
            r"holds|They hold) \$(\d+)B of taxable (?:SEP )?withdrawals in 2024\.",
        )
        cut = _says(
            path,
            r"which covers both\. Our 27 November 2026 build holds only \$([\d.]+)B, and we "
            r"have not checked that figure against an outside source",
        )
        assert re.search(rf"cuts? them to \${cut[0]}B", text)
    assert printed == (total,) and cut == (f"{held['total_b']:.1f}",)
    assert re.search(r"IRS total for 2023, which covers both", text)
    _says(path, r"No scenario raises (?:SEP|these) withdrawals|We do not shock `taxable_sep_")
    assert not any("sep" in name for name in run["metadata"]["capital_income_vars"])

    revenue, poverty = _moves(published, sep["withdrawals_scaled"]["scenarios"])
    (bound, up_to), = re.findall(
        r"by less than \$([\d.]+)B and poverty changes by up to ([\d.]+) points", text
    )
    assert float(bound) - 0.1 < revenue < float(bound)
    assert float(up_to) == round(poverty, 2)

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


@pytest.mark.parametrize(
    "path, pattern",
    [
        ("analysis/AI_SCENARIOS.md", r"A quarter of positive `partnership_s_corp_income` takes the"),
        ("analysis/AI_SCENARIOS.md", r"Losses in every variable stay at their baseline level\."),
        ("analysis/AI_SCENARIOS.md", r"subtracts losses from profits first, and we leave losses unchanged\."),
        ("paper/sections/methodology.tex", r"already receives and leaves losses unchanged:"),
        ("paper/sections/methodology.tex", r"A quarter of positive partnership and S-corporation income"),
        ("paper/sections/results.tex", r"We count a worker's positive wages and nonfarm self-employment income as earnings\."),
        ("paper/sections/results.tex", r"this state total does not change, because those states levy no individual income tax"),
        ("paper/sections/results.tex", r"income above about \$1 million per individual or couple"),
        ("ai-scenarios-memo.md", r"income above about \$1 million per individual or couple"),
        ("ai-scenarios-memo.md", r"We apply these rates to positive amounts only\. Labor income means wages, nonfarm"),
        ("paper/sections/sensitivity.tex", r"retirees generally owe tax on what they withdraw from pensions and"),
    ],
)
def test_texts_keep_the_limits_on_what_the_runs_show(path, pattern):
    _says(path, pattern)
