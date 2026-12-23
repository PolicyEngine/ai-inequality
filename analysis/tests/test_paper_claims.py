"""Selected claims in the paper must stay true of its generated numbers.

Every number in the paper is a macro from ``paper/values_generated.tex``, so a
rerun cannot leave a stale figure behind. A rerun can still leave a stale
*word*: "falls", "nearly doubles", "about a third", "within one step". Each
test here states one such claim, cites where the prose makes it, and checks it
against the committed macros or results, so new outputs that falsify the claim
fail CI. Most tests do not read the prose, so they miss an edit that reverses a
sentence. The tests at the end look up the few numbers and state names that the
prose spells out without a macro.

The site's scenario panel also shows the federal keep-rate. Its data must
match the corresponding macro.
"""

import json
import re
from pathlib import Path

import pytest

from analysis import reconcile_budget_lab as bridge

ROOT = Path(__file__).resolve().parents[2]
VALUES = ROOT / "paper" / "values_generated.tex"
OUTPUTS = ROOT / "analysis" / "outputs"
PANEL_DATA = ROOT / "src" / "data" / "aiScenariosData.json"


def _macros():
    text = VALUES.read_text()
    return dict(re.findall(r"\\newcommand\{\\gen(\w+)\}\{([^}]*)\}", text))


@pytest.fixture(scope="module")
def v():
    raw = _macros()

    class Values(dict):
        def num(self, name):
            return float(self[name].replace("−", "-").replace(",", ""))

        def triplet(self, name):
            values = [float(x) for x in self[name].split("/")]
            assert len(values) == 3, name
            return values

    return Values(raw)


def test_the_tilt_leaves_half_the_revenue_and_a_sixth_of_the_poverty_gain(v):
    """Intro: with the forecast tilt, Rapid raises less than half of the revenue
    it raises with shares fixed, and cuts poverty by about a sixth as much."""
    assert v.num("RapidFixedPovPp") < v.num("RapidPropPovPp") < 0
    assert 14 <= v.num("RapidPovGainKeptPct") <= 19
    assert 40 <= v.num("KeptHouseholdRapidPct") < 50


def test_wage_spread_flips_the_poverty_sign_but_not_the_revenue_sign(v):
    """Abstract, intro, results, discussion: Rapid revenue rises in every wage
    case, while poverty falls when wages compress and rises when they spread."""
    assert v.num("RapidCompPovPp") < 0 < v.num("RapidExpPovPp")
    revenues = [v.num(f"Rapid{x}Rev") for x in ("Comp", "Prop", "Exp")]
    assert min(revenues) > 0
    assert revenues == sorted(revenues)


def test_state_take_nearly_doubles_across_the_wage_spread(v):
    """Abstract, results: the state tax gain nearly doubles from the compressive
    to the expansive case."""
    assert 1.6 <= v.num("RapidStateSpanRatio") < 1.95


def test_state_net_is_about_a_sixth_of_the_federal_total(run, v):
    """Results: in Rapid/expansive, net state tax equals about a sixth of our
    total on the Budget Lab's basis, which holds no state tax."""
    assert (
        r"In Rapid/expansive, state tax net of refundable state credits rises "
        r"\amt{\genRapidExpStateNet}. That equals about a sixth of the federal total we "
        r"compare with the Budget Lab's in Section~\ref{sec:reconciliation}, which leaves "
        "state tax out." in _flat("results.tex")
    )
    row = _cell(run, "Rapid", "expansive")
    state = row["state_tax_change_b"] - row["state_refundable_credits_change_b"]
    grid = bridge.load_theirs(bridge.THEIRS_PATH)
    federal = bridge.compare(run, grid, "Rapid", "expansive")["ours"]["total"]
    assert v.num("RapidExpStateNet") == round(state)
    assert v.num("BridgeOursTotal") == round(federal)
    # "About a sixth", within 10%.
    assert federal / state == pytest.approx(6, rel=0.1)


def test_revenue_stays_positive_at_every_realized_share(v):
    """Abstract, intro, sensitivity: revenue rises even at a 0% realized share,
    so there is no breakeven to cite. Revision note: the July inputs had one."""
    assert v.num("RealZeroRev") > 0
    assert "RealBreakevenPct" not in v
    assert 0 < v.num("RevRealBreakevenOldPct") < 100
    assert v.num("RevRealZeroRevOld") < 0


def test_realization_sweep_is_linear_and_moves_a_quarter_trillion(v):
    """Sensitivity, discussion: revenue rises almost in a straight line, by
    about a quarter-trillion dollars, and poverty barely moves."""
    assert v.num("RealLineMaxGapPct") < 1
    assert 225 <= v.num("RealFullLessZeroB") <= 275
    assert v.num("RealPovSpanPp") < 0.1


def test_the_corporate_wedge_lifts_the_all_in_total(v):
    """Sensitivity: the Budget Lab's corporate estimate adds to the total at a
    0% realized share."""
    assert v.num("RealZeroAllIn") > v.num("RealZeroRev") > 0


def test_excluding_retirement_cuts_rapid_by_a_third_and_flips_slow(v):
    """Intro, sensitivity, site: leaving retirement distributions out cuts Rapid
    by about a third and turns the Slow gain into a loss."""
    assert 30 <= v.num("RapidScopeCutPct") <= 40
    assert v.num("SlowScopeFull") > 0 > v.num("SlowScopeExcl")


def test_realization_spans_nearly_the_scenario_range(v):
    """Intro, sensitivity, memo: the realized share moves the Rapid estimate
    nearly as much as moving from Slow to Rapid, and the estimate without
    retirement distributions lies inside that range."""
    ratio = v.num("RealFullLessZeroB") / v.num("ScenarioSpanB")
    assert 0.8 <= ratio < 1
    assert v.num("RealZeroRev") < v.num("RapidScopeExcl") < v.num("RealFullRev")


def test_average_tax_rates_on_a_matched_numerator(v):
    """Reconciliation, memo: the Budget Lab's 21% to 32% range reproduces from
    its published receipts, and its full-year rates lie above it. Rates rise as
    wages spread in both models."""
    ours, theirs, published = (
        v.triplet(name)
        for name in (
            "AtrOursMatchedTriplet",
            "AtrTheirsTriplet",
            "AtrTheirsPublishedTriplet",
        )
    )
    low, high = published[0], published[2]
    assert (
        rf"Its report gives a range of {low:.0f}\% to {high:.0f}\%, because it counts "
        "fiscal-year receipts." in _flat("reconciliation.tex")
    )
    assert all(f > p for f, p in zip(theirs, published))
    for rates in (ours, theirs, published):
        assert rates == sorted(rates)
    assert ours != theirs


def test_payroll_moves_less_with_the_wage_spread_and_more_with_shares_fixed(v):
    """Reconciliation, memo: from compressed to wider wages, our payroll tax falls
    by less than theirs. With shares fixed it rises by more."""
    ours, theirs = (v.triplet(f"PayrollTriplet{x}") for x in ("Ours", "Theirs"))
    assert 0 < ours[0] - ours[2] < theirs[0] - theirs[2]
    assert v.num("PayrollFixedRapidOurs") > v.num("PayrollFixedRapidTheirs") > 0
    assert v.num("PayrollFixedRapidExcessPct") > 0


def test_forecast_range_is_the_first_decade_of_the_sweep(v):
    """Methodology, results: every scenario sits within the sweep's first
    10-point step."""
    shifts = [v.num(f"ForecastShift{x}Pct") for x in ("Slow", "Mod", "Rapid")]
    assert shifts == sorted(shifts)
    assert 0 < shifts[0] and shifts[-1] < 10


def test_household_keep_rate_is_below_the_federal_one_because_of_the_wedge(v):
    """Results, reconciliation: the all-government share kept is below the
    federal one because it leaves out corporate tax. Without the corporate
    estimate, the two shares are within a point of each other."""
    household = v.num("KeptHouseholdRapidPct")
    assert household < v.num("KeptMatchedRapidPct")
    assert abs(v.num("KeptFederalNoWedgeRapidPct") - household) <= 1
    assert v.num("KeptMatchedRapidPct") - household >= 5


def test_tilt_ratios_have_the_same_ordering_in_both_models(v):
    """Reconciliation: both models put shares-fixed revenue above as-forecast
    revenue, by factors in the same order across scenarios. The Budget Lab's
    factor is the larger in all three."""
    ours = [v.num(f"TiltOursMatched{x}") for x in ("Slow", "Mod", "Rapid")]
    theirs = [v.num(f"TiltTheirs{x}") for x in ("Slow", "Mod", "Rapid")]
    order = lambda xs: sorted(range(3), key=lambda i: xs[i])  # noqa: E731
    assert order(ours) == order(theirs)
    assert all(t > o > 1 for o, t in zip(ours, theirs))


def test_payroll_rises_under_compression_and_falls_under_expansion(v):
    """Results, reconciliation: every Rapid variant grows labor income by the
    same amount; payroll tax rises when wages compress and falls when they
    spread out, in both models."""
    assert v.num("RapidCompLaborPct") > 0
    assert v.num("RapidExpPayroll") < 0 < v.num("RapidCompPayroll")
    for name in ("PayrollTripletOurs", "PayrollTripletTheirs"):
        compressive, proportional, expansive = v.triplet(name)
        assert compressive > 0 > expansive, name
        assert expansive < proportional < compressive, name


def test_income_tax_gap_narrows_as_wages_spread(v):
    """Reconciliation: our income tax response exceeds the Budget Lab's in the
    three Rapid variants, by less as wages spread, and so do our totals. Abstract,
    intro: the totals' excess, in percent."""
    assert (
        "The gap narrows as wages spread out, because the Budget Lab's income tax "
        "estimate rises by more than ours." in _flat("reconciliation.tex")
    )
    for name, floor in (
        ("IITGapTriplet", 0),
        ("BridgeRatioTriplet", 1),
        ("BridgeExcessTriplet", 0),
    ):
        compressive, proportional, expansive = v.triplet(name)
        assert compressive > proportional > expansive > floor, name


def test_slow_compressive_is_the_budget_labs_largest_shortfall(v):
    """Reconciliation: the Budget Lab's grid shows its largest shortfall in
    Slow/compressive, over the full year and in its receipts. The report's 82%
    matches the receipts when the shares-fixed case also has compressed wages."""
    grid = bridge.load_theirs(bridge.THEIRS_PATH)
    published = grid["total_with_macro_cit"]
    ratio = published["ai_S_R_S2_V1"] / published["ai_S_F_S2_V1"]
    assert (
        rf"The Budget Lab's report gives {100 * (1 - ratio):.0f}\%, counting fiscal-year "
        r"receipts. On that basis, its workbook gives \genSlowCompTheirsPublishedLowerPct\% "
        "against the case with shares and the wage spread unchanged, and "
        rf"{100 * (1 - ratio):.0f}\% against a shares-fixed case in which wages compress too."
        in _flat("reconciliation.tex")
    )
    sides = {cell.Index: bridge.their_side(cell) for cell in grid.itertuples()}
    for period, macro in (
        ("full_year", "SlowCompTheirsLowerPct"),
        ("fiscal_year", "SlowCompTheirsPublishedLowerPct"),
    ):
        shortfall = {
            (s, w): 1
            - bridge.ratio(
                sides[f"ai_{s}_R_{w}_V1"][period],
                sides[f"ai_{s}_F_S0_V1"][period],
                "total",
            )
            for s in "SMR"
            for w in ("S0", "S2", "S3")
        }
        assert max(shortfall, key=shortfall.get) == ("S", "S2")
        assert round(100 * shortfall["S", "S2"]) == v.num(macro)


def test_washington_collects_while_the_seven_zero_states_collect_nothing(v):
    """Results, memo: Washington collects, and net revenue does not change in
    the seven zero states."""
    assert int(v["NZeroStates"]) == 7
    assert v.num("WAState") > 0


def test_site_panel_federal_keep_rate_matches_the_paper(v):
    """The scenario panel's federal keep-rate uses the same bridged basis."""
    metadata = json.loads(PANEL_DATA.read_text())["metadata"]
    assert metadata["rapidFederalKeptPct"] == v.num("KeptMatchedRapidPct")


def test_revision_note_findings(v):
    """Revision note: on the July inputs, Rapid labor income fell, poverty rose
    and revenue fell at a 0% realized share. All three change direction on the
    corrected inputs, and the transfer share rises with the stored earnings."""
    assert v.num("RevRapidPropPovPpOld") > 0 > v.num("RevRapidPropPovPpNew")
    assert v.num("RevRapidLaborGrowthOld") < 0 < v.num("RevRapidLaborGrowthNew")
    assert v.num("RevRealZeroRevOld") < 0 < v.num("RevRealZeroRevNew")
    assert v.num("RevRapidPropRevOld") < v.num("RevRapidPropRevNew")
    old, new = (v.num(f"RevKeptHouseholdRapid{x}Pct") for x in ("Old", "New"))
    assert old < new
    assert v.num("CorrTransferAbsorbPct") < v.num("TransferAbsorbPct")
    assert v.num("CorrTransferAbsorbPct") < v.num("PubTransferAbsorbPct")


@pytest.fixture(scope="module")
def run():
    return json.loads((OUTPUTS / "ai_scenarios.json").read_text())


def _cell(run, name, variant):
    for row in run["scenarios"]:
        s = row["scenario"]
        fixed = variant == "fixed"
        if s["name"] == name and s["hold_shares_fixed"] == fixed:
            if fixed or s["inequality"] == variant:
                return row
    raise KeyError((name, variant))


def test_as_forecast_labor_income_changes_by_under_a_percent(run):
    """Reconciliation: the as-forecast cases change total labor income by less
    than 1%. Methodology: it falls in Slow."""
    growth = {
        n: _cell(run, n, "proportional")["scenario"]["labor_growth"]
        for n in ("Slow", "Moderate", "Rapid")
    }
    assert all(abs(g) < 0.01 for g in growth.values())
    assert growth["Slow"] < 0 < growth["Rapid"]


def test_the_tilt_shrinks_revenue_and_the_poverty_reduction(run):
    """Results, discussion: with a proportional wage spread, the tilt shrinks
    both gains in every scenario. It reverses neither in Moderate and Rapid; in
    Slow, revenue still rises and poverty edges up."""
    base = run["baseline"]["spm_poverty_rate"]
    for name in ("Slow", "Moderate", "Rapid"):
        fixed = _cell(run, name, "fixed")
        tilted = _cell(run, name, "proportional")
        assert 0 < tilted["total_rev_change_b"] < fixed["total_rev_change_b"]
        assert fixed["spm_poverty_rate"] < tilted["spm_poverty_rate"]
        assert (tilted["spm_poverty_rate"] > base) == (name == "Slow")


def test_the_tilt_works_through_market_income_and_the_rate_on_it(run):
    """Results: market income grows less with the tilt, and governments collect
    a smaller share of each added dollar."""
    fixed = _cell(run, "Rapid", "fixed")
    tilted = _cell(run, "Rapid", "proportional")
    assert tilted["market_income_change_b"] < fixed["market_income_change_b"]
    fixed_take, tilted_take = (
        r["total_rev_change_b"] / r["market_income_change_b"] for r in (fixed, tilted)
    )
    assert tilted_take < fixed_take


def test_compressed_wages_cut_poverty_and_inequality_most(run):
    """Results: Rapid/compressive cuts poverty by more than shares fixed does.
    The net Gini falls below baseline there and rises above it in the
    proportional and expansive cases."""
    gini = run["baseline"]["net_gini"]
    comp, prop, exp, fixed = (
        _cell(run, "Rapid", x)
        for x in ("compressive", "proportional", "expansive", "fixed")
    )
    assert comp["spm_poverty_rate"] < fixed["spm_poverty_rate"]
    assert comp["net_gini"] < gini < prop["net_gini"] < exp["net_gini"]


def test_federal_programs_make_up_nearly_all_of_the_transfer_response(run):
    """States: state refundable credits and state-funded benefits change little
    across the Rapid wage variants."""
    comp, exp = (_cell(run, "Rapid", x) for x in ("compressive", "expansive"))

    def swing(*keys):
        return sum(exp[k] - comp[k] for k in keys)

    total = swing("refundable_credits_change_b", "benefits_change_b")
    state = swing("state_refundable_credits_change_b", "state_benefits_change_b")
    assert 0 < state < 0.1 * total


def _budget_lab_sheet(name):
    pytest.importorskip("openpyxl")
    pd = pytest.importorskip("pandas")
    return pd.read_excel(OUTPUTS / "yale_publishable_2030_v101.xlsx", sheet_name=name)


def test_retirement_makes_up_two_fifths_of_the_flow_in_both_models(run):
    """Revision note, sensitivity, reconciliation, AI_SCENARIOS.md: both models
    send about two fifths of the capital flow through taxable retirement
    distributions."""
    full = _cell(run, "Rapid", "proportional")["diagnostics"]
    (excluded,) = (
        r["diagnostics"]
        for r in run["sensitivities"]["capital_scope_excluding_retirement"]
        if r["scenario"]["name"] == "Rapid"
    )
    base = "baseline_positive_capital"
    ours = 1 - excluded[base] / full[base]

    sheet = _budget_lab_sheet("parameters")
    row = sheet[sheet.iloc[:, 0] == "R"].iloc[0]
    (slice_col,) = (c for c in sheet.columns if c.startswith("Retirement slice (pre"))
    (flow_col,) = (c for c in sheet.columns if c.startswith("Capital flow from shock"))
    slice_b, flow_b = row[slice_col], row[flow_col] / 1e9
    assert ours == pytest.approx(0.4, abs=0.03)
    assert slice_b / flow_b == pytest.approx(0.4, abs=0.03)


def _paper_text():
    paper = ROOT / "paper"
    files = [paper / "main.tex", *sorted((paper / "sections").glob("*.tex"))]
    return {p.name: p.read_text() for p in files}


def test_every_generated_macro_the_paper_uses_exists(v):
    """A dropped macro would stop the PDF build; CI does not run LaTeX."""
    used = {
        name
        for text in _paper_text().values()
        for name in re.findall(r"\\gen([A-Za-z]+)", text)
    }
    assert used and not used - set(v)


def _state_net(row):
    return {
        code: values["state_net_change_b"]
        for code, values in row["state_deltas"].items()
        if isinstance(values, dict) and "state_net_change_b" in values
    }


def _flat(name):
    return " ".join(_paper_text()[name].split())


def test_headline_macros_match_the_results(run, v):
    """Abstract, intro, results: the shares-fixed gain, the tax and transfer
    differences between the Rapid wage cases, and the five-state share."""
    comp, exp, prop, fixed = (
        _cell(run, "Rapid", x)
        for x in ("compressive", "expansive", "proportional", "fixed")
    )
    assert v.num("RapidFixedRev") == round(fixed["total_rev_change_b"])

    def transfers(row):
        return row["refundable_credits_change_b"] + row["benefits_change_b"]

    transfer_swing = transfers(exp) - transfers(comp)
    net_swing = exp["total_rev_change_b"] - comp["total_rev_change_b"]
    gross_swing = net_swing + transfer_swing
    assert v.num("GrossTaxSwing") == round(gross_swing)
    assert v.num("TransferAbsorbPct") == round(100 * transfer_swing / gross_swing)

    kept = prop["total_rev_change_b"] / fixed["total_rev_change_b"]
    assert v.num("KeptHouseholdRapidPct") == round(100 * kept)

    net = _state_net(prop)
    top = sorted(net.values(), reverse=True)[:5]
    share = 100 * sum(top) / sum(net.values())
    assert v.num("StateTopFiveSharePct") == round(share)
    assert share > 50  # discussion: "more than half of it in five states"


def test_results_names_the_states_behind_each_amount(v):
    """Results spells out the state names; the macros carry only codes."""
    text = _flat("results.tex")
    names = (
        ("First", "CA", "California collects"),
        ("Second", "NY", "New York"),
        ("Third", "NJ", "New Jersey"),
        ("Fourth", "MA", "Massachusetts"),
        ("Fifth", "MD", "Maryland"),
    )
    for rank, code, name in names:
        assert v[f"State{rank}"].startswith(f"{code} +")
        assert rf"{name} \stateamt{{\genState{rank}}}" in text


def test_alaska_changes_only_through_state_benefits(run):
    """Results: Alaska's net revenue changes by less than $0.1M, all of it
    state-funded benefits."""
    alaska = _cell(run, "Rapid", "proportional")["state_deltas"]["AK"]
    assert alaska["state_tax_change_b"] == 0
    assert alaska["state_refundable_credits_change_b"] == 0
    assert 0 < 1000 * abs(alaska["state_net_change_b"]) < 0.1
    text = _flat("results.tex")
    assert (
        "Alaska also levies no individual income tax, and its total changes by "
        r"less than \$\num{0.1}M, all of it through state-funded benefits"
    ) in text
    # Alaska levies an unemployment tax, which the state totals leave out.
    assert "These state totals leave out unemployment taxes" in text


def test_comparison_percentages_written_in_the_prose(run, v):
    """Reconciliation: how much less Slow/compressive raises than Slow with shares
    fixed on the Budget Lab's basis, how far our Rapid totals exceed the Budget
    Lab's, and how far our Rapid payroll gain with shares fixed does, without and
    with the Additional Medicare Tax. The prose takes each from a macro."""
    grid = bridge.load_theirs(bridge.THEIRS_PATH)
    tilted, fixed = (
        bridge.compare(run, grid, "Slow", case)["ours"]
        for case in ("compressive", "shares fixed")
    )
    medicare = bridge.load_additional_medicare(run)
    rapid = bridge.compare(run, grid, "Rapid", "shares fixed", medicare)
    lower = 1 - bridge.ratio(tilted, fixed, "total")
    assert v.num("SlowCompOursMatchedLowerPct") == round(100 * lower)
    for side, macro in (
        ("ours", "PayrollFixedRapidExcessPct"),
        ("ours_with_additional_medicare", "AddMedPayrollFixedRapidExcessPct"),
    ):
        excess = bridge.ratio(rapid[side], rapid["full_year"], "payroll") - 1
        assert v.num(macro) == round(100 * excess)
    totals = [
        bridge.compare(run, grid, "Rapid", case)
        for case in ("compressive", "proportional", "expansive")
    ]
    assert v.triplet("BridgeExcessTriplet") == [
        round(100 * (bridge.ratio(both["ours"], both["full_year"], "total") - 1))
        for both in totals
    ]

    text = _flat("reconciliation.tex")
    assert (
        r"Revenue there rises \genSlowCompOursMatchedLowerPct\% less than in Slow with "
        r"shares and the wage spread unchanged in our estimates, and "
        r"\genSlowCompTheirsLowerPct\% less in the Budget Lab's." in text
    )
    assert (
        r"by \genPayrollFixedRapidExcessPct\%, or by \genAddMedPayrollFixedRapidExcessPct\% "
        "when we add that tax to ours." in text
    )


def test_build_differences_written_in_the_prose():
    """Sensitivity, limitations: between the two data builds, the
    Rapid/proportional poverty change moved 0.04 points and New York's gain
    moved $2.0B."""
    poverty, new_york = [], []
    for name in ("ai_scenarios_buildo.json", "ai_scenarios_buildp_published.json"):
        build = json.loads((OUTPUTS / name).read_text())
        row = _cell(build, "Rapid", "proportional")
        base = build["baseline"]["spm_poverty_rate"]
        poverty.append(100 * (row["spm_poverty_rate"] - base))
        new_york.append(_state_net(row)["NY"])
    poverty_move = abs(poverty[1] - poverty[0])
    new_york_move = abs(new_york[1] - new_york[0])
    assert f"moved by {poverty_move:.2f} points" in _flat("sensitivity.tex")
    assert rf"moved by \${new_york_move:.1f}B" in _flat("discussion.tex")
