"""Generate the income-shift manuscript's metadata and tables from saved results."""

import json
import math
import sys
from pathlib import Path
from statistics import linear_regression

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import esi_sensitivity as esi  # noqa: E402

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


#: The policyengine release whose bundle manifest certifies each Microcosm build
#: a published sweep runs on, by SHA-256. The sweep can run a later
#: policyengine whose bundle certifies a newer build (6.28.5 certifies
#: populace-us-2024-3b3de63), so the paper names this release, not the one
#: it ran. A new build needs its entry here.
CERTIFIED_BY = {
    # populace-us-2024-spm-20260915
    "6496cc4393d4d3c6574f76eca231de5898c803b9067645591fd5c4d3e65aee84": "6.25.0",
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def by_shift(rows):
    keyed = {row["shift_pct"]: row for row in rows}
    assert len(keyed) == len(rows), "each shift must appear once"
    return keyed


def payroll_taxes(row):
    return sum(row[key] for key in (
        "employee_ss_tax_change_b", "employee_medicare_tax_change_b",
        "employer_payroll_change_b", "self_employment_tax_change_b",
        "additional_medicare_tax_change_b", "employee_state_payroll_tax_change_b",
    ))


def fed_income_tax(row):
    """Federal income tax before refundable credits, dependents' own tax included."""
    return row["fed_income_tax_before_refundable_credits_change_b"] + row["dependent_income_tax_change_b"]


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


def state_payroll(payroll_state):
    """A state's own payroll taxes: workers', employers' and the MCTMT."""
    return sum(payroll_state[key] for key in (WORKER_STATE, EMPLOYER_STATE, EMPLOYER_MCTMT))


def prose_values(metadata, scenarios, lines, summary, full, midpoint, payroll):
    """Check the claims that determine the wording before discarding signs."""
    v = {}

    def put(key, value, sign, digits=0):
        assert math.isfinite(value) and sign * value > 0, f"{key}: wrong sign for {value}"
        v[key] = f"{abs(value):,.{digits}f}"
        # The text gives each a direction, so it must not print as zero.
        assert float(v[key].replace(",", "")) > 0, f"{key}: prints as zero"

    s, r, pay = scenarios, lines, payroll
    ten = s[10]
    check_payroll_run(pay, s, r)

    def split(p, health=True, rows=s):
        return by_government(rows[p], r[p], pay[p]["national"], health)

    def nets(p, rows=s):
        return levy_nets(rows[p], pay[p]["states"])

    # National totals and their path.
    for p in SHIFTS[1:]:
        assert full[p][TOTAL] < full[p - 10][TOTAL], f"1.00 loss must grow at {p}%"
        federal = split(p)["Federal"]
        assert federal < 0 and federal <= 0.9 * s[p][TOTAL], (
            f"the federal government must bear at least 90% of the loss at {p}%"
        )
    for p in (10, 50, 100):
        put(f"tot{p}", s[p][TOTAL], -1)
    peak = min(s, key=lambda p: s[p][TOTAL])
    assert peak == 90
    put("totpeak", s[peak][TOTAL], -1)
    v["totpeak_shift"] = str(peak)
    steps = {p: s[p][TOTAL] - s[p - 10][TOTAL] for p in SHIFTS[1:]}
    assert all(steps[p] < 0 for p in SHIFTS[1:-1]) and steps[100] > 0
    assert all(steps[p] > steps[10] for p in SHIFTS[2:]), "the first tenth must cost the most"
    put("step20", steps[20], -1)
    middle = [steps[p] for p in range(20, 61, 10)]
    assert all(steps[p] > max(middle) for p in range(70, 101, 10)), "the cost must ease after 60%"
    put("step_hi", min(middle), -1)
    put("step_lo", max(middle), -1)
    put("step100", steps[100], 1, 1)
    put("totx10", ten["total_rev_change_excluding_health_b"], -1)

    # By the government that levies each tax.
    for p in (10, 100):
        g, x = split(p), split(p, health=False)
        put(f"fed{p}", g["Federal"], -1)
        put(f"st{p}", g["States"], -1, 1)
        put(f"loc{p}", g["Local"], 1, 1)
        v[f"fedshare{p}"] = f"{100 * g['Federal'] / s[p][TOTAL]:.0f}"
    put("stx10", split(10, health=False)["States"], -1, 1)
    # "makes up most of the loss": the states lose before health coverage, and
    # their share of the added health coverage exceeds that loss.
    assert split(10, health=False)["States"] < 0, "states must lose before health coverage"
    assert ten[STATE_HEALTH] > -split(10, health=False)["States"], "health must be most of the states' loss"
    put("stx100", split(100, health=False)["States"], 1, 1)
    before = {p: split(p, health=False)["States"] for p in SHIFTS[1:]}
    turn = min(p for p in SHIFTS[1:] if before[p] > 0)
    assert all(before[p] < 0 for p in SHIFTS[1:] if p < turn)
    assert all(before[p] > 0 for p in SHIFTS[1:] if p >= turn)
    v["stx_turn"] = str(turn)
    assert all(split(p)["States"] < 0 for p in SHIFTS[1:]), "states must lose at every shift"
    assert all(split(p)["Local"] > 0 for p in SHIFTS[1:]), "localities must gain at every shift"
    n10, n100 = pay[10]["national"], pay[100]["national"]
    put("stpay10", n10[WORKER_STATE], -1, 1)
    put("empstpay10", n10[EMPLOYER_STATE] + n10[EMPLOYER_MCTMT], -1, 1)
    put("empstpay100", n100[EMPLOYER_STATE] + n100[EMPLOYER_MCTMT], -1)
    n90 = pay[90]["national"]
    last = (n100[EMPLOYER_STATE] + n100[EMPLOYER_MCTMT]) - (n90[EMPLOYER_STATE] + n90[EMPLOYER_MCTMT])
    put("empst_last", last, -1)
    assert -last > 10 * -(n10[EMPLOYER_STATE]), "state UI must collapse in the last tenth"

    # Composition at 10%.
    put("pay10", payroll_taxes(ten), -1)
    put("emppay10", ten["employer_payroll_change_b"], -1)
    fica = ten["employer_payroll_change_b"] - sum(n10[k] for k in (EMPLOYER_STATE, EMPLOYER_MCTMT, FUTA))
    assert fica / ten["employer_payroll_change_b"] > 0.95
    put("empfica10", fica, -1)
    transfers = ten["refundable_credits_change_b"] + ten["benefits_change_b"] + ten[HEALTH]
    taxes = ten["household_tax_change_b"] + ten["employer_payroll_change_b"]
    assert abs(transfers - (taxes - ten[TOTAL])) <= 1e-6, "10% transfer identity"
    put("transfers10", transfers, 1)
    # Dependents' own federal income tax is federal income tax too.
    put("fit10", fed_income_tax(ten), 1)
    put("cgt10", ten["fed_capital_gains_tax_change_b"], 1)
    put("ord10", ten["fed_main_rates_change_b"], -1)
    offset = ten["fed_capital_gains_tax_change_b"] / -ten["fed_main_rates_change_b"]
    assert 1 < offset < 1.1, "preferential-rate gains must slightly exceed ordinary-rate losses"
    put("niit10", ten["fed_niit_change_b"], 1)
    assert ten["fed_niit_change_b"] > ten["fed_income_tax_before_refundable_credits_change_b"] / 2
    put("ben10", ten["benefits_change_b"], 1, 1)
    put("snap10", ten["snap_change_b"], 1, 1)
    put("ref10", ten["refundable_credits_change_b"], 1, 1)
    put("eitc10", ten["eitc_change_b"], 1, 1)
    # "X billion of it": each is a part of its group's rise. The text ranks
    # neither against the group's other components, which can offset.
    assert 0 < ten["snap_change_b"] < ten["benefits_change_b"], "SNAP must be part of the benefits rise"
    assert 0 < ten["eitc_change_b"] < ten["refundable_credits_change_b"], "the EITC must be part of the refundable credits rise"
    put("eitc100", s[100]["eitc_change_b"], -1)
    put("sttax10", ten[TAX] - ten[CREDITS], 1, 1)
    put("netinc10", ten["net_income_change_b"], 1)

    # Health coverage.
    put("hlth10", ten[HEALTH], 1)
    # What households receive differs slightly from what governments spend.
    put("hval10", ten["health_value_change_b"], 1)
    # Colorado's OmniSalud, priced at other members' benchmark premiums.
    assert ten["excluded_health_programs_change_b"] < 0
    put("omni10", ten["excluded_health_programs_change_b"], -1, 2)
    put("hlth100", s[100][HEALTH], 1)
    assert all(s[p][HEALTH] > s[p - 10][HEALTH] for p in SHIFTS[1:]), "health must rise at every shift"
    v["hlthshare10"] = f"{100 * ten[HEALTH] / abs(ten[TOTAL]):.0f}"
    v["hlthshare100"] = f"{100 * s[100][HEALTH] / abs(s[100][TOTAL]):.0f}"
    assert 18 <= 100 * ten[HEALTH] / abs(ten[TOTAL]) <= 22, "health must be about a fifth"
    put("fedh10", ten["federal_health_change_b"], 1, 1)
    put("sth10", ten[STATE_HEALTH], 1, 1)
    ptc = {p: s[p]["premium_tax_credit_change_b"] for p in SHIFTS[1:]}
    assert ptc[10] > 0 and ptc[20] > ptc[10] and ptc[50] < 0
    assert all(ptc[p] < ptc[p - 10] for p in range(30, 101, 10)), "credits must fall after 20%"
    put("ptc10", ptc[10], 1, 1)
    put("ptc20", ptc[20], 1, 1)
    put("ptc100", ptc[100], -1, 1)

    multipliers = summary["multipliers"]
    assert multipliers == [0.22, 0.5, 1.0] and not summary["problems"]
    series = {row["field"]: row["values"] for row in summary["table"]}
    for m, run in zip(multipliers, ("sweep_10pct_esi_0.22", "sweep_10pct_esi_0.50", "sweep_10pct_esi_1.00")):
        raw = by_shift(load(ESI / f"{run}.json")["scenarios"])[10]
        for field, values in series.items():
            got = raw
            for part in field.split("."):
                got = got[part]
            assert abs(got - values[multipliers.index(m)]) <= 1e-9, f"summary {field} at {m}"
    assert abs(series[TOTAL][0] - ten[TOTAL]) <= 1e-9, "the 0.22 run must match the published one"
    put("tot10m1", series[TOTAL][-1], -1)
    put("hlth10m1", series[HEALTH][-1], 1)
    put("esislope_tenth", linear_regression(multipliers, series[TOTAL]).slope / 10, -1, 1)
    # The manuscript supplies the dollar sign, as it does for the billion amounts.
    v["esi_lin_gap"] = str(math.ceil(summary["linearity_worst_gap"] * 1e9))
    put("hlth100m1", full[100][HEALTH], 1)
    assert full[100][HEALTH] > 2 * s[100][HEALTH], "health must more than double at 100%"
    put("tot100m1", full[100][TOTAL], -1)

    # States, with the payroll taxes each levies.
    for p in SHIFTS[1:]:
        for label, rows in (("0.22", s), ("1.00", full)):
            got = nets(p, rows)
            assert all(got[code] < 0 for code in NO_INCOME_TAX), (
                f"the eight states without a broad income tax must lose at {p}% ({label})"
            )
            assert got["CA"] > 0, f"California must gain at {p}% ({label})"
        got = nets(p)
        assert all(got["CA"] > x for code, x in got.items() if code != "CA"), (
            f"California must gain the most at {p}% at 0.22"
        )
    mid_ca = midpoint["state_deltas"]["CA"][NET] + state_payroll(pay[10]["states"]["CA"])
    assert mid_ca > 0, "California must gain at 10% (0.50)"
    lead_1 = [p for p in SHIFTS[1:] if max(nets(p, full).values()) == nets(p, full)["CA"]]
    assert lead_1[0] == 10 and 20 not in lead_1
    rival = max((c for c in nets(20, full) if c != "CA"), key=nets(20, full).get)
    assert rival == "NY"
    ten_nets = nets(10)
    gainers = sorted((c for c in ten_nets if ten_nets[c] > 0), key=ten_nets.get, reverse=True)
    assert gainers == ["CA", "MA", "WA", "DC", "MT", "CT"], gainers
    put("ct10", ten_nets["CT"], 1, 2)
    others = sum(ten_nets[c] for c in gainers[1:])
    assert ten_nets["CA"] > others, "California must gain more than the other gainers together"
    put("others10", others, 1, 2)
    # Hawaii's and New York's worker contributions for disability and paid
    # family leave go mostly to private insurers, though the model counts them
    # as state payroll taxes.
    for p in (10, 100):
        insured = sum(pay[p]["states"][c][WORKER_STATE] for c in ("HI", "NY"))
        put(f"privins{p}", insured, -1, 2 if p == 10 else 1)
    v["nlose10"] = str(sum(x < 0 for x in ten_nets.values()))
    assert v["nlose10"] == "45", "the text says forty-five states lose"
    for code in ("CA", "MA", "WA", "DC", "MT"):
        put(f"{code.lower()}10", ten_nets[code], 1, 2 if code != "CA" else 1)
    for code in ("IL", "TX", "PA", "NY"):
        put(f"{code.lower()}10", ten_nets[code], -1, 2)
    assert sorted(ten_nets, key=ten_nets.get)[:3] == ["IL", "PA", "TX"]
    for code in ("IL", "PA"):
        put(f"{code.lower()}_tax10", ten["state_deltas"][code][TAX], -1, 2)
    published10 = state_nets(ten)
    assert published10["DC"] > 0
    v["ngain10_page_states"] = str(sum(x > 0 for c, x in published10.items() if c != "DC"))
    final = nets(100)
    assert final["DC"] > 0
    v["ngain100_states"] = str(sum(x > 0 for c, x in final.items() if c != "DC"))
    assert min(final, key=final.get) == "TX"
    put("tx100", final["TX"], -1, 1)
    # Texas's regular matching rate falls from 59.83% to 58.54% on 1 October
    # 2026 (fiscal year 2027). An illustration, not a bound: a quarter of its
    # added Medicaid, CHIP and Medicare Savings Programs spending, less
    # coverage no government pays for, at that drop, which raises Texas's share
    # of the cost. Those programs' split holds gross shares, so it would also
    # count coverage Texas paid for alone (policyengine-us 2.238.11 gives it no
    # state-funded immigrant coverage) and the small Qualifying Individual
    # program, which the federal government pays in full. Extra Help and
    # premium tax credits sit outside it.
    tx = ten["state_deltas"]["TX"]
    if "federal_health_split_change_b" in tx:
        tx_health = (
            tx["federal_health_split_change_b"]
            + tx["state_health_split_change_b"]
            - tx["unfunded_federal_coverage_change_b"]
            - tx["unfunded_state_coverage_change_b"]
        )
    else:
        # A sweep from before the split fields: Texas has no state health
        # program or Basic Health Program, so its health spending less premium
        # tax credits is the same gross Medicaid, CHIP and Medicare Savings
        # Programs spending less unfunded coverage, unless the model also
        # prices Medicare's Extra Help, which sits outside those programs.
        federal = (metadata.get("health_tanf_programs") or {}).get("federal", [])
        assert "part_d_lis" not in federal, "a sweep that prices Extra Help needs the split fields"
        tx_health = tx["health_change_b"] - tx["premium_tax_credit_change_b"]
    v["tx_fmap10"] = f"{1000 * tx_health * (0.5983 - 0.5854) / 4:.0f}"
    put("wa_tax10", ten["state_deltas"]["WA"][TAX], 1, 2)
    put("ny100", final["NY"], 1, 1)
    assert sorted(final, key=final.get)[-2:] == ["NY", "CA"], "New York must gain second most at 100%"
    ny = pay[10]["states"]["NY"]
    put("ny_pay10", state_payroll(ny), -1, 2)
    put("ny_tax10", ten["state_deltas"]["NY"][TAX], 1, 2)
    # Verifier A would charge the MCTMT to the MTA instead of New York State.
    put("ny10_mta", ten_nets["NY"] - ny[EMPLOYER_MCTMT], 1, 2)

    # California.
    ca, ca_pay = ten["state_deltas"]["CA"], pay[10]["states"]["CA"]
    put("ca10", ten_nets["CA"], 1, 1)
    put("ca10_page", published10["CA"], 1, 1)
    put("ca_tax10", ca[TAX], 1, 1)
    put("ca_sdi10", ca_pay[WORKER_STATE], -1, 1)
    assert abs(ca_pay[EMPLOYER_STATE]) < 0.05 and ca_pay[EMPLOYER_MCTMT] == 0
    put("ca_ref10", ca[CREDITS], 1, 1)
    put("ca_bentanf10", state_benefits(ca), 1, 2)
    put("ca_tanf10", ca["tanf_state_charge_change_b"], 1, 2)
    put("ca_ben10", ca["state_benefits_change_b"], 1, 2)
    put("ca_hlth10", ca[STATE_HEALTH], 1, 1)
    put("ca_fedh10", ca["federal_health_change_b"], 1, 1)
    put("ca10m05", mid_ca, 1, 1)
    put("ca10m1", nets(10, full)["CA"], 1, 2)
    put("ca100", final["CA"], 1, 1)
    # The ESI figure's description: California's gain grows with the shift
    # under both multipliers.
    for rows in (s, full):
        assert all(nets(p, rows)["CA"] > nets(p - 10, rows)["CA"] for p in SHIFTS[2:]), "California's gain must grow at every shift"
    per_point = [nets(p)["CA"] / p for p in SHIFTS[1:]]
    assert all(b > a for a, b in zip(per_point, per_point[1:])), "California's gain must grow faster than the shift"
    put("ca100m1", nets(100, full)["CA"], 1, 1)
    put("ca_sdi100", pay[100]["states"]["CA"][WORKER_STATE], -1, 1)

    # The experiment.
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
    v["spm_version"] = versions["spm-calculator"]
    v["dataset_sha"] = metadata["policyengine_bundle"]["runtime_dataset_sha256"]
    v["data_pe_version"] = CERTIFIED_BY[v["dataset_sha"]]
    v["code_commit"] = metadata["code_commit"][:7]

    # Households.
    deciles = by_shift(facts["decile_impacts"]["scenarios"])[10]["deciles"]
    assert sorted(d["decile"] for d in deciles) == list(range(1, 11))
    impacts = {d["decile"]: d["pct_change"] for d in deciles}
    losing = [d for d in impacts if impacts[d] < 0]
    assert losing == list(range(2, 10)), "exactly deciles 2 to 9 must lose"
    v["nlosedec"] = str(len(losing))
    assert impacts[5] == min(impacts.values()), "the fifth decile must lose most"
    assert abs(impacts[1]) < 1 and impacts[10] > 0, "the bottom decile must barely move"
    put("dec10_top", impacts[10], 1, 1)
    put("dec10_d5", impacts[5], -1, 1)
    dollars = {d["decile"]: d["delta_mean_net"] for d in deciles}
    assert min(dollars, key=dollars.get) == 8, "the eighth decile must lose the most dollars"
    put("dec10_d5_usd", dollars[5], -1)
    put("dec10_d8_usd", dollars[8], -1)
    v["dec10_d1"] = f"{impacts[1]:+.1f}".replace("-", "−")
    for p in (0, 10, 100):
        v[f"gini{p}"] = f"{s[p]['net_gini']:.3f}"
        v[f"hgini{p}"] = f"{s[p]['net_gini_including_health_benefits']:.3f}"
    for p in (0, 10, 50):
        v[f"pov{p}"] = f"{100 * s[p]['spm_poverty_rate']:.1f}"
    for field in ("spm_poverty_rate", "net_gini", "net_gini_including_health_benefits"):
        assert all(s[p][field] > s[p - 10][field] for p in SHIFTS[1:]), f"{field} must rise at every shift"
    for row in s.values():
        assert 0 < row["spm_poverty_rate"] < 1, "poverty rates must be shares"
        for field in ("net_gini", "market_gini", "net_gini_including_health_benefits"):
            assert 0 < row[field] < 1, f"{field} must lie between 0 and 1"
    # The text says each rises; the printed values must show it.
    for key in ("pov", "gini", "hgini"):
        shown = [float(v[f"{key}{p}"]) for p in ((0, 10, 50) if key == "pov" else (0, 10, 100))]
        assert shown == sorted(set(shown)), f"{key} must rise in print"

    def rise(field, p):
        return s[p][field] - s[0][field]

    put("mgrise10", rise("market_gini", 10), 1, 3)
    put("ngrise10", rise("net_gini", 10), 1, 3)
    assert rise("net_gini", 10) < rise("market_gini", 10)
    put("mgrise100", rise("market_gini", 100), 1, 2)
    put("ngrise100", rise("net_gini", 100), 1, 2)
    assert v["mgrise100"] == v["ngrise100"], "market and net Ginis must both rise the same, rounded"
    put("hgrise100", rise("net_gini_including_health_benefits", 100), 1, 2)
    assert rise("net_gini_including_health_benefits", 100) < rise("net_gini", 100)
    return v


def amount(value, digits=1):
    # Don't print a minus sign on amounts that round to zero.
    return f"{value:z,.{digits}f}".replace("-", "−")


ROUNDING = "Components may not sum to totals because of rounding."


def table(name, caption, headings, rows, note=ROUNDING):
    def pipe(cells):
        return "| " + " | ".join(cells) + " |"

    # Pandoc uses the delimiter widths to wrap long pipe tables in print.
    widths = {
        "national": [43, 11, 11, 11],
        "states": [17, 11, 10, 11, 11, 10, 8],
        "esi": [43, 11, 11, 11],
        "appendix": [6, 10, 10, 10, 8, 7, 7, 6, 8],
        "bridge": [52, 11, 11],
        "allstates": [20, 9, 14, 14, 9],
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
        note,
        "",
    ])


def bold_total(cells):
    cells = [f"**{cell}**" for cell in cells]
    cells[0] = r"`\midrule`{=latex}" + cells[0]
    return cells


def national_table(scenarios, lines, payroll):
    shifts = (10, 50, 100)
    columns = []
    for p in shifts:
        row, n = scenarios[p], payroll[p]["national"]
        employer_state = n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT]
        effects = {
            "Federal payroll taxes": payroll_federal(row, employer_state),
            "State payroll taxes": row[WORKER_STATE] + employer_state,
            "Federal income tax before refundable credits": fed_income_tax(row),
            "State income and use taxes before refundable credits": row[TAX],
            "Local income and occupation taxes": (
                row["local_income_tax_before_refundable_credits_change_b"]
                + row["local_occupational_tax_change_b"]
            ),
            "Refundable credits other than the premium tax credit": -row["refundable_credits_change_b"],
            "Benefits including TANF": -row["benefits_change_b"],
            "Health coverage, federal": -row["federal_health_change_b"],
            "Health coverage, state": -row[STATE_HEALTH],
        }
        split = by_government(row, lines[p], n)
        assert abs(sum(effects.values()) - row[TOTAL]) <= 1e-3, f"components at {p}%"
        columns.append({**effects, "Net revenue, all governments": row[TOTAL],
                        **{f"{k}{' governments' if k == 'Local' else ''}": x for k, x in split.items()}})
    rows = []
    for label in columns[0]:
        cells = [label, *(amount(col[label]) for col in columns)]
        rows.append(bold_total(cells) if label.startswith("Net revenue") else cells)
    return table(
        "national",
        "Net revenue change by component and by the government that levies each tax, 2026 "
        "($ billion; positive means more revenue)",
        ["Component", *(f"{p}%" for p in shifts)], rows,
    )


def payroll_federal(row, employer_state):
    return payroll_taxes(row) - row[WORKER_STATE] - employer_state


def states_table(ten, payroll_states):
    nets = levy_nets(ten, payroll_states)
    ordered = sorted(nets, key=nets.get)
    rows = []
    for code in list(reversed(ordered[-5:])) + ordered[:5]:
        state = ten["state_deltas"][code]
        effects = [
            state[TAX], state_payroll(payroll_states[code]), -state[CREDITS],
            -state_benefits(state), -state[STATE_HEALTH],
        ]
        assert abs(sum(effects) - nets[code]) <= 1e-3, f"state components in {code}"
        rows.append([STATE_NAMES[code], *(amount(x, 2) for x in effects + [nets[code]])])
    return table(
        "states",
        "States with the largest gains and losses at a 10% shift, 2026 "
        "($ billion; positive means more revenue)",
        ["State", "Income and use tax", "Payroll taxes", "Refundable credits",
         "Benefits and TANF", "Health coverage", "Net"], rows,
    )


def all_states_table(scenarios, full, payroll):
    """Every state's net change, so no reader depends on the map's colors."""
    ten, hundred = scenarios[10], scenarios[100]
    pay10, pay100 = payroll[10]["states"], payroll[100]["states"]
    net10, net100 = levy_nets(ten, pay10), levy_nets(hundred, pay100)
    high10 = levy_nets(full[10], pay10)
    rows = []
    for code in sorted(STATE_NAMES, key=STATE_NAMES.get):
        before = net10[code] + ten["state_deltas"][code][STATE_HEALTH]
        rows.append([STATE_NAMES[code], *(amount(1000 * x, 0) for x in (
            net10[code], before, high10[code], net100[code]))])
    return table(
        "allstates",
        "Each state's net revenue change, counting the payroll taxes it levies, "
        "2026 ($ million; positive means more revenue). The multiplier column "
        "prices Medicaid enrollees with employer coverage at 1.0 instead of 0.22.",
        ["State", "10%", "10%, before health coverage", "10%, multiplier 1.0", "100%"],
        rows,
        # The note sits in the caption, so the table ends on its last row and
        # leaves no page of its own in print.
        note="",
    )


def esi_table(summary, scenarios, lines, payroll):
    series = {row["field"]: row["values"] for row in summary["table"]}
    ten, n = scenarios[10], payroll[10]["national"]
    states = by_government(ten, lines[10], n)["States"]
    moved = [x - series[STATE_HEALTH][0] for x in series[STATE_HEALTH]]
    ca_pay = state_payroll(payroll[10]["states"]["CA"])
    rows = [
        ("All governments, net", series[TOTAL]),
        ("All governments, net before health coverage",
         series["total_rev_change_excluding_health_b"]),
        ("Health coverage spending, federal", series["federal_health_change_b"]),
        ("Health coverage spending, states", series[STATE_HEALTH]),
        ("States, net", [states - m for m in moved]),
        ("California, net", [x + ca_pay for x in series[f"state_deltas.CA.{NET}"]]),
    ]
    assert all(abs(h - (f + st)) <= 1e-6 for h, f, st in zip(
        series[HEALTH], series["federal_health_change_b"], series[STATE_HEALTH]))
    return table(
        "esi",
        "Results at a 10% shift by the Medicaid multiplier for enrollees with "
        "employer coverage, 2026 ($ billion)",
        ["Line", *(f"{m:.2f}" for m in summary["multipliers"])],
        [[label, *map(amount, values)] for label, values in rows],
        note="Net lines show revenue changes; spending lines show increases. " + ROUNDING,
    )


def appendix_table(scenarios, lines, payroll):
    rows = []
    for p in SHIFTS:
        row = scenarios[p]
        g = by_government(row, lines[p], payroll[p]["national"])
        rows.append([
            f"{p}%", amount(row[TOTAL]), amount(row["total_rev_change_excluding_health_b"]),
            amount(g["Federal"]), amount(g["States"]), amount(g["Local"]),
            amount(row[HEALTH]), f"{row['net_gini']:.3f}", f"{100 * row['spm_poverty_rate']:.1f}%",
        ])
    return table(
        "appendix",
        "National results by shift, 2026. Shift is the percent of labor income moved. The next five "
        "columns are net revenue changes in $ billion, positive meaning more revenue; Health is the "
        "increase in health coverage spending in $ billion; the net income Gini coefficient has no "
        "unit; and SPM poverty is the percent of people in poverty",
        ["Shift", "All govts.", "Before health", "Federal", "States", "Local", "Health",
         "Net Gini", "SPM poverty"], rows,
    )


def bridge_table(scenarios, lines, payroll):
    rows = []
    shifts = (10, 100)
    cols = []
    for p in shifts:
        row, line, n = scenarios[p], lines[p], payroll[p]["national"]
        g = by_government(row, line, n)
        employer_state = n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT]
        col = {
            "Federal line on the interactive page": line[FEDERAL],
            "Move out employers' state payroll taxes and the MCTMT": -employer_state,
            "Move in the Additional Medicare Tax": n[ADDITIONAL_MEDICARE],
            "Federal, by levying government": g["Federal"],
            "States' line on the interactive page": line[STATES],
            "Move in workers' state payroll taxes": n[WORKER_STATE],
            "Move in employers' state payroll taxes and the MCTMT": employer_state,
            "States, by levying government": g["States"],
            "Outside both lines on the interactive page": outside_net(line),
            "Move out the Additional Medicare Tax and workers' state payroll taxes":
                -(n[ADDITIONAL_MEDICARE] + n[WORKER_STATE]),
            "Local, by levying government": g["Local"],
        }
        assert abs(sum(list(col.values())[:3]) - g["Federal"]) <= 1e-6
        assert abs(col["States' line on the interactive page"] + n[WORKER_STATE] + employer_state - g["States"]) <= 1e-6
        assert abs(outside_net(line) - n[ADDITIONAL_MEDICARE] - n[WORKER_STATE] - g["Local"]) <= 1e-3
        cols.append(col)
    for label in cols[0]:
        cells = [label, *(amount(col[label]) for col in cols)]
        rows.append([f"**{c}**" for c in cells] if "by levying" in label else cells)
    return table(
        "bridge",
        "From the interactive page's budget lines to the levying government, counting health "
        "coverage, 2026 ($ billion)",
        ["Line", *(f"{p}%" for p in shifts)], rows,
        note="Each move adds its amount to the line above it. " + ROUNDING,
    )


def emit(output=PAPER):
    published = load(DATA / "shiftSweepData.json")
    scenarios = by_shift(published["scenarios"])
    lines = by_shift(load(DATA / "revenueLines.json")["lines"])
    summary = load(ESI / "summary.json")
    runs = [load(ESI / f"sweep_10pct_esi_{m}.json") for m in ("0.22", "0.50", "1.00")]
    assert summary == esi.summarize(published, runs), "summary.json must match its three runs"
    assert not esi.check_control(published, runs[0])
    assert not esi.check_full_sweep(published, load(ESI / "sweep_full_esi_1.00.json"), runs[2])
    full = by_shift(load(ESI / "sweep_full_esi_1.00.json")["scenarios"])
    midpoint = by_shift(load(ESI / "sweep_10pct_esi_0.50.json")["scenarios"])[10]
    payroll = by_shift(load(PAYROLL)["scenarios"])
    assert sorted(scenarios) == sorted(lines) == sorted(full) == sorted(payroll) == list(SHIFTS)
    values = prose_values(
        published["metadata"], scenarios, lines, summary, full, midpoint, payroll
    )
    tables = {
        "national": national_table(scenarios, lines, payroll),
        "states": states_table(scenarios[10], payroll[10]["states"]),
        "esi": esi_table(summary, scenarios, lines, payroll),
        "appendix": appendix_table(scenarios, lines, payroll),
        "bridge": bridge_table(scenarios, lines, payroll),
        "allstates": all_states_table(scenarios, full, payroll),
    }

    # The /paper page's summary quotes the paper's own split, not the
    # interactive page's lines.
    ten, n10 = scenarios[10], payroll[10]["national"]
    split = by_government(ten, lines[10], n10)
    headline = {
        "year": published["metadata"].get("year", published.get("year")),
        "shift_pct": 10,
        "total_b": round(ten[TOTAL], 6),
        "federal_b": round(split["Federal"], 6),
        "states_b": round(split["States"], 6),
        "california_b": round(levy_nets(ten, payroll[10]["states"])["CA"], 6),
    }

    # JSON double-quoted strings are valid YAML and preserve trailing zeros.
    yaml = "v:\n" + "".join(f"  {k}: {json.dumps(values[k])}\n" for k in sorted(values))
    generated = output / "_generated"
    generated.mkdir(parents=True, exist_ok=True)
    (output / "_values.yml").write_text(yaml, encoding="utf-8")
    for name, markdown in tables.items():
        (generated / f"table_{name}.md").write_text(markdown, encoding="utf-8")
    (generated / "headline.json").write_text(json.dumps(headline, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    emit()
