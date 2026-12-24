"""Generate the income-shift manuscript's metadata and tables from saved results.

The manuscript states claims in words around the numbers this script fills in.
The script checks each one against the saved results, lists every claim that
fails with its line and sentence, and writes nothing if any does. Sentences the
saved results can't settle go to ``_generated/unsettled.json`` and the build
goes on.
"""

import json
import math
import re
import sys
from contextlib import contextmanager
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
REQUIREMENTS = ROOT / "analysis/requirements-shift-sweep.txt"
SHIFTS = range(0, 101, 10)
MOVED = SHIFTS[1:]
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
#: a published sweep runs on, by SHA-256, and the policyengine-us it pairs the
#: build with. The sweep can run a later policyengine whose bundle certifies a
#: newer build, so the paper names this release, not the one it ran. A build
#: without an entry still runs: the paper then prints its SHA-256 and says only
#: what the sweep's own bundle records.
CERTIFIED_BY = {
    # populace-us-2024-spm-20260915
    "6496cc4393d4d3c6574f76eca231de5898c803b9067645591fd5c4d3e65aee84": {
        "policyengine": "6.25.0", "policyengine-us": "2.2.2",
    },
}
#: Releases whose bundle certifies a newer build than those above.
CERTIFIES_NEWER_BUILD = {"6.28.5": "populace-us-2024-3b3de63"}

#: Texas's regular matching rate through 30 September 2026 and from 1 October
#: 2026 (fiscal year 2027).
TEXAS_FMAP = (0.5983, 0.5854)

#: Facts the text states that no saved result holds: a name, the value the text
#: needs, words from its sentence, and what the name means. A sweep that saves
#: the name under ``metadata.paper_facts`` settles its sentence.
PAPER_FACTS = (
    ("marketplace_response_inputs", False, "our data lack the inputs that requires",
     "whether the data carry the inputs for Marketplace enrollment to respond to price"),
    ("estates", False, "our data record no estates",
     "whether the data hold any estate for the estate tax"),
    ("home_long_term_care", False, "Our data don't identify long-term care that enrollees receive at home",
     "whether the data identify long-term care received at home"),
    ("niit_rate", 0.038, "3.8% of the lesser of net investment income",
     "the net investment income tax rate the model applies in 2026"),
    ("ca_ui_wage_base", 7000, "$7,000 in California",
     "California's unemployment insurance wage base in the model in 2026"),
    ("ca_top_bracket_rate", 0.123, "13.3% where its 12.3% bracket",
     "California's top income tax bracket rate in the model in 2026"),
    ("ca_behavioral_health_tax_rate", 0.01, "the 1% Behavioral Health Services Tax",
     "California's Behavioral Health Services Tax rate in the model in 2026"),
    ("ca_behavioral_health_tax_threshold", 1_000_000, "on taxable income above $1 million",
     "the income above which that tax applies in the model in 2026"),
    ("tx_fmap_fy2026", TEXAS_FMAP[0], "falls from 59.83% to 58.54%",
     "Texas's regular matching rate in the model for fiscal year 2026"),
    ("tx_fmap_fy2027", TEXAS_FMAP[1], "falls from 59.83% to 58.54%",
     "Texas's regular matching rate in the model for fiscal year 2027"),
)

#: The policyengine-us version whose behavior the text describes, and the
#: sentences to reread before changing it.
DESCRIBED_MODEL = "2.238.11"
MODEL_SENTENCES = (
    "PolicyEngine-US doesn't model corporate income taxes",
    "PolicyEngine-US prices each Medicaid enrollee",
    "by the matching shares the model assigns",
    "The model leaves out the MCTMT on self-employment earnings",
    "at 22% of what Medicaid would otherwise pay for them",
    "The model counts all of a filer's rental income in net investment income",
    "It applies Washington's capital gains excise to long-term gains in aggregate",
    "It sizes each worker's employer for the MCTMT",
    "Its Pennsylvania use tax includes",
    "it charges to states some benefits that cities and utility customers fund",
    "The model matches children in Medicaid-expansion CHIP at the regular Medicaid rate",
    "It charges Connecticut the full cost of Covered Connecticut",
)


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
    assert sorted(payroll_rows) == list(SHIFTS), "the payroll run must hold every shift"
    problems = []
    for p in SHIFTS:
        n, row, line = payroll_rows[p]["national"], scenarios[p], lines[p]
        problems += [
            f"{key} differs from the sweep at {p}%"
            for key in (WORKER_STATE, ADDITIONAL_MEDICARE)
            if not abs(n[key] - line[key]) <= 1e-4
        ]
        # Employer payroll tax less employer Social Security and Medicare,
        # which equal the employee taxes at the same rates on the same wages.
        employer_other = (
            row["employer_payroll_change_b"]
            - row["employee_ss_tax_change_b"] - row["employee_medicare_tax_change_b"]
        )
        if not abs(employer_other - (n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT] + n[FUTA])) <= 1e-4:
            problems.append(f"employer state, MCTMT and FUTA don't match the sweep at {p}%")
        states = payroll_rows[p]["states"]
        if states.keys() != STATE_NAMES.keys():
            problems.append(f"the payroll run lacks a state at {p}%")
        problems += [
            f"{key} by state doesn't add to the nation at {p}%"
            for key in (WORKER_STATE, EMPLOYER_STATE, EMPLOYER_MCTMT)
            if not abs(sum(state[key] for state in states.values()) - n[key]) <= 1e-6
        ]
    assert not problems, "; ".join(problems)


def levy_split(row, line, n, health=True):
    """Net revenue change charged to the government that levies each tax."""
    moved_in = n[WORKER_STATE] + n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT]
    if health:
        federal, states = line[FEDERAL], line[STATES]
    else:
        federal = line["federal_not_counting_health_change_b"]
        states = line["states_not_counting_health_change_b"]
    return {
        "Federal": federal - n[EMPLOYER_STATE] - n[EMPLOYER_MCTMT] + n[ADDITIONAL_MEDICARE],
        "States": states + moved_in,
        "Local": (
            row["local_income_tax_before_refundable_credits_change_b"]
            + row["local_occupational_tax_change_b"] - row["local_transfers_change_b"]
        ),
    }


def by_government(row, line, n, health=True):
    """``levy_split``, which must add to all governments' total."""
    split = levy_split(row, line, n, health)
    total = row[TOTAL] if health else row["total_rev_change_excluding_health_b"]
    assert abs(row["flat_tax_change_b"]) <= 1e-9, "the flat tax belongs to no government here"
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


class ClaimsError(AssertionError):
    """The saved results contradict the paper, or each other."""


#: Sentences end at a period, question mark or exclamation point and a space,
#: unless the period ends an initial, as in "N.Y. Tax Law".
SENTENCE_END = re.compile(r"(?<!\b[A-Z]\.)(?<=[.!?])\s+(?=[A-Z@!\[$])")
META = re.compile(r"{{<\s*meta\s+v\.([\w-]+)\s*>}}")


class Claims:
    """Collect every claim the saved results break, each with its sentence.

    A check names the words it guards, and a value names itself, so both can
    be traced to a line of the manuscript. A check whose words have left the
    manuscript fails too: it guards nothing and should go.
    """

    def __init__(self, text=None):
        text = (PAPER / "index.qmd").read_text(encoding="utf-8") if text is None else text
        self.sentences = [
            (number, sentence)
            for number, line in enumerate(text.splitlines(), 1)
            for sentence in SENTENCE_END.split(line)
        ]
        self.used = {}
        for place in self.sentences:
            for key in META.findall(place[1]):
                self.used.setdefault(key, []).append(place)
        self.values = {}
        self.failures = []  # (reason, places)
        self.flags = []

    def fail(self, reason, places=()):
        self.failures.append((reason, list(places)))

    def find(self, phrases):
        """The sentences that hold each phrase."""
        places = []
        for phrase in (phrases,) if isinstance(phrases, str) else phrases:
            found = [place for place in self.sentences if phrase in place[1]]
            if not found:
                self.fail(f"the paper no longer says {phrase!r}, so drop or reword its check")
            places += [place for place in found if place not in places]
        return places

    def check(self, holds, phrases, reason):
        """Fail, quoting the sentences that say ``phrases``, unless ``holds``."""
        places = self.find(phrases)
        if not holds:
            self.fail(reason, places)

    def check_at(self, shifts, holds, phrases, reason):
        """``check`` at several shifts; ``reason`` takes the failing ones as {at}."""
        failing = [p for p in shifts if not holds(p)]
        self.check(not failing, phrases, reason.format(at=", ".join(f"{p}%" for p in failing)))

    def put(self, key, value, sign=None, digits=0):
        """Emit a value. The text gives a signed amount its direction, so the
        amount must have that sign and must not print as zero."""
        if sign is not None:
            printed = f"{abs(value):,.{digits}f}"
            if not (math.isfinite(value) and sign * value > 0):
                self.fail(f"{key}: wrong sign for {value}", self.used.get(key, ()))
            elif float(printed.replace(",", "")) == 0:
                self.fail(f"{key}: prints as zero", self.used.get(key, ()))
            value = printed
        elif value in ("nan", "inf", "-inf"):
            self.fail(f"{key}: not a number", self.used.get(key, ()))
        self.values[key] = value
        if key not in self.used:
            self.fail(f"{key}: no sentence uses this value, so drop it")

    def flag(self, phrase, needs, why):
        """Record a sentence the saved results can't settle. The build goes on."""
        if self.find(phrase):
            self.flags.append({"phrase": phrase, "needs": needs, "why": why})

    @contextmanager
    def section(self, name):
        """Report an error that stops a group of checks, and go on to the next."""
        try:
            yield
        except Exception as error:  # noqa: BLE001
            self.fail(f"couldn't finish checking {name}: {type(error).__name__}: {error}")

    def quote(self, places):
        """Each sentence with its line and, where they exist, its values."""
        return [
            f'    line {number}: "'
            + META.sub(lambda m: str(self.values.get(m[1], m[0])), sentence).strip()
            + '"'
            for number, sentence in places
        ]

    def finish(self):
        """Raise one error that lists every failure, in the paper's order."""
        for key, places in self.used.items():
            if key not in self.values:
                self.fail(f"{key}: the paper uses this value, but the script didn't compute it", places)
        if not self.failures:
            return
        ordered = sorted(self.failures, key=lambda f: f[1][0][0] if f[1] else math.inf)
        lines = [f"{len(ordered)} problem(s) in income-shift-paper/index.qmd or its saved results:"]
        for reason, places in ordered:
            lines += [f"- {reason}", *self.quote(places)]
        raise ClaimsError("\n".join(lines))

    def describe_flags(self):
        lines = [f"{len(self.flags)} sentence(s) the saved results can't settle:"]
        for flag in self.flags:
            lines += [f"- needs {flag['needs']}: {flag['why']}", *self.quote(self.find(flag["phrase"]))]
        return "\n".join(lines)


class Results:
    """The saved runs the paper reports, keyed by shift."""

    def __init__(self, metadata, scenarios, lines, summary, full, midpoint, payroll):
        self.metadata, self.summary = metadata, summary
        self.s, self.lines, self.full, self.pay = scenarios, lines, full, payroll
        self.midpoint = midpoint

    def split(self, p, health=True):
        return levy_split(self.s[p], self.lines[p], self.pay[p]["national"], health)

    def nets(self, p, rows=None):
        return levy_nets((rows or self.s)[p], self.pay[p]["states"])


def claim_national(c, d):
    """National totals and their path."""
    s, full = d.s, d.full
    c.check_at(
        MOVED, lambda p: full[p][TOTAL] < full[p - 10][TOTAL],
        "the loss grows at every step through 100%", "1.00 loss must grow at {at}",
    )
    c.check_at(
        MOVED, lambda p: d.split(p)["Federal"] <= 0.9 * s[p][TOTAL] < 0,
        "the all-governments and federal lines fall almost together",
        "the federal government must bear at least 90% of the loss at {at}",
    )
    for p in (10, 50, 100):
        c.put(f"tot{p}", s[p][TOTAL], -1)
    peak = min(s, key=lambda p: s[p][TOTAL])
    c.put("totpeak", s[peak][TOTAL], -1)
    c.put("totpeak_shift", str(peak))
    c.check(peak == 90, "instead of peaking at 90%", f"the loss must peak at 90%, not {peak}%")
    steps = {p: s[p][TOTAL] - s[p - 10][TOTAL] for p in MOVED}
    c.check_at(
        MOVED[:-1], lambda p: steps[p] < 0, "until the last one raises net revenue",
        "every tenth before the last must cost money: {at} doesn't",
    )
    c.check_at(
        MOVED[1:], lambda p: steps[p] > steps[10],
        "The first tenth of labor income costs the most",
        "the first tenth must cost the most, but the tenth ending at {at} costs as much",
    )
    middle = [steps[p] for p in range(20, 61, 10)]
    c.check_at(
        range(70, 101, 10), lambda p: steps[p] > max(middle),
        "the tenths after that cost less", "the cost must ease after 60%, not at {at}",
    )
    c.put("step_hi", min(middle), -1)
    c.put("step_lo", max(middle), -1)
    c.put("step100", steps[100], 1, 1)
    c.put("totx10", s[10]["total_rev_change_excluding_health_b"], -1)


def claim_governments(c, d):
    """The split by the government that levies each tax."""
    s, pay = d.s, d.pay
    for p in (10, 100):
        g = d.split(p)
        c.put(f"fed{p}", g["Federal"], -1)
        c.put(f"st{p}", g["States"], -1, 1)
        c.put(f"loc{p}", g["Local"], 1, 1)
        c.put(f"fedshare{p}", f"{100 * g['Federal'] / s[p][TOTAL]:.0f}")
    # The description of the figure rounds these. It gives the federal line the
    # total's number, so that line only has to lie within a tenth of it.
    g = d.split(100)
    c.check(
        round(s[100][TOTAL], -2) == -1100 and abs(g["Federal"] + 1100) <= 110,
        "to about minus 1.1 trillion dollars",
        "the all-governments total at a full shift must round to -$1.1 trillion and the federal one lie "
        f"within a tenth of that: {s[100][TOTAL]:,.0f} and {g['Federal']:,.0f} ($ billion)",
    )
    c.check(
        round(g["States"], -1) == -80, "reach about minus 80 billion dollars",
        f"the states' full-shift loss must round to $80 billion, not {g['States']:,.1f}",
    )
    before = {p: d.split(p, health=False)["States"] for p in MOVED}
    c.put("stx10", before[10], -1, 1)
    c.put("stx100", before[100], 1, 1)
    c.check(
        0 < -before[10] < s[10][STATE_HEALTH],
        "share of the added health coverage makes up most of the loss",
        "health must be most of the states' loss",
    )
    turn = min((p for p in MOVED if before[p] > 0), default=None)
    c.put("stx_turn", str(turn))
    c.check(
        turn is not None and all((before[p] > 0) == (p >= turn) for p in MOVED),
        "their loss turns into a gain from a",
        "the states' change before health coverage must turn from loss to gain once",
    )
    c.check_at(
        MOVED, lambda p: d.split(p)["States"] < 0,
        ("They lose at every shift", "the states stay below zero at every shift"),
        "states must lose at every shift, including {at}",
    )
    c.check_at(
        MOVED, lambda p: d.split(p)["Local"] > 0, "local governments rise slightly above zero",
        "localities must gain at every shift, including {at}",
    )
    employers = {p: sum(pay[p]["national"][k] for k in (EMPLOYER_STATE, EMPLOYER_MCTMT)) for p in (10, 90, 100)}
    c.put("empstpay10", employers[10], -1, 1)
    c.put("empstpay100", employers[100], -1)
    last = employers[100] - employers[90]
    c.put("empst_last", last, -1)
    c.check(
        -last > 10 * -pay[10]["national"][EMPLOYER_STATE],
        "barely moves these taxes until wages fall below those bases",
        "state UI must collapse in the last tenth",
    )


def claim_composition(c, d):
    """The components of the 10% change."""
    ten, n = d.s[10], d.pay[10]["national"]
    employer_state = n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT]
    fica = ten["employer_payroll_change_b"] - employer_state - n[FUTA]
    transfers = ten["refundable_credits_change_b"] + ten["benefits_change_b"] + ten[HEALTH]
    taxes = ten["household_tax_change_b"] + ten["employer_payroll_change_b"]
    if not abs(transfers - (taxes - ten[TOTAL])) <= 1e-6:
        c.fail("saved results: taxes less transfers must equal the 10% total")
    c.put("pay10", payroll_taxes(ten), -1)
    c.put("emppay10", ten["employer_payroll_change_b"], -1)
    c.put("empfica10", fica, -1)
    c.put("transfers10", transfers, 1)
    # Dependents' own federal income tax is federal income tax too.
    c.put("fit10", fed_income_tax(ten), 1)
    gains, ordinary = ten["fed_capital_gains_tax_change_b"], ten["fed_main_rates_change_b"]
    c.put("cgt10", gains, 1)
    c.put("ord10", ordinary, -1)
    c.check(
        -ordinary < gains < -1.1 * ordinary, "slightly more than the",
        "preferential-rate gains must slightly exceed ordinary-rate losses, by under a tenth",
    )
    c.put("niit10", ten["fed_niit_change_b"], 1)
    c.put("ben10", ten["benefits_change_b"], 1, 1)
    c.put("snap10", ten["snap_change_b"], 1, 1)
    c.put("ref10", ten["refundable_credits_change_b"], 1, 1)
    c.put("eitc10", ten["eitc_change_b"], 1, 1)
    # "X billion of it": each is a part of its group's rise. The text ranks
    # neither against the group's other components, which can offset.
    c.check(
        0 < ten["snap_change_b"] < ten["benefits_change_b"],
        "billion of it in the Supplemental Nutrition Assistance Program",
        "SNAP must be part of the benefits rise",
    )
    c.check(
        0 < ten["eitc_change_b"] < ten["refundable_credits_change_b"],
        "billion of it in the earned income tax credit",
        "the EITC must be part of the refundable credits rise",
    )
    c.put("sttax10", ten[TAX] - ten[CREDITS], 1, 1)

    hundred = d.s[100]
    c.put("eitc100", hundred["eitc_change_b"], -1)
    c.check(
        hundred["eitc_change_b"] < 0 and hundred["refundable_ctc_change_b"] < 0,
        "the credits that require earnings shrink",
        "the EITC and the refundable child tax credit must both fall at 100%: "
        f"{hundred['eitc_change_b']:+.1f} and {hundred['refundable_ctc_change_b']:+.1f} ($ billion)",
    )

    # The bars of the composition figure.
    largest = {
        "employers' federal payroll taxes": -(ten["employer_payroll_change_b"] - employer_state),
        "workers' federal payroll taxes": -(
            ten["employee_ss_tax_change_b"] + ten["employee_medicare_tax_change_b"]
        ),
    }
    spending = [ten[HEALTH], ten["benefits_change_b"], ten["refundable_credits_change_b"]]
    smaller = [
        -ten["self_employment_tax_change_b"], -ten[ADDITIONAL_MEDICARE], -ten[WORKER_STATE],
        -employer_state, 0,
    ]
    ranked = [min(largest.values()), *spending, max(smaller)]
    c.check(
        all(a > b for a, b in zip(ranked, ranked[1:])),
        "make the largest losses, followed by health coverage, benefits and refundable credits",
        "federal payroll taxes, health coverage, benefits and refundable credits must be the "
        "largest losses at 10%, in that order",
    )
    local = (
        ten["local_income_tax_before_refundable_credits_change_b"] + ten["local_occupational_tax_change_b"]
    )
    c.check(
        fed_income_tax(ten) > max(ten[TAX], local, 0), "The federal income tax makes the largest gain",
        "the federal income tax must make the largest gain at 10%",
    )
    others = [transfers, *spending, -fed_income_tax(ten), -ten[TAX], -local]
    c.check(
        -payroll_taxes(ten) > max(others), "which apply only to labor, drive the loss",
        "the payroll tax loss must exceed the rise in transfers and every other component",
    )

    # Who receives the loss.
    c.put("netinc10", ten["net_income_change_b"], 1)
    c.check(
        ten["household_tax_change_b"] < 0 < transfers,
        "because their taxes fall and their transfers rise",
        f"household taxes must fall at 10%, not change by {ten['household_tax_change_b']:+.1f} billion, "
        "and transfers must rise",
    )
    c.check_at(
        MOVED, lambda p: abs(d.s[p]["market_income_change_b"]) <= 1e-3,
        "their market income stays the same in aggregate",
        "aggregate market income must stay fixed at {at}",
    )
    rest = (
        -ten[TOTAL] - ten["net_income_change_b"]
        - (ten["health_value_change_b"] - ten["premium_tax_credit_change_b"])
    )
    share = -ten["employer_payroll_change_b"] / rest
    phrase = "Employers' payroll taxes account for most of the rest"
    c.check(
        rest > 0 and share > 0.5, phrase,
        f"employers' payroll taxes must be over half of the rest, not {100 * share:.0f}%",
    )
    if share > 0.95:
        c.flag(phrase, "new wording", (
            "employers' payroll taxes equal all of what household net income and health "
            "coverage leave, apart from how the model values coverage"
        ))


def claim_health(c, d):
    """Health coverage and the multiplier that prices it."""
    s, full, ten = d.s, d.full, d.s[10]
    c.put("hlth10", ten[HEALTH], 1)
    c.put("hval10", ten["health_value_change_b"], 1)
    c.put("fedh10", ten["federal_health_change_b"], 1, 1)
    c.put("sth10", ten[STATE_HEALTH], 1, 1)
    c.put("hlth100", s[100][HEALTH], 1)
    c.check_at(
        MOVED, lambda p: s[p][HEALTH] > s[p - 10][HEALTH], "Its spending rises at every shift",
        "health must rise at every shift, including {at}",
    )
    share = {p: 100 * s[p][HEALTH] / abs(s[p][TOTAL]) for p in (10, 100)}
    for p in share:
        c.put(f"hlthshare{p}", f"{share[p]:.0f}")
    c.check(
        18 <= share[10] <= 22, ("about a fifth of the total", "about a fifth of it"),
        f"health must be about a fifth (18% to 22%) of the loss, not {share[10]:.1f}%",
    )
    c.check(
        round(share[100]) > round(share[10]), "its share of the loss grows from",
        f"health's share must grow from 10% to 100%: {share[10]:.1f}% to {share[100]:.1f}%",
    )
    ptc = {p: s[p]["premium_tax_credit_change_b"] for p in MOVED}
    c.put("ptc10", ptc[10], 1, 1)
    c.put("ptc20", ptc[20], 1, 1)
    c.put("ptc100", ptc[100], -1, 1)
    c.check(
        ptc[20] > ptc[10] and all(ptc[p] < ptc[p - 10] for p in range(30, 101, 10)),
        "Premium tax credits move differently from the rest",
        "premium tax credits must rise through 20% and fall after it",
    )

    # The runs at other multipliers.
    multipliers = d.summary["multipliers"]
    if multipliers != [0.22, 0.5, 1.0] or d.summary["problems"]:
        c.fail("saved results: summary.json must hold sound runs at 0.22, 0.5 and 1.0")
    series = {row["field"]: row["values"] for row in d.summary["table"]}
    for m, run in zip(multipliers, ("sweep_10pct_esi_0.22", "sweep_10pct_esi_0.50", "sweep_10pct_esi_1.00")):
        raw = by_shift(load(ESI / f"{run}.json")["scenarios"])[10]
        for field, values in series.items():
            got = raw
            for part in field.split("."):
                got = got[part]
            if not abs(got - values[multipliers.index(m)]) <= 1e-9:
                c.fail(f"saved results: summary {field} at {m} must match its run")
    if not abs(series[TOTAL][0] - ten[TOTAL]) <= 1e-9:
        c.fail("saved results: the 0.22 run must match the published one")
    c.put("tot10m1", series[TOTAL][-1], -1)
    c.put("hlth10m1", series[HEALTH][-1], 1)
    c.put("esislope_tenth", linear_regression(multipliers, series[TOTAL]).slope / 10, -1, 1)
    # The manuscript supplies the dollar sign, as it does for the billion amounts.
    gap = d.summary["linearity_worst_gap"]
    c.put("esi_lin_gap", str(math.ceil(gap * 1e9)))
    c.check(
        gap <= esi.TOLERANCE, "dollar results match a straight line between the other two runs",
        f"the 0.50 run must sit within $1,000 of the straight line, not ${gap * 1e9:,.0f}",
    )
    c.check(
        series[HEALTH][-1] >= 1.25 * series[HEALTH][0], "One assumption drives much of this cost",
        "the multiplier must move health spending by at least a quarter: "
        f"{series[HEALTH][0]:.1f} to {series[HEALTH][-1]:.1f} ($ billion)",
    )
    untouched = series["total_rev_change_excluding_health_b"]
    c.check(
        max(untouched) - min(untouched) <= esi.TOLERANCE, "Only health coverage moves",
        "the loss before health coverage must stay the same in all three runs",
    )
    c.put("hlth100m1", full[100][HEALTH], 1)
    c.put("tot100m1", full[100][TOTAL], -1)
    c.check(
        full[100][HEALTH] > 2 * s[100][HEALTH], "more than doubles the increase in health coverage spending",
        "health must more than double at 100%",
    )
    widening = {p: s[p][TOTAL] - full[p][TOTAL] for p in SHIFTS}
    c.check_at(
        MOVED, lambda p: widening[p] > widening[p - 10] >= 0,
        "The national loss widens under 1.0, most at high shifts",
        "the gap between the two multipliers' losses must widen at every shift, including {at}",
    )


def claim_states(c, d):
    """Which states gain and lose, with the payroll taxes each levies."""
    s, full, pay, ten = d.s, d.full, d.pay, d.s[10]
    for label, rows in (("0.22", s), ("1.00", full)):
        def failing(p, code):
            state = rows[p]["state_deltas"][code]
            return not (
                abs(state[TAX]) <= 1e-6 and state_payroll(pay[p]["states"][code]) < 0
                and state[STATE_HEALTH] > 0
            )
        c.check_at(
            MOVED, lambda p: all(d.nets(p, rows)[code] < 0 for code in NO_INCOME_TAX),
            "The eight other states without a broad personal income tax lose at every shift",
            "the eight states without a broad income tax must lose at {at} " + f"({label})",
        )
        broken = sorted({code for p in MOVED for code in NO_INCOME_TAX if failing(p, code)})
        c.check_at(
            MOVED, lambda p: not any(failing(p, code) for code in NO_INCOME_TAX),
            "they collect nothing from it, while their payroll taxes fall and their health coverage costs rise",
            f"in {', '.join(broken)}, income tax must stay at zero, payroll taxes must fall and "
            "health costs must rise at {at} " + f"({label})",
        )
    ten_nets, final = d.nets(10), d.nets(100)
    gainers = sorted((code for code in ten_nets if ten_nets[code] > 0), key=ten_nets.get, reverse=True)
    c.check(
        gainers == ["CA", "MA", "WA", "DC", "MT", "CT"],
        ("The map shades California, Massachusetts, Washington, the District of Columbia, Montana and Connecticut as gains",
         "Six gain at a 10% shift: California", "five states and the District of Columbia gain",
         "five of them and the District of Columbia gain"),
        f"the states that gain at 10% must be CA, MA, WA, DC, MT and CT, not {', '.join(gainers)}",
    )
    losers = sum(x < 0 for x in ten_nets.values())
    c.check(
        losers == 45, ("Forty-five states lose", "Forty-five lose, while"),
        f"the text says forty-five states lose, not {losers}",
    )
    ordered = sorted(ten_nets, key=ten_nets.get)
    c.check(
        all(ten_nets[code] < 0 for code in ordered[:5]) and all(ten_nets[code] > 0 for code in ordered[-5:]),
        "lists the largest gains and losses at a 10% shift",
        "the table's five largest gains must be gains and its five largest losses losses",
    )
    c.check(
        ordered[:3] == ["IL", "PA", "TX"],
        ("with the largest losses in Illinois, Pennsylvania and Texas",
         "Illinois, Pennsylvania and Texas lose the most at 10%"),
        f"IL, PA and TX must lose the most, in that order, not {', '.join(ordered[:3])}",
    )
    others = sum(ten_nets[code] for code in gainers if code != "CA")
    c.put("others10", others, 1, 2)
    c.check(
        ten_nets["CA"] > others, "California's gain exceeds the other five's combined",
        "California must gain more than the other gainers together",
    )
    for code in ("CA", "MA", "WA", "DC", "MT", "CT"):
        c.put(f"{code.lower()}10", ten_nets[code], 1, 2 if code != "CA" else 1)
    for code in ("IL", "TX", "PA", "NY"):
        c.put(f"{code.lower()}10", ten_nets[code], -1, 2)
    for code in ("IL", "PA"):
        c.put(f"{code.lower()}_tax10", ten["state_deltas"][code][TAX], -1, 2)
    turned = sorted(
        code for code, net in ten_nets.items() if net < 0 < net + ten["state_deltas"][code][STATE_HEALTH]
    )
    if turned:
        c.flag("Two forces separate the states", "new wording", (
            f"health coverage alone turns a gain into a loss in {', '.join(turned)}, so it separates "
            "the states too"
        ))

    # Hawaii's and New York's worker contributions for disability and paid
    # family leave go mostly to private insurers, though the model counts them
    # as state payroll taxes.
    for p in (10, 100):
        insured = sum(pay[p]["states"][code][WORKER_STATE] for code in ("HI", "NY"))
        c.put(f"privins{p}", insured, -1, 2 if p == 10 else 1)

    # A full shift.
    c.put("ngain100_states", str(sum(x > 0 for code, x in final.items() if code != "DC")))
    c.check(
        final["DC"] > 0, "states and the District of Columbia gain in all",
        "the District of Columbia must gain at 100%",
    )
    c.check(
        min(final, key=final.get) == "TX", "more than any other state at a full shift",
        "Texas must lose the most at 100%",
    )
    c.put("tx100", final["TX"], -1, 1)
    c.put("ny100", final["NY"], 1, 1)
    c.check(
        sorted(final, key=final.get)[-2:] == ["NY", "CA"], "second only to California",
        "New York must gain second most at 100%",
    )

    # New York.
    ny, ny_pay = ten["state_deltas"]["NY"], pay[10]["states"]["NY"]
    c.put("ny_pay10", state_payroll(ny_pay), -1, 2)
    c.put("ny_tax10", ny[TAX], 1, 2)
    c.put("ny10_mta", ten_nets["NY"] - ny_pay[EMPLOYER_MCTMT], 1, 2)
    spending = ny[STATE_HEALTH] + ny[CREDITS] + state_benefits(ny)
    c.check(
        spending > 0, "and its spending rises",
        f"New York's health, credit and benefit spending must rise at 10%, not change by {spending:+.2f} billion",
    )

    # Washington's state tax is its capital gains excise.
    c.put("wa_tax10", ten["state_deltas"]["WA"][TAX], 1, 2)
    c.check(
        0 < ten_nets["WA"] < ten["state_deltas"]["WA"][TAX],
        "Washington would lose rather than gain if those rules cut that by more than",
        "Washington's net gain must be positive and smaller than its excise gain",
    )


def texas_rate_drop(metadata, tx):
    """What a fall in Texas's matching rate would cost it in a quarter, $ million.

    An illustration, not a bound: a quarter of its added Medicaid, CHIP and
    Medicare Savings Programs spending, less coverage no government pays for,
    at the drop from fiscal year 2026 to 2027. Those programs' split holds
    gross shares, so it would also count coverage Texas paid for alone
    (policyengine-us 2.238.11 gives it no state-funded immigrant coverage) and
    the small Qualifying Individual program, which the federal government pays
    in full. Extra Help and premium tax credits sit outside it.
    """
    if "federal_health_split_change_b" in tx:
        health = (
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
        health = tx["health_change_b"] - tx["premium_tax_credit_change_b"]
    return 1000 * health * (TEXAS_FMAP[0] - TEXAS_FMAP[1]) / 4


def claim_california(c, d):
    """California's lines, its lead and its path."""
    s, full, ten = d.s, d.full, d.s[10]
    ca, ca_pay = ten["state_deltas"]["CA"], d.pay[10]["states"]["CA"]
    gain = {"0.22": {p: d.nets(p) for p in MOVED}, "1.00": {p: d.nets(p, full) for p in MOVED}}
    middle = levy_nets(d.midpoint, d.pay[10]["states"])
    grows = "California's gain stays above zero under both multipliers and grows with the shift"
    for label, rows in (*gain.items(), ("0.50", {10: middle})):
        c.check_at(
            rows, lambda p: rows[p]["CA"] > 0,
            (grows, "California gains at every shift and", "California still gains at every shift under 1.0",
             "and the net line stays above zero at every shift"),
            "California must gain at {at} " + f"({label})",
        )
    c.check_at(
        MOVED, lambda p: max(gain["0.22"][p], key=gain["0.22"][p].get) == "CA",
        ("and California gains the most", "gains more than any other state", "led by California", "California the most"),
        "California must gain the most at {at} at 0.22",
    )
    leaders = {p: max(gain["1.00"][p], key=gain["1.00"][p].get) for p in MOVED}
    c.check(
        leaders == {p: "NY" if p == 20 else "CA" for p in MOVED},
        "under 1.0 New York gains more than California at a 20% shift",
        "at 1.0 New York must lead at 20% and California at every other shift; "
        + ", ".join(f"{code} leads at {p}%" for p, code in leaders.items()
                    if code != ("NY" if p == 20 else "CA")),
    )
    c.check_at(
        MOVED[1:], lambda p: all(rows[p]["CA"] > rows[p - 10]["CA"] for rows in gain.values()), grows,
        "California's gain must grow at every shift, including {at}",
    )
    c.check_at(
        MOVED[1:], lambda p: gain["0.22"][p]["CA"] / p > gain["0.22"][p - 10]["CA"] / (p - 10),
        "California's gain grows faster than the shift",
        "California's gain must grow faster than the shift, including at {at}",
    )
    c.put("ca10", gain["0.22"][10]["CA"], 1, 1)
    c.put("ca10m05", middle["CA"], 1, 1)
    c.put("ca10m1", gain["1.00"][10]["CA"], 1, 2)
    c.put("ca100", gain["0.22"][100]["CA"], 1, 1)
    c.put("ca100m1", gain["1.00"][100]["CA"], 1, 1)
    tested = [gain["0.22"][10], middle, gain["1.00"][10]]
    falls = [nets["CA"] for nets in tested]
    c.check(
        falls[0] > falls[1] > falls[2] > 0 and float(c.values["ca10"]) > float(c.values["ca10m1"]),
        "and cuts California's gain to",
        "a higher multiplier must cut California's 10% gain: "
        + ", ".join(f"{x:.2f}" for x in falls) + " at 0.22, 0.50 and 1.0",
    )
    margins = [nets["CA"] - max(x for code, x in nets.items() if code != "CA") for nets in tested]
    c.check(
        margins[0] > margins[1] > margins[2], "A higher multiplier narrows its margin",
        "California's 10% lead over the next state must narrow as the multiplier rises",
    )
    c.check(
        gain["1.00"][10]["CA"] <= 0.05 * gain["1.00"][100]["CA"],
        "though it sits close to zero at a 10% shift under 1.0",
        "California's 10% gain at 1.0 must be under a twentieth of its full-shift gain to look close to zero",
    )

    c.put("ca_tax10", ca[TAX], 1, 1)
    c.put("ca_sdi10", ca_pay[WORKER_STATE], -1, 1)
    c.put("ca_ref10", ca[CREDITS], 1, 1)
    c.put("ca_bentanf10", state_benefits(ca), 1, 2)
    c.put("ca_tanf10", ca["tanf_state_charge_change_b"], 1, 2)
    c.put("ca_ben10", ca["state_benefits_change_b"], 1, 2)
    c.put("ca_hlth10", ca[STATE_HEALTH], 1, 1)
    c.put("ca_fedh10", ca["federal_health_change_b"], 1, 1)
    line = {p: s[p]["state_deltas"]["CA"] for p in MOVED}
    c.check_at(
        MOVED, lambda p: line[p][TAX] > (line[p - 10][TAX] if p > 10 else 0),
        "The income and use tax rises steeply with the shift",
        "California's income and use tax must rise at every shift, including {at}",
    )
    c.check_at(
        MOVED, lambda p: state_payroll(d.pay[p]["states"]["CA"]) < 0 < line[p][STATE_HEALTH],
        "payroll taxes and health coverage pull the other way",
        "California's payroll taxes must fall and its health costs rise at {at}",
    )


def claim_interactive_page(c, d):
    """How the interactive page groups taxes, rebuilt from the sweep's fields."""
    published = state_nets(d.s[10])
    c.put("ca10_page", published["CA"], 1, 1)
    c.put("ngain10_page_states", str(sum(x > 0 for code, x in published.items() if code != "DC")))
    c.check(
        published["DC"] > 0, "states and the District of Columbia gaining",
        "the District of Columbia must gain at 10% on the interactive page's lines",
    )

    def grouped(p):
        row, line, n = d.s[p], d.lines[p], d.pay[p]["national"]
        employer_state = n[EMPLOYER_STATE] + n[EMPLOYER_MCTMT]
        credits = (
            row["refundable_credits_change_b"] - row[CREDITS] - row["local_refundable_credits_change_b"]
        )
        benefits = row["benefits_change_b"] - state_benefits(row) - row["local_benefits_change_b"]
        federal = (
            payroll_federal(row, employer_state) + fed_income_tax(row) - credits - benefits
            - row["federal_health_change_b"]
        )
        states = row[TAX] - row[CREDITS] - state_benefits(row) - row[STATE_HEALTH]
        return (
            abs(line[FEDERAL] - (federal + employer_state - n[ADDITIONAL_MEDICARE])) <= 1e-3
            and abs(line[STATES] - states) <= 1e-3
        )

    c.check_at(
        MOVED, grouped,
        ("The interactive page charges employers' state payroll taxes and the MCTMT to the federal government",
         "It charges employers' state payroll taxes and the MCTMT to the federal line"),
        "the interactive page's lines must hold employers' state payroll taxes on the federal line and "
        "leave out the Additional Medicare Tax and workers' state payroll taxes at {at}",
    )


def claim_limits(c, d):
    """Amounts the limitations section sizes."""
    ten = d.s[10]
    # Colorado's OmniSalud, priced at other members' benchmark premiums.
    c.put("omni10", ten["excluded_health_programs_change_b"], -1, 2)
    c.put("tx_fmap10", texas_rate_drop(d.metadata, ten["state_deltas"]["TX"]), 1)
    c.check(
        TEXAS_FMAP[0] > TEXAS_FMAP[1],
        f"falls from {100 * TEXAS_FMAP[0]:.2f}% to {100 * TEXAS_FMAP[1]:.2f}%",
        "Texas's matching rate must fall",
    )
    c.flag("All of them sit within California's", "new wording", (
        "the benefits total nets rises against falls, so a part can exceed it; the sweep saves the "
        "total, not these parts"
    ))
    c.flag("Only a fall in that federal support", "new wording", (
        "such a fall would be enough to turn Connecticut's gain into a loss, but the other "
        "approximations could do so too"
    ))
    c.flag("Line chart of California's budget lines by shift", "new wording", "the figure has two panels")


def claim_experiment(c, d):
    """The baseline, and what the sweep records about its model and data."""
    facts = d.metadata["baseline_facts"]
    labor, capital = facts["positive_labor_income_t"], facts["positive_capital_income_t"]
    c.put("labor_t", f"{labor:.1f}")
    c.put("capital_t", f"{capital:.1f}")
    c.put("moved10_t", f"{0.1 * labor:.2f}")
    c.put("capgrowth10", f"{100 * 0.1 * labor / capital:.0f}")
    c.put("capshare", f"{100 * facts['households_with_positive_capital_income_share']:.0f}")
    c.check(
        labor >= 3 * capital > 0, "The shift draws on a large, lopsided base",
        f"labor income must be at least three times capital income: {labor:.1f} and {capital:.1f} ($ trillion)",
    )
    programs = d.metadata["health_tanf_programs"]
    c.check(
        programs["excluded"] == ["co_omnisalud"],
        "We leave Colorado's OmniSalud out of every government's budget",
        f"OmniSalud must be the only program left out, not {programs['excluded']}",
    )
    c.check(
        "part_d_lis" in programs["federal"],
        "Medicare pays for Extra Help, so we charge it to the federal government",
        "the sweep must charge Extra Help to the federal government",
    )
    c.check(
        sorted(programs["split_by_federal_matching"]) == ["chip", "medicaid_cost", "msp_cost"],
        "We split Medicaid, CHIP and the Medicare Savings Programs between the federal government and the states",
        "the sweep must split Medicaid, CHIP and the Medicare Savings Programs, and nothing else, by matching share",
    )
    c.check_at(
        SHIFTS, lambda p: (
            programs["medicaid_priced_from_root_index"] is True
            and abs(d.s[p]["medicaid_relative_index_max_abs_diff"]) <= 1e-9
        ),
        "held at its baseline value", "the premium index must stay at its baseline value at {at}",
    )
    c.check_at(
        MOVED, lambda p: abs(d.s[p]["tanf_change_b"] - d.s[p]["tanf_state_charge_change_b"]) <= 1e-6,
        "so we treat every change in TANF benefits as a state cost",
        "the sweep must charge the whole TANF change to the states at {at}",
    )


def claim_unsaved_facts(c, d):
    """Facts the text states about the data, the law and the model.

    ``metadata.paper_facts`` settles one where the sweep saves it. Otherwise
    the sentence is flagged, not assumed.
    """
    saved = d.metadata.get("paper_facts") or {}
    for key, expected, phrase, meaning in PAPER_FACTS:
        value = saved.get(key)
        if value is None:
            c.flag(phrase, f"the sweep to save paper_facts.{key}", f"the text needs {expected!r}: {meaning}")
        else:
            same = value is expected if isinstance(expected, bool) else value == expected
            c.check(same, phrase, f"the sweep records paper_facts.{key} = {value!r}, not {expected!r}: {meaning}")
    c.flag("federal revenue gains nearly twice as much by 2030", "its outside source", (
        "the Budget Lab's 9 October 2026 revision gives this comparison and the 52% labor share; "
        "no saved result holds them"
    ))
    version = d.metadata["policyengine_bundle"]["runtime_packages"]["policyengine-us"]
    if version != DESCRIBED_MODEL:
        for phrase in MODEL_SENTENCES:
            c.flag(phrase, "a reading of the model", (
                f"the text describes policyengine-us {DESCRIBED_MODEL}, and the sweep ran {version}"
            ))


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def claim_provenance(c, d):
    """The runtime, the data file and how policyengine certifies the pair."""
    metadata, bundle = d.metadata, d.metadata["policyengine_bundle"]
    versions, sha = bundle["runtime_packages"], bundle.get("runtime_dataset_sha256")
    engine, model = versions["policyengine"], versions["policyengine-us"]
    c.put("pe_version", engine)
    c.put("pe_us_version", model)
    c.put("pe_core_version", versions["policyengine-core"])
    c.put("spm_version", versions["spm-calculator"])
    c.put("dataset_sha", str(sha))
    c.put("code_commit", metadata["code_commit"][:7])
    if not re.fullmatch(r"[0-9a-f]{64}", str(sha)):
        c.fail(f"the sweep must record the data file's SHA-256, not {sha!r}", c.used["dataset_sha"])

    build = "the Microcosm US 2024 national build"
    release = CERTIFIED_BY.get(sha)
    if release:
        build += f" that the policyengine {release['policyengine']} release manifest certifies"
        paired = release["policyengine-us"]
        earlier = version_key(paired) < version_key(model)
        pairing = "That release pairs the file with " + (
            "an earlier policyengine-us" if earlier else f"policyengine-us {paired}"
        )
        if engine in CERTIFIES_NEWER_BUILD:
            pairing += f", and policyengine {engine} certifies a newer build"
    else:
        # A run on an explicit path records the pairing as unverified without
        # looking the file up, so the text can't say that no release certifies it.
        pairing = f"The runs don't take this file from the policyengine {engine} release manifest"
    c.put("data_build", build)
    c.put("data_pairing", pairing)
    c.check(
        "microcosm-us-2024-national" in str(bundle.get("runtime_dataset_uri")), "The runs use {{< meta v.data_build >}}",
        "the data file must come from the Microcosm US 2024 national release",
    )
    c.check(
        bundle["certified_by"] is None
        and str(bundle["compatibility_basis"]).startswith("unverified")
        and bundle["data_selection"] == "explicit_local_unmanaged",
        "so each run passes the file explicitly and records the pairing as unverified",
        "the sweep records a certified pairing of model and data "
        f"({bundle['compatibility_basis']}, certified by {bundle['certified_by']}), so reword this and the "
        "--allow-unmanaged commands below it",
    )
    pins = REQUIREMENTS.read_text(encoding="utf-8")
    pinned = dict(re.findall(r"^([\w-]+)==(\S+)$", pins, re.M))
    wrong = [f"{name} {pinned.get(name)} against {ran}" for name, ran in versions.items() if pinned.get(name) != ran]
    c.check(
        not wrong and "Python 3.12." in pins, "pins the runtime for Python 3.12",
        f"{REQUIREMENTS.name} must pin Python 3.12 and the versions the sweep ran: {'; '.join(wrong)}",
    )


def claim_households(c, d):
    """Deciles, inequality and poverty."""
    s, v = d.s, c.values
    deciles = by_shift(d.metadata["baseline_facts"]["decile_impacts"]["scenarios"])[10]["deciles"]
    impacts = {row["decile"]: row["pct_change"] for row in deciles}
    dollars = {row["decile"]: row["delta_mean_net"] for row in deciles}
    if sorted(impacts) != list(range(1, 11)) or len(deciles) != 10:
        c.fail("saved results: expected deciles 1 to 10, once each")
    losing = sorted(decile for decile in impacts if impacts[decile] < 0)
    c.check(
        losing == list(range(2, 10)),
        ("mean net income falls in eight of ten income deciles", "Deciles 2 through 9 lose",
         "mean net income falls in deciles 2 through 9"),
        f"exactly deciles 2 to 9 must lose, not {losing}",
    )
    c.check(
        impacts[5] == min(impacts.values()),
        ("The fifth has the largest percentage decline", "most in percentage terms in the middle deciles"),
        "the fifth decile must lose most in percent",
    )
    c.check(
        abs(impacts[1]) < 1, "The bottom decile's mean net income barely moves",
        f"the bottom decile must barely move, by under 1%, not {impacts[1]:+.1f}%",
    )
    c.check(
        min(dollars, key=dollars.get) == 8, "and the eighth the largest decline in dollars",
        "the eighth decile must lose the most dollars",
    )
    c.put("dec10_top", impacts[10], 1, 1)
    c.put("dec10_d5", impacts[5], -1, 1)
    c.put("dec10_d5_usd", dollars[5], -1)
    c.put("dec10_d8_usd", dollars[8], -1)
    c.put("dec10_d1", f"{impacts[1]:+.1f}".replace("-", "−"))

    for p in (0, 10, 100):
        c.put(f"gini{p}", f"{s[p]['net_gini']:.3f}")
        c.put(f"hgini{p}", f"{s[p]['net_gini_including_health_benefits']:.3f}")
    for p in (0, 10, 50):
        c.put(f"pov{p}", f"{100 * s[p]['spm_poverty_rate']:.1f}")
    rises = "The net income Gini coefficient and the poverty rate rise steadily with the shift"
    for field, phrase in (
        ("spm_poverty_rate", rises), ("net_gini", rises),
        ("net_gini_including_health_benefits", "counting the value of health coverage, it rises from"),
    ):
        c.check_at(
            MOVED, lambda p: s[p][field] > s[p - 10][field], phrase,
            f"{field} must rise at every shift, including {{at}}",
        )
    c.check_at(
        SHIFTS, lambda p: 0 < s[p]["spm_poverty_rate"] < 1, "The poverty rate, which counts people",
        "poverty rates must be shares, at {at} too",
    )
    for field in ("net_gini", "market_gini", "net_gini_including_health_benefits"):
        c.check_at(
            SHIFTS, lambda p: 0 < s[p][field] < 1, "The Gini coefficient of household net income",
            f"{field} must lie between 0 and 1, at {{at}} too",
        )
    # The text says each rises; the printed values must show it.
    for key, shifts in (("pov", (0, 10, 50)), ("gini", (0, 10, 100)), ("hgini", (0, 10, 100))):
        shown = [float(v[f"{key}{p}"]) for p in shifts]
        if shown != sorted(set(shown)):
            c.fail(f"{key} must rise in print", c.used[f"{key}10"])

    def rise(field, p):
        return s[p][field] - s[0][field]

    c.put("mgrise10", rise("market_gini", 10), 1, 3)
    c.put("ngrise10", rise("net_gini", 10), 1, 3)
    c.put("ngrise100", rise("net_gini", 100), 1, 2)
    c.put("hgrise100", rise("net_gini_including_health_benefits", 100), 1, 2)
    c.check_at(
        # At 100% the text says both rise the same, which the next check covers.
        MOVED, lambda p: 0.9 <= rise("net_gini", p) / rise("market_gini", p) and (
            p == 100 or rise("net_gini", p) < rise("market_gini", p)
        ),
        "Taxes and transfers barely damp the rise in the conventional measure",
        "the net Gini's rise must fall short of the market Gini's, by at most a tenth, at {at}",
    )
    market = f"{rise('market_gini', 100):,.2f}"
    c.check(
        market == v["ngrise100"], "at 100%, both rise",
        f"market and net Ginis must both rise the same, rounded, not {market} and {v['ngrise100']}",
    )
    c.check(
        float(v["hgrise100"]) < float(v["ngrise100"]), "while the health-inclusive measure rises",
        "the health-inclusive Gini's rise must print below the net Gini's at 100%, "
        f"not {v['hgrise100']} against {v['ngrise100']}",
    )


SECTIONS = {
    "the national path": claim_national,
    "the split by government": claim_governments,
    "the 10% components": claim_composition,
    "health coverage": claim_health,
    "the states": claim_states,
    "California": claim_california,
    "the interactive page's lines": claim_interactive_page,
    "the limitations": claim_limits,
    "the experiment": claim_experiment,
    "households": claim_households,
    "the runtime and data": claim_provenance,
    "facts the sweep may not save": claim_unsaved_facts,
}


def prose_values(metadata, scenarios, lines, summary, full, midpoint, payroll, claims=None):
    """The numbers the text quotes, checked against the words around them.

    Without ``claims``, raises one ClaimsError that lists every failure. A
    caller that passes its own collects them and calls ``finish``.
    """
    c = Claims() if claims is None else claims
    results = Results(metadata, scenarios, lines, summary, full, midpoint, payroll)
    with c.section("the payroll run against the sweep"):
        check_payroll_run(payroll, scenarios, lines)
    for p in SHIFTS:
        for health in (True, False):
            with c.section(f"the split by government at {p}%"):
                by_government(scenarios[p], lines[p], payroll[p]["national"], health)
    for name, claim in SECTIONS.items():
        with c.section(name):
            claim(c, results)
    if claims is None:
        c.finish()
    return c.values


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
    """Write the values and tables, or raise one error that lists every failure."""
    claims = Claims()
    published = load(DATA / "shiftSweepData.json")
    scenarios = by_shift(published["scenarios"])
    lines = by_shift(load(DATA / "revenueLines.json")["lines"])
    summary = load(ESI / "summary.json")
    runs = [load(ESI / f"sweep_10pct_esi_{m}.json") for m in ("0.22", "0.50", "1.00")]
    full_run = load(ESI / "sweep_full_esi_1.00.json")
    payroll_run = load(PAYROLL)
    full = by_shift(full_run["scenarios"])
    midpoint = by_shift(runs[1]["scenarios"])[10]
    payroll = by_shift(payroll_run["scenarios"])

    with claims.section("the multiplier runs"):
        if summary != esi.summarize(published, runs):
            claims.fail("saved results: summary.json must match its three runs")
        for problem in esi.check_control(published, runs[0]):
            claims.fail(f"saved results: the 0.22 run: {problem}")
        for problem in esi.check_full_sweep(published, full_run, runs[2]):
            claims.fail(f"saved results: the full sweep at 1.0: {problem}")
    with claims.section("the payroll run's data and model"):
        if payroll_run["metadata"]["policyengine_bundle"] != published["metadata"]["policyengine_bundle"]:
            claims.fail("saved results: the payroll run must use the sweep's data and model")
    for name, rows in (("sweep", scenarios), ("revenue lines", lines), ("full sweep at 1.0", full), ("payroll run", payroll)):
        if sorted(rows) != list(SHIFTS):
            claims.fail(f"saved results: the {name} must hold every shift from 0% to 100%")

    values = prose_values(
        published["metadata"], scenarios, lines, summary, full, midpoint, payroll, claims
    )
    tables = {}
    for name, build in {
        "national": lambda: national_table(scenarios, lines, payroll),
        "states": lambda: states_table(scenarios[10], payroll[10]["states"]),
        "esi": lambda: esi_table(summary, scenarios, lines, payroll),
        "appendix": lambda: appendix_table(scenarios, lines, payroll),
        "bridge": lambda: bridge_table(scenarios, lines, payroll),
        "allstates": lambda: all_states_table(scenarios, full, payroll),
    }.items():
        with claims.section(f"the {name} table"):
            tables[name] = build()
    claims.finish()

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
    for name, content in (("headline", headline), ("unsettled", claims.flags)):
        (generated / f"{name}.json").write_text(
            json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return claims


if __name__ == "__main__":
    try:
        print(emit().describe_flags())
    except ClaimsError as error:
        sys.exit(str(error))
