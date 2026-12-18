"""Turn windfall_scenarios.json into the tables in WINDFALL_SCENARIOS.md.

Every table in the note sits between `<!-- windfall:BEGIN name -->` and
`<!-- windfall:END name -->` markers and is generated here from
`analysis/outputs/windfall_scenarios.json`. `--write` rewrites those blocks in
place; `analysis/tests/test_windfall_report.py` fails if the note and the
output disagree.

Usage:
    python -m analysis.report_windfall_scenarios          # print the tables
    python -m analysis.report_windfall_scenarios --write  # update the note

Needs only the standard library, so CI can run the check.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re

HERE = os.path.dirname(__file__)
OUTPUT_PATH = os.path.join(HERE, "outputs", "windfall_scenarios.json")
NOTE_PATH = os.path.join(HERE, "WINDFALL_SCENARIOS.md")

WINDFALL_ORDER = ("Slow Uptake", "Few Winners", "Open Competition")
STUDY_ORDER = ("Slow", "Moderate", "Rapid")

#: Largest chart identity residual `--merge` accepts, in $B. It repeats
#: `compute_windfall_scenarios.CHART_IDENTITY_TOLERANCE_B` so the report and
#: its tests need no PolicyEngine; a test keeps the two equal.
CHART_IDENTITY_TOLERANCE_B = 5e-4

#: A certified Microcosm build id: dataset key, year, build letter, commit.
BUILD_ID = re.compile(
    r"^[a-z]+-(?P<country>[a-z]{2})-(?P<year>\d{4})-build(?P<build>[a-z])-"
    r".*-(?P<commit>[0-9a-f]{7})-\d{8}T\d{6}Z$"
)

BLOCK = re.compile(
    r"(<!-- windfall:BEGIN (?P<name>[a-z_]+) -->\n)(?P<body>.*?)"
    r"(<!-- windfall:END (?P=name) -->)",
    re.DOTALL,
)


def load(path=OUTPUT_PATH):
    with open(path) as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------
# Derived quantities
# ---------------------------------------------------------------------------


def revenue(row):
    """Net government revenue as the website's income-shift sweep counts it, $B.

    Taxes less refundable credits, benefits, cash and in-kind (TANF counted once), and health
    coverage spending: `fiscal.net_fiscal_impact`'s
    `total_change_with_health_tanf`.
    """
    return row["fiscal_delta_b"]["total_change_with_health_tanf"]


def federal_net(row):
    """The website's federal sweep line with health and TANF counted, $B.

    Mirrors `federalRow(scenario, true)` in `src/utils/sweepRevenue.js` and
    `fiscal.federal_chart_change`: federal income tax less federal refundable
    credits; employee Social Security and Medicare tax, self-employment tax and
    every employer payroll tax; less the benefits outside
    `household_state_benefits` other than TANF, which the states' line holds;
    less federal health spending.
    """
    d = row["fiscal_delta_b"]
    return (
        d["fed_income_tax_before_refundable_credits_change"]
        - (
            d["household_refundable_tax_credits_change"]
            - d["state_refundable_credits_change"]
        )
        + d["employee_social_security_tax_change"]
        + d["employee_medicare_tax_change"]
        + d["self_employment_tax_change"]
        + d["employer_payroll_tax_change"]
        - (
            d["household_benefits_change"]
            - d["state_benefits_change"]
            - d["tanf_change"]
        )
        - d["federal_health_change"]
    )


def state_net(row):
    """Every state's sweep line added up, with health and TANF counted, $B.

    Mirrors `stateDeltaRow(delta, true)` and `fiscal.states_chart_change`:
    state income and use tax less state refundable credits, the benefits in
    `household_state_benefits`, the TANF those benefits don't already hold,
    and the states' health spending.
    """
    d = row["fiscal_delta_b"]
    return (
        d["state_tax_before_refundable_credits_change"]
        - d["state_refundable_credits_change"]
        - d["state_benefits_change"]
        - d["tanf_charge_change"]
        - d["state_health_change"]
    )


def other_net(row):
    """Taxes the website's charts leave out (`fiscal.OUTSIDE_CHART_TAXES`), $B.

    Additional Medicare Tax, workers' state payroll taxes, the flat tax, and
    local income and occupational taxes. Carried from the run, not derived
    from the total, so `federal + state + other == total` is a real check.
    """
    return row["fiscal_delta_b"]["taxes_outside_charts_change"]


def transfers(row):
    """Change in refundable credits plus benefits, cash and in-kind, TANF counted once, $B.

    `household_benefits` holds some states' TANF twice (`tanf` and a copy in
    `household_state_benefits`); the sweep's accounting removes the copy.
    Positive: more paid.
    """
    d = row["fiscal_delta_b"]
    return (
        row["refundable_credits_change_b"]
        + row["benefits_change_b"]
        - d["tanf_in_state_benefits_change"]
    )


def health_spending(row):
    """Change in government health coverage spending, $B (positive: more)."""
    return row["fiscal_delta_b"]["health_total_change"]


def health_change(row, baseline):
    """Change in the value of health coverage to households, $B.

    Revenue counts government spending on coverage (`health_spending`), not this.
    """
    field = "healthcare_benefit_value_total"
    return row["health_b"][field] - baseline["health_b"][field]


# ---------------------------------------------------------------------------
# Row lookup
# ---------------------------------------------------------------------------


def study_row(data, name, method="sweep"):
    """The study scenario's row under a labor-shock method.

    The "sweep" rows are the comparison basis for Windfall's cells, which run
    the same way. The "study" rows keep the original built-only method.
    """
    suffix = "-sweep" if method == "sweep" else ""
    return next(r for r in data["rows"] if r["key"] == f"study:{name}{suffix}")


def windfall_rows(data, family=None):
    rows = [r for r in data["rows"] if r["kind"] == "windfall"]
    if family is not None:
        families = (family,) if isinstance(family, str) else family
        rows = [r for r in rows if r["windfall"]["family"] in families]
    return rows


def centre_row(data, scenario):
    return next(
        r
        for r in windfall_rows(data, "centre")
        if r["windfall"]["windfall_scenario"] == scenario
    )


def family_row(data, family, scenario, **match):
    return next(
        r
        for r in windfall_rows(data, family)
        if r["windfall"]["windfall_scenario"] == scenario
        and all(r["windfall"][k] == v for k, v in match.items())
    )


def grid_rows(data, scenario):
    return [
        r
        for r in windfall_rows(data, ("centre", "edge", "corner"))
        if r["windfall"]["windfall_scenario"] == scenario
    ]


def cell_row(data, scenario, gdp_point, share_point, inequality="proportional"):
    for row in windfall_rows(data):
        cell = row["windfall"]
        if (
            cell["windfall_scenario"] == scenario
            and cell["gdp_point"] == gdp_point
            and cell["share_point"] == share_point
            and cell["inequality"] == inequality
            and cell["growth_mapping"] == "windfall_total"
            and cell["capital_scope"] == "all"
        ):
            return row
    raise KeyError((scenario, gdp_point, share_point, inequality))


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def _signed(text):
    """Drop the sign from a rounded zero, then use a true minus sign."""
    if (
        text.lstrip("+-").rstrip("%").replace(",", "").replace(".", "").strip("0") == ""
        and text[:1] in "+-"
    ):
        text = text[1:]
    return text.replace("-", "−")


def pct(value, digits=1, signed=False):
    if value is None:
        return "—"
    sign = "+" if signed else ""
    return _signed(f"{value * 100:{sign}.{digits}f}%")


def pp(value, digits=2):
    return _signed(f"{value * 100:+.{digits}f}")


def billions(value, digits=0):
    return _signed(f"{value:+,.{digits}f}")


def gini(value, digits=4):
    return _signed(f"{value:+.{digits}f}")


def span(values, fmt):
    low, high = min(values), max(values)
    return f"{fmt(low)} to {fmt(high)}"


def table(header, rows, align=None):
    align = align or ["---"] + ["---:"] * (len(header) - 1)
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(align) + " |",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


def inputs_table(data):
    """Windfall's ranges and the model inputs they map to, at each centre."""
    header = [
        "Scenario",
        "GDP growth, %/yr",
        "Total 2026–2030",
        "Excess over CBO by 2030 (g_Y)",
        "Labor share, 2030",
        "Change, points",
        "Model labor share",
        "Labor income vs baseline (g_L)",
        "Capital income vs baseline (g_K)",
    ]
    rows = []
    for name in WINDFALL_ORDER:
        cell = centre_row(data, name)["windfall"]
        source = data["metadata"]["windfall"]["scenarios"][name]
        growth_low, growth_high = source["gdp_growth_annual"]
        total_low, total_high = source["gdp_growth_total"]
        share_low, share_high = source["labor_share"]
        rows.append(
            [
                f"{name} (Windfall)",
                f"{growth_low * 100:g}–{growth_high * 100:g}",
                f"{total_low * 100:g}–{total_high * 100:g}%",
                pct(cell["gdp_growth"], signed=True),
                f"{share_low * 100:g}–{share_high * 100:g}%",
                _signed(f"{cell['labor_share_change'] * 100:+.1f}"),
                pct(cell["model_target_labor_share"]),
                pct(cell["labor_growth"], signed=True),
                pct(cell["capital_growth"], signed=True),
            ]
        )
    baseline_share = None
    for name in STUDY_ORDER:
        scenario = study_row(data, name)["scenario"]
        baseline_share = scenario["baseline_labor_share"]
        rows.append(
            [
                f"{name} (study)",
                f"{scenario['annual_gdp_growth'] * 100:g}",
                "",
                pct(scenario["gdp_growth"], signed=True),
                "",
                _signed(
                    f"{(scenario['target_labor_share'] - baseline_share) * 100:+.1f}"
                ),
                pct(scenario["target_labor_share"]),
                pct(scenario["labor_growth"], signed=True),
                pct(scenario["capital_growth"], signed=True),
            ]
        )
    return table(header, rows)


def _result_cells(row, baseline):
    return [
        billions(revenue(row)),
        billions(federal_net(row)),
        billions(state_net(row)),
        billions(other_net(row)),
        billions(row["fed_income_tax_change_b"]),
        billions(row["payroll_change_b"]),
        billions(transfers(row)),
        billions(health_spending(row)),
        pp(row["spm_poverty_rate"] - baseline["spm_poverty_rate"]),
        gini(row["net_gini"] - baseline["net_gini"]),
        gini(
            row["net_gini_including_health_benefits"]
            - baseline["net_gini_including_health_benefits"]
        ),
        pp(row["market_top_1_share"] - baseline["market_top_1_share"]),
    ]


RESULT_HEADER = [
    "Scenario",
    "Revenue",
    "Federal",
    "State",
    "Other taxes",
    "Federal income tax",
    "Social Security and Medicare",
    "Transfers",
    "Health coverage",
    "Poverty, pp",
    "Net Gini",
    "Net Gini with health",
    "Top 1% market share, pp",
]

#: Column alignment for tables that start with label columns.
NUMERIC_COLUMNS = len(RESULT_HEADER) - 1


def headline_table(data):
    """Centre of each Windfall scenario beside the study's scenarios."""
    baseline = data["baseline"]
    rows = [
        [f"{name} (Windfall centre)"] + _result_cells(centre_row(data, name), baseline)
        for name in WINDFALL_ORDER
    ]
    rows += [
        [f"{name} (study)"] + _result_cells(study_row(data, name), baseline)
        for name in STUDY_ORDER
    ]
    return table(RESULT_HEADER, rows)


def range_table(data):
    """Each Windfall scenario's centre and its spread across the 3x3 grid."""
    baseline = data["baseline"]
    measures = [
        ("Revenue, $B", revenue, billions),
        ("Federal, $B", federal_net, billions),
        ("State, $B", state_net, billions),
        ("Other taxes, $B", other_net, billions),
        ("Federal income tax, $B", lambda r: r["fed_income_tax_change_b"], billions),
        (
            "Social Security and Medicare, $B",
            lambda r: r["payroll_change_b"],
            billions,
        ),
        ("Transfers, $B", transfers, billions),
        ("Health coverage, $B", health_spending, billions),
        (
            "Poverty, pp",
            lambda r: r["spm_poverty_rate"] - baseline["spm_poverty_rate"],
            pp,
        ),
        ("Net Gini", lambda r: r["net_gini"] - baseline["net_gini"], gini),
        (
            "Net Gini with health",
            lambda r: (
                r["net_gini_including_health_benefits"]
                - baseline["net_gini_including_health_benefits"]
            ),
            gini,
        ),
    ]
    header = ["Measure"]
    for name in WINDFALL_ORDER:
        header += [f"{name} centre", f"{name} range"]
    rows = []
    for label, measure, fmt in measures:
        line = [label]
        for name in WINDFALL_ORDER:
            values = [measure(r) for r in grid_rows(data, name)]
            line += [fmt(measure(centre_row(data, name))), span(values, fmt)]
        rows.append(line)
    return table(header, rows)


def grid_table(data):
    """All 27 proportional cells."""
    baseline = data["baseline"]
    header = ["Scenario", "GDP %/yr", "Labor share"] + RESULT_HEADER[1:]
    rows = []
    for name in WINDFALL_ORDER:
        for gdp_point in ("low", "mid", "high"):
            for share_point in ("low", "mid", "high"):
                row = cell_row(data, name, gdp_point, share_point)
                cell = row["windfall"]
                rows.append(
                    [
                        name,
                        f"{cell['windfall_gdp_growth_annual'] * 100:g}",
                        f"{cell['windfall_labor_share'] * 100:g}%",
                    ]
                    + _result_cells(row, baseline)
                )
    return table(
        header, rows, align=["---", "---:", "---:"] + ["---:"] * NUMERIC_COLUMNS
    )


def _decile_rows(data, field):
    rows = []
    entries = [(f"{n} (Windfall centre)", centre_row(data, n)) for n in WINDFALL_ORDER]
    entries += [(f"{n} (study)", study_row(data, n)) for n in STUDY_ORDER]
    for label, row in entries:
        rows.append(
            [label]
            + [
                pct(d["pct_change"], digits=1, signed=True)
                for d in row["household"][field]
            ]
        )
    return table(["Scenario"] + [str(d) for d in range(1, 11)], rows)


def decile_table(data):
    """Percent change in household net income by baseline market-income decile."""
    return _decile_rows(data, "decile_impacts")


def decile_health_table(data):
    """The same, for household net income with health coverage at its value."""
    return _decile_rows(data, "decile_impacts_including_health")


def sensitivity_table(data):
    """Growth mapping and wage spread at the Windfall centres."""
    baseline = data["baseline"]
    header = ["Scenario", "Run", "g_Y"] + RESULT_HEADER[1:]
    rows = []
    for name in WINDFALL_ORDER:
        centre = centre_row(data, name)
        rows.append(
            [
                name,
                "Centre (four-year total)",
                pct(centre["scenario"]["gdp_growth"], signed=True),
            ]
            + _result_cells(centre, baseline)
        )
        plug = next(
            r
            for r in windfall_rows(data, "plug_in")
            if r["windfall"]["windfall_scenario"] == name
        )
        rows.append(
            [
                name,
                "Rate put straight into the formula",
                pct(plug["scenario"]["gdp_growth"], signed=True),
            ]
            + _result_cells(plug, baseline)
        )
        for variant in ("compressive", "expansive"):
            spread = [
                r
                for r in windfall_rows(data, "wage_spread")
                if r["windfall"]["windfall_scenario"] == name
                and r["windfall"]["inequality"] == variant
            ]
            if spread:
                rows.append(
                    [
                        name,
                        f"{variant.capitalize()} wages (λ {spread[0]['scenario']['inequality_lambda']:.3f})",
                        pct(spread[0]["scenario"]["gdp_growth"], signed=True),
                    ]
                    + _result_cells(spread[0], baseline)
                )
        scope = family_row(data, "capital_scope", name)
        rows.append(
            [
                name,
                "Without pension and IRA distributions",
                pct(scope["scenario"]["gdp_growth"], signed=True),
            ]
            + _result_cells(scope, baseline)
        )
    for key, label in (
        ("study:Rapid-sweep", "Study's Rapid"),
        (
            "study:Rapid-excl_retirement-sweep",
            "Study's Rapid without pension and IRA",
        ),
    ):
        row = next(r for r in data["rows"] if r["key"] == key)
        rows.append(
            ["Rapid (study)", label, pct(row["scenario"]["gdp_growth"], signed=True)]
            + _result_cells(row, baseline)
        )
    return table(
        header, rows, align=["---", "---", "---:"] + ["---:"] * NUMERIC_COLUMNS
    )


def method_table(data):
    """Compare the original labor shock with the stored-input shock."""
    # Preserve the published labels for the historical note only.
    revised = "study:Slow-sweep" in data["metadata"]["rerun_check"]
    control = "built inputs only" if revised else "published"
    header = [
        "Scenario",
        "Revenue, built inputs only"
        if revised
        else "Revenue as published (study's accounting)",
        "Labor shock reaches stored inputs",
        "Also counting health coverage, TANF once",
        f"TANF, {control}",
        "TANF, stored inputs",
        f"SNAP, {control}",
        "SNAP, stored inputs",
    ]
    rows = []
    for name in STUDY_ORDER:
        original = study_row(data, name, method="study")
        sweep = study_row(data, name)
        rows.append(
            [
                name,
                billions(original["total_rev_change_b"], 1),
                billions(sweep["total_rev_change_b"], 1),
                billions(revenue(sweep), 1),
                billions(original["tanf_change_b"], 2),
                billions(sweep["tanf_change_b"], 2),
                billions(original["snap_change_b"], 2),
                billions(sweep["snap_change_b"], 2),
            ]
        )
    return table(header, rows)


def jobs_table(data):
    """What Windfall says about jobs, pay and the top 1%, and what the model does."""
    baseline = data["baseline"]
    header = [
        "Scenario",
        "Windfall unemployment, 2030",
        "Windfall median real hourly wage, change 2026–2030",
        "Model: positive wages and ordinary self-employment vs 2030 baseline (g_L)",
        "People with positive wages or ordinary self-employment income, change (millions)",
        "Unemployment compensation, $B",
        "SNAP, $B",
        "Health coverage value (outside net income), $B",
        "Windfall top 1% share of pre-tax national income, 2030",
        "Model top 1% share of household market income, pp vs 2030 baseline",
    ]
    latest = data["metadata"]["windfall"]["latest"]
    rows = []
    for name in WINDFALL_ORDER:
        row = centre_row(data, name)
        source = data["metadata"]["windfall"]["scenarios"][name]
        unemployment_low, unemployment_high = source["unemployment_rate"]
        wage_low, wage_high = source["median_real_wage_total"]
        top_low, top_high = source["top_1_share"]
        rows.append(
            [
                name,
                (
                    f"{unemployment_low * 100:g}–{unemployment_high * 100:g}% "
                    f"(latest {latest['unemployment_rate'] * 100:g}%)"
                ),
                _signed(f"{wage_low * 100:+g}% to {wage_high * 100:+g}%"),
                pct(row["windfall"]["labor_growth"], signed=True),
                _signed(f"{row['household']['labor_earners_change'] / 1e6:+.2f}"),
                billions(row["household"]["unemployment_compensation_change_b"]),
                billions(row["snap_change_b"]),
                billions(health_change(row, baseline)),
                (
                    f"{top_low * 100:g}–{top_high * 100:g}% "
                    f"(latest {latest['top_1_share'] * 100:g}%)"
                ),
                pp(row["market_top_1_share"] - baseline["market_top_1_share"]),
            ]
        )
    return table(header, rows)


def committed_references(data):
    """The committed rows each matching labor-method rerun reproduces, keyed by unit.

    Mirrors `compute_windfall_scenarios._committed_reference_rows`, read from
    the committed run that `metadata.committed_run` names.
    """
    path = os.path.join(os.path.dirname(HERE), data["metadata"]["committed_run"])
    with open(path) as handle:
        committed = json.load(handle)
    proportional = {
        row["scenario"]["name"]: row
        for row in committed["scenarios"]
        if row["scenario"]["inequality"] == "proportional"
        and not row["scenario"]["hold_shares_fixed"]
    }
    references = {f"study:{name}": proportional[name] for name in STUDY_ORDER}
    excluding = {
        row["scenario"]["name"]: row
        for row in committed["sensitivities"]["capital_scope_excluding_retirement"]
    }
    references["study:Rapid-excl_retirement"] = excluding["Rapid"]
    suffix = "-sweep" if committed["metadata"].get("shock_revision", 0) >= 1 else ""
    return {key + suffix: row for key, row in references.items()}


def checks_table(data):
    """Reruns against the committed run, and the pipeline's own diagnostics."""
    metadata = data["metadata"]
    rows = []
    for name, check in metadata["rerun_check"].items():
        label = name.removeprefix("study:").removesuffix("-sweep").replace(
            "-excl_retirement", " without pension and IRA"
        )
        fields = (
            f"the {len(check['gaps'])} baseline summary measures"
            if name == "Baseline"
            else f"the {len(check['gaps'])} checked fields"
        )
        rows.append(
            [
                f"{label} vs the committed run, largest gap in {fields}",
                f"{check['max_abs_gap']:.1e}",
            ]
        )
    all_rows = data["rows"]
    by_key = {r["key"]: r for r in all_rows}
    field = "net_gini_including_health_benefits"
    health_gini_gap = max(
        abs(by_key[key][field] - reference[field])
        for key, reference in committed_references(data).items()
    )
    rows.append(
        [
            (
                "Reruns vs the committed run, largest gap in the net Gini with "
                "health coverage (not checked: Medicaid priced per enrollee)"
            ),
            f"{health_gini_gap:.1e}",
        ]
    )
    measures = [
        (
            "Largest net-income identity residual, $B",
            lambda r: abs(r["identity_residual_b"]),
            "{:.1e}",
        ),
        (
            "Largest federal + state + other taxes minus revenue, $B",
            lambda r: abs(federal_net(r) + state_net(r) + other_net(r) - revenue(r)),
            "{:.1e}",
        ),
        (
            "Largest gap between the states' own rows added up and State, $B",
            lambda r: abs(
                # fsum rounds exactly, so the printed residual is the same on
                # every Python (3.12 changed what sum() returns for floats).
                math.fsum(s["state_net_change_b"] for s in r["state_deltas"].values())
                - state_net(r)
            ),
            "{:.1e}",
        ),
        (
            "Largest labor-growth miss",
            lambda r: abs(r["diagnostics"]["labor_growth_error"]),
            "{:.1e}",
        ),
        (
            "Largest change in people with positive wages or ordinary self-employment income, any run",
            lambda r: abs(r["household"]["labor_earners_change"]),
            "{:,.0f}",
        ),
        (
            "Largest change in unemployment compensation, any run, $B",
            lambda r: abs(r["household"]["unemployment_compensation_change_b"]),
            "{:.1e}",
        ),
    ]
    for label, measure, fmt in measures:
        rows.append([label, fmt.format(max(measure(r) for r in all_rows))])
    stored = sorted(
        {
            ", ".join(r["labor_stored_inputs_set"])
            for r in all_rows
            if r["method"] == "sweep"
        }
    )
    rows.append(["Stored labor inputs the sweep runs set", "; ".join(stored)])
    rows.append(["Runs", f"{len(all_rows)}"])
    return table(["Check", "Value"], rows, align=["---", "---:"])


def microcosm_build(build_id):
    """'Microcosm's US 2024 build p (commit `cae8640`)' from a certified build id.

    The frozen dataset key and release id stay in the JSON metadata; prose
    names the data as Microcosm's.
    """
    match = BUILD_ID.match(build_id)
    if match is None:
        raise ValueError(f"not a certified Microcosm build id: {build_id!r}")
    return (
        f"Microcosm's {match['country'].upper()} {match['year']} build "
        f"{match['build']} (commit `{match['commit']}`)"
    )


def baseline_line(data):
    baseline = data["baseline"]
    metadata = data["metadata"]
    return (
        f"Baseline 2030: SPM poverty {pct(baseline['spm_poverty_rate'], 2)}, "
        f"net Gini {baseline['net_gini']:.4f}, top 1% share of household market "
        f"income {pct(baseline['market_top_1_share'], 2)}, "
        f"{baseline['household']['labor_earners'] / 1e6:.1f} million people with "
        f"positive wages or ordinary self-employment income, health coverage worth "
        f"${baseline['health_b']['healthcare_benefit_value_total']:,.0f}B. Run on "
        f"{metadata['country_model_package']} {metadata['country_model_version']}, "
        f"policyengine.py {metadata['policyengine_version']} and "
        f"{microcosm_build(metadata['certified_data_build_id'])}.\n"
    )


def _money(value):
    return f"${abs(value):,.0f} billion"


def _moves(value, up="rises", down="falls", still="changes"):
    """'rises by $12 billion', or 'changes by $0.5 billion or less'.

    The second form covers every value the whole-billion display shows as 0,
    exactly 0.5 included.
    """
    if _money(value) == "$0 billion":
        return f"{still} by $0.5 billion or less"
    return f"{up if value > 0 else down} by {_money(value)}"


def _upper_cents(value):
    """`value` rounded up to the cent, so 'at most' stays true; 0.07 stays 0.07."""
    return math.ceil(value * 100 - 1e-9) / 100


def _join(items):
    items = list(items)
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _possessive(name):
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _sign(value):
    return (value > 0) - (value < 0)


def _decile_span(row, name):
    """'from X (decile n) to Y (decile m) under Name', or why there is none."""
    impacts = row["household"]["decile_impacts"]
    known = [
        (number, d["pct_change"])
        for number, d in enumerate(impacts, start=1)
        if d["pct_change"] is not None
    ]
    if not known:
        return f"no decile has positive baseline income under {name}"
    low = min(known, key=lambda item: item[1])
    high = max(known, key=lambda item: item[1])
    text = (
        f"from {pct(low[1], signed=True)} (decile {low[0]}) to "
        f"{pct(high[1], signed=True)} (decile {high[0]}) under {name}"
    )
    missing = [
        str(number)
        for number, d in enumerate(impacts, start=1)
        if d["pct_change"] is None
    ]
    if missing:
        text += (
            f", leaving out decile {_join(missing) if len(missing) > 1 else missing[0]}, "
            "whose baseline net income is not positive"
        )
    return text


#: The centre measures whose direction a sensitivity can reverse.
DIRECTION_MEASURES = (
    ("revenue", lambda row, base: revenue(row)),
    ("poverty", lambda row, base: row["spm_poverty_rate"] - base["spm_poverty_rate"]),
    ("net Gini", lambda row, base: row["net_gini"] - base["net_gini"]),
    (
        "net Gini with health coverage",
        lambda row, base: (
            row["net_gini_including_health_benefits"]
            - base["net_gini_including_health_benefits"]
        ),
    ),
)


def sensitivity_runs(data, name):
    """Each centre sensitivity that ran for `name`, as (label, row) pairs."""
    runs = [
        (
            "putting the rate straight into the formula",
            family_row(data, "plug_in", name),
        ),
        (
            "leaving pension and IRA distributions out",
            family_row(data, "capital_scope", name),
        ),
    ]
    for variant in ("compressive", "expansive"):
        rows = [
            r
            for r in windfall_rows(data, "wage_spread")
            if r["windfall"]["windfall_scenario"] == name
            and r["windfall"]["inequality"] == variant
        ]
        if rows:
            runs.append((f"the {variant} wage spread", rows[0]))
    return runs


def reversals(data):
    """{sensitivity label: [(scenario, [measures it reverses])]} at the centres."""
    baseline = data["baseline"]
    found = {}
    for name in WINDFALL_ORDER:
        centre = centre_row(data, name)
        for label, row in sensitivity_runs(data, name):
            flipped = [
                measure
                for measure, value in DIRECTION_MEASURES
                if _sign(value(row, baseline)) * _sign(value(centre, baseline)) < 0
            ]
            entry = found.setdefault(label, [])
            if flipped:
                entry.append((name, flipped))
    return found


def new_capital_income(row):
    """New capital income the run adds, $: base it grows times its growth."""
    diagnostics = row["diagnostics"]
    return (
        diagnostics["baseline_positive_capital"]
        * diagnostics["effective_capital_growth"]
    )


def findings_list(data):
    """The note's key figures, as sentences built from the output."""
    baseline = data["baseline"]
    centres = {name: centre_row(data, name) for name in WINDFALL_ORDER}
    lines = []

    moves = [f"{_moves(revenue(row))} under {name}" for name, row in centres.items()]
    study = [billions(revenue(study_row(data, n))) for n in STUDY_ORDER]
    lines.append(
        "At the centre of each Windfall range, net government revenue in 2030, "
        f"after the change in health coverage spending, {_join(moves)}. The "
        f"study's Slow, Moderate and Rapid scenarios, counted the same way, give "
        f"{_join(study)} $B."
    )

    spans = [
        f"{name} {span([revenue(r) for r in grid_rows(data, name)], billions)}"
        for name in WINDFALL_ORDER
    ]
    not_rising = [
        f"{name} at {gdp_point} growth"
        for name in WINDFALL_ORDER
        for gdp_point in ("low", "mid", "high")
        if not (
            revenue(cell_row(data, name, gdp_point, "low"))
            < revenue(cell_row(data, name, gdp_point, "mid"))
            < revenue(cell_row(data, name, gdp_point, "high"))
        )
    ]
    lines.append(
        f"Across each scenario's nine cells, the revenue change runs: {_join(spans)} $B. "
        + (
            "At each growth rate in every scenario, revenue rises with the labor share."
            if not not_rising
            else f"Revenue does not rise with the labor share for {_join(not_rising)}."
        )
    )

    for name, row in centres.items():
        lines.append(
            f"{name}: Social Security and Medicare tax "
            f"{_moves(row['payroll_change_b'])} and federal "
            f"income tax {_moves(row['fed_income_tax_change_b'])}; federal net "
            f"revenue {_moves(federal_net(row))} and state net revenue "
            f"{_moves(state_net(row))}. "
            f"Transfers {_moves(transfers(row), 'rise', 'fall', 'change')} and health "
            f"coverage spending {_moves(health_spending(row), 'rises', 'falls')}. "
            "The SPM poverty rate moves "
            f"{pp(row['spm_poverty_rate'] - baseline['spm_poverty_rate'])} points, "
            f"the net Gini {gini(row['net_gini'] - baseline['net_gini'])} and the "
            "net Gini with health coverage "
            + gini(
                row["net_gini_including_health_benefits"]
                - baseline["net_gini_including_health_benefits"]
            )
            + "."
        )

    plug = []
    for name in WINDFALL_ORDER:
        plugged = revenue(family_row(data, "plug_in", name))
        plug.append(
            f"{name} {billions(plugged)} "
            f"({billions(plugged - revenue(centres[name]))} from the centre)"
        )
    lines.append(
        "Putting Windfall's annual growth rate straight into the study's "
        f"five-year formula gives revenue changes of {_join(plug)} $B."
    )

    scopes = {name: family_row(data, "capital_scope", name) for name in WINDFALL_ORDER}
    cuts = sorted(
        {
            round(
                100
                * (1 - new_capital_income(scopes[n]) / new_capital_income(centres[n]))
            )
            for n in WINDFALL_ORDER
        }
    )
    cut = (
        f"by {cuts[0]}% at every centre"
        if len(cuts) == 1
        else f"by {cuts[0]}% to {cuts[-1]}% across the centres"
    )
    scope = [
        f"{name} {billions(revenue(scopes[name]))} (from {billions(revenue(centres[name]))})"
        for name in WINDFALL_ORDER
    ]
    losing = []
    for name in WINDFALL_ORDER:
        impacts = scopes[name]["household"]["decile_impacts"]
        count = sum(
            1 for d in impacts if d["pct_change"] is not None and d["pct_change"] < 0
        )
        losing.append(f"{count} under {name}")
    lines.append(
        "Leaving pension and IRA distributions out of the capital income that "
        f"grows, with g_K unchanged, cuts the new capital income {cut} and "
        f"changes the centres' revenue to {_join(scope)} $B. By decile, the change "
        "in household net income then runs "
        + _join([_decile_span(scopes[name], name) for name in WINDFALL_ORDER])
        + f"; the deciles that lose net income number {_join(losing)}."
    )

    found = reversals(data)
    parts = []
    for label, entries in found.items():
        named = [f"{_possessive(name)} {_join(measures)}" for name, measures in entries]
        if not named:
            parts.append(f"{label} reverses none")
        elif len(named) == 1:
            parts.append(f"{label} reverses {named[0]}")
        else:
            parts.append(f"{label} reverses {', '.join(named[:-1])}, and {named[-1]}")
    lines.append(
        "Against the centres' directions of revenue, poverty, the net Gini and the "
        f"net Gini with health coverage: {'; '.join(parts)}."
    )

    method = []
    program_gap = 0.0
    for name in STUDY_ORDER:
        original = study_row(data, name, method="study")
        stored = study_row(data, name)
        change = stored["total_rev_change_b"] - original["total_rev_change_b"]
        method.append(f"{name} {billions(change, 2)}")
        for field in ("tanf_change_b", "snap_change_b"):
            program_gap = max(program_gap, abs(stored[field] - original[field]))
    lines.append(
        "Letting the labor shock reach the stored labor inputs changes the study's "
        f"own revenue figures, not counting health coverage spending, by "
        f"{_join(method)} $B; TANF and SNAP each move by at most "
        f"${_upper_cents(program_gap):,.2f} billion."
    )

    lines.append(
        "By decile of baseline market income, the change in household net income "
        f"runs {_join([_decile_span(row, name) for name, row in centres.items()])}."
    )
    return "".join(f"- {line}\n" for line in lines)


TABLES = {
    "findings": findings_list,
    "baseline": baseline_line,
    "inputs": inputs_table,
    "headline": headline_table,
    "ranges": range_table,
    "deciles": decile_table,
    "deciles_health": decile_health_table,
    "method": method_table,
    "sensitivities": sensitivity_table,
    "jobs": jobs_table,
    "grid": grid_table,
    "checks": checks_table,
}


def render(data):
    return {name: build(data) for name, build in TABLES.items()}


def fill_note(note_text, rendered):
    """Replace each marked block's body with its rendered table."""

    def replace(match):
        name = match.group("name")
        if name not in rendered:
            raise KeyError(f"No table named {name!r}")
        return match.group(1) + rendered[name] + match.group(4)

    return BLOCK.sub(replace, note_text)


def note_blocks(note_text):
    return {m.group("name"): m.group("body") for m in BLOCK.finditer(note_text)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", default=OUTPUT_PATH)
    parser.add_argument("--note", default=NOTE_PATH)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    rendered = render(load(args.output))
    if args.write:
        with open(args.note) as handle:
            text = handle.read()
        with open(args.note, "w") as handle:
            handle.write(fill_note(text, rendered))
        print(f"Updated {args.note}")
        return
    for name, body in rendered.items():
        print(f"## {name}\n\n{body}")


if __name__ == "__main__":
    main()
