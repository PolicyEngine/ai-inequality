"""Check the manuscript and publication without Quarto, PyYAML or plotting libraries."""

import html
import json
import re
from contextlib import ExitStack
from unittest import TestCase
from unittest.mock import patch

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
    assert used and not used - values.keys()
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
        metadata = self.inputs[0]
        programs = dict(metadata.get("health_tanf_programs") or {})
        without_extra_help = {
            **programs,
            "federal": [f for f in programs.get("federal", []) if f != "part_d_lis"],
        }
        with_extra_help = {
            **programs,
            "federal": [*without_extra_help["federal"], "part_d_lis"],
        }

        def illustration(row, federal_programs):
            with patch.dict(states, {"TX": row}), patch.dict(
                metadata, {"health_tanf_programs": federal_programs}
            ):
                return paper.prose_values(*self.inputs)["tx_fmap10"]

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
