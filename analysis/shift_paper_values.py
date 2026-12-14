"""Generate the income-shift manuscript's metadata and tables from saved results."""

import json
import math
from pathlib import Path
from statistics import linear_regression

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "income-shift-paper"
DATA = ROOT / "src/data"
ESI = ROOT / "analysis/outputs/esi_sensitivity"
PAYROLL = ROOT / "analysis/outputs/state_payroll_by_state.json"
SHIFTS = range(0, 101, 10)
TOTAL = "total_rev_change_b"
NET = "state_net_change_b"
FEDERAL = "federal_counting_health_change_b"
STATES = "states_counting_health_change_b"
TAX = "state_tax_before_refundable_credits_change_b"
CREDITS = "state_refundable_credits_change_b"
STATE_HEALTH = "state_health_change_b"
HEALTH = "health_change_b"
# Payroll taxes the published lines place outside the government that levies
# them, from analysis.state_payroll_by_state.
WORKER_STATE = "employee_state_payroll_tax_change_b"
EMPLOYER_STATE = "employer_state_payroll_tax_change_b"
# New York State levies the MCTMT (Tax Law art. 23, sec. 801), the only tax in
# the model's employer_local_payroll_tax, so it goes to the states too.
EMPLOYER_MCTMT = "employer_local_payroll_tax_change_b"
FUTA = "employer_federal_unemployment_tax_change_b"
ADDITIONAL_MEDICARE = "additional_medicare_tax_change_b"
# The states other than Washington without a broad income tax in 2026.
NO_INCOME_TAX = ("AK", "FL", "NH", "NV", "SD", "TN", "TX", "WY")
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def by_shift(rows):
    return {row["shift_pct"]: row for row in rows}


def payroll(row):
    return sum(row[key] for key in (
        "employee_ss_tax_change_b", "employee_medicare_tax_change_b",
        "employer_payroll_change_b", "self_employment_tax_change_b",
        "additional_medicare_tax_change_b", "employee_state_payroll_tax_change_b",
    ))


def state_benefits(row):
    return row["state_benefits_change_b"] + row["tanf_state_charge_change_b"]


def outside_net(line):
    # Both local refundable credits and local benefits also sit outside the
    # federal and state lines.
    return line["taxes_outside_charts_change_b"] - line["local_transfers_change_b"]


def state_nets(row):
    states = row["state_deltas"]
    assert states.keys() == STATE_NAMES.keys(), "expected all 50 states and DC"
    return {code: state[NET] for code, state in states.items()}


def check_payroll_run(payroll_rows, scenarios, lines):
    """Tie the by-state payroll run to the published sweep at every shift."""
    assert sorted(payroll_rows) == list(SHIFTS)
    for p in SHIFTS:
        n, row, line = payroll_rows[p]["national"], scenarios[p], lines[p]
        for key in (WORKER_STATE, ADDITIONAL_MEDICARE):
            assert abs(n[key] - line[key]) <= 1e-4, f"{key} differs from the sweep at {p}%"
        # Employer payroll tax less employer Social Security and Medicare,
        # which equal the employee taxes at the same rates on the same wages.
        employer_other = (
            row["employer_payroll_change_b"]
            - row["employee_ss_tax_change_b"] - row["employee_medicare_tax_change_b"]
        )
        assert abs(employer_other - (n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT] + n[FUTA])) <= 1e-4, (
            f"employer state, MCTMT and FUTA don't match the sweep at {p}%"
        )
        assert payroll_rows[p]["states"].keys() == STATE_NAMES.keys()
        for key in (WORKER_STATE, EMPLOYER_STATE, EMPLOYER_MCTMT):
            assert abs(sum(s[key] for s in payroll_rows[p]["states"].values()) - n[key]) <= 1e-6


def by_government(row, line, n, health=True):
    """Net revenue change charged to the government that levies each tax."""
    assert abs(row["flat_tax_change_b"]) <= 1e-9
    moved_in = n[WORKER_STATE] + n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT]
    if health:
        federal, states = line[FEDERAL], line[STATES]
    else:
        federal = line["federal_not_counting_health_change_b"]
        states = line["states_not_counting_health_change_b"]
    split = {
        "Federal": federal - n[EMPLOYER_STATE] - n[EMPLOYER_MCTMT] + n[ADDITIONAL_MEDICARE],
        "States": states + moved_in,
        "Local": (
            row["local_income_tax_before_refundable_credits_change_b"]
            + row["local_occupational_tax_change_b"] - row["local_transfers_change_b"]
        ),
    }
    total = row[TOTAL] if health else row["total_rev_change_excluding_health_b"]
    assert abs(sum(split.values()) - total) <= 1e-3, f"by-government split at {row['shift_pct']}%"
    return split


def levy_nets(row, payroll_states):
    """Each state's net change with the payroll taxes it levies."""
    return {
        code: net + sum(payroll_states[code][key] for key in (WORKER_STATE, EMPLOYER_STATE, EMPLOYER_MCTMT))
        for code, net in state_nets(row).items()
    }


def check_california(row, multiplier):
    nets = state_nets(row)
    context = f"{row['shift_pct']}% shift at multiplier {multiplier:.2f}"
    california = nets.pop("CA")
    assert california > 0, f"California must gain at {context}"
    assert all(california > other for other in nets.values()), (
        f"California must gain more than every other state at {context}"
    )


def prose_values(metadata, scenarios, lines, summary, full, midpoint):
    """Check the claims that determine the wording before discarding signs."""
    v = {}

    def put(key, value, sign, digits=0):
        assert math.isfinite(value) and sign * value > 0, f"{key}: wrong sign for {value}"
        v[key] = f"{abs(value):,.{digits}f}"

    s, r = scenarios, lines
    ten = s[10]
    for p in SHIFTS[1:]:
        assert full[p][TOTAL] < full[p - 10][TOTAL], f"1.00 loss must grow at {p}%"
        check_california(s[p], 0.22)
        check_california(full[p], 1.0)
    check_california(midpoint, 0.50)
    for p in SHIFTS[1:]:
        nets = state_nets(s[p])
        assert all(nets[code] < 0 for code in NO_INCOME_TAX), (
            f"the eight states without a broad income tax must lose at {p}%"
        )
        assert abs(r[p][FEDERAL]) >= 0.9 * abs(s[p][TOTAL]), (
            f"the federal government must bear nearly all of the loss at {p}%"
        )

    for p in (10, 50, 100):
        put(f"tot{p}", s[p][TOTAL], -1)
        put(f"st{p}", r[p][STATES], 1 if p == 100 else -1, 1)
        put(f"ca{p}", s[p]["state_deltas"]["CA"][NET], 1, 1)
    peak = min(s, key=lambda p: s[p][TOTAL])
    assert 50 < peak < 100
    put("totpeak", s[peak][TOTAL], -1)
    v["totpeak_shift"] = str(peak)
    put("totx10", ten["total_rev_change_excluding_health_b"], -1)
    put("stx10", r[10]["states_not_counting_health_change_b"], 1, 1)
    shares = {}
    for p in (10, 100):
        put(f"fed{p}", r[p][FEDERAL], -1)
        put(f"hlth{p}", s[p][HEALTH], 1)
        shares[p] = 100 * s[p][HEALTH] / abs(s[p][TOTAL])
        v[f"hlthshare{p}"] = f"{shares[p]:.0f}"
    assert shares[100] > shares[10]
    put("fedh10", ten["federal_health_change_b"], 1, 1)
    put("sth10", ten[STATE_HEALTH], 1, 1)
    put("pay10", payroll(ten), -1)
    put("emppay10", ten["employer_payroll_change_b"], -1)
    put("stpay10", ten["employee_state_payroll_tax_change_b"], -1, 1)
    transfers = ten["refundable_credits_change_b"] + ten["benefits_change_b"] + ten[HEALTH]
    taxes = ten["household_tax_change_b"] + ten["employer_payroll_change_b"]
    assert abs(transfers - (taxes - ten[TOTAL])) <= 1e-6, "10% transfer identity"
    put("transfers10", transfers, 1)
    put("fit10", ten["fed_income_tax_before_refundable_credits_change_b"], 1)
    put("cgt10", ten["fed_capital_gains_tax_change_b"], 1)
    put("ord10", ten["fed_main_rates_change_b"], -1)
    put("niit10", ten["fed_niit_change_b"], 1)
    put("ben10", ten["benefits_change_b"], 1, 1)
    put("snap10", ten["snap_change_b"], 1, 1)
    put("ref10", ten["refundable_credits_change_b"], 1, 1)
    put("eitc10", ten["eitc_change_b"], 1, 1)
    put("eitc100", s[100]["eitc_change_b"], -1)
    put("sttax10", ten[TAX] - ten[CREDITS], 1, 1)
    put("netinc10", ten["net_income_change_b"], 1)
    put("ptc10", ten["premium_tax_credit_change_b"], 1, 1)

    facts = metadata["baseline_facts"]
    labor, capital = facts["positive_labor_income_t"], facts["positive_capital_income_t"]
    v["labor_t"], v["capital_t"] = f"{labor:.1f}", f"{capital:.1f}"
    v["moved10_t"] = f"{0.1 * labor:.2f}"
    v["capgrowth10"] = f"{100 * 0.1 * labor / capital:.0f}"
    v["capshare"] = f"{100 * facts['households_with_positive_capital_income_share']:.0f}"
    versions = metadata["policyengine_bundle"]["runtime_packages"]
    v["pe_version"] = versions["policyengine"]
    v["pe_us_version"] = versions["policyengine-us"]
    v["pe_core_version"] = versions["policyengine-core"]

    for p in (10, 50, 100):
        nets = state_nets(s[p])
        v[f"nlose{p}"] = str(sum(x < 0 for x in nets.values()))
        if p < 100:
            v[f"ngain{p}"] = str(sum(x > 0 for x in nets.values()))
    nets = state_nets(ten)
    other_gains = [x for code, x in nets.items() if code != "CA" and x > 0]
    v["ngain10_others"] = str(len(other_gains))
    put("gain10_others", sum(other_gains), 1, 1)
    for code in ("WA", "NY", "TX", "IL", "PA"):
        put(f"{code.lower()}10", nets[code], 1 if code in ("WA", "NY") else -1, 1)
    final = state_nets(s[100])
    assert final["TX"] == min(final.values())
    assert ten["fed_niit_change_b"] > ten["fed_income_tax_before_refundable_credits_change_b"] / 2
    put("ny100", final["NY"], 1, 1)
    put("tx100", final["TX"], -1, 1)
    ca = ten["state_deltas"]["CA"]
    put("ca_tax10", ca[TAX], 1, 1)
    put("ca_ref10", ca[CREDITS], 1, 1)
    put("ca_bentanf10", state_benefits(ca), 1, 1)
    put("ca_hlth10", ca[STATE_HEALTH], 1, 1)
    put("ca_fedh10", ca["federal_health_change_b"], 1, 1)

    multipliers = summary["multipliers"]
    assert multipliers == [0.22, 0.5, 1.0] and not summary["problems"]
    series = {row["field"]: row["values"] for row in summary["table"]}
    put("tot10m1", series[TOTAL][-1], -1)
    put("hlth10m1", series[HEALTH][-1], 1)
    put("ca10m1", series[f"state_deltas.CA.{NET}"][-1], 1, 1)
    put("ca_hlth10m1", series[f"state_deltas.CA.{STATE_HEALTH}"][-1], 1, 1)
    put("esislope_tenth", linear_regression(multipliers, series[TOTAL]).slope / 10, -1, 1)
    # The manuscript supplies the dollar sign, as it does for the billion amounts.
    v["esi_lin_gap"] = str(math.ceil(summary["linearity_worst_gap"] * 1e9))
    put("hlth100m1", full[100][HEALTH], 1)
    assert full[100][HEALTH] > 2 * s[100][HEALTH], (
        "Health spending must more than double at a 100% shift"
    )
    put("tot100m1", full[100][TOTAL], -1)
    put("ca100m1", full[100]["state_deltas"]["CA"][NET], 1, 1)

    deciles = by_shift(facts["decile_impacts"]["scenarios"])[10]["deciles"]
    impacts = {d["decile"]: d["pct_change"] for d in deciles}
    assert all(impacts[d] < 0 for d in range(2, 10)), "deciles 2 to 9 must lose"
    assert impacts[5] == min(impacts.values()), "the fifth decile must lose most"
    assert abs(impacts[1]) < 1, "the bottom decile must barely move"
    put("dec10_top", impacts[10], 1, 1)
    put("dec10_d5", impacts[5], -1, 1)
    v["dec10_d1"] = f"{impacts[1]:+.1f}"
    for p in (0, 10, 100):
        v[f"gini{p}"] = f"{s[p]['net_gini']:.3f}"
    for p in (0, 10, 50):
        v[f"pov{p}"] = f"{100 * s[p]['spm_poverty_rate']:.1f}"

    def rise(field, p):
        return s[p][field] - s[0][field]

    put("mgrise10", rise("market_gini", 10), 1, 3)
    put("ngrise10", rise("net_gini", 10), 1, 3)
    assert rise("net_gini", 10) < rise("market_gini", 10)
    put("grise100", rise("market_gini", 100), 1, 2)
    assert v["grise100"] == f"{rise('net_gini', 100):.2f}"
    return v


def amount(value, digits=1):
    # Don't print a minus sign on amounts that round to zero.
    return f"{value:z,.{digits}f}".replace("-", "−")


def table(name, caption, headings, rows):
    def pipe(cells):
        return "| " + " | ".join(cells) + " |"

    # Pandoc uses the delimiter widths to wrap long pipe tables in print.
    widths = {
        "national": [43, 11, 11, 11],
        "states": [19, 13, 14, 13, 12, 8],
        "esi": [43, 11, 11, 11],
        "appendix": [6, 10, 10, 10, 7, 8, 7, 6, 8],
    }[name]
    assert len(headings) == len(widths) and all(len(row) == len(widths) for row in rows)
    rule = [":" + "-" * widths[0], *("-" * n + ":" for n in widths[1:])]
    return "\n".join([
        pipe(headings),
        pipe(rule),
        *map(pipe, rows),
        "",
        f": {caption} {{#tbl-{name}}}",
        "",
    ])


def national_table(scenarios, lines):
    shifts = (10, 50, 100)
    columns = []
    for p in shifts:
        row, line = scenarios[p], lines[p]
        effects = {
            "Payroll taxes": payroll(row),
            "Federal income tax before refundable credits":
                row["fed_income_tax_before_refundable_credits_change_b"],
            "State income and use taxes before refundable credits": row[TAX],
            "Local income and occupation taxes": (
                row["local_income_tax_before_refundable_credits_change_b"]
                + row["local_occupational_tax_change_b"]
            ),
            "Other taxes": row["dependent_income_tax_change_b"],
            "Refundable credits": -row["refundable_credits_change_b"],
            "Benefits including TANF": -row["benefits_change_b"],
            "Health coverage, federal": -row["federal_health_change_b"],
            "Health coverage, state": -row[STATE_HEALTH],
        }
        split = {
            "Federal": line[FEDERAL],
            "States": line[STATES],
            "Outside the federal and state lines": outside_net(line),
        }
        assert abs(sum(effects.values()) - row[TOTAL]) <= 1e-3, f"components at {p}%"
        assert abs(sum(split.values()) - row[TOTAL]) <= 1e-3, f"split at {p}%"
        columns.append({**effects, "Net revenue, all governments": row[TOTAL], **split})
    rows = []
    for label in columns[0]:
        cells = [label, *(amount(col[label]) for col in columns)]
        if label == "Net revenue, all governments":
            cells = [f"**{cell}**" for cell in cells]
            cells[0] = r"`\midrule`{=latex}" + cells[0]
        rows.append(cells)
    return table(
        "national",
        "Net revenue change by component, 2026 ($ billion; positive means more revenue)",
        ["Component", *(f"{p}%" for p in shifts)], rows,
    )


def states_table(ten):
    nets = state_nets(ten)
    ordered = sorted(nets, key=nets.get)
    rows = []
    for code in list(reversed(ordered[-5:])) + ordered[:5]:
        state = ten["state_deltas"][code]
        effects = [state[TAX], -state[CREDITS], -state_benefits(state), -state[STATE_HEALTH]]
        assert abs(sum(effects) - state[NET]) <= 1e-3, f"state components in {code}"
        rows.append([STATE_NAMES[code], *(amount(x, 2) for x in effects + [state[NET]])])
    return table(
        "states",
        "States with the largest gains and losses at a 10% shift, 2026 "
        "($ billion; positive means more revenue)",
        ["State", "Income and use tax", "Refundable credits", "Benefits and TANF",
         "Health coverage", "Net"], rows,
    )


def esi_table(summary):
    rows = [[row["line"], *map(amount, row["values"])] for row in summary["table"]]
    assert len(rows) == 8
    return table(
        "esi",
        "Results at a 10% shift by the Medicaid multiplier for enrollees with "
        "employer coverage, 2026 ($ billion)",
        ["Budget line", *(f"{m:.2f}" for m in summary["multipliers"])], rows,
    ) + "\nNet lines show revenue changes. The other lines show spending increases.\n"


def appendix_table(scenarios, lines):
    rows = []
    for p in SHIFTS:
        row, line = scenarios[p], lines[p]
        rows.append([
            f"{p}%", amount(row[TOTAL]), amount(row["total_rev_change_excluding_health_b"]),
            amount(line[FEDERAL]), amount(line[STATES]), amount(outside_net(line)),
            amount(row[HEALTH]), f"{row['net_gini']:.3f}", f"{100 * row['spm_poverty_rate']:.1f}%",
        ])
    return table(
        "appendix", "National results by shift, 2026 ($ billion except the last two columns)",
        ["Shift", "All govts.", "Before health", "Federal", "States", "Outside", "Health",
         "Net Gini", "SPM poverty"], rows,
    )


def emit(output=PAPER):
    published = load(DATA / "shiftSweepData.json")
    scenarios = by_shift(published["scenarios"])
    lines = by_shift(load(DATA / "revenueLines.json")["lines"])
    summary = load(ESI / "summary.json")
    full = by_shift(load(ESI / "sweep_full_esi_1.00.json")["scenarios"])
    midpoint = by_shift(load(ESI / "sweep_10pct_esi_0.50.json")["scenarios"])[10]
    assert sorted(scenarios) == sorted(lines) == sorted(full) == list(SHIFTS)
    values = prose_values(published["metadata"], scenarios, lines, summary, full, midpoint)
    tables = {
        "national": national_table(scenarios, lines),
        "states": states_table(scenarios[10]),
        "esi": esi_table(summary),
        "appendix": appendix_table(scenarios, lines),
    }

    # JSON double-quoted strings are valid YAML and preserve trailing zeros.
    yaml = "v:\n" + "".join(f"  {k}: {json.dumps(values[k])}\n" for k in sorted(values))
    generated = output / "_generated"
    generated.mkdir(parents=True, exist_ok=True)
    (output / "_values.yml").write_text(yaml, encoding="utf-8")
    for name, markdown in tables.items():
        (generated / f"table_{name}.md").write_text(markdown, encoding="utf-8")


if __name__ == "__main__":
    emit()
