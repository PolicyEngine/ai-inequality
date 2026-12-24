"""Check the manuscript and publication without Quarto, PyYAML or plotting libraries."""

import html
import json
import re
from contextlib import ExitStack
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import pytest

from analysis import shift_paper_values as paper

PAPER = paper.PAPER
SOURCE = (PAPER / "index.qmd").read_text(encoding="utf-8")
BIB = (PAPER / "references.bib").read_text(encoding="utf-8")
WEB = paper.ROOT / "public/paper/web/index.html"
RETIRED = re.compile(
    r"populace|enhanced[\s_-]*(?:cps|current[\s_-]*population[\s_-]*survey)"
    r"|(?<![a-z])e[\s_-]*cps(?![a-z])|policyengine[\s_-]*us[\s_-]*data",
    re.I,
)


def test_metadata_keys():
    # The emitter writes a single mapping of JSON-quoted YAML strings.
    header, *lines = (PAPER / "_values.yml").read_text(encoding="utf-8").splitlines()
    assert header == "v:"
    values = {}
    for line in lines:
        key, value = line.split(": ", 1)
        values[key.strip()] = json.loads(value)
    used = set(re.findall(r"{{<\s*meta\s+v\.([\w-]+)\s*>}}", SOURCE))
    assert used and used == values.keys()
    assert all(isinstance(values[key], str) and values[key] for key in used)
    for key, path in (
        ("hlth100", paper.DATA / "shiftSweepData.json"),
        ("hlth100m1", paper.ESI / "sweep_full_esi_1.00.json"),
    ):
        final = paper.by_shift(paper.load(path)["scenarios"])[100]
        assert values[key] == f"{final['health_change_b']:,.0f}"


class TestSensitivityClaims(TestCase):
    def setUp(self):
        published = paper.load(paper.DATA / "shiftSweepData.json")
        self.scenarios = paper.by_shift(published["scenarios"])
        full = paper.load(paper.ESI / "sweep_full_esi_1.00.json")
        self.full = paper.by_shift(full["scenarios"])
        half = paper.load(paper.ESI / "sweep_10pct_esi_0.50.json")
        self.midpoint = paper.by_shift(half["scenarios"])[10]
        self.inputs = (
            published["metadata"],
            self.scenarios,
            paper.by_shift(paper.load(paper.DATA / "revenueLines.json")["lines"]),
            paper.load(paper.ESI / "summary.json"),
            self.full,
            self.midpoint,
            paper.by_shift(paper.load(paper.PAYROLL)["scenarios"]),
        )

    def test_health_must_more_than_double(self):
        for rows, key in ((self.scenarios, "hlth100"), (self.full, "hlth100m1")):
            with patch.dict(rows[100], health_change_b=0):
                with self.assertRaisesRegex(AssertionError, f"{key}: wrong sign"):
                    paper.prose_values(*self.inputs)
        self.full[100][paper.HEALTH] = 2 * self.scenarios[100][paper.HEALTH]
        with self.assertRaisesRegex(AssertionError, "more than double"):
            paper.prose_values(*self.inputs)

    def test_loss_must_grow_at_each_step(self):
        for p in range(10, 101, 10):
            previous = self.full[p - 10][paper.TOTAL]
            with patch.dict(self.full[p], total_rev_change_b=previous):
                with self.assertRaisesRegex(AssertionError, f"loss must grow at {p}%"):
                    paper.prose_values(*self.inputs)

    def test_california_must_gain_in_each_run_and_lead_at_the_default(self):
        runs = [("0.22", self.scenarios), ("1.00", self.full), ("0.50", {10: self.midpoint})]
        for label, rows in runs:
            for p, row in rows.items():
                if p == 0:
                    continue
                with patch.dict(row["state_deltas"]["CA"], state_net_change_b=-5):
                    message = re.escape(f"California must gain at {p}% ({label})")
                    with self.assertRaisesRegex(AssertionError, message):
                        paper.prose_values(*self.inputs)
        for p in range(10, 101, 10):
            states = self.scenarios[p]["state_deltas"]
            with patch.dict(states["NY"], state_net_change_b=states["CA"][paper.NET] + 5):
                with self.assertRaisesRegex(AssertionError, f"California must gain the most at {p}%"):
                    paper.prose_values(*self.inputs)


def test_generated_files_match_data(tmp_path):
    paper.emit(tmp_path)
    actual = {path.relative_to(tmp_path) for path in tmp_path.rglob("*") if path.is_file()}
    expected = {path.relative_to(PAPER) for path in (PAPER / "_generated").glob("*.*")}
    expected.add((PAPER / "_values.yml").relative_to(PAPER))
    assert actual == expected
    for name in expected:
        assert (tmp_path / name).read_bytes() == (PAPER / name).read_bytes(), name


def test_cross_references_and_citations():
    includes = re.findall(r"{{<\s*include\s+(\S+)\s*>}}", SOURCE)
    manuscript = SOURCE + "\n".join((PAPER / path).read_text(encoding="utf-8") for path in includes)
    keys = set(re.findall(r"(?<![\w.])@([\w-]+)", manuscript))
    refs = {key for key in keys if key.startswith(("fig-", "tbl-", "sec-"))}
    targets = set(re.findall(r"\{[^{}]*#((?:fig|tbl|sec)-[\w-]+)\b", manuscript))
    assert refs and not refs - targets
    citations = keys - refs
    entries = set(re.findall(r"@\w+\s*\{\s*([\w-]+),", BIB))
    assert citations and not citations - entries


def test_published_html_is_resolved():
    rendered = html.unescape(WEB.read_text(encoding="utf-8"))
    # TIPS_ and NEEDS mark text still to write; neither may reach a reader.
    for token in ("?meta:", "{{<", "?@", "TIPS_", "[NEEDS"):
        assert token not in rendered, token
    assert not re.search(r"@(?:fig|tbl|sec)-[\w-]+\b", rendered)
    for key in re.findall(r"@\w+\s*\{\s*([\w-]+),", BIB):
        assert f'id="ref-{key}"' in rendered, key
    for figure in re.findall(r"\(figures/([\w-]+)\)", SOURCE):
        for extension in ("svg", "pdf"):
            assert (PAPER / f"figures/{figure}.{extension}").is_file()


def test_paper_uses_current_dataset_name():
    for text in (SOURCE, BIB, WEB.read_text(encoding="utf-8")):
        assert not RETIRED.search(html.unescape(text))


def test_bibliography_matches_sweep_versions():
    # The References section cites policyengine-us, its ESI multiplier file,
    # and the Microcosm build by exact version and digest; keep them in sync
    # with the committed sweep on every rerun.
    metadata = paper.load(paper.DATA / "shiftSweepData.json")["metadata"]
    version = metadata["policyengine_bundle"]["runtime_packages"]["policyengine-us"]
    dataset_sha = metadata["policyengine_bundle"]["runtime_dataset_sha256"]
    entries = {
        match.group(1): match.group(0)
        for match in re.finditer(r"@\w+\s*\{\s*([\w-]+),[\s\S]*?\n\}", BIB)
    }
    assert f"version {version}" in entries["policyengineus"]
    assert f"{{policyengine-us}} {version} parameter file" in entries["esimultiplier"]
    assert dataset_sha in entries["microcosm"]
    rendered = html.unescape(WEB.read_text(encoding="utf-8"))
    for ref_id in ("ref-policyengineus", "ref-esimultiplier"):
        match = re.search(rf'id="{ref_id}"[\s\S]*?</div>', rendered)
        assert match and version in match.group(0), ref_id
    assert dataset_sha in rendered


class TestWordingClaims(TestSensitivityClaims):
    """The prose states these without a number, so the emitter asserts them."""

    def test_states_without_an_income_tax_must_lose_at_every_shift(self):
        for p in range(10, 101, 10):
            for code in paper.NO_INCOME_TAX:
                with patch.dict(self.scenarios[p]["state_deltas"][code], state_net_change_b=100):
                    with self.assertRaisesRegex(AssertionError, f"must lose at {p}%"):
                        paper.prose_values(*self.inputs)

    def test_federal_government_must_bear_nearly_all(self):
        lines, payroll = self.inputs[2], self.inputs[6]
        for p in range(10, 101, 10):
            row, line = self.scenarios[p], lines[p]
            federal = paper.by_government(row, line, payroll[p]["national"])["Federal"]
            # Move enough from the federal line to the states' to leave the
            # federal government 89% of the loss, keeping the total.
            moved = 0.89 * row[paper.TOTAL] - federal
            with patch.dict(line, {
                paper.FEDERAL: line[paper.FEDERAL] + moved,
                paper.STATES: line[paper.STATES] - moved,
            }):
                with self.assertRaisesRegex(AssertionError, f"at least 90% of the loss at {p}%"):
                    paper.prose_values(*self.inputs)

    def test_health_must_be_most_of_the_states_loss(self):
        # The states' health share at 10% must exceed their loss before health
        # coverage, or "makes up most of the loss" is false.
        ten = self.scenarios[10]
        with patch.dict(ten, {paper.STATE_HEALTH: 0.5}):
            with self.assertRaisesRegex(AssertionError, "health must be most of the states' loss"):
                paper.prose_values(*self.inputs)

    def test_texas_illustration_leaves_out_extra_help(self):
        # The illustration counts Medicaid, CHIP and the Medicare Savings
        # Programs, less coverage no government pays for. Medicare's Extra
        # Help sits outside those programs and must leave it alone. The
        # fixtures are written out, so the test holds whichever schema the
        # published sweep has.
        states = self.scenarios[10]["state_deltas"]
        legacy = {k: v for k, v in states["TX"].items() if not k.endswith("_health_split_change_b")}
        current = {
            **legacy,
            "federal_health_split_change_b": 2.0,
            "state_health_split_change_b": 1.5,
            "unfunded_federal_coverage_change_b": 0.5,
            "unfunded_state_coverage_change_b": 1.0,
        }
        drop = 0.5983 - 0.5854
        without_extra_help = ["assigned_aca_ptc", "basic_health_program"]
        with_extra_help = [*without_extra_help, "part_d_lis"]

        def illustration(row, federal_programs):
            metadata = {"health_tanf_programs": {"federal": federal_programs}}
            return f"{paper.texas_rate_drop(metadata, row):.0f}"

        # A sweep with the split: Medicaid, CHIP and the Medicare Savings
        # Programs, less coverage no government pays for.
        split = f"{1000 * (2.0 + 1.5 - 0.5 - 1.0) * drop / 4:.0f}"
        # Leaving out either deduction, or taking one twice, rounds elsewhere.
        assert split not in {
            f"{1000 * x * drop / 4:.0f}" for x in (2.0 + 1.5 - 1.0, 2.0 + 1.5 - 0.5, 2.0 + 1.5 - 2.0)
        }
        assert illustration(current, with_extra_help) == split
        more_extra_help = {**current, "health_change_b": current["health_change_b"] + 1.0}
        assert illustration(more_extra_help, with_extra_help) == split
        # A sweep from before the split, on a model without Extra Help: Texas's
        # health spending less premium tax credits.
        old = legacy["health_change_b"] - legacy["premium_tax_credit_change_b"]
        assert illustration(legacy, without_extra_help) == f"{1000 * old * drop / 4:.0f}"
        # Such a sweep can't separate Extra Help out.
        with self.assertRaisesRegex(AssertionError, "needs the split fields"):
            illustration(legacy, with_extra_help)

    def test_poverty_rates_must_be_shares(self):
        # A rate above 100% once passed every check.
        hundred = self.scenarios[100]
        with patch.dict(hundred, {"spm_poverty_rate": 1.08}):
            with self.assertRaisesRegex(AssertionError, "poverty rates must be shares"):
                paper.prose_values(*self.inputs)

    def test_health_inclusive_ginis_must_lie_between_0_and_1(self):
        # Adding 0.3 to every health-inclusive Gini kept it rising and once
        # passed every check, printing 1.029 at 100%.
        with ExitStack() as stack:
            for row in self.scenarios.values():
                value = row["net_gini_including_health_benefits"] + 0.3
                stack.enter_context(patch.dict(row, {"net_gini_including_health_benefits": value}))
            with self.assertRaisesRegex(AssertionError, "net_gini_including_health_benefits must lie between 0 and 1"):
                paper.prose_values(*self.inputs)

    def test_a_rise_the_text_quotes_must_not_print_as_zero(self):
        # Market Ginis 0.0002 apart rise, but print a rise of 0.000.
        base = self.scenarios[0]["market_gini"]
        with patch.dict(self.scenarios[10], {"market_gini": base + 0.0002}):
            with self.assertRaisesRegex(AssertionError, "mgrise10: prints as zero"):
                paper.prose_values(*self.inputs)

    def test_snap_must_be_part_of_the_benefits_rise(self):
        # The text says the benefits rise includes SNAP's; a SNAP rise larger
        # than the whole group's would make "X billion of it" false.
        ten = self.scenarios[10]
        with patch.dict(ten, {"snap_change_b": ten["benefits_change_b"] + 1}):
            with self.assertRaisesRegex(AssertionError, "SNAP must be part of the benefits rise"):
                paper.prose_values(*self.inputs)

    def test_printed_poverty_must_rise(self):
        # Rates that rise by less than the printed precision would read
        # "rises from 15.6% to 15.6%".
        rates = {0: 0.15570, 10: 0.15571, 20: 0.15572, 30: 0.15573, 40: 0.15574, 50: 0.15575}
        with ExitStack() as stack:
            for p, rate in rates.items():
                stack.enter_context(patch.dict(self.scenarios[p], {"spm_poverty_rate": rate}))
            with self.assertRaisesRegex(AssertionError, "pov must rise in print"):
                paper.prose_values(*self.inputs)

    def test_california_must_gain_more_at_each_shift_under_either_multiplier(self):
        # Moving costs from Texas's books to California's at 30% under 1.0,
        # totals unchanged, once passed every check.
        thirty = self.full[30]["state_deltas"]
        with ExitStack() as stack:
            stack.enter_context(patch.dict(thirty["CA"], {"state_net_change_b": thirty["CA"]["state_net_change_b"] - 2.5}))
            stack.enter_context(patch.dict(thirty["TX"], {"state_net_change_b": thirty["TX"]["state_net_change_b"] + 2.5}))
            with self.assertRaisesRegex(AssertionError, "California's gain must grow at every shift"):
                paper.prose_values(*self.inputs)

    def test_poverty_must_rise_at_every_shift(self):
        # The text says poverty rises with the shift; a 50% rate below the 40%
        # one must fail, as it once passed every check.
        fifty = self.scenarios[50]
        with patch.dict(fifty, {"spm_poverty_rate": 0.03}):
            with self.assertRaisesRegex(AssertionError, "spm_poverty_rate must rise at every shift"):
                paper.prose_values(*self.inputs)

    def test_california_must_grow_faster_than_the_shift(self):
        # "California's gain grows faster than the shift" needs its gain per
        # point of shift to rise; a flat 100% gain must fail.
        hundred = self.scenarios[100]["state_deltas"]["CA"]
        with patch.dict(hundred, {paper.NET: hundred[paper.NET] - 15}):
            with self.assertRaisesRegex(AssertionError, "faster than the shift"):
                paper.prose_values(*self.inputs)

    def test_decile_pattern(self):
        deciles = paper.by_shift(
            self.inputs[0]["baseline_facts"]["decile_impacts"]["scenarios"]
        )[10]["deciles"]
        by_decile = {row["decile"]: row for row in deciles}
        for decile, value, message in (
            (2, 0.1, "deciles 2 to 9 must lose"),
            (9, 0.1, "deciles 2 to 9 must lose"),
            (6, -9.0, "fifth decile must lose most"),
            (1, -0.5, "deciles 2 to 9 must lose"),
            (1, 1.5, "bottom decile must barely move"),
        ):
            with patch.dict(by_decile[decile], pct_change=value):
                with self.assertRaisesRegex(AssertionError, message):
                    paper.prose_values(*self.inputs)


class TestPayrollByGovernment(TestCase):
    """The by-state payroll run must reproduce the published sweep."""

    def setUp(self):
        self.scenarios = paper.by_shift(paper.load(paper.DATA / "shiftSweepData.json")["scenarios"])
        self.lines = paper.by_shift(paper.load(paper.DATA / "revenueLines.json")["lines"])
        self.payroll = paper.by_shift(paper.load(paper.PAYROLL)["scenarios"])

    def test_payroll_run_ties_to_the_sweep(self):
        paper.check_payroll_run(self.payroll, self.scenarios, self.lines)

    def test_a_wrong_state_payroll_amount_fails(self):
        states = self.payroll[10]["states"]
        with patch.dict(states["CA"], {paper.WORKER_STATE: states["CA"][paper.WORKER_STATE] + 0.5}):
            with self.assertRaises(AssertionError):
                paper.check_payroll_run(self.payroll, self.scenarios, self.lines)

    def test_split_by_government_adds_to_the_total(self):
        for p in paper.SHIFTS:
            for health in (True, False):
                paper.by_government(
                    self.scenarios[p], self.lines[p], self.payroll[p]["national"], health
                )

    def test_moved_taxes_leave_the_federal_line(self):
        n = self.payroll[100]["national"]
        split = paper.by_government(self.scenarios[100], self.lines[100], n)
        published = self.lines[100][paper.FEDERAL]
        moved = n[paper.EMPLOYER_STATE] + n[paper.EMPLOYER_MCTMT] - n[paper.ADDITIONAL_MEDICARE]
        assert abs(split["Federal"] - (published - moved)) <= 1e-9


def saved_results():
    """A fresh copy of everything prose_values reads, for a test to falsify."""
    published = paper.load(paper.DATA / "shiftSweepData.json")
    half = paper.load(paper.ESI / "sweep_10pct_esi_0.50.json")
    return SimpleNamespace(
        metadata=published["metadata"],
        scenarios=paper.by_shift(published["scenarios"]),
        lines=paper.by_shift(paper.load(paper.DATA / "revenueLines.json")["lines"]),
        summary=paper.load(paper.ESI / "summary.json"),
        full=paper.by_shift(paper.load(paper.ESI / "sweep_full_esi_1.00.json")["scenarios"]),
        midpoint=paper.by_shift(half["scenarios"])[10],
        payroll=paper.by_shift(paper.load(paper.PAYROLL)["scenarios"]),
    )


def collect(results, text=None):
    claims = paper.Claims(text)
    paper.prose_values(**vars(results), claims=claims)
    return claims


def state(rows, p, code):
    return rows[p]["state_deltas"][code]


def bundle(d):
    return d.metadata["policyengine_bundle"]


def halve_the_net_gini_rise(d, shifts=paper.MOVED):
    base = d.scenarios[0]
    for p in shifts:
        row = d.scenarios[p]
        row["net_gini"] = base["net_gini"] + (row["market_gini"] - base["market_gini"]) / 2


def match_the_printed_gini_rises(d):
    # The raw rise stays below the net Gini's, but both print 0.31.
    row, base = d.scenarios[100], d.scenarios[0]
    row["net_gini_including_health_benefits"] = (
        base["net_gini_including_health_benefits"] + row["net_gini"] - base["net_gini"] - 1e-4
    )


def new_york_leads_at(*shifts):
    def change(d):
        for p in shifts:
            lead = state(d.full, p, "CA")[paper.NET] + 10
            state(d.full, p, "NY")[paper.NET] = lead
    return change


def certify(d):
    bundle(d).update(
        certified_by="policyengine 6.28.5", compatibility_basis="certified", data_selection="certified_default"
    )


def drop_in_texas_matched_spending(d):
    # Enough to print as 10 million, with a minus sign the text can't carry.
    state(d.scenarios, 10, "TX").update(
        federal_health_split_change_b=-2.0, state_health_split_change_b=-1.1,
        unfunded_federal_coverage_change_b=0.0, unfunded_state_coverage_change_b=0.0,
    )


def set_state(field, value, code, rows="scenarios", shift=10):
    return lambda d: state(getattr(d, rows), shift, code).update({field: value})


def set_row(shift=10, rows="scenarios", **fields):
    return lambda d: getattr(d, rows)[shift].update(fields)


def set_series(field, index, value):
    def change(d):
        next(row for row in d.summary["table"] if row["field"] == field)["values"][index] = value
    return change


def baseline(**fields):
    return lambda d: d.metadata["baseline_facts"].update(fields)


def programs(**fields):
    return lambda d: d.metadata["health_tanf_programs"].update(fields)


def align_the_page_lines(d):
    # The page's lines already charge each tax to the government that levies it.
    for p in paper.MOVED:
        n, line = d.payroll[p]["national"], d.lines[p]
        employers = n[paper.EMPLOYER_STATE] + n[paper.EMPLOYER_MCTMT]
        line[paper.FEDERAL] += n[paper.ADDITIONAL_MEDICARE] - employers
        line[paper.STATES] += n[paper.WORKER_STATE] + employers


def flatten_the_gap_between_multipliers(d):
    d.full[90][paper.TOTAL] = d.scenarios[90][paper.TOTAL] - (
        d.scenarios[80][paper.TOTAL] - d.full[80][paper.TOTAL]
    )


def set_total(p, change, rows="scenarios"):
    """Put the total at one shift ``change`` above the total at the shift before."""
    return lambda d: getattr(d, rows)[p].update({paper.TOTAL: getattr(d, rows)[p - 10][paper.TOTAL] + change})


def set_payroll(field, value, shift):
    return lambda d: d.payroll[shift]["national"].update({field: value})


def set_line(shift, **fields):
    return lambda d: d.lines[shift].update(fields)


def set_gini_rise(field, rise, shift):
    return lambda d: d.scenarios[shift].update({field: d.scenarios[0][field] + rise})


def set_decile(number, **fields):
    def change(d):
        rows = paper.by_shift(d.metadata["baseline_facts"]["decile_impacts"]["scenarios"])[10]["deciles"]
        next(row for row in rows if row["decile"] == number).update(fields)
    return change


def set_bundle(**fields):
    return lambda d: bundle(d).update(fields)


def leave_two_gainers(d):
    for code in ("WA", "DC", "MT", "CT"):
        state(d.scenarios, 10, code)[paper.NET] = -1.0


# Each false result, the reason the generator gives, and words from the sentence
# it makes false.
FALSE_CASES = {
    "the net Gini rises half as much as the market Gini": (
        halve_the_net_gini_rise, "by at most a tenth", "barely damp the rise"),
    "the net Gini rises half as much at 10% alone": (
        lambda d: halve_the_net_gini_rise(d, [10]), "by at most a tenth, at 10%", "barely damp the rise"),
    "Alaska's health costs fall": (
        set_state(paper.STATE_HEALTH, -0.005, "AK"), "in AK, income tax must stay at zero",
        "their health coverage costs rise"),
    "Alaska's health costs fall at another shift and multiplier": (
        set_state(paper.STATE_HEALTH, -0.005, "AK", "full", 70), "rise at 70% (1.00)",
        "their health coverage costs rise"),
    "Texas collects income tax": (
        set_state(paper.TAX, 0.2, "TX"), "in TX, income tax must stay at zero", "they collect nothing from it"),
    "New York's spending falls": (
        set_state(paper.STATE_HEALTH, -1.0, "NY"), "spending must rise at 10%, not change by -0.64",
        "and its spending rises"),
    "New York leads at 30% and 40% under 1.0": (
        new_york_leads_at(30, 40), "NY leads at 30%, NY leads at 40%", "at a 20% shift"),
    "New York leads at 90% under 1.0": (
        new_york_leads_at(90), "NY leads at 90%", "at a 20% shift"),
    "policyengine certifies the pairing": (
        certify, "the sweep records a certified pairing", "records the pairing as unverified"),
    "Texas's matched spending falls": (
        drop_in_texas_matched_spending, "tx_fmap10: wrong sign for -9.99", "raise Texas's share of the cost"),
    "the refundable child tax credit rises at a full shift": (
        set_row(100, refundable_ctc_change_b=5.0), "must both fall at 100%", "the credits that require earnings shrink"),
    "the health-inclusive Gini prints the same rise": (
        match_the_printed_gini_rises, "must print below", "while the health-inclusive measure rises"),
    "capital income exceeds labor income": (
        baseline(positive_capital_income_t=13.0), "at least three times capital income", "large, lopsided base"),
    "a higher multiplier raises California's gain": (
        set_state(paper.NET, 9.0, "CA", "full"), "must cut California's 10% gain", "cuts California's gain to"),
    "California's lead widens with the multiplier": (
        lambda d: [state(d.full, 10, code).update({paper.NET: -1.0})
                   for code in paper.STATE_NAMES if code != "CA"],
        "lead over the next state must narrow", "narrows its margin"),
    "California's gain at 1.0 isn't close to zero": (
        set_state(paper.NET, 5.5, "CA", "full"), "close to zero", "sits close to zero"),
    "the full-shift loss is $1.4 trillion": (
        set_row(100, total_rev_change_b=-1400.0), "must round to -$1.1 trillion", "minus 1.1 trillion"),
    "the states lose $100 billion at a full shift": (
        lambda d: d.lines[100].update({
            paper.STATES: d.lines[100][paper.STATES] - 16, paper.FEDERAL: d.lines[100][paper.FEDERAL] + 16}),
        "must round to $80 billion", "minus 80 billion"),
    "refundable credits rise more than benefits": (
        set_row(refundable_credits_change_b=20.0), "in that order", "followed by health coverage, benefits"),
    "self-employment tax falls more than credits rise": (
        set_row(self_employment_tax_change_b=-12.0), "in that order", "followed by health coverage, benefits"),
    "state income tax gains more than federal": (
        set_row(state_tax_before_refundable_credits_change_b=60.0), "must make the largest gain",
        "federal income tax makes the largest gain"),
    "household taxes rise": (
        set_row(household_tax_change_b=5.0), "household taxes must fall at 10%", "because their taxes fall"),
    "aggregate market income moves": (
        set_row(30, market_income_change_b=4.0), "market income must stay fixed at 30%",
        "stays the same in aggregate"),
    "households receive most of the loss": (
        set_row(net_income_change_b=0.0, employer_payroll_change_b=-40.0),
        "must be over half of the rest", "account for most of the rest"),
    "health's share of the loss shrinks": (
        set_row(100, health_change_b=200.0), "health's share must grow", "its share of the loss grows from"),
    "the multiplier barely moves health spending": (
        set_series(paper.HEALTH, -1, 34.0), "at least a quarter", "drives much of this cost"),
    "the 0.50 run bends away from the line": (
        lambda d: d.summary.update(linearity_worst_gap=2e-3), "within $1,000 of the straight line",
        "match a straight line"),
    "the multiplier moves the loss before health coverage": (
        set_series("total_rev_change_excluding_health_b", 1, -100.0), "must stay the same in all three runs",
        "Only health coverage moves"),
    "the multipliers' losses stop diverging": (
        flatten_the_gap_between_multipliers, "including 90%", "widens under 1.0, most at high shifts"),
    "only two states gain": (
        leave_two_gainers, "five largest gains must be gains", "lists the largest gains and losses"),
    "payroll taxes lose less than transfers cost": (
        set_row(employee_ss_tax_change_b=70.0), "payroll tax loss must exceed", "drive the loss"),
    "California's payroll taxes rise at 60%": (
        lambda d: d.payroll[60]["states"]["CA"].update({paper.WORKER_STATE: 15.0}),
        "payroll taxes must fall and its health costs rise at 60%", "pull the other way"),
    "California's health costs fall at 80%": (
        set_state(paper.STATE_HEALTH, -1.0, "CA", shift=80),
        "payroll taxes must fall and its health costs rise at 80%", "pull the other way"),
    "Washington's net gain exceeds its excise gain": (
        set_state(paper.TAX, 0.1, "WA"), "smaller than its excise gain", "Washington would lose rather than gain"),
    "the interactive page groups taxes by levying government": (
        align_the_page_lines, "the interactive page's lines must hold", "leaves workers' state payroll taxes out"),
    "the sweep leaves out a second health program": (
        programs(excluded=["co_omnisalud", "nj_njhps"]), "the only program left out", "leave Colorado's OmniSalud out"),
    "the sweep doesn't charge Extra Help to the federal government": (
        programs(federal=["assigned_aca_ptc", "basic_health_program"]), "must charge Extra Help",
        "we charge it to the federal government"),
    "the premium index moves": (
        set_row(40, medicaid_relative_index_max_abs_diff=0.01), "baseline value at 40%", "held at its baseline value"),
    "part of TANF stays off the states' books": (
        set_row(20, tanf_state_charge_change_b=0.0), "whole TANF change to the states at 20%",
        "every change in TANF benefits as a state cost"),
    "the data come from another release": (
        lambda d: bundle(d).update(runtime_dataset_uri="/data/another-release/file.h5"),
        "must come from the Microcosm US 2024 national release", "The runs use the Microcosm US 2024 national build"),
    "the runtime differs from the requirements file": (
        lambda d: bundle(d)["runtime_packages"].update({"policyengine-core": "3.49.28"}),
        "policyengine-core 3.49.25 against 3.49.28", "pins the runtime for Python 3.12"),
    "the sweep finds estates in the data": (
        lambda d: d.metadata.update(paper_facts={"estates": True}), "paper_facts.estates = True",
        "our data record no estates"),
    "the sweep finds inputs for Marketplace response": (
        lambda d: d.metadata.update(paper_facts={"marketplace_response_inputs": True}),
        "paper_facts.marketplace_response_inputs = True", "our data lack the inputs"),
    "the sweep finds long-term care at home": (
        lambda d: d.metadata.update(paper_facts={"home_long_term_care": True}),
        "paper_facts.home_long_term_care = True", "don't identify long-term care"),
    "the full-shift loss is $1.0 trillion": (
        lambda d: [d.scenarios[100].update({paper.TOTAL: -1020.0}),
                   d.lines[100].update({paper.FEDERAL: d.lines[100][paper.FEDERAL] + 40})],
        "must round to -$1.1 trillion", "minus 1.1 trillion"),
    "the federal full-shift loss is $1.3 trillion": (
        lambda d: d.lines[100].update({paper.FEDERAL: d.lines[100][paper.FEDERAL] - 250}),
        "must round to -$1.1 trillion", "minus 1.1 trillion"),
    "the loss peaks at a full shift": (
        set_total(90, 5.0), "must peak at 90%, not 100%", "instead of peaking at 90%"),
    "a middle tenth costs nothing": (
        set_total(40, 1.0), "must cost money: 40%", "until the last one raises net revenue"),
    "the second tenth costs the most": (
        set_total(20, -200.0), "the tenth ending at 20%", "The first tenth of labor income costs the most"),
    "the seventh tenth costs as much as the ones before": (
        set_total(70, -131.0), "must ease after 60%, not at 70%", "the tenths after that cost less"),
    "the states lose before health coverage at a full shift": (
        set_line(100, states_not_counting_health_change_b=-50.0), "from loss to gain once",
        "their loss turns into a gain"),
    "the states gain at 90%": (
        lambda d: d.lines[90].update({paper.STATES: 200.0}), "states must lose at every shift, including 90%",
        "They lose at every shift"),
    "localities lose at 40%": (
        set_row(40, local_transfers_change_b=50.0), "localities must gain at every shift, including 40%",
        "local governments rise slightly above zero"),
    "state unemployment taxes fall steadily": (
        set_payroll(paper.EMPLOYER_STATE, -2.0, 100), "must collapse in the last tenth", "barely moves these taxes"),
    "preferential-rate gains fall short of ordinary-rate losses": (
        set_row(fed_capital_gains_tax_change_b=140.0), "by under a tenth", "slightly more than the"),
    "preferential-rate gains far exceed ordinary-rate losses": (
        set_row(fed_capital_gains_tax_change_b=200.0), "by under a tenth", "slightly more than the"),
    "the EITC rises more than all refundable credits": (
        set_row(eitc_change_b=50.0), "the EITC must be part of", "in the earned income tax credit"),
    "the EITC rises at a full shift": (
        set_row(100, eitc_change_b=5.0), "must both fall at 100%", "the credits that require earnings shrink"),
    "health spending falls back at 50%": (
        set_row(50, health_change_b=1.0), "health must rise at every shift, including 50%",
        "Its spending rises at every shift"),
    "health is an eighth of the loss": (
        set_row(health_change_b=19.0), "health must be about a fifth", "about a fifth of the total"),
    "health is over a quarter of the loss": (
        set_row(health_change_b=40.0), "health must be about a fifth", "about a fifth of the total"),
    "premium tax credits fall at 20%": (
        set_row(20, premium_tax_credit_change_b=0.1), "must rise through 20% and fall after it",
        "Premium tax credits move differently"),
    "premium tax credits rise again at 60%": (
        set_row(60, premium_tax_credit_change_b=50.0), "must rise through 20% and fall after it",
        "Premium tax credits move differently"),
    "Vermont gains": (
        set_state(paper.NET, 1.0, "VT"), "the states that gain at 10% must be", "Six gain at a 10% shift"),
    "forty-four states lose": (
        set_state(paper.NET, 1.0, "VT"), "forty-five states lose, not 44", "Forty-five states lose"),
    "Ohio loses the most": (
        set_state(paper.NET, -5.0, "OH"), "not OH, IL, PA", "Illinois, Pennsylvania and Texas lose the most at 10%"),
    "the other gainers together outgain California": (
        lambda d: state(d.scenarios, 10, "MA").update({paper.NET: state(d.scenarios, 10, "MA")[paper.NET] + 2}),
        "more than the other gainers together", "exceeds the other five's combined"),
    "the District of Columbia loses at a full shift": (
        set_state(paper.NET, -5.0, "DC", shift=100), "the District of Columbia must gain at 100%",
        "states and the District of Columbia gain in all"),
    "Florida loses the most at a full shift": (
        set_state(paper.NET, -60.0, "FL", shift=100), "Texas must lose the most at 100%",
        "more than any other state at a full shift"),
    "Massachusetts gains more than New York at a full shift": (
        set_state(paper.NET, 40.0, "MA", shift=100), "New York must gain second most", "second only to California"),
    "a multiplier of 0.50 raises California's gain": (
        lambda d: d.midpoint["state_deltas"]["CA"].update({paper.NET: 9.0}), "must cut California's 10% gain",
        "cuts California's gain to"),
    "California's income tax falls back at 50%": (
        set_state(paper.TAX, 0.1, "CA", shift=50), "must rise at every shift, including 50%",
        "The income and use tax rises steeply"),
    "California loses at 40%": (
        set_state(paper.NET, -5.0, "CA", shift=40), "California must gain at 40% (0.22)",
        "the net line stays above zero at every shift"),
    "the District of Columbia loses on the interactive page": (
        set_state(paper.NET, -0.01, "DC"), "on the interactive page's lines",
        "states and the District of Columbia gaining"),
    "the sweep splits TANF by matching share": (
        programs(split_by_federal_matching=["chip", "medicaid_cost", "msp_cost", "tanf"]), "and nothing else",
        "We split Medicaid, CHIP and the Medicare Savings Programs"),
    "each run prices Medicaid from its own index": (
        programs(medicaid_priced_from_root_index=False), "must stay at its baseline value at 0%",
        "held at its baseline value"),
    "the bundle names a certifying release": (
        set_bundle(certified_by="policyengine 6.28.5"), "a certified pairing", "records the pairing as unverified"),
    "the bundle verifies the pairing": (
        set_bundle(compatibility_basis="certified"), "a certified pairing", "records the pairing as unverified"),
    "the run takes policyengine's own data file": (
        set_bundle(data_selection="certified_default"), "a certified pairing", "each run passes the file explicitly"),
    "the ninth decile loses the most dollars": (
        set_decile(9, delta_mean_net=-9e4), "eighth decile must lose the most dollars",
        "the eighth the largest decline in dollars"),
    "the net Gini rises more than the market Gini at 10%": (
        set_gini_rise("net_gini", 0.025, 10), "by at most a tenth, at 10%", "barely damp the rise"),
    "the market Gini prints a larger rise at a full shift": (
        set_gini_rise("market_gini", 0.325, 100), "must both rise the same, rounded", "at 100%, both rise"),
    "Texas's matching rate differs in the model": (
        lambda d: d.metadata.update(paper_facts={"tx_fmap_fy2027": 0.59}), "paper_facts.tx_fmap_fy2027 = 0.59",
        "falls from 59.83% to 58.54%"),
}


@pytest.mark.parametrize("name", FALSE_CASES)
def test_false_results_fail_with_their_sentence(name):
    change, reason, words = FALSE_CASES[name]
    results = saved_results()
    change(results)
    claims = collect(results)
    caught = [places for why, places in claims.failures if reason in why]
    assert caught, [why for why, _ in claims.failures]
    quoted = [line for places in caught for line in claims.quote(places)]
    assert any(words in line for line in quoted), quoted
    lines = SOURCE.splitlines()
    for places in caught:
        for number, sentence in places:
            assert sentence in lines[number - 1]
    with pytest.raises(paper.ClaimsError, match=re.escape(reason)):
        claims.finish()


@pytest.mark.parametrize("change, reason", [
    (set_row(household_tax_change_b=-30.0), "taxes less transfers must equal the 10% total"),
    (set_series(paper.TOTAL, 0, -150.0), "the 0.22 run must match the published one"),
    (set_series(paper.TOTAL, 1, -150.0), "summary total_rev_change_b at 0.5 must match its run"),
    (lambda d: d.summary.update(problems=["a run differs"]), "summary.json must hold sound runs"),
    (set_decile(9, decile=8), "expected deciles 1 to 10, once each"),
    (set_payroll(paper.WORKER_STATE, -9.0, 30), "employee_state_payroll_tax_change_b differs from the sweep at 30%"),
])
def test_saved_results_that_disagree_fail(change, reason):
    results = saved_results()
    change(results)
    assert any(reason in why for why, _ in collect(results).failures)


@pytest.mark.parametrize("value, sign, reason", [
    (5.0, -1, "wrong sign"), (-5.0, 1, "wrong sign"), (0.0, 1, "wrong sign"), (float("nan"), 1, "wrong sign"),
    (float("inf"), 1, "wrong sign"), (0.4, 1, "prints as zero"), ("nan", None, "not a number"),
])
def test_an_amount_the_text_cannot_print_fails(value, sign, reason):
    claims = paper.Claims("It falls {{< meta v.x >}} billion.")
    claims.put("x", value, sign)
    [(why, places)] = claims.failures
    assert reason in why and places == claims.used["x"]


def test_only_these_values_carry_no_direction():
    signs = {}
    put = paper.Claims.put

    def record(self, key, value, sign=None, digits=0):
        signs[key] = sign
        put(self, key, value, sign, digits)

    with patch.object(paper.Claims, "put", record):
        collect(saved_results())
    levels = {f"{name}{p}" for name in ("gini", "hgini") for p in (0, 10, 100)} | {"pov0", "pov10", "pov50"}
    assert {key for key, sign in signs.items() if sign is None} == levels | {
        "totpeak_shift", "stx_turn", "fedshare10", "fedshare100", "hlthshare10", "hlthshare100", "esi_lin_gap",
        "ngain10_page_states", "ngain100_states", "labor_t", "capital_t", "moved10_t", "capgrowth10", "capshare",
        "dec10_d1", "pe_version", "pe_us_version", "pe_core_version", "spm_version", "dataset_sha", "code_commit",
        "data_build", "data_pairing",
    }


def test_the_saved_results_pass_every_check():
    assert collect(saved_results()).failures == []


def test_one_error_lists_every_failure():
    results = saved_results()
    halve_the_net_gini_rise(results)
    certify(results)
    FALSE_CASES["Alaska's health costs fall"][0](results)
    FALSE_CASES["New York's spending falls"][0](results)
    with pytest.raises(paper.ClaimsError) as raised:
        paper.prose_values(**vars(results))
    message = str(raised.value)
    found = [int(number) for number in re.findall(r'^    line (\d+): "', message, re.M)]
    assert found == sorted(found) and len(set(found)) >= 4
    for words in ("health coverage costs rise", "its spending rises", "barely damp", "pairing as unverified"):
        assert words in message
    # Sentences print with their numbers, not the shortcodes that hold them.
    assert "{{<" not in message


def test_a_missing_field_doesnt_hide_other_failures():
    results = saved_results()
    halve_the_net_gini_rise(results)
    del results.scenarios[10]["fed_niit_change_b"]
    with pytest.raises(paper.ClaimsError) as raised:
        paper.prose_values(**vars(results))
    message = str(raised.value)
    assert "couldn't finish checking the 10% components: KeyError: 'fed_niit_change_b'" in message
    assert "niit10: the paper uses this value" in message
    assert "by at most a tenth" in message


def test_a_claim_without_a_sentence_doesnt_stop_the_build():
    # The paper compares the net investment income tax with nothing.
    results = saved_results()
    results.scenarios[10]["fed_niit_change_b"] = 5.0
    assert collect(results).failures == []


def test_a_check_fails_once_its_sentence_is_gone():
    text = SOURCE.replace("Taxes and transfers barely damp the rise in the conventional measure.", "")
    assert text != SOURCE
    reasons = [reason for reason, _ in collect(saved_results(), text).failures]
    assert len(reasons) == 1 and "the paper no longer says 'Taxes and transfers barely damp" in reasons[0]


def test_a_value_fails_once_no_sentence_uses_it():
    text = SOURCE.replace("{{< meta v.tx_fmap10 >}}", "7")
    assert text != SOURCE
    assert [reason for reason, _ in collect(saved_results(), text).failures] == [
        "tx_fmap10: no sentence uses this value, so drop it"
    ]


def test_an_uncertified_data_file_is_accepted_and_named_by_its_digest():
    results = saved_results()
    sha = "ab" * 32
    bundle(results)["runtime_dataset_sha256"] = sha
    claims = collect(results)
    assert claims.failures == []
    assert claims.values["dataset_sha"] == sha
    # The text names no certifying release and claims only what the run records.
    assert claims.values["data_build"] == "the Microcosm US 2024 national build"
    assert claims.values["data_pairing"] == (
        "The runs don't take this file from the policyengine 6.28.5 release manifest"
    )


@pytest.mark.parametrize("sha", [None, "", "6496cc43"])
def test_a_data_file_without_its_digest_fails(sha):
    results = saved_results()
    bundle(results)["runtime_dataset_sha256"] = sha
    assert any("must record the data file's SHA-256" in reason for reason, _ in collect(results).failures)


def test_unsaved_facts_are_flagged_until_the_sweep_saves_them():
    results = saved_results()
    needs = {flag["needs"] for flag in collect(results).flags}
    facts = {key: expected for key, expected, *_ in paper.PAPER_FACTS}
    assert {f"the sweep to save paper_facts.{key}" for key in facts} <= needs
    results.metadata["paper_facts"] = facts
    claims = collect(results)
    assert claims.failures == []
    assert not any("paper_facts" in flag["needs"] for flag in claims.flags)


def test_another_model_version_flags_the_sentences_that_describe_it():
    results = saved_results()
    assert not any(flag["needs"] == "a reading of the model" for flag in collect(results).flags)
    bundle(results)["runtime_packages"]["policyengine-us"] = "2.273.0"
    flagged = {flag["phrase"] for flag in collect(results).flags if flag["needs"] == "a reading of the model"}
    assert flagged == set(paper.MODEL_SENTENCES)


def test_nothing_is_written_when_a_claim_fails(tmp_path):
    with patch.object(paper, "TEXAS_FMAP", (0.5854, 0.5983)):
        with pytest.raises(paper.ClaimsError):
            paper.emit(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("path, change, reason", [
    (paper.PAYROLL, lambda run: run["metadata"]["policyengine_bundle"].update(model_version="2.0.0"),
     "the payroll run must use the sweep's data and model"),
    (paper.ESI / "summary.json", lambda run: run.update(shift_pct=20), "summary.json must match its three runs"),
    (paper.ESI / "sweep_full_esi_1.00.json", lambda run: run["scenarios"].pop(),
     "the full sweep at 1.0 must hold every shift"),
])
def test_runs_that_dont_belong_together_fail(tmp_path, path, change, reason):
    load = paper.load

    def altered(file):
        run = load(file)
        if file == path:
            change(run)
        return run

    with patch.object(paper, "load", altered), pytest.raises(paper.ClaimsError, match=re.escape(reason)):
        paper.emit(tmp_path)
    assert not list(tmp_path.iterdir())


def test_published_html_names_the_data_as_the_values_do():
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", WEB.read_text(encoding="utf-8")))
    text = html.unescape(text).replace("’", "'")
    values = collect(saved_results()).values
    assert f"The runs use {values['data_build']}, whose SHA-256 digest is {values['dataset_sha']}." in text
    assert f"{values['data_pairing']}, so each run passes the file explicitly" in text
