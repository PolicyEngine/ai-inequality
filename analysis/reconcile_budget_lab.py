"""Compare our scenario results to The Budget Lab's, cell by cell, for a full year.

Their AI-Fiscal repository (github.com/Budget-Lab-Yale/AI-Fiscal, MIT) commits
the full published result grid:
`results/aggregates/ai_fiscal_publishable_2030_latest.xlsx`, with revenue by
instrument for all 18 cells. The revised bridge reads
yale_publishable_2030_v101.xlsx (v1.0.1, 2026-10-09, AI-Fiscal 2190fe15,
blob b4cdf12c). The July bridge uses yale_publishable_2030.xlsx (v1.0.0,
2026-07-20, AI-Fiscal 7e6335fb, blob 3090e94d). Three accounting details matter
for both releases:

  Their published changes are fiscal-year receipts; ours are full-year taxes.
  Their Tax-Simulator books 75% of a year's withheld tax in the same fiscal
  year, 25% of the previous year's, and all of what taxpayers settle at filing.
  Only 2030 differs between their runs, so a published change holds
  three-quarters of the change in withheld tax. They treat all payroll tax as
  withheld, so the full-year payroll change is the published one over 0.75.
  For income tax the withheld part differs by cell. Full-year income tax net of
  refundable credits is the change in pre-tax income less the change in
  after-tax income in their other result workbook, which
  extract_budget_lab_income.py copies into budget_lab_income_2030_v*.json. It
  leaves out dependents' own returns, so our matched line does too.
  policyengine-us 1.764.6 doesn't compute them. From 2.x it does, and ``main``
  prints our change in that tax below the comparison. The corporate estimate applies full-year growth to CBO's
  level, so it needs no conversion. ``their_side`` returns both periods, and
  ``gap`` and ``ratio`` refuse to mix them.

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

One tax sits on one side only: their payroll line includes the Additional
Medicare Tax and ours leaves it out. If additional_medicare_tax.json holds our
change in that tax (``load_additional_medicare`` gives the format), the
comparison shows our payroll line both ways.

Usage:
    python analysis/reconcile_budget_lab.py [ours.json] [theirs.xlsx]
"""

import json
import os
import sys

import numpy as np
import pandas as pd

if __package__:
    from . import data_source
else:  # python analysis/reconcile_budget_lab.py
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from analysis import data_source

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
OURS_PATH = os.path.join(OUT, "ai_scenarios.json")
THEIRS_PATH = os.path.join(OUT, "yale_publishable_2030_v101.xlsx")
JULY_WORKBOOK = os.path.join(OUT, "yale_publishable_2030.xlsx")
#: Their full-year income changes, from the same model run as each grid.
FULL_YEAR_INCOME = {
    os.path.basename(THEIRS_PATH): "budget_lab_income_2030_v101.json",
    os.path.basename(JULY_WORKBOOK): "budget_lab_income_2030_v100.json",
}
#: Our change in the Additional Medicare Tax. The file is optional.
ADDITIONAL_MEDICARE_PATH = os.path.join(OUT, "additional_medicare_tax.json")

FULL_YEAR = "full-year 2030 tax"
FISCAL_YEAR = "fiscal-year 2030 receipts"
#: The share of a year's withheld tax their model books in the same fiscal year.
WITHHELD_SHARE = 0.75

VARIANT = {"Slow": "S", "Moderate": "M", "Rapid": "R"}
LABOR = {"proportional": "S0", "compressive": "S2", "expansive": "S3"}
CASES = ("shares fixed", "compressive", "proportional", "expansive")
#: What the Additional Medicare Tax file must share with the scenario run. On a
#: build no release certifies, the file's sha256 replaces the build id
#: (``data_source.check_same_data``).
RUN_FIELDS = (
    "certified_data_build_id",
    "country_model_version",
    "budget_lab_version",
    "shock_revision",
)


def load_theirs(path, income_path=None):
    """Their published grid, joined with their full-year income changes.

    ``income_path`` defaults to the extract committed for that workbook. Its
    fiscal-year receipts must equal the grid's, which shows that both come from
    one model run.
    """
    df = pd.read_excel(path, sheet_name="revenue_grid_wide", engine="openpyxl")
    grid = df.set_index("scenario_id")
    if not grid.index.is_unique:
        raise ValueError(f"{path}: duplicate scenario_id in revenue_grid_wide")
    if income_path is None:
        name = os.path.basename(path)
        if name not in FULL_YEAR_INCOME:
            raise ValueError(f"{path}: name the extract with its full-year income")
        income_path = os.path.join(OUT, FULL_YEAR_INCOME[name])
    with open(income_path) as handle:
        extract = json.load(handle)
    receipts = pd.DataFrame.from_dict(
        extract["fiscal_year_receipts"]["cells"], orient="index"
    )
    if set(receipts.index) != set(grid.index):
        raise ValueError(f"{income_path}: scenarios differ from {path}")
    off = (receipts - grid[receipts.columns]).abs().to_numpy().max()
    if not off < 1e-9:
        raise ValueError(
            f"{income_path}: receipts differ from {path} by up to ${off:.3f}B"
        )
    for kind in ("pretax", "aftertax"):
        grid[f"full_year_{kind}_income"] = pd.Series(
            {
                scenario: cell[kind]["delta"]
                for scenario, cell in extract["full_year_income"]["cells"].items()
            }
        )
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


def our_side(row, cit=None, additional_medicare=0.0):
    """Our federal-only decomposition on their accounting basis, $B, full year.

    ``cit`` adds the Budget Lab's corporate estimate for the matching cell.
    ``additional_medicare`` adds our change in that tax to the payroll line,
    where their payroll line counts it. The income tax line leaves out the tax
    on dependents' own returns, as theirs does, and every state and local credit.
    A run on policyengine-us 1.764.6 has no local line: its state line holds the
    local credits.
    """
    def line(name):
        if row.get(name) is None:
            raise ValueError(f"Missing tax line: {name}")
        return row[name]

    has_local = any(key.startswith("local_") for key in row)
    fed_refundable = (
        line("refundable_credits_change_b")
        - line("state_refundable_credits_change_b")
        - (line("local_refundable_credits_change_b") if has_local else 0.0)
    )
    iit_net = line("fed_income_tax_change_b") - fed_refundable
    payroll = line("payroll_change_b") + additional_medicare
    return _side(FULL_YEAR, iit_net, payroll, cit)


def _side(period, iit_net, payroll, cit=None):
    side = {
        "period": period,
        "iit_net": float(iit_net),
        "payroll": float(payroll),
        "microsim_total": float(iit_net + payroll),
    }
    if cit is not None:
        side.update(cit=float(cit), total=float(side["microsim_total"] + cit))
    return side


def their_side(cell):
    """Their changes in one cell, $B, for each period.

    ``fiscal_year`` holds the amounts they publish. ``full_year`` holds the same
    model run for all of 2030, the period our estimates cover.
    """
    return {
        "fiscal_year": _side(
            FISCAL_YEAR,
            cell.revenues_income_tax - cell.outlays_tax_credits,
            cell.revenues_payroll_tax,
            cell.macro_cit_delta,
        ),
        "full_year": _side(
            FULL_YEAR,
            cell.full_year_pretax_income - cell.full_year_aftertax_income,
            cell.revenues_payroll_tax / WITHHELD_SHARE,
            cell.macro_cit_delta,
        ),
    }


def _same_period(a, b):
    if a["period"] != b["period"]:
        raise ValueError(f"cannot compare {a['period']} with {b['period']}")


def gap(a, b, item):
    """a's amount less b's, for two sides that cover one period."""
    _same_period(a, b)
    return a[item] - b[item]


def ratio(a, b, item):
    """a's amount over b's, for two sides that cover one period."""
    _same_period(a, b)
    return a[item] / b[item]


def load_additional_medicare(ours, path=None):
    """Our change in the Additional Medicare Tax by case, or None without a file.

    The file holds $B, full-year 2030, keyed by scenario label:

        {"metadata": {<RUN_FIELDS, as in the scenario run's metadata>,
                      "dataset_sha256": <the data file's>},
         "additional_medicare_tax_change_b": {
             "Rapid / shares fixed": ..., "Rapid / compressive": ...,
             "Rapid / proportional": ..., "Rapid / expansive": ...}}

    It must come from the same data, model, inputs and shock as ``ours``. On a
    certified build, the build id can stand in for the sha256.
    """
    path = path or ADDITIONAL_MEDICARE_PATH
    if not os.path.exists(path):
        return None
    with open(path) as handle:
        doc = json.load(handle)
    for field in RUN_FIELDS:
        if field == "certified_data_build_id":
            data_source.check_same_data(doc["metadata"], ours["metadata"], path)
            continue
        found, expected = doc["metadata"].get(field), ours["metadata"].get(field)
        if found is None or found != expected:
            raise ValueError(f"{path}: {field} is {found!r}; the run has {expected!r}")
    amounts = doc["additional_medicare_tax_change_b"]
    missing = {f"Rapid / {case}" for case in CASES} - set(amounts)
    if missing:
        raise ValueError(f"{path}: no amount for {sorted(missing)}")
    return {label: float(amount) for label, amount in amounts.items()}


def compare(ours, theirs, name, case, additional_medicare=None):
    """One case on both sides: ours, and theirs for each period.

    ``case`` is a wage-spread variant or "shares fixed". Passing the amounts
    from ``load_additional_medicare`` adds ``ours_with_additional_medicare``.
    """
    v = VARIANT[name]
    if case == "shares fixed":
        row = our_row(ours, name, "none", shares_fixed=True)
        cell_id = f"ai_{v}_F_S0_V1"
    else:
        row = our_row(ours, name, case)
        cell_id = f"ai_{v}_R_{LABOR[case]}_V1"
    them = their_side(theirs.loc[cell_id])
    cit = them["full_year"]["cit"]
    sides = {"ours": our_side(row, cit), **them}
    if additional_medicare is not None:
        sides["ours_with_additional_medicare"] = our_side(
            row, cit, additional_medicare[f"{name} / {case}"]
        )
    return sides


def matched_totals(ours, theirs, name):
    """Our full-year federal total plus their CIT wedge, fixed and forecast."""
    v = VARIANT[name]
    fixed = our_row(ours, name, "none", shares_fixed=True)
    forecast = our_row(ours, name, "proportional")
    return (
        our_side(fixed)["microsim_total"] + theirs.loc[f"ai_{v}_F_S0_V1", "macro_cit_delta"],
        our_side(forecast)["microsim_total"] + theirs.loc[f"ai_{v}_R_S0_V1", "macro_cit_delta"],
    )


def their_proportional_cells():
    """Their cells with proportional wages, v1.0.0 and v1.0.1, without repeats.

    Each row holds the labor and capital growth rates and the change in income
    tax net of refundable credits, $B, for the full year and in receipts. Both
    releases share one baseline and one model.
    """
    rows = []
    for path in (JULY_WORKBOOK, THEIRS_PATH):
        grid = load_theirs(path)
        sheet = pd.read_excel(path, sheet_name="cell_params", engine="openpyxl")
        for cell in sheet[sheet["labor_scenario"] == LABOR["proportional"]].itertuples():
            sides = their_side(
                grid.loc[f"ai_{cell.variant}_{cell.share_mode}_{cell.labor_scenario}_V1"]
            )
            rows.append(
                {
                    "g_l": cell.g_l,
                    "g_k": cell.g_k,
                    **{period: side["iit_net"] for period, side in sides.items()},
                }
            )
    rows = pd.DataFrame(rows)
    return rows[~rows[["g_l", "g_k"]].round(9).duplicated()].reset_index(drop=True)


def their_labor_tax(cells, g_l, period="full_year"):
    """Their income tax on labor growth alone, $B, and the fit's largest error.

    Their workbook splits results between labor and capital for receipts only.
    A quadratic in the two growth rates, with no constant, fits the proportional
    cells, and setting capital growth to zero gives the labor part.
    """

    def terms(labor, capital):
        return np.column_stack(
            [labor, capital, labor**2, capital**2, labor * capital]
        )

    design = terms(cells["g_l"].to_numpy(), cells["g_k"].to_numpy())
    taxes = cells[period].to_numpy()
    weights = np.linalg.lstsq(design, taxes, rcond=None)[0]
    labor_only = terms(np.array([g_l]), np.array([0.0])) @ weights
    return float(labor_only[0]), float(np.abs(design @ weights - taxes).max())


def tax_on_added_capital(ours, theirs):
    """Income tax on Rapid / proportional's added capital income, both models.

    Ours is the change from the run in which households realize none of the added
    capital income. Theirs takes the labor part from ``their_labor_tax``.
    """
    (labor_only,) = [
        row
        for row in ours["sensitivities"]["realization"]
        if row["scenario"]["realization_rate"] == 0
    ]
    sides = compare(ours, theirs, "Rapid", "proportional")
    scenario = our_row(ours, "Rapid", "proportional")["scenario"]
    sheet = pd.read_excel(THEIRS_PATH, sheet_name="cell_params", engine="openpyxl")
    cell = sheet.set_index(["variant", "share_mode", "labor_scenario"]).loc[
        ("R", "R", "S0")
    ]
    their_labor, error = their_labor_tax(their_proportional_cells(), cell["g_l"])
    base = 1000 * ours["baseline"]["context"]["positive_capital_income_t"]
    return {
        "ours": {
            "tax": sides["ours"]["iit_net"] - our_side(labor_only)["iit_net"],
            "income": scenario["capital_growth"] * base,
        },
        "theirs": {
            "tax": sides["full_year"]["iit_net"] - their_labor,
            "income": float(cell["X_B"]),
        },
        "fit_error": error,
    }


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

    print("=" * 100)
    print("OURS vs THE BUDGET LAB, CELL BY CELL (their committed result grid)")
    print(f"  ours:   {data_source.data_label(ours['metadata'])}")
    print(f"  theirs: {theirs_path}")
    print("  basis:  $B for the full year 2030. Federal IIT net of refundable credits")
    print("          + payroll ('ms'); 'total' adds their corporate estimate,")
    print(f"          g x ${anchors['cit_b']:,.1f}B, to both sides.")
    print("  publ.:  the total they publish, in fiscal-year 2030 receipts. Don't set")
    print("          it beside our figures.")
    print("=" * 100)

    header = (
        f"\n{'cell':24s} {'IIT ours':>9s} {'IIT them':>9s} "
        f"{'pay ours':>9s} {'pay them':>9s} {'ms ours':>8s} {'ms them':>8s} "
        f"{'total':>7s} {'them':>7s} {'ratio':>6s} | {'publ.':>6s}"
    )
    print(header)
    print("-" * (len(header) - 1))
    for name in ("Slow", "Moderate", "Rapid"):
        for case in CASES:
            sides = compare(ours, theirs, name, case)
            us, them = sides["ours"], sides["full_year"]
            print(
                f"{name + ' / ' + case:24s} "
                f"{us['iit_net']:>+9.0f} {them['iit_net']:>+9.0f} "
                f"{us['payroll']:>+9.0f} {them['payroll']:>+9.0f} "
                f"{us['microsim_total']:>+8.0f} {them['microsim_total']:>+8.0f} "
                f"{us['total']:>+7.0f} {them['total']:>+7.0f} "
                f"{ratio(us, them, 'total'):>5.2f}x | "
                f"{sides['fiscal_year']['total']:>+6.0f}"
            )

    print("\nRAPID, OUR PAYROLL LINE WITH AND WITHOUT THE ADDITIONAL MEDICARE TAX")
    try:
        medicare = load_additional_medicare(ours)
        reason = f"no {os.path.basename(ADDITIONAL_MEDICARE_PATH)}"
    except ValueError as error:  # the file belongs to another run
        medicare, reason = None, str(error)
    if medicare is None:
        print(f"  {reason}")
        print("  Their payroll line counts the tax and ours leaves it out.")
    else:
        for case in CASES:
            sides = compare(ours, theirs, "Rapid", case, medicare)
            them = sides["full_year"]
            without, with_ = sides["ours"], sides["ours_with_additional_medicare"]
            print(
                f"  {case:13s} payroll without {without['payroll']:+.1f}B "
                f"(gap {gap(without, them, 'payroll'):+.1f}B), "
                f"with {with_['payroll']:+.1f}B "
                f"(gap {gap(with_, them, 'payroll'):+.1f}B), "
                f"theirs {them['payroll']:+.1f}B; "
                f"total {ratio(without, them, 'total'):.2f}x, "
                f"with {ratio(with_, them, 'total'):.2f}x"
            )

    dependents = {
        row["scenario"]["label"]: row.get("dependent_income_tax_change_b", 0.0)
        for row in ours["scenarios"]
    }
    if any(dependents.values()):
        print("\nOUR FEDERAL INCOME TAX ON DEPENDENTS' OWN RETURNS")
        print("  The Budget Lab's figures leave this tax out, so the lines above do too.")
        for label, amount in dependents.items():
            print(f"  {label:24s} {amount:+.1f}B")

    if version != "v1.0.0":
        added = tax_on_added_capital(ours, theirs)
        print("\nRAPID / PROPORTIONAL, INCOME TAX ON ADDED CAPITAL INCOME")
        for side in ("ours", "theirs"):
            tax, income = added[side]["tax"], added[side]["income"]
            print(f"  {side:6s} {tax:+.1f}B on {income:+.1f}B ({tax / income:.1%})")
        print(f"  their split is our estimate; largest error {added['fit_error']:.2f}B")

    print("\nTILT RATIOS (revenue with shares fixed / as forecast, proportional)")
    for name in ("Slow", "Moderate", "Rapid"):
        fixed = compare(ours, theirs, name, "shares fixed")
        tilted = compare(ours, theirs, name, "proportional")
        household = (
            our_row(ours, name, "none", shares_fixed=True)["total_rev_change_b"]
            / our_row(ours, name, "proportional")["total_rev_change_b"]
        )
        print(
            f"  {name:9s} theirs {fixed['full_year']['total']:>+6.0f}"
            f"/{tilted['full_year']['total']:>+6.0f}"
            f" = {ratio(fixed['full_year'], tilted['full_year'], 'total'):4.2f}x"
            f"    ours bridged {ratio(fixed['ours'], tilted['ours'], 'total'):.2f}x,"
            f" household {household:.2f}x"
        )

    sides = compare(ours, theirs, "Rapid", "expansive")
    us, them = sides["ours"], sides["full_year"]
    print("\nHEADLINE, LIKE FOR LIKE (Rapid + expansive, full year)")
    print(
        f"  ours bridged {us['total']:+,.0f}B vs theirs {them['total']:+,.0f}B"
        f"  ({ratio(us, them, 'total'):.2f}x; "
        f"{us['total'] / anchors['revenue_b']:.1%} vs "
        f"{them['total'] / anchors['revenue_b']:.1%} of CBO 2030 revenue)"
    )

    print("\nSTILL NOT NETTED OUT")
    print("  - Capital allocation: SCF total wealth (theirs) vs realized capital")
    print("    income (ours).")
    print("  - Pass-through: their active/passive-aware split vs our single rule.")
    print("  - Microdata: 2015 IRS PUF aged to 2030 vs Microcosm survey build.")
    print(
        f"  - Capital base: their committed y0_k is ${their_y0k_t:.2f}T against our "
        f"${our_k_t:.2f}T ({our_k_t / their_y0k_t - 1:.0%} larger)."
    )


if __name__ == "__main__":
    main()
