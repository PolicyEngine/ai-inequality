"""Emit paper/values_generated.tex and paper/tables_generated.tex.

Every number that appears in the paper's prose or tables is generated here from
the canonical result files — analysis/outputs/ai_scenarios.json (2030
scenarios), src/data/shiftSweepData.json (2026 mechanism sweep) and
analysis/outputs/yale_publishable_2030_v101.xlsx (the revised Budget Lab grid).

Every comparison with the Budget Lab sets full-year 2030 taxes beside full-year
2030 taxes. Their published grid holds fiscal-year 2030 receipts instead;
reconcile_budget_lab.py converts them. The amounts and shares they publish keep
"Published" in their macro names, and no macro sets one beside our figures.
If analysis/outputs/additional_medicare_tax.json exists, macros with "AddMed" in
their names repeat the Rapid comparison with that tax in our payroll line, as it
is in theirs.

Four archived files feed the stability and Head Start correction values:
analysis/outputs/ai_scenarios_buildo.json (build o),
analysis/outputs/ai_scenarios_buildp_published.json (build p as first
published, with Head Start and Early Head Start still counted in household net
income), analysis/outputs/ai_scenarios_buildp_corrected.json (same inputs and
labor shock with Head Start excluded) and
analysis/outputs/transfer_detail_buildp_published.json
(compute_transfer_detail.py on that published runtime: program-by-program
benefit totals, including the two Head Start programs). The data-build
comparison pairs the first two, because both count net income the same way;
the correction values compare the published build-p run with the corrected
one and take the Head Start amounts from the transfer detail. The revision
comparison uses a fresh July-inputs run on the headline run's runtime, with
the same treatment of stored labor inputs.

Usage:
    python analysis/emit_paper_values.py
"""

import json
import os
import sys

import pandas as pd

if __package__:
    from . import data_source
    from . import reconcile_budget_lab as bridge
    from .website_exports import scenario_federal_income_tax
else:  # python analysis/emit_paper_values.py
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from analysis import data_source
    from analysis import reconcile_budget_lab as bridge
    from analysis.website_exports import scenario_federal_income_tax

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "analysis", "outputs")
PAPER = os.path.join(ROOT, "paper")

XLSX_PATH = bridge.THEIRS_PATH
JULY_WORKBOOK = bridge.JULY_WORKBOOK
JULY_INPUTS_FILE = "ai_scenarios_v1_0_0_inputs.json"
CORRECTED_FILE = "ai_scenarios_buildp_corrected.json"

our_row = bridge.our_row

STATE_NAMES = {
    "FL": "Florida",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "WY": "Wyoming",
}


def transfers(row):
    """Transfer outlays (refundable credits + benefits) and gross taxes, $B."""
    tr = row["refundable_credits_change_b"] + row["benefits_change_b"]
    gross = row["total_rev_change_b"] + tr
    return {"transfers": tr, "gross_tax": gross}


def state_net(deltas):
    return {
        k: v["state_net_change_b"]
        for k, v in deltas.items()
        if isinstance(v, dict) and "state_net_change_b" in v
    }


def net_income_accounting(metadata):
    """What a run counted in household net income, as a comparable key.

    The model version plus the benefit programs the run kept out of net
    income. Runs from before the Head Start correction carry no
    ``net_income_excluded_benefits`` and kept nothing out.
    """
    return (
        metadata.get("country_model_version"),
        tuple(sorted(metadata.get("net_income_excluded_benefits") or ())),
    )


def data_build_values(metadata):
    """Macros that name the data build behind a run.

    ``DataBuildShort`` is the build's commit, or the start of the file's sha256
    where the build's name holds no commit.
    """
    build = data_source.data_build_id(metadata)
    commit, built = data_source.build_parts(build)
    return {
        "DataBuild": build,
        "DataBuildShort": commit or data_source.data_sha256(metadata)[:12],
        "DataBuildDate": (
            f"{built:%d %B %Y}" if built else "build date not recorded"
        ),
    }


def realization_breakeven(grid):
    """Interpolate the first break-even point on a sorted realization grid."""
    for (x0, y0), (x1, y1) in zip(grid, grid[1:]):
        if y0 == 0:
            return x0
        if y0 < 0 <= y1:
            return x0 - y0 * (x1 - x0) / (y1 - y0)
    return None


def revision_values(current, july, current_workbook_path, july_workbook_path):
    """Macros for the October 2026 revision note, using each run's own grid."""
    out = {}
    for tag, doc, workbook in (
        ("Old", july, july_workbook_path),
        ("New", current, current_workbook_path),
    ):
        for name, macro in (("Moderate", "Mod"), ("Rapid", "Rapid")):
            s = our_row(doc, name, "proportional")["scenario"]
            out[f"Rev{macro}LaborShare{tag}"] = fmt(100 * s["target_labor_share"], 1)
            out[f"Rev{macro}CapGrowth{tag}"] = fmt(100 * s["capital_growth"], 2)
            out[f"Rev{macro}LaborGrowth{tag}"] = sfmt(100 * s["labor_growth"], 2)
        for variant, macro in (("proportional", "Prop"), ("expansive", "Exp")):
            out[f"RevRapid{macro}Rev{tag}"] = sfmt(
                our_row(doc, "Rapid", variant)["total_rev_change_b"]
            )
        fixed = our_row(doc, "Rapid", "none", shares_fixed=True)
        prop = our_row(doc, "Rapid", "proportional")
        out[f"RevKeptHouseholdRapid{tag}Pct"] = fmt(
            100 * prop["total_rev_change_b"] / fixed["total_rev_change_b"], 0
        )
        out[f"RevRapidPropPovPp{tag}"] = sfmt(
            100 * (prop["spm_poverty_rate"] - doc["baseline"]["spm_poverty_rate"]), 2
        )
        real = sorted(
            (r["scenario"]["realization_rate"], r["total_rev_change_b"])
            for r in doc["sensitivities"]["realization"]
        )
        out[f"RevRealZeroRev{tag}"] = sfmt(real[0][1])
        breakeven = realization_breakeven(real)
        if breakeven is not None:
            out[f"RevRealBreakeven{tag}Pct"] = fmt(100 * breakeven, 1)
        sides = bridge.compare(
            doc, bridge.load_theirs(workbook), "Rapid", "expansive"
        )
        out[f"RevBridgeOurs{tag}"] = sfmt(sides["ours"]["total"])
        out[f"RevBridgeTheirs{tag}"] = sfmt(sides["full_year"]["total"])
        out[f"RevBridgeTheirsPublished{tag}"] = sfmt(sides["fiscal_year"]["total"])
        out[f"RevTheirCitAnchor{tag}B"] = fmt(bridge.their_anchors(workbook)["cit_b"], 1)

    # Cells the labor-share revision leaves alone (Slow and every shares-fixed
    # counterfactual) move only through the CBO growth factor's last digits.
    def key(row):
        s = row["scenario"]
        return (s["name"], s["inequality"], bool(s.get("hold_shares_fixed")))

    july_rows = {key(r): r for r in july["scenarios"]}
    untouched = [
        abs(r["total_rev_change_b"] - july_rows[key(r)]["total_rev_change_b"])
        for r in current["scenarios"]
        if r["scenario"]["name"] == "Slow" or r["scenario"].get("hold_shares_fixed")
    ]
    out["RevUntouchedMaxMoveB"] = fmt(max(untouched), 2)
    return out


def fmt(x, nd=1):
    return f"{x:.{nd}f}"


def sfmt(x, nd=0):
    return f"{x:+.{nd}f}"


def sweep_net_revenue(row):
    """A mechanism-sweep row's change in net government revenue, as the paper defines it.

    The paper's methodology section counts taxes less refundable credits and
    benefit outlays, with no health spending. Sweeps that count health coverage
    and TANF keep that measure in ``total_rev_change_published_definition_b``;
    older sweeps hold it in ``total_rev_change_b``.
    """
    return row.get(
        "total_rev_change_published_definition_b", row["total_rev_change_b"]
    )


def sweep_federal_income_tax(row):
    """A sweep row's change in federal income tax before refundable credits.

    ``income_tax_change_b`` leaves out the tax on dependents' own returns, which
    net revenue counts. Older sweeps have no field for it.
    """
    return row["income_tax_change_b"] + row.get("dependent_income_tax_change_b", 0.0)


def sweep_table(sw):
    """The appendix's ``\\tabSweep``: the mechanism sweep every 10 points.

    ``sw`` maps each shift to its sweep row. The revenue column reads
    ``sweep_net_revenue``, so the table keeps the paper's definition of net
    revenue. The income tax column includes tax on dependents' own returns.
    """
    T = [
        r"\newcommand{\tabSweep}{%",
        r"\begin{tabular}{rrrrr}",
        r"\toprule",
        r"Shift & Revenue & Income tax & Poverty & Net Gini \\",
        r"\midrule",
    ]
    for pct in range(0, 101, 10):
        r = sw[pct]
        T.append(
            f"{pct}\\% & {sweep_net_revenue(r):+.0f} & "
            f"{sweep_federal_income_tax(r):+.0f} & "
            f"{100 * r['spm_poverty_rate']:.1f}\\% & {r['net_gini']:.3f} \\\\"
        )
    T += [r"\bottomrule", r"\end{tabular}}"]
    return T


def main(paper_dir=None):
    """Write values_generated.tex and tables_generated.tex into paper_dir."""
    if paper_dir is None:
        paper_dir = PAPER
    with open(os.path.join(OUT, "ai_scenarios.json")) as fh:
        sc = json.load(fh)
    with open(os.path.join(ROOT, "src", "data", "shiftSweepData.json")) as fh:
        sweep = json.load(fh)
    xlsx = XLSX_PATH
    theirs = bridge.load_theirs(xlsx)
    anchors = bridge.their_anchors(xlsx)
    their_cbo_rev = anchors["revenue_b"]
    their_cit_anchor = anchors["cit_b"]
    cell_params = pd.read_excel(xlsx, sheet_name="cell_params", engine="openpyxl")
    (their_y0k,) = cell_params["y0_k_B"].dropna().unique()
    their_y0k = float(their_y0k)

    V = {}  # macro name -> string value
    base = sc["baseline"]
    meta = sc["metadata"]

    # --- Scenario inputs, from the run itself ---
    for name, macro in (("Slow", "Slow"), ("Moderate", "Mod"), ("Rapid", "Rapid")):
        s = our_row(sc, name, "proportional")["scenario"]
        V[f"Input{macro}GrowthPct"] = fmt(100 * s["annual_gdp_growth"], 1)
        V[f"Input{macro}LaborSharePct"] = fmt(100 * s["target_labor_share"], 1)

    # --- Baseline (2030) ---
    V["BaselinePovertyPct"] = fmt(100 * base["spm_poverty_rate"], 2)
    V["BaselineGini"] = fmt(base["net_gini"], 4)

    # --- Scenario grid rows ---
    rows = {}
    for name in ("Slow", "Moderate", "Rapid"):
        rows[(name, "fixed")] = our_row(sc, name, "none", shares_fixed=True)
        for var in ("compressive", "proportional", "expansive"):
            rows[(name, var)] = our_row(sc, name, var)

    rp = rows[("Rapid", "proportional")]
    rc = rows[("Rapid", "compressive")]
    re_ = rows[("Rapid", "expansive")]
    rf = rows[("Rapid", "fixed")]

    V["RapidFixedRev"] = sfmt(rf["total_rev_change_b"])
    V["RapidPropRev"] = sfmt(rp["total_rev_change_b"])
    V["RapidExpRev"] = sfmt(re_["total_rev_change_b"])
    V["RapidCompRev"] = sfmt(rc["total_rev_change_b"])
    V["RapidShareKeptPct"] = fmt(
        100 * rp["total_rev_change_b"] / rf["total_rev_change_b"], 0
    )
    V["RapidFixedPovPp"] = sfmt(
        100 * (rf["spm_poverty_rate"] - base["spm_poverty_rate"]), 2
    )
    V["RapidPropPovPp"] = sfmt(
        100 * (rp["spm_poverty_rate"] - base["spm_poverty_rate"]), 2
    )
    V["RapidCompPovPp"] = sfmt(
        100 * (rc["spm_poverty_rate"] - base["spm_poverty_rate"]), 2
    )
    V["RapidExpPovPp"] = sfmt(
        100 * (re_["spm_poverty_rate"] - base["spm_poverty_rate"]), 2
    )
    # Share of shares-fixed growth's poverty change the forecast tilt keeps.
    V["RapidPovGainKeptPct"] = fmt(
        100
        * (rp["spm_poverty_rate"] - base["spm_poverty_rate"])
        / (rf["spm_poverty_rate"] - base["spm_poverty_rate"]),
        0,
    )
    V["RapidPovSpanPp"] = fmt(
        100 * (re_["spm_poverty_rate"] - rc["spm_poverty_rate"]), 2
    )
    V["RapidRevRelMovePct"] = fmt(
        100 * (re_["total_rev_change_b"] / rc["total_rev_change_b"] - 1), 0
    )

    # Wage crossovers (Rapid).
    V["RapidCompLambda"] = fmt(rc["diagnostics"]["inequality_lambda"], 3)
    V["RapidExpLambda"] = fmt(re_["diagnostics"]["inequality_lambda"], 3)
    V["RapidCompCrossover"] = f"{rc['diagnostics']['labor_crossover_income']:,.0f}"
    V["RapidExpCrossover"] = f"{re_['diagnostics']['labor_crossover_income']:,.0f}"

    # Social Security cap diagnostics: baseline shares from baseline.context.
    ctx = base["context"]
    V["SSCap"] = f"{ctx['social_security_cap']:,.0f}"
    V["ShareWagesAboveCapPct"] = fmt(100 * ctx["share_of_wages_above_cap"], 1)
    V["ShareWorkersAboveCapPct"] = fmt(100 * ctx["share_of_workers_above_cap"], 1)
    V["ModelledLaborShareT"] = fmt(ctx["positive_labor_income_t"], 1)
    V["ModelledCapitalShareT"] = fmt(ctx["positive_capital_income_t"], 1)
    V["RapidCompPayroll"] = sfmt(rc["payroll_change_b"])
    V["RapidPropPayroll"] = sfmt(rp["payroll_change_b"])
    V["RapidExpPayroll"] = sfmt(re_["payroll_change_b"])
    V["RapidCompLaborPct"] = fmt(100 * rc["scenario"]["labor_growth"], 2)

    # --- Transfer decomposition across Rapid lambda variants ---
    tc, te = transfers(rc), transfers(re_)
    V["GrossTaxSwing"] = fmt(te["gross_tax"] - tc["gross_tax"], 0)
    V["TransferSwing"] = fmt(te["transfers"] - tc["transfers"], 0)
    V["TransferAbsorbPct"] = fmt(
        100
        * (te["transfers"] - tc["transfers"])
        / (te["gross_tax"] - tc["gross_tax"]),
        0,
    )
    V["BenefitSwing"] = fmt(
        re_["benefits_change_b"] - rc["benefits_change_b"], 0
    )
    V["RapidCompBenefits"] = sfmt(rc["benefits_change_b"])
    V["RapidExpBenefits"] = sfmt(re_["benefits_change_b"])
    V["SnapSwing"] = fmt(re_["snap_change_b"] - rc["snap_change_b"], 0)
    V["RapidCompSnap"] = sfmt(rc["snap_change_b"])
    V["RapidExpSnap"] = sfmt(re_["snap_change_b"])
    V["SsiSwing"] = fmt(re_["ssi_change_b"] - rc["ssi_change_b"], 0)
    V["CreditSwing"] = fmt(
        re_["refundable_credits_change_b"] - rc["refundable_credits_change_b"], 0
    )
    mc = rows[("Moderate", "compressive")]
    me = rows[("Moderate", "expansive")]
    V["ModCompBenefits"] = sfmt(mc["benefits_change_b"])
    V["ModExpBenefits"] = sfmt(me["benefits_change_b"])
    V["NetRevSwing"] = fmt(
        re_["total_rev_change_b"] - rc["total_rev_change_b"], 0
    )

    # --- States ---
    V["RapidCompState"] = sfmt(rc["state_tax_change_b"])
    V["RapidPropState"] = sfmt(rp["state_tax_change_b"])
    V["RapidExpState"] = sfmt(re_["state_tax_change_b"])
    exp_state_net = (
        re_["state_tax_change_b"] - re_["state_refundable_credits_change_b"]
    )
    V["RapidExpStateNet"] = sfmt(exp_state_net)
    V["RapidStateSpanRatio"] = fmt(
        re_["state_tax_change_b"] / rc["state_tax_change_b"], 2
    )
    sn = state_net(rp["state_deltas"])
    top5 = sorted(sn.items(), key=lambda kv: kv[1], reverse=True)[:5]
    V["StateTopFiveSharePct"] = fmt(
        100 * sum(v for _, v in top5) / sum(sn.values()), 0
    )
    for (code, val), macro in zip(
        top5, ("StateFirst", "StateSecond", "StateThird", "StateFourth", "StateFifth")
    ):
        V[macro] = f"{code} {val:+.1f}"
    V["WAState"] = sfmt(sn["WA"], 1)
    # Zero-collecting states are derived from the data, not asserted.
    zero_states = sorted(k for k, v in sn.items() if v == 0.0)
    n_zero = len(zero_states)
    V["NZeroStates"] = str(n_zero)
    names = [STATE_NAMES.get(s, s) for s in zero_states]
    V["ZeroStatesList"] = ", ".join(names[:-1]) + " and " + names[-1]
    V["ZeroStatesCodes"] = ", ".join(zero_states)

    # --- Realization sweep ---
    real = sorted(
        sc["sensitivities"]["realization"],
        key=lambda r: r["scenario"]["realization_rate"],
    )
    revs = {
        r["scenario"]["realization_rate"]: r["total_rev_change_b"] for r in real
    }
    revs[1.0] = rp["total_rev_change_b"]
    V["RealZeroRev"] = sfmt(revs[0.0])
    V["RealFullRev"] = sfmt(revs[1.0])
    # Linear interpolation for the breakeven realized share.
    grid = sorted(revs.items())
    breakeven = realization_breakeven(grid)
    # Revenue may stay positive at every realized share, in which case there
    # is no breakeven to report and the prose must not cite one.
    if breakeven is not None:
        V["RealBreakevenPct"] = fmt(100 * breakeven, 1)
    V["RealGridStepPct"] = fmt(100 * (grid[1][0] - grid[0][0]), 0)
    # Largest gap between the sweep and the straight line through its ends, as
    # a share of the revenue range: the "linear to within a percent" check.
    (x_lo, y_lo), (x_hi, y_hi) = grid[0], grid[-1]
    line_gap = max(
        abs(y - (y_lo + (x - x_lo) * (y_hi - y_lo) / (x_hi - x_lo))) for x, y in grid
    )
    V["RealLineMaxGapPct"] = fmt(100 * line_gap / abs(y_hi - y_lo), 1)
    V["RealFullLessZeroB"] = fmt(revs[1.0] - revs[0.0], 0)
    V["RealQuarterRev"] = sfmt(revs[0.25])
    povs = [r["spm_poverty_rate"] for r in real] + [rp["spm_poverty_rate"]]
    V["RealPovMinPct"] = fmt(100 * min(povs), 2)
    V["RealPovMaxPct"] = fmt(100 * max(povs), 2)
    V["RealPovSpanPp"] = fmt(100 * (max(povs) - min(povs)), 2)
    their_rapid_cit = theirs.loc["ai_R_R_S0_V1", "macro_cit_delta"]
    V["TheirRapidCit"] = sfmt(their_rapid_cit)
    # Their wedge equals g_K times their CBO 2030 CIT level on every committed
    # cell (the base cancels): verify against their own per-cell g_k rather
    # than asserting it.
    n_cells = len(cell_params)
    cit_dev = max(
        abs(row.delta_R_CIT_B - row.g_k * their_cit_anchor)
        for row in cell_params.itertuples()
    )
    V["TheirCitAnchorB"] = fmt(their_cit_anchor, 1)
    V["CitWedgeMaxDevB"] = fmt(cit_dev, 3)
    V["TheirNCells"] = str(n_cells)
    V["RealZeroAllIn"] = sfmt(revs[0.0] + their_rapid_cit)

    # --- Capital scope ---
    scope = {
        r["scenario"]["name"]: r
        for r in sc["sensitivities"]["capital_scope_excluding_retirement"]
    }
    for name, macro in (("Slow", "Slow"), ("Moderate", "Mod"), ("Rapid", "Rapid")):
        full = rows[(name, "proportional")]["total_rev_change_b"]
        excl = scope[name]["total_rev_change_b"]
        V[f"{macro}ScopeFull"] = sfmt(full)
        V[f"{macro}ScopeExcl"] = sfmt(excl)
    scope_diff = (
        scope["Rapid"]["total_rev_change_b"]
        - rows[("Rapid", "proportional")]["total_rev_change_b"]
    )
    V["RapidScopeDiff"] = sfmt(scope_diff)
    V["RapidScopeDiffAbs"] = fmt(abs(scope_diff), 0)
    V["RapidScopeCutPct"] = fmt(
        100 * -scope_diff / rows[("Rapid", "proportional")]["total_rev_change_b"], 0
    )
    # The span between the Slow and Rapid headlines, against which the
    # realization span (RealFullLessZeroB) is compared.
    V["ScenarioSpanB"] = fmt(
        rows[("Rapid", "proportional")]["total_rev_change_b"]
        - rows[("Slow", "proportional")]["total_rev_change_b"],
        0,
    )

    # --- Average tax rate cross-check ---
    V["RapidPropMarketDelta"] = sfmt(rp["market_income_change_b"])
    V["RapidPropATRPct"] = fmt(
        100 * rp["total_rev_change_b"] / rp["market_income_change_b"], 1
    )
    # Their report's Rapid band (21% to 32%) is the change in fiscal-year
    # federal receipts, including their corporate wedge, over the gross factor
    # income the shock adds in a full year: the capital flow X plus the change
    # in labor income. The matched rates put full-year taxes over full-year
    # income on both sides (ours over the market income our shock adds), per
    # wage-spread variant.
    rapid_cell = cell_params[
        (cell_params["variant"] == "R")
        & (cell_params["share_mode"] == "R")
        & (cell_params["labor_scenario"] == "S0")
    ].iloc[0]
    their_gross = rapid_cell.X_B + rapid_cell.y1_l_B - rapid_cell.y0_l_B
    V["TheirRapidGrossIncomeB"] = fmt(their_gross, 0)
    # Every case as (ours, theirs), both for the full year.
    cases = {
        (name, case): bridge.compare(sc, theirs, name, case)
        for name in ("Slow", "Moderate", "Rapid")
        for case in bridge.CASES
    }
    spreads = ("compressive", "proportional", "expansive")
    rapid = [cases["Rapid", var] for var in spreads]
    rapid_market = [rows["Rapid", var]["market_income_change_b"] for var in spreads]

    def triplet(values, form="{:+.0f}"):
        return "/".join(form.format(x) for x in values)

    V["AtrOursMatchedTriplet"] = triplet(
        (100 * c["ours"]["total"] / m for c, m in zip(rapid, rapid_market)), "{:.0f}"
    )
    V["AtrTheirsTriplet"] = triplet(
        (100 * c["full_year"]["total"] / their_gross for c in rapid), "{:.0f}"
    )
    V["AtrTheirsPublishedTriplet"] = triplet(
        (100 * c["fiscal_year"]["total"] / their_gross for c in rapid), "{:.0f}"
    )

    # --- Reconciliation with their committed grid ---
    headline = cases["Rapid", "expansive"]
    us, them, published = (headline[k] for k in ("ours", "full_year", "fiscal_year"))
    V["BridgeWedge"] = sfmt(them["cit"])
    for macro, side in (
        ("Ours", us),
        ("Theirs", them),
        ("TheirsPublished", published),
    ):
        V[f"Bridge{macro}IIT"] = sfmt(side["iit_net"])
        V[f"Bridge{macro}Payroll"] = sfmt(side["payroll"])
        V[f"Bridge{macro}Total"] = sfmt(side["total"])
        # CBO's level is fiscal-year revenue: a common scale for the changes.
        V[f"Bridge{macro}CboPct"] = fmt(100 * side["total"] / their_cbo_rev, 1)
    V["BridgeRatio"] = fmt(bridge.ratio(us, them, "total"), 2)
    V["TheirCBORevB"] = f"{their_cbo_rev:,.0f}"
    V["TheirYZeroKT"] = fmt(their_y0k / 1000, 2)
    V["BaseGapPct"] = fmt(
        100 * (ctx["positive_capital_income_t"] * 1000 / their_y0k - 1), 0
    )
    V["IITRatio"] = fmt(bridge.ratio(us, them, "iit_net"), 2)
    prop = cases["Rapid", "proportional"]
    V["IITRatioProp"] = fmt(bridge.ratio(prop["ours"], prop["full_year"], "iit_net"), 2)

    V["BridgeTripletOurs"] = triplet(c["ours"]["total"] for c in rapid)
    V["BridgeTripletTheirs"] = triplet(c["full_year"]["total"] for c in rapid)
    V["BridgeTripletTheirsPublished"] = triplet(c["fiscal_year"]["total"] for c in rapid)
    V["BridgeRatioTriplet"] = triplet(
        (bridge.ratio(c["ours"], c["full_year"], "total") for c in rapid), "{:.2f}"
    )
    V["BridgeExcessTriplet"] = triplet(
        (100 * (bridge.ratio(c["ours"], c["full_year"], "total") - 1) for c in rapid),
        "{:.0f}",
    )
    # Both totals hold the same corporate estimate, which narrows the excess.
    V["BridgeNoCorpExcessTriplet"] = triplet(
        (
            100 * (bridge.ratio(c["ours"], c["full_year"], "microsim_total") - 1)
            for c in rapid
        ),
        "{:.0f}",
    )
    fixed = cases["Rapid", "shares fixed"]
    V["BridgeFixedRapidExcessPct"] = fmt(
        100 * (bridge.ratio(fixed["ours"], fixed["full_year"], "total") - 1), 0
    )
    V["PayrollTripletOurs"] = triplet(c["ours"]["payroll"] for c in rapid)
    V["PayrollTripletTheirs"] = triplet(c["full_year"]["payroll"] for c in rapid)
    V["PayrollTripletTheirsPublished"] = triplet(
        c["fiscal_year"]["payroll"] for c in rapid
    )
    for macro, item in (("IIT", "iit_net"), ("Payroll", "payroll")):
        V[f"{macro}GapTriplet"] = triplet(
            bridge.gap(c["ours"], c["full_year"], item) for c in rapid
        )
    V["PayrollMaxCellGap"] = fmt(
        max(
            abs(bridge.gap(c["ours"], c["full_year"], "payroll"))
            for (_, case), c in cases.items()
            if case != "shares fixed"
        ),
        1,
    )

    # Payroll in the shares-fixed counterfactuals, where labor income grows with
    # output: the level response, which the as-forecast cells (small aggregate
    # labor growth) do not test.
    fixed = cases["Rapid", "shares fixed"]
    V["PayrollFixedRapidOurs"] = sfmt(fixed["ours"]["payroll"])
    V["PayrollFixedRapidTheirs"] = sfmt(fixed["full_year"]["payroll"])
    V["PayrollFixedRapidTheirsPublished"] = sfmt(fixed["fiscal_year"]["payroll"])
    fixed_payroll_ratio = bridge.ratio(fixed["ours"], fixed["full_year"], "payroll")
    V["PayrollFixedRapidRatio"] = fmt(fixed_payroll_ratio, 1)
    V["PayrollFixedRapidExcessPct"] = fmt(100 * (fixed_payroll_ratio - 1), 0)

    # The same Rapid comparison with the Additional Medicare Tax in our payroll
    # line. Their payroll line always counts it.
    medicare = bridge.load_additional_medicare(sc)
    if medicare is not None:
        both = {
            case: bridge.compare(sc, theirs, "Rapid", case, medicare)
            for case in bridge.CASES
        }
        added = {c: x["ours_with_additional_medicare"] for c, x in both.items()}
        full = {c: x["full_year"] for c, x in both.items()}
        V["AddMedTriplet"] = triplet(
            (medicare[f"Rapid / {var}"] for var in spreads), "{:+.1f}"
        )
        V["AddMedFixedRapid"] = sfmt(medicare["Rapid / shares fixed"], 1)
        V["AddMedPayrollTripletOurs"] = triplet(added[var]["payroll"] for var in spreads)
        V["AddMedPayrollGapTriplet"] = triplet(
            bridge.gap(added[var], full[var], "payroll") for var in spreads
        )
        V["AddMedPayrollFixedRapidOurs"] = sfmt(added["shares fixed"]["payroll"])
        V["AddMedPayrollFixedRapidExcessPct"] = fmt(
            100
            * (bridge.ratio(added["shares fixed"], full["shares fixed"], "payroll") - 1),
            0,
        )
        V["AddMedBridgeOursPayroll"] = sfmt(added["expansive"]["payroll"])
        V["AddMedBridgeOursTotal"] = sfmt(added["expansive"]["total"])
        V["AddMedBridgeRatio"] = fmt(
            bridge.ratio(added["expansive"], full["expansive"], "total"), 2
        )
        V["AddMedBridgeTripletOurs"] = triplet(added[var]["total"] for var in spreads)
        V["AddMedBridgeRatioTriplet"] = triplet(
            (bridge.ratio(added[var], full[var], "total") for var in spreads), "{:.2f}"
        )
        V["AddMedKeptMatchedRapidPct"] = fmt(
            100
            * bridge.ratio(added["proportional"], added["shares fixed"], "total"),
            0,
        )

    # Market-income deltas behind the tilt (Section: national vs modelled shares).
    V["RapidFixedMarketDelta"] = sfmt(rf["market_income_change_b"])

    # Tilt ratios: shares fixed / as forecast (proportional), full-year federal
    # tax plus their corporate wedge on both sides; household basis separately.
    for name, macro in (("Slow", "Slow"), ("Moderate", "Mod"), ("Rapid", "Rapid")):
        fixed, tilted = cases[name, "shares fixed"], cases[name, "proportional"]
        for tag, side in (
            ("OursMatched", "ours"),
            ("Theirs", "full_year"),
            ("TheirsPublished", "fiscal_year"),
        ):
            V[f"Tilt{tag}{macro}"] = fmt(
                bridge.ratio(fixed[side], tilted[side], "total"), 2
            )
            # Keep-rates (inverse tilt ratios), so the paper can state the basis.
            kept = tag.removeprefix("Ours")
            V[f"Kept{kept}{macro}Pct"] = fmt(
                100 * bridge.ratio(tilted[side], fixed[side], "total"), 0
            )
        # The federal microsimulation total without their wedge: separates the
        # wedge's effect on the keep-rate from that of states and transfers.
        V[f"KeptFederalNoWedge{macro}Pct"] = fmt(
            100 * bridge.ratio(tilted["ours"], fixed["ours"], "microsim_total"), 0
        )
        household = (
            rows[(name, "proportional")]["total_rev_change_b"]
            / rows[(name, "fixed")]["total_rev_change_b"]
        )
        V[f"TiltOursHousehold{macro}"] = fmt(1 / household, 2)
        V[f"KeptHousehold{macro}Pct"] = fmt(100 * household, 0)

    # Slow / compressive extreme case: percent below shares-and-distribution
    # unchanged (their S_F_S0 vs S_R_S2; ours shares-fixed vs compressive).
    # SlowCompOursLowerPct counts all governments; OursMatched uses the federal
    # basis theirs has.
    fixed, squeezed = cases["Slow", "shares fixed"], cases["Slow", "compressive"]
    for tag, side in (
        ("OursMatched", "ours"),
        ("Theirs", "full_year"),
        ("TheirsPublished", "fiscal_year"),
    ):
        V[f"SlowComp{tag}LowerPct"] = fmt(
            100 * (1 - bridge.ratio(squeezed[side], fixed[side], "total")), 0
        )
    ours_low = 1 - (
        rows[("Slow", "compressive")]["total_rev_change_b"]
        / rows[("Slow", "fixed")]["total_rev_change_b"]
    )
    V["SlowCompOursLowerPct"] = fmt(100 * ours_low, 0)

    # --- Mechanism sweep (2026) ---
    sw = {r["shift_pct"]: r for r in sweep["scenarios"]}
    V["SweepYear"] = str(sweep["metadata"]["year"])
    V["SweepBaseGini"] = fmt(sw[0]["net_gini"], 3)
    V["SweepFullGini"] = fmt(sw[100]["net_gini"], 3)
    V["SweepBasePovPct"] = fmt(100 * sw[0]["spm_poverty_rate"], 1)
    V["SweepFullPovPct"] = fmt(100 * sw[100]["spm_poverty_rate"], 1)
    trough = min(sweep["scenarios"], key=sweep_net_revenue)
    V["SweepTroughRev"] = sfmt(sweep_net_revenue(trough))
    V["SweepTroughShift"] = str(trough["shift_pct"])
    V["SweepFullRev"] = sfmt(sweep_net_revenue(sw[100]))
    ten = sw[10]
    V["SweepTenIIT"] = sfmt(sweep_federal_income_tax(ten))
    V["SweepTenOrdinaryRate"] = sfmt(ten["fed_main_rates_change_b"])
    V["SweepTenGainsRate"] = sfmt(ten["fed_capital_gains_tax_change_b"])
    V["SweepTenNiit"] = sfmt(ten["fed_niit_change_b"])
    V["SweepTenPayroll"] = sfmt(
        ten["employee_ss_tax_change_b"]
        + ten["employee_medicare_tax_change_b"]
        + ten["employer_payroll_change_b"]
        + ten.get("self_employment_tax_change_b", 0.0)
    )
    bf = sweep["metadata"]["baseline_facts"]
    V["SweepLaborT"] = fmt(bf["positive_labor_income_t"], 1)
    V["SweepCapitalT"] = fmt(bf["positive_capital_income_t"], 1)
    V["SweepHHCapSharePct"] = fmt(
        100 * bf["households_with_positive_capital_income_share"], 0
    )
    dec = {
        s["shift_pct"]: s for s in bf["decile_impacts"]["scenarios"]
    }
    d100 = {d["decile"]: d["pct_change"] for d in dec[100]["deciles"]}
    V["SweepTopDecilePct"] = sfmt(d100[10], 0)
    V["SweepBottomDecilePct"] = sfmt(d100[1], 1)
    worst = min((v, k) for k, v in d100.items() if k != 10)
    V["SweepWorstDecilePct"] = fmt(worst[0], 1)
    V["SweepWorstDecile"] = str(worst[1])

    # --- Forecast-equivalence mapping (sweep axis position of scenarios) ---
    for name, macro in (("Slow", "Slow"), ("Moderate", "Mod"), ("Rapid", "Rapid")):
        s = rows[(name, "proportional")]["scenario"]
        k = 1 - (1 + s["labor_growth"]) / (1 + s["gdp_growth"])
        V[f"ForecastShift{macro}Pct"] = fmt(100 * k, 1)

    # --- Calibration constants and identity diagnostics ---
    V["IdentityMaxResidual"] = fmt(
        max(abs(r["identity_residual_b"]) for r in sc["scenarios"]), 3
    )
    V["ModelVersion"] = meta["country_model_version"]
    V["RunnerVersion"] = meta["policyengine_version"]
    V.update(data_build_values(meta))

    # --- Stability across data builds (build o vs build p, same model) ---
    # A data-only comparison needs the same model and the same net-income
    # accounting on both builds. Build o was run while Head Start and Early
    # Head Start were still counted in net income, so it is compared with
    # build p as published, which counted them the same way, rather than with
    # the archived corrected build-p run.
    with open(os.path.join(OUT, "ai_scenarios_buildo.json")) as fh:
        old = json.load(fh)
    with open(os.path.join(OUT, "ai_scenarios_buildp_published.json")) as fh:
        pub = json.load(fh)
    assert net_income_accounting(old["metadata"]) == net_income_accounting(
        pub["metadata"]
    ), "build-o and build-p stability runs count net income differently"
    with open(os.path.join(OUT, CORRECTED_FILE)) as fh:
        corrected = json.load(fh)
    for field in ("country_model_version", "policyengine_version"):
        assert pub["metadata"][field] == corrected["metadata"][field], field
    data_source.check_same_data(
        pub["metadata"], corrected["metadata"], "the published and corrected runs"
    )

    def skey(r):
        s = r["scenario"]
        return (s["name"], s["inequality"], bool(s.get("hold_shares_fixed")))

    orows = {skey(r): r for r in old["scenarios"]}
    obase = old["baseline"]
    prows = {skey(r): r for r in pub["scenarios"]}
    pbase = pub["baseline"]
    max_abs = max_rel = max_rel_mr = max_pov = 0.0
    for r in pub["scenarios"]:
        o = orows[skey(r)]
        d = abs(r["total_rev_change_b"] - o["total_rev_change_b"])
        rel = d / abs(o["total_rev_change_b"])
        max_abs = max(max_abs, d)
        max_rel = max(max_rel, rel)
        if r["scenario"]["name"] != "Slow":
            max_rel_mr = max(max_rel_mr, rel)
        dpov = abs(
            (r["spm_poverty_rate"] - pbase["spm_poverty_rate"])
            - (o["spm_poverty_rate"] - obase["spm_poverty_rate"])
        )
        max_pov = max(max_pov, dpov)
    V["StabMaxAbsRevB"] = fmt(max_abs, 1)
    V["StabMaxRelPct"] = fmt(100 * max_rel, 0)
    V["StabMaxRelModRapidPct"] = fmt(100 * max_rel_mr, 1)
    V["StabMaxPovChangePp"] = fmt(100 * max_pov, 2)
    V["StabTopOneOld"] = fmt(100 * obase["net_top_1_share"], 2)
    V["StabTopOneNew"] = fmt(100 * pbase["net_top_1_share"], 2)
    V["BaselineTopOnePct"] = fmt(100 * base["net_top_1_share"], 2)
    ny_old = orows[("Rapid", "proportional", False)]["state_deltas"]["NY"][
        "state_net_change_b"
    ]
    ny_pub = prows[("Rapid", "proportional", False)]["state_deltas"]["NY"][
        "state_net_change_b"
    ]
    V["StabNYOld"] = fmt(ny_old, 1)
    V["StabNYNew"] = fmt(ny_pub, 1)

    # --- Head Start correction (build p as published vs the corrected run) ---
    # Keep the original shock on both sides. A fresh July run also shocks
    # *_before_lsr, changing the payments of programs other than Head Start.
    jrows = {skey(r): r for r in corrected["scenarios"]}
    V["CorrMaxRevMoveB"] = fmt(
        max(
            abs(r["total_rev_change_b"] - prows[skey(r)]["total_rev_change_b"])
            for r in corrected["scenarios"]
        ),
        0,
    )
    jtc = transfers(jrows[("Rapid", "compressive", False)])
    jte = transfers(jrows[("Rapid", "expansive", False)])
    V["CorrTransferSwing"] = fmt(jte["transfers"] - jtc["transfers"], 0)
    V["CorrTransferAbsorbPct"] = fmt(
        100
        * (jte["transfers"] - jtc["transfers"])
        / (jte["gross_tax"] - jtc["gross_tax"]),
        0,
    )
    ptc = transfers(prows[("Rapid", "compressive", False)])
    pte = transfers(prows[("Rapid", "expansive", False)])
    V["PubTransferSwing"] = fmt(pte["transfers"] - ptc["transfers"], 0)
    V["PubTransferAbsorbPct"] = fmt(
        100
        * (pte["transfers"] - ptc["transfers"])
        / (pte["gross_tax"] - ptc["gross_tax"]),
        0,
    )
    V["PubBaselineGini"] = fmt(pbase["net_gini"], 4)

    # The Head Start amounts the published run counted, from the transfer
    # detail on the same runtime and data. Its benefit changes must equal the
    # published scenario file's, so it cannot come from a different run.
    with open(os.path.join(OUT, "transfer_detail_buildp_published.json")) as fh:
        pub_detail = json.load(fh)
    assert net_income_accounting(pub_detail["metadata"]) == net_income_accounting(
        pub["metadata"]
    ), "published transfer detail counts net income differently"
    data_source.check_same_data(
        pub_detail["metadata"], pub["metadata"], "the transfer detail and its run"
    )
    for variant, detail in pub_detail["scenarios"].items():
        published_benefits = prows[("Rapid", variant, False)]["benefits_change_b"]
        assert (
            abs(detail["deltas_b"]["household_benefits"] - published_benefits) < 1e-6
        ), f"transfer detail and published run differ on Rapid / {variant}"
    pub_totals = pub_detail["baseline_totals"]
    V["PubEarlyHeadStartB"] = fmt(pub_totals["early_head_start"] / 1e9, 0)
    V["PubHeadStartB"] = fmt(pub_totals["head_start"] / 1e9, 0)

    # --- The Budget Lab's 2026-10-09 revision (July inputs vs this run) ---
    with open(os.path.join(OUT, JULY_INPUTS_FILE)) as fh:
        july = json.load(fh)
    before = july["metadata"]
    assert net_income_accounting(before) == net_income_accounting(meta)
    assert before["runtime_fingerprint"]["digest"] == meta["runtime_fingerprint"]["digest"]
    data_source.check_same_data(before, meta, "the July and October inputs")
    for field in ("shock_revision", "capital_income_vars"):
        assert before[field] == meta[field], field
    assert before["budget_lab_version"] == "v1.0.0"
    assert meta["budget_lab_version"] == "v1.0.1"
    V.update(revision_values(sc, july, xlsx, JULY_WORKBOOK))

    # ---------------- values_generated.tex ----------------
    lines = [
        "% values_generated.tex — machine-generated by analysis/emit_paper_values.py",
        "% from analysis/outputs/ai_scenarios.json, src/data/shiftSweepData.json,",
        "% analysis/outputs/yale_publishable_2030_v101.xlsx and the comparison files",
        "% ai_scenarios_v1_0_0_inputs.json, yale_publishable_2030.xlsx,",
        "% budget_lab_income_2030_v100.json, budget_lab_income_2030_v101.json,",
        "% ai_scenarios_buildo.json, ai_scenarios_buildp_published.json,",
        "% ai_scenarios_buildp_corrected.json and",
        "% transfer_detail_buildp_published.json. DO NOT EDIT BY HAND.",
    ]
    for k, v in V.items():
        lines.append(rf"\newcommand{{\gen{k}}}{{{v}}}")
    os.makedirs(paper_dir, exist_ok=True)
    with open(os.path.join(paper_dir, "values_generated.tex"), "w") as fh:
        fh.write("\n".join(lines) + "\n")

    # ---------------- tables_generated.tex ----------------
    T = []
    T.append("% tables_generated.tex — machine-generated by analysis/emit_paper_values.py.")
    T.append("% DO NOT EDIT BY HAND.")

    def pov(row):
        return 100 * (row["spm_poverty_rate"] - base["spm_poverty_rate"])

    # Scenario grid.
    T.append(r"\newcommand{\tabScenarioGrid}{%")
    T.append(r"\begin{tabular}{lrrrrrrr}")
    T.append(r"\toprule")
    T.append(
        r"Scenario & Revenue & Income tax & Payroll & State & Poverty & $\Delta$pp & Net Gini \\"
    )
    T.append(r"\midrule")
    for name in ("Slow", "Moderate", "Rapid"):
        for var, label in (
            ("fixed", "shares fixed"),
            ("compressive", "compressive"),
            ("proportional", "proportional"),
            ("expansive", "expansive"),
        ):
            r = rows[(name, var)]
            T.append(
                f"{name} / {label} & {r['total_rev_change_b']:+.0f} & "
                f"{scenario_federal_income_tax(r):+.0f} & {r['payroll_change_b']:+.0f} & "
                f"{r['state_tax_change_b']:+.0f} & {100 * r['spm_poverty_rate']:.2f}\\% & "
                f"{pov(r):+.2f} & {r['net_gini']:.4f} \\\\"
            )
        if name != "Rapid":
            T.append(r"\addlinespace")
    T.append(r"\bottomrule")
    T.append(r"\end{tabular}}")

    # Tilt table.
    T.append(r"\newcommand{\tabTilt}{%")
    T.append(r"\begin{tabular}{lrrr}")
    T.append(r"\toprule")
    T.append(r"Scenario & Shares fixed & As forecast & Share kept \\")
    T.append(r"\midrule")
    for name in ("Slow", "Moderate", "Rapid"):
        a = rows[(name, "fixed")]["total_rev_change_b"]
        b = rows[(name, "proportional")]["total_rev_change_b"]
        T.append(
            f"{name} & {a:+.0f} & {b:+.0f} & {100 * b / a:.0f}\\% \\\\"
        )
    T.append(r"\bottomrule")
    T.append(r"\end{tabular}}")

    # Realization table.
    T.append(r"\newcommand{\tabRealization}{%")
    T.append(r"\begin{tabular}{lr}")
    T.append(r"\toprule")
    T.append(r"Realized share & Revenue \\")
    T.append(r"\midrule")
    for rate, rev in sorted(revs.items()):
        note = " (today's rate, their assumption)" if rate == 1.0 else ""
        T.append(f"{100 * rate:.0f}\\%{note} & {rev:+.0f} \\\\")
    T.append(r"\bottomrule")
    T.append(r"\end{tabular}}")

    # Capital-scope table.
    T.append(r"\newcommand{\tabCapitalScope}{%")
    T.append(r"\begin{tabular}{lrrr}")
    T.append(r"\toprule")
    T.append(r"Scenario & Full capital set & Excl.\ retirement & Difference \\")
    T.append(r"\midrule")
    for name in ("Slow", "Moderate", "Rapid"):
        full = rows[(name, "proportional")]["total_rev_change_b"]
        excl = scope[name]["total_rev_change_b"]
        T.append(f"{name} & {full:+.0f} & {excl:+.0f} & {excl - full:+.0f} \\\\")
    T.append(r"\bottomrule")
    T.append(r"\end{tabular}}")

    # Bridge table: full-year amounts, then the ones the Budget Lab publishes.
    T.append(r"\newcommand{\tabBridge}{%")
    T.append(r"\begin{tabular}{lrrrr}")
    T.append(r"\toprule")
    T.append(
        r"Rapid / expansive & IIT (net) & Payroll & Corporate tax & Total \\"
    )
    T.append(r"\midrule")

    def bridge_line(label, side):
        T.append(
            f"{label} & {side['iit_net']:+.0f} & {side['payroll']:+.0f} & "
            f"{side['cit']:+.0f} & {side['total']:+.0f} \\\\"
        )

    bridge_line("This paper, full year", us)
    if medicare is not None:
        bridge_line("This paper, with the Additional Medicare Tax", added["expansive"])
    bridge_line("Budget Lab, full year", them)
    T.append(r"\addlinespace")
    bridge_line("Budget Lab, fiscal-year receipts as published", published)
    T.append(r"\bottomrule")
    T.append(r"\end{tabular}}")

    # Income tax and payroll table (all nine as-forecast cells, full year).
    T.append(r"\newcommand{\tabPayrollCells}{%")
    T.append(r"\begin{tabular}{lrrrr}")
    T.append(r"\toprule")
    T.append(r"Cell & \multicolumn{2}{c}{IIT net of credits} & \multicolumn{2}{c}{Payroll} \\")
    T.append(r" & Ours & Theirs & Ours & Theirs \\")
    T.append(r"\midrule")
    for name in ("Slow", "Moderate", "Rapid"):
        for var in spreads:
            o, t = (cases[name, var][side] for side in ("ours", "full_year"))
            T.append(
                f"{name} / {var} & {o['iit_net']:+.0f} & {t['iit_net']:+.0f} & "
                f"{o['payroll']:+.0f} & {t['payroll']:+.0f} \\\\"
            )
        if name != "Rapid":
            T.append(r"\addlinespace")
    T.append(r"\bottomrule")
    T.append(r"\end{tabular}}")

    # Top-state table.
    T.append(r"\newcommand{\tabStates}{%")
    T.append(r"\begin{tabular}{lr}")
    T.append(r"\toprule")
    T.append(r"State & Net revenue change \\")
    T.append(r"\midrule")
    for code, val in sorted(sn.items(), key=lambda kv: kv[1], reverse=True)[:10]:
        T.append(f"{code} & {val:+.2f} \\\\")
    T.append(r"\addlinespace")
    T.append(
        rf"\multicolumn{{2}}{{l}}{{\footnotesize {n_zero} states collect exactly \$0: "
        + V["ZeroStatesCodes"]
        + r".} \\"
    )
    T.append(r"\bottomrule")
    T.append(r"\end{tabular}}")

    # Sweep table (every 10 points).
    T.extend(sweep_table(sw))

    with open(os.path.join(paper_dir, "tables_generated.tex"), "w") as fh:
        fh.write("\n".join(T) + "\n")

    print(f"wrote {len(V)} macros and 8 tables to {paper_dir}")
    for k in sorted(V):
        print(f"  \\gen{k} = {V[k]}")


if __name__ == "__main__":
    main()
