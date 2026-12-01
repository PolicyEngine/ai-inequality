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
import os
import re

HERE = os.path.dirname(__file__)
OUTPUT_PATH = os.path.join(HERE, "outputs", "windfall_scenarios.json")
NOTE_PATH = os.path.join(HERE, "WINDFALL_SCENARIOS.md")

WINDFALL_ORDER = ("Slow Uptake", "Few Winners", "Open Competition")
STUDY_ORDER = ("Slow", "Moderate", "Rapid")

BLOCK = re.compile(
    r"(<!-- windfall:BEGIN (?P<name>[a-z_]+) -->\n)(?P<body>.*?)"
    r"(<!-- windfall:END (?P=name) -->)",
    re.S,
)


def load(path=OUTPUT_PATH):
    with open(path) as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------
# Derived quantities
# ---------------------------------------------------------------------------


def state_net(row):
    """State tax less state refundable credits and state benefits, $B."""
    return (
        row["state_tax_change_b"]
        - row["state_refundable_credits_change_b"]
        - row["state_benefits_change_b"]
    )


def federal_net(row):
    """Federal income tax and payroll tax less federal transfers, $B."""
    federal_credits = (
        row["refundable_credits_change_b"] - row["state_refundable_credits_change_b"]
    )
    federal_benefits = row["benefits_change_b"] - row["state_benefits_change_b"]
    return (
        row["fed_income_tax_change_b"]
        + row["payroll_change_b"]
        - federal_credits
        - federal_benefits
    )


def other_net(row):
    """Taxes neither line holds: Additional Medicare, state payroll, flat, local."""
    return row["total_rev_change_b"] - federal_net(row) - state_net(row)


def transfers(row):
    """Change in refundable credits plus benefits, $B (positive: more paid)."""
    return row["refundable_credits_change_b"] + row["benefits_change_b"]


# ---------------------------------------------------------------------------
# Row lookup
# ---------------------------------------------------------------------------


def study_row(data, name):
    return next(r for r in data["rows"] if r["key"] == f"study:{name}")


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
        ):
            return row
    raise KeyError((scenario, gdp_point, share_point, inequality))


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def pct(value, digits=1, signed=False):
    sign = "+" if signed else ""
    return f"{value * 100:{sign}.{digits}f}%".replace("-", "−")


def pp(value, digits=2):
    return f"{value * 100:+.{digits}f}".replace("-", "−")


def billions(value):
    text = f"{value:+,.0f}"
    if text in ("+0", "-0"):
        text = "0"
    return text.replace("-", "−")


def gini(value, digits=4):
    return f"{value:+.{digits}f}".replace("-", "−")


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
        "Labor income (g_L)",
        "Capital income (g_K)",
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
                f"{cell['labor_share_change_points'] * 100:+.1f}".replace("-", "−"),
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
                f"{(scenario['target_labor_share'] - baseline_share) * 100:+.1f}".replace(
                    "-", "−"
                ),
                pct(scenario["target_labor_share"]),
                pct(scenario["labor_growth"], signed=True),
                pct(scenario["capital_growth"], signed=True),
            ]
        )
    return table(header, rows)


def _result_cells(row, baseline):
    return [
        billions(row["total_rev_change_b"]),
        billions(federal_net(row)),
        billions(state_net(row)),
        billions(row["fed_income_tax_change_b"]),
        billions(row["payroll_change_b"]),
        billions(transfers(row)),
        pp(row["spm_poverty_rate"] - baseline["spm_poverty_rate"]),
        gini(row["net_gini"] - baseline["net_gini"]),
        pp(row["market_top_1_share"] - baseline["market_top_1_share"]),
    ]


RESULT_HEADER = [
    "Scenario",
    "Revenue",
    "Federal",
    "State",
    "Federal income tax",
    "Payroll",
    "Transfers",
    "Poverty, pp",
    "Net Gini",
    "Top 1% market share, pp",
]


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
        ("Revenue, $B", lambda r: r["total_rev_change_b"], billions),
        ("Federal, $B", federal_net, billions),
        ("State, $B", state_net, billions),
        ("Payroll, $B", lambda r: r["payroll_change_b"], billions),
        ("Transfers, $B", transfers, billions),
        (
            "Poverty, pp",
            lambda r: r["spm_poverty_rate"] - baseline["spm_poverty_rate"],
            pp,
        ),
        ("Net Gini", lambda r: r["net_gini"] - baseline["net_gini"], gini),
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
    return table(header, rows, align=["---", "---:", "---:"] + ["---:"] * 9)


def decile_table(data):
    """Percent change in household net income by baseline market-income decile."""
    header = ["Scenario"] + [str(d) for d in range(1, 11)]
    rows = []
    entries = [(f"{n} (Windfall centre)", centre_row(data, n)) for n in WINDFALL_ORDER]
    entries += [(f"{n} (study)", study_row(data, n)) for n in STUDY_ORDER]
    for label, row in entries:
        rows.append(
            [label]
            + [
                pct(d["pct_change"], digits=1, signed=True)
                for d in row["household"]["decile_impacts"]
            ]
        )
    return table(header, rows)


def sensitivity_table(data):
    """Growth mapping and wage spread at the Windfall centres."""
    baseline = data["baseline"]
    header = ["Scenario", "Run", "g_Y"] + RESULT_HEADER[1:]
    rows = []
    for name in WINDFALL_ORDER:
        centre = centre_row(data, name)
        rows.append(
            [name, "Centre (four-year total)", pct(centre["scenario"]["gdp_growth"], signed=True)]
            + _result_cells(centre, baseline)
        )
        plug = next(
            r
            for r in windfall_rows(data, "plug_in")
            if r["windfall"]["windfall_scenario"] == name
        )
        rows.append(
            [name, "Rate plugged into g_Y", pct(plug["scenario"]["gdp_growth"], signed=True)]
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
    return table(header, rows, align=["---", "---", "---:"] + ["---:"] * 9)


def jobs_table(data):
    """What Windfall says about jobs and pay, and what the model does."""
    baseline = data["baseline"]
    header = [
        "Scenario",
        "Windfall unemployment, 2030",
        "Windfall typical pay, 2026–2030",
        "Model: every earner's pay vs baseline path",
        "People with earnings, change (millions)",
        "Unemployment compensation, $B",
        "SNAP, $B",
        "Windfall top 1% share, change",
        "Model top 1% market share, pp",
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
                f"{unemployment_low * 100:g}–{unemployment_high * 100:g}% "
                f"(latest {latest['unemployment_rate'] * 100:g}%)",
                f"{wage_low * 100:+g} to {wage_high * 100:+g}%".replace("-", "−"),
                pct(row["windfall"]["labor_growth"], signed=True),
                f"{row['household']['labor_earners_change'] / 1e6:+.2f}".replace(
                    "-", "−"
                ),
                billions(row["household"]["unemployment_compensation_change_b"]),
                billions(row["snap_change_b"]),
                f"{(top_low - latest['top_1_share']) * 100:+g} to "
                f"{(top_high - latest['top_1_share']) * 100:+g}".replace("-", "−"),
                pp(row["market_top_1_share"] - baseline["market_top_1_share"]),
            ]
        )
    return table(header, rows)


def checks_table(data):
    """Reruns against the committed run, and the pipeline's own diagnostics."""
    metadata = data["metadata"]
    rows = []
    for name, check in metadata["rerun_check"].items():
        rows.append([f"{name} rerun vs committed run", f"{check['max_abs_gap']:.1e}"])
    all_rows = data["rows"]
    rows.append(
        [
            "Largest net-income identity residual, $B",
            f"{max(abs(r['identity_residual_b']) for r in all_rows):.1e}",
        ]
    )
    rows.append(
        [
            "Largest labor-growth miss",
            f"{max(abs(r['diagnostics']['labor_growth_error']) for r in all_rows):.1e}",
        ]
    )
    rows.append(
        [
            "Largest change in people with earnings",
            f"{max(abs(r['household']['labor_earners_change']) for r in all_rows):,.0f}",
        ]
    )
    rows.append(
        [
            "Largest change in unemployment compensation, $B",
            f"{max(abs(r['household']['unemployment_compensation_change_b']) for r in all_rows):.1e}",
        ]
    )
    rows.append(
        [
            "Largest tax change outside the federal and state lines, $B",
            f"{max(abs(other_net(r)) for r in all_rows):.2f}",
        ]
    )
    return table(["Check", "Value"], rows, align=["---", "---:"])


def baseline_line(data):
    baseline = data["baseline"]
    metadata = data["metadata"]
    return (
        f"Baseline 2030: SPM poverty {pct(baseline['spm_poverty_rate'], 2)}, "
        f"net Gini {baseline['net_gini']:.4f}, top 1% share of household market "
        f"income {pct(baseline['market_top_1_share'], 2)}, "
        f"{baseline['household']['labor_earners'] / 1e6:.1f} million people with "
        f"earnings. Run on {metadata['country_model_package']} "
        f"{metadata['country_model_version']}, policyengine.py "
        f"{metadata['policyengine_version']} and {metadata['dataset_name']} "
        f"({metadata['certified_data_build_id']}).\n"
    )


TABLES = {
    "baseline": baseline_line,
    "inputs": inputs_table,
    "headline": headline_table,
    "ranges": range_table,
    "deciles": decile_table,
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
