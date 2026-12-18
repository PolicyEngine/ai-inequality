"""Compare our scenario results to The Budget Lab's, cell by cell.

Their AI-Fiscal repository (github.com/Budget-Lab-Yale/AI-Fiscal, MIT) commits
the full published result grid:
`results/aggregates/ai_fiscal_publishable_2030_latest.xlsx`, with revenue by
instrument for all 18 cells. The revised bridge reads
yale_publishable_2030_v101.xlsx (v1.0.1, 2026-10-09, AI-Fiscal 2190fe15,
blob b4cdf12c). The July bridge uses yale_publishable_2030.xlsx (v1.0.0,
2026-07-20, AI-Fiscal 7e6335fb, blob 3090e94d). Two accounting details matter
for both releases:

  The wedge cancels its base.  Their corporate line is
  dR_CIT = X * (R_CIT_CBO / Y0_K) with X = Y0_K * g, so dR_CIT = g * R_CIT_CBO
  — the capital base drops out. Every committed macro_cit_delta equals g times
  the workbook's CBO 2030 CIT level: $477.3B in v1.0.1, $486.1B in v1.0.0. The
  earliest bridge applied a flat 10.5% to OUR larger capital base, overstating
  the borrowed wedge (Rapid, v1.0.0: $96B vs the correct $84B).

  The base is not recoverable from the wedge.  Because it cancels, "inverting
  the identity" says nothing about their Y0_K. Their committed cell_params
  sheet records it instead: $4.51T of baseline realized taxable capital
  income (y0_k_B), the same in both releases.

Alignment of cells: their share_mode R (reallocate) is our as-forecast run and
F (fixed share) is our shares-fixed counterfactual; S0/S2/S3 are our
proportional/compressive/expansive. Their microsim total = individual income
tax + payroll - refundable-credit outlays, which matches our federal IIT net of
refundable credits plus payroll.

Usage:
    python analysis/reconcile_budget_lab.py [ours.json] [theirs.xlsx]
"""

import json
import os
import sys

import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
OURS_PATH = os.path.join(OUT, "ai_scenarios.json")
THEIRS_PATH = os.path.join(OUT, "yale_publishable_2030_v101.xlsx")
JULY_WORKBOOK = os.path.join(OUT, "yale_publishable_2030.xlsx")

VARIANT = {"Slow": "S", "Moderate": "M", "Rapid": "R"}
LABOR = {"proportional": "S0", "compressive": "S2", "expansive": "S3"}


def load_theirs(path):
    df = pd.read_excel(path, sheet_name="revenue_grid_wide", engine="openpyxl")
    grid = df.set_index("scenario_id")
    if not grid.index.is_unique:
        raise ValueError(f"{path}: duplicate scenario_id in revenue_grid_wide")
    return grid


def their_anchors(path):
    """CBO 2030 anchors as their workbook records them, $B.

    The CBO Table 1-1 ratios in v1.0.1 replace the rounded ratios, moving
    the corporate anchor from $486.1B to $477.3B and total revenue from
    $6,618.2B to $6,595.1B.
    """
    parameters = pd.read_excel(path, sheet_name="parameters", engine="openpyxl")
    cit = parameters["CBO baseline-year CIT level, $"].dropna().unique()
    rev_gdp = pd.read_excel(path, sheet_name="revenue_to_gdp", engine="openpyxl")
    revenue = rev_gdp["baseline_revenue_B_cbo"].dropna().unique()
    if len(cit) != 1 or len(revenue) != 1:
        raise ValueError(f"{path}: expected one CBO CIT level and one revenue total")
    return {"cit_b": float(cit[0]) / 1e9, "revenue_b": float(revenue[0])}


def our_row(data, name, variant, shares_fixed=False):
    for row in data["scenarios"]:
        s = row["scenario"]
        if (
            s["name"] == name
            and bool(s.get("hold_shares_fixed")) == shares_fixed
            and (shares_fixed or s["inequality"] == variant)
        ):
            return row
    return None


def our_side(row):
    """Our federal-only decomposition on their accounting basis, $B."""
    fed_refundable = row.get("refundable_credits_change_b", 0.0) - row.get(
        "state_refundable_credits_change_b", 0.0
    )
    iit_net = row.get("fed_income_tax_change_b", 0.0) - fed_refundable
    payroll = row.get("payroll_change_b", 0.0)
    return {
        "iit_net": iit_net,
        "payroll": payroll,
        "microsim_total": iit_net + payroll,
    }


def their_side(cell):
    iit_net = cell.revenues_income_tax - cell.outlays_tax_credits
    return {
        "iit_net": iit_net,
        "payroll": cell.revenues_payroll_tax,
        "microsim_total": cell.total,
        "cit": cell.macro_cit_delta,
        "publishable": cell.total_with_macro_cit,
    }


def matched_totals(ours, theirs, name):
    """Federal microsimulation plus the matching CIT wedge, fixed and forecast."""
    v = VARIANT[name]
    fixed = our_row(ours, name, "none", shares_fixed=True)
    forecast = our_row(ours, name, "proportional")
    return (
        our_side(fixed)["microsim_total"] + theirs.loc[f"ai_{v}_F_S0_V1", "macro_cit_delta"],
        our_side(forecast)["microsim_total"] + theirs.loc[f"ai_{v}_R_S0_V1", "macro_cit_delta"],
    )


def main():
    ours_path = sys.argv[1] if len(sys.argv) > 1 else OURS_PATH

    with open(ours_path) as handle:
        ours = json.load(handle)
    version = ours["metadata"].get("budget_lab_version")
    default_grid = JULY_WORKBOOK if version == "v1.0.0" else THEIRS_PATH
    theirs_path = sys.argv[2] if len(sys.argv) > 2 else default_grid
    theirs = load_theirs(theirs_path)
    anchors = their_anchors(theirs_path)
    (their_y0k_b,) = (
        pd.read_excel(theirs_path, sheet_name="cell_params", engine="openpyxl")[
            "y0_k_B"
        ]
        .dropna()
        .unique()
    )
    their_y0k_t = float(their_y0k_b) / 1000
    our_k_t = ours["baseline"]["context"]["positive_capital_income_t"]

    print("=" * 96)
    print("OURS vs THE BUDGET LAB, CELL BY CELL (their committed result grid)")
    print(f"  ours:   {ours['metadata']['certified_data_build_id']}")
    print(f"  theirs: {theirs_path}")
    print("  basis:  federal IIT net of refundable credits + payroll ('microsim');")
    print(
        "          'bridged' adds their corporate wedge "
        f"g x ${anchors['cit_b']:,.1f}B to our microsim."
    )
    print("=" * 96)

    header = (
        f"\n{'cell':24s} {'IIT ours':>9s} {'IIT them':>9s} "
        f"{'pay ours':>9s} {'pay them':>9s} {'ms ours':>8s} {'ms them':>8s} "
        f"{'bridged':>8s} {'publ.':>7s}"
    )
    print(header)
    print("-" * (len(header) - 1))
    for name in ("Slow", "Moderate", "Rapid"):
        for variant, code in LABOR.items():
            mine = our_row(ours, name, variant)
            cell_id = f"ai_{VARIANT[name]}_R_{code}_V1"
            if mine is None or cell_id not in theirs.index:
                continue
            us = our_side(mine)
            them = their_side(theirs.loc[cell_id])
            bridged = us["microsim_total"] + them["cit"]
            print(
                f"{name + ' / ' + variant:24s} "
                f"{us['iit_net']:>+9.0f} {them['iit_net']:>+9.0f} "
                f"{us['payroll']:>+9.0f} {them['payroll']:>+9.0f} "
                f"{us['microsim_total']:>+8.0f} {them['microsim_total']:>+8.0f} "
                f"{bridged:>+8.0f} {them['publishable']:>+7.0f}"
            )

    fixed = our_row(ours, "Rapid", "none", shares_fixed=True)
    if fixed:
        print(
            "\nRapid / shares fixed payroll:"
            f" ours {our_side(fixed)['payroll']:+.1f}B,"
            f" theirs {theirs.loc['ai_R_F_S0_V1', 'revenues_payroll_tax']:+.1f}B"
        )

    print("\nTILT RATIOS (revenue with shares fixed / as forecast, proportional)")
    for name in ("Slow", "Moderate", "Rapid"):
        v = VARIANT[name]
        them_fixed = theirs.loc[f"ai_{v}_F_S0_V1", "total_with_macro_cit"]
        them_realloc = theirs.loc[f"ai_{v}_R_S0_V1", "total_with_macro_cit"]
        ours_fixed = our_row(ours, name, "none", shares_fixed=True)
        ours_realloc = our_row(ours, name, "proportional")
        line = (
            f"  {name:9s} theirs {them_fixed:>+6.0f}/{them_realloc:>+6.0f}"
            f" = {them_fixed / them_realloc:4.2f}x"
        )
        if ours_fixed and ours_realloc:
            a = ours_fixed["total_rev_change_b"]
            b = ours_realloc["total_rev_change_b"]
            fixed, forecast = matched_totals(ours, theirs, name)
            line += f"    ours bridged {fixed / forecast:.2f}x, household {a / b:.2f}x"
        print(line)

    rapid_exp = our_row(ours, "Rapid", "expansive")
    if rapid_exp is not None:
        us = our_side(rapid_exp)
        cit = theirs.loc["ai_R_R_S3_V1", "macro_cit_delta"]
        publ = theirs.loc["ai_R_R_S3_V1", "total_with_macro_cit"]
        bridged = us["microsim_total"] + cit
        print("\nHEADLINE, LIKE FOR LIKE (Rapid + expansive)")
        print(
            f"  ours bridged {bridged:+,.0f}B vs theirs {publ:+,.0f}B"
            f"  ({bridged / publ:.2f}x; "
            f"{bridged / anchors['revenue_b']:.1%} vs "
            f"{publ / anchors['revenue_b']:.1%} of CBO 2030 revenue)"
        )

    print("\nSTILL NOT NETTED OUT")
    print("  - Capital allocation: SCF total wealth (theirs) vs realized capital")
    print("    income (ours); they note a narrower base is more top-concentrated.")
    print("  - Pass-through: their active/passive-aware split vs our single rule.")
    print("  - Microdata: 2015 IRS PUF aged to 2030 vs Microcosm survey build.")
    print(
        f"  - Capital base: their committed y0_k is ${their_y0k_t:.2f}T against our "
        f"${our_k_t:.2f}T ({our_k_t / their_y0k_t - 1:.0%} larger)."
    )


if __name__ == "__main__":
    main()
