"""The Budget Lab comparison sets full-year amounts beside full-year amounts.

The Budget Lab publishes changes in fiscal-year 2030 receipts. Our estimates are
full-year 2030 taxes. ``reconcile_budget_lab.their_side`` converts theirs with
the full-year income changes that ``extract_budget_lab_income.py`` copies from
their second result workbook. These tests check that extract's source, the
accounting identities behind the conversion, and that no comparison mixes the
two periods.
"""

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
openpyxl = pytest.importorskip("openpyxl")

from analysis import emit_paper_values as emit  # noqa: E402
from analysis import extract_budget_lab_income as extractor  # noqa: E402
from analysis import reconcile_budget_lab as bridge  # noqa: E402
from analysis.website_exports import ai_scenarios_website_payload  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GRIDS = {"v1.0.0": bridge.JULY_WORKBOOK, "v1.0.1": bridge.THEIRS_PATH}
#: git blobs of the two committed extracts.
EXTRACT_BLOBS = {
    "v1.0.0": "d7db8eeb71c9cc897c5ff7e9d20b96cd159111db",
    "v1.0.1": "b353c393c77b6f914297fa8c91d64ff0d331e880",
}
VERSIONS = sorted(GRIDS)


def _extract_path(version):
    return Path(extractor.OUT) / extractor.SOURCES[version]["file"]


@pytest.fixture(scope="module", params=VERSIONS)
def version(request):
    return request.param


@pytest.fixture(scope="module")
def grid(version):
    return bridge.load_theirs(GRIDS[version])


@pytest.fixture(scope="module")
def sides(grid):
    return {cell.Index: bridge.their_side(cell) for cell in grid.itertuples()}


@pytest.fixture(scope="module")
def extract(version):
    return json.loads(_extract_path(version).read_text())


@pytest.fixture(scope="module")
def run():
    return json.loads(Path(bridge.OURS_PATH).read_text())


# --- Where the full-year amounts come from ---


def test_extract_names_its_source_and_is_unedited(version, extract):
    source, pinned = extract["source"], extractor.SOURCES[version]
    assert extractor.git_blob(_extract_path(version).read_bytes()) == EXTRACT_BLOBS[version]
    assert source["version"] == version
    assert source["git_blob"] == pinned["git_blob"]
    assert source["commit"] == pinned["commit"]
    assert source["url"] == (
        "https://github.com/Budget-Lab-Yale/AI-Fiscal/blob/"
        f"{pinned['commit']}/results/aggregates/ai_fiscal_2030_latest.xlsx"
    )
    assert source["license"].startswith("MIT")
    assert bridge.FULL_YEAR_INCOME[os.path.basename(GRIDS[version])] == pinned["file"]


def test_git_keeps_the_comparison_inputs():
    names = [s["file"] for s in extractor.SOURCES.values()]
    names += [os.path.basename(bridge.ADDITIONAL_MEDICARE_PATH), "fix_sizes.json"]
    for name in names:
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", f"analysis/outputs/{name}"],
            cwd=ROOT,
        ).returncode
        assert ignored == 1, name


def test_extract_reproduces_from_the_source_workbook(version):
    """Set AI_FISCAL_WORKBOOKS to a folder of <commit>.xlsx downloads to run it."""
    folder = os.environ.get("AI_FISCAL_WORKBOOKS")
    if not folder:
        pytest.skip("AI_FISCAL_WORKBOOKS is not set")
    workbook = Path(folder) / f"{extractor.SOURCES[version]['commit']}.xlsx"
    assert extractor.main([version, str(workbook), "--check"]) == 0


def _toy_workbook(path, income):
    book = openpyxl.Workbook()
    info = book.active
    info.title = "run_info"
    for row in (
        ("field", "value"),
        ("Generated", "today"),
        ("Tax-Simulator vintage", "1"),
    ):
        info.append(row)
    sheet = book.create_sheet("income_deltas")
    sheet.append(("scenario_id", "income_type", "baseline", "counterfactual", "delta"))
    for row in income:
        sheet.append(row)
    sheet = book.create_sheet("revenue_deltas")
    sheet.append(("scenario_id", "instrument", "baseline", "counterfactual", "delta"))
    for instrument in (*extractor.RECEIPTS, "revenues_vat"):
        sheet.append(("cell", instrument, 1.0, 3.0, 2.0))
    book.save(path)
    return path.read_bytes()


def test_extractor_reads_both_sheets_and_refuses_other_bytes(tmp_path, monkeypatch):
    pretax = ("cell", "pretax", 10.0, 14.0, 4.0)
    aftertax = ("cell", "aftertax", 8.0, 11.0, 3.0)
    content = _toy_workbook(tmp_path / "toy.xlsx", [pretax, aftertax])
    with pytest.raises(ValueError, match="expected git blob"):
        extractor.extract(content, "v1.0.1")

    def pin(content):
        source = dict(extractor.SOURCES["v1.0.1"], git_blob=extractor.git_blob(content))
        monkeypatch.setitem(extractor.SOURCES, "v1.0.1", source)

    pin(content)
    toy = extractor.extract(content, "v1.0.1")
    assert toy["full_year_income"]["cells"]["cell"]["aftertax"] == {
        "baseline": 8.0,
        "counterfactual": 11.0,
        "delta": 3.0,
    }
    assert toy["fiscal_year_receipts"]["cells"]["cell"] == dict.fromkeys(
        extractor.RECEIPTS, 2.0
    )
    for income in ([pretax], [pretax, pretax, aftertax]):
        content = _toy_workbook(tmp_path / "toy.xlsx", income)
        pin(content)
        with pytest.raises(ValueError, match="cell"):
            extractor.extract(content, "v1.0.1")


def test_full_year_income_must_come_from_the_grids_own_run():
    other = str(_extract_path("v1.0.0"))
    with pytest.raises(ValueError, match="receipts differ"):
        bridge.load_theirs(bridge.THEIRS_PATH, other)


def test_an_unknown_workbook_needs_its_extract_named(tmp_path):
    copy = tmp_path / "latest.xlsx"
    copy.write_bytes(Path(bridge.THEIRS_PATH).read_bytes())
    with pytest.raises(ValueError, match="name the extract"):
        bridge.load_theirs(copy)
    assert len(bridge.load_theirs(copy, _extract_path("v1.0.1"))) == 18


# --- The accounting, in all 18 cells of both releases ---


def test_income_changes_are_differences_from_one_baseline(extract):
    cells = extract["full_year_income"]["cells"]
    assert len(cells) == 18
    for kind in ("pretax", "aftertax"):
        assert len({cell[kind]["baseline"] for cell in cells.values()}) == 1
        for cell in cells.values():
            assert cell[kind]["delta"] == pytest.approx(
                cell[kind]["counterfactual"] - cell[kind]["baseline"], abs=1e-8
            )


def test_fiscal_year_side_is_what_they_publish(grid, sides):
    for cell in grid.itertuples():
        side = sides[cell.Index]["fiscal_year"]
        assert side["microsim_total"] == pytest.approx(cell.total, abs=1e-9)
        assert side["total"] == pytest.approx(cell.total_with_macro_cit, abs=1e-9)


def test_full_year_side_adds_up(grid, extract, sides):
    income = extract["full_year_income"]["cells"]
    for cell in grid.itertuples():
        side = sides[cell.Index]["full_year"]
        pretax, aftertax = (income[cell.Index][k]["delta"] for k in ("pretax", "aftertax"))
        assert side["iit_net"] == pytest.approx(pretax - aftertax, abs=1e-9)
        assert 0.75 * side["payroll"] == pytest.approx(cell.revenues_payroll_tax, abs=1e-9)
        assert side["microsim_total"] == side["iit_net"] + side["payroll"]
        assert side["total"] == side["microsim_total"] + side["cit"]


def test_corporate_estimate_covers_the_full_year_already(version, sides):
    """It is CBO's level times the full growth in capital income, in each cell."""
    params = pd.read_excel(GRIDS[version], sheet_name="cell_params", engine="openpyxl")
    level = bridge.their_anchors(GRIDS[version])["cit_b"]
    assert len(params) == 18
    for row in params.itertuples():
        both = sides[f"ai_{row.variant}_{row.share_mode}_{row.labor_scenario}_V1"]
        assert both["full_year"]["cit"] == both["fiscal_year"]["cit"]
        assert both["full_year"]["cit"] == pytest.approx(row.g_k * level, abs=1e-6)


def test_income_tax_splits_into_withheld_and_settled_tax(version, grid, sides):
    """Receipts are 0.75 of withheld tax plus all settled tax; a full year is both.

    The two workbooks give two equations, so each cell yields its settled tax.
    That tax should follow new capital income: with wages changed in proportion
    it is the same 6% of the new capital income in all six cells. A wrong period
    or a wrong cell on either side would break that.
    """
    params = pd.read_excel(GRIDS[version], sheet_name="cell_params", engine="openpyxl")
    flow = {
        f"ai_{r.variant}_{r.share_mode}_{r.labor_scenario}_V1": r.X_B
        for r in params.itertuples()
    }
    shares = []
    for cell in grid.itertuples():
        full = sides[cell.Index]["full_year"]["iit_net"] + cell.outlays_tax_credits
        withheld = (full - cell.revenues_income_tax) / (1 - bridge.WITHHELD_SHARE)
        settled = full - withheld
        assert 0 < settled < 0.1 * flow[cell.Index]
        if cell.labor == "S0":
            shares.append(settled / flow[cell.Index])
    assert len(shares) == 6
    assert all(0.060 < share < 0.064 for share in shares)


def test_payroll_conversion_matches_what_income_tax_on_wages_shows(sides):
    """The workbook gives payroll for the fiscal year only, so no second figure
    for its full-year level exists. Income tax gives a second route to the
    factor: changing only the spread of wages changes tax on wages, nearly all
    withheld, and receipts then move by three-quarters of the full-year change.
    """
    for variant in "SMR":
        for mode in "RF":
            base = sides[f"ai_{variant}_{mode}_S0_V1"]
            for wages in ("S2", "S3"):
                spread = sides[f"ai_{variant}_{mode}_{wages}_V1"]
                moved = {
                    (period, item): bridge.gap(spread[period], base[period], item)
                    for period in ("fiscal_year", "full_year")
                    for item in ("iit_net", "payroll")
                }
                for item, tolerance in (("iit_net", 0.01), ("payroll", 1e-9)):
                    assert moved["fiscal_year", item] / moved["full_year", item] == (
                        pytest.approx(bridge.WITHHELD_SHARE, abs=tolerance)
                    )


def test_all_of_their_payroll_change_comes_from_labor(version):
    """So all of it is on wages and self-employment income, which they withhold."""
    parts = pd.read_excel(GRIDS[version], sheet_name="revenue_decomp", engine="openpyxl")
    payroll = parts[parts["instrument"] == "revenues_payroll_tax"]
    assert len(payroll) == 18
    assert payroll["delta_capital"].abs().max() < 1e-9


#: Their Rapid amounts for the full year, $B: income tax, payroll, total.
RAPID_FULL_YEAR = {
    "v1.0.1": {
        "ai_R_R_S2_V1": (28.6, 71.4, 174.4),
        "ai_R_R_S0_V1": (147.0, 6.5, 227.9),
        "ai_R_R_S3_V1": (279.3, -64.0, 289.8),
        "ai_R_F_S0_V1": (312.3, 112.5, 459.0),
    },
    "v1.0.0": {
        "ai_R_R_S2_V1": (-2.4, 48.9, 130.5),
        "ai_R_R_S0_V1": (114.7, -15.1, 183.6),
        "ai_R_R_S3_V1": (245.7, -84.6, 245.1),
        "ai_R_F_S0_V1": (312.3, 112.5, 459.6),
    },
}


def test_rapid_amounts_match_an_independent_reading(version, sides):
    for scenario, expected in RAPID_FULL_YEAR[version].items():
        side = sides[scenario]["full_year"]
        found = tuple(round(side[k], 1) for k in ("iit_net", "payroll", "total"))
        assert found == expected, scenario


# --- No comparison mixes the periods ---


def test_comparing_a_fiscal_year_with_a_full_year_fails(run, grid):
    case = bridge.compare(run, grid, "Rapid", "expansive")
    for compare in (bridge.gap, bridge.ratio):
        assert compare(case["ours"], case["full_year"], "total")
        for ours in (case["ours"], case["full_year"]):
            with pytest.raises(ValueError, match="cannot compare"):
                compare(ours, case["fiscal_year"], "total")
            with pytest.raises(ValueError, match="cannot compare"):
                compare(case["fiscal_year"], ours, "total")


def _emitted(folder):
    folder.mkdir()
    emit.main(paper_dir=str(folder))
    values = dict(
        re.findall(
            r"\\newcommand\{\\gen(\w+)\}\{(.*)\}",
            (folder / "values_generated.tex").read_text(),
        )
    )
    tables = (folder / "tables_generated.tex").read_text().splitlines()
    return values, tables


def _moved(period):
    """their_side with one period's amounts moved, by an uneven factor so that
    ratios of two of their own amounts move too."""
    original = bridge.their_side

    def their_side(cell):
        both = original(cell)
        both[period] = {
            k: v if k == "period" else 3 * v + 1000 for k, v in both[period].items()
        }
        return both

    return their_side


def _changed(before, after):
    assert before.keys() == after.keys()
    return {name for name in before if before[name] != after[name]}


def test_published_receipts_reach_only_values_named_published(tmp_path, monkeypatch):
    values, tables = _emitted(tmp_path / "a")
    monkeypatch.setattr(bridge, "their_side", _moved("fiscal_year"))
    new_values, new_tables = _emitted(tmp_path / "b")
    changed = _changed(values, new_values)
    assert changed == {name for name in values if "Published" in name}
    lines = [a for a, b in zip(tables, new_tables, strict=True) if a != b]
    assert len(lines) == 1 and "as published" in lines[0]


def test_full_year_amounts_drive_every_comparison(tmp_path, monkeypatch):
    values, _ = _emitted(tmp_path / "a")
    monkeypatch.setattr(bridge, "their_side", _moved("full_year"))
    new_values, _ = _emitted(tmp_path / "b")
    changed = _changed(values, new_values)
    assert not any("Published" in name for name in changed)
    assert {
        "AtrTheirsTriplet",
        "BridgeExcessTriplet",
        "BridgeRatio",
        "BridgeRatioTriplet",
        "BridgeTheirsCboPct",
        "BridgeTheirsTotal",
        "IITGapTriplet",
        "IITRatio",
        "IITRatioProp",
        "KeptTheirsModPct",
        "KeptTheirsRapidPct",
        "KeptTheirsSlowPct",
        "PayrollFixedRapidExcessPct",
        "PayrollFixedRapidRatio",
        "PayrollGapTriplet",
        "PayrollMaxCellGap",
        "PayrollTripletTheirs",
        "RevBridgeTheirsNew",
        "RevBridgeTheirsOld",
        "SlowCompTheirsLowerPct",
        "TiltTheirsMod",
        "TiltTheirsRapid",
        "TiltTheirsSlow",
    } <= changed


def test_paper_ratios_recompute_from_the_two_sources(run, tmp_path):
    """The headline macros, rebuilt from the raw files without the bridge."""
    values, _ = _emitted(tmp_path / "a")
    income = json.loads(_extract_path("v1.0.1").read_text())["full_year_income"]["cells"]
    grid = pd.read_excel(
        bridge.THEIRS_PATH, sheet_name="revenue_grid_wide", engine="openpyxl"
    ).set_index("scenario_id")

    def theirs(scenario):
        cell = income[scenario]
        tax = cell["pretax"]["delta"] - cell["aftertax"]["delta"]
        published = grid.loc[scenario]
        return tax + published["revenues_payroll_tax"] / 0.75 + published["macro_cit_delta"]

    def ours(label, scenario):
        (row,) = (r for r in run["scenarios"] if r["scenario"]["label"] == label)
        credits = row["refundable_credits_change_b"] - row["state_refundable_credits_change_b"]
        tax = row["fed_income_tax_change_b"] - credits + row["payroll_change_b"]
        return tax + grid.loc[scenario, "macro_cit_delta"]

    headline = "ai_R_R_S3_V1"
    assert values["BridgeRatio"] == (
        f"{ours('Rapid / expansive', headline) / theirs(headline):.2f}"
    )
    fixed, tilted = "ai_R_F_S0_V1", "ai_R_R_S0_V1"
    assert values["KeptTheirsRapidPct"] == f"{100 * theirs(tilted) / theirs(fixed):.0f}"
    assert values["TiltTheirsRapid"] == f"{theirs(fixed) / theirs(tilted):.2f}"
    kept = ours("Rapid / proportional", tilted) / ours("Rapid / shares fixed", fixed)
    assert values["KeptMatchedRapidPct"] == f"{100 * kept:.0f}"
    # The share kept in the other two scenarios, which the memo's table prints too.
    for name, letter, macro in (("Slow", "S", "Slow"), ("Moderate", "M", "Mod")):
        fixed, tilted = f"ai_{letter}_F_S0_V1", f"ai_{letter}_R_S0_V1"
        kept = {
            "Theirs": theirs(tilted) / theirs(fixed),
            "Matched": ours(f"{name} / proportional", tilted)
            / ours(f"{name} / shares fixed", fixed),
        }
        for side, share in kept.items():
            assert values[f"Kept{side}{macro}Pct"] == f"{100 * share:.0f}"
    slow = 1 - theirs("ai_S_R_S2_V1") / theirs("ai_S_F_S0_V1")
    assert values["SlowCompTheirsLowerPct"] == f"{100 * slow:.0f}"


def test_other_runs_totals_are_the_sum_of_their_parts(run):
    """The two files that hold totals from runs we don't commit."""
    outputs = ROOT / "analysis" / "outputs"
    later = json.loads((outputs / "data_sensitivity.json").read_text())["later_build"]
    fixes = json.loads((outputs / "fix_sizes.json").read_text())["fixes"]
    once, cut = fixes["population_growth"], later["scaled_to_july"]
    name = "budget_lab_accounting_rapid"
    records = {
        "December": (later[f"{name}_parts_b"], later[f"{name}_b"]),
        **{
            key: (cut[key][f"{name}_parts_b"], cut[key][f"{name}_b"])
            for key in ("rent", "gains", "rent_and_gains")
        },
        **{
            side: (once[f"{name}_parts_b"][side], once[f"{name}_b"][side])
            for side in ("before", "after", "theirs")
        },
    }
    grid = bridge.load_theirs(bridge.THEIRS_PATH)
    for record, (parts, totals) in records.items():
        assert parts.keys() == totals.keys() == {"compressive", "proportional", "expansive"}
        for case, part in parts.items():
            assert part.keys() == {"iit_net", "payroll", "cit"}
            assert math.fsum(part.values()) == pytest.approx(
                totals[case], rel=0, abs=1e-9
            ), (record, case)
            sides = bridge.compare(run, grid, "Rapid", case)
            assert part["cit"] == sides["full_year"]["cit"], (record, case)
            # These two sides are committed elsewhere, so each part must match.
            source = {"before": "ours", "theirs": "full_year"}.get(record)
            if source:
                expected = {key: sides[source][key] for key in part}
                assert part == pytest.approx(expected, rel=0, abs=1e-6), (record, case)


def test_only_the_bridge_reads_their_receipts():
    """The paper and site code reaches their receipts through their_side, which
    labels the period. Reading a grid column would skip the check."""
    columns = (
        "revenues_income_tax",
        "outlays_tax_credits",
        "revenues_payroll_tax",
        "total_with_macro_cit",
    )
    for name in ("emit_paper_values.py", "website_exports.py"):
        source = (ROOT / "analysis" / name).read_text()
        for column in columns:
            assert column not in source, (name, column)


# --- The Additional Medicare Tax ---

AMOUNTS = {
    "Rapid / shares fixed": 6.0,
    "Rapid / compressive": -2.0,
    "Rapid / proportional": 1.0,
    "Rapid / expansive": 4.0,
}


@pytest.fixture
def medicare_file(run, tmp_path, monkeypatch):
    """A file with made-up amounts for this run."""
    path = tmp_path / "additional_medicare_tax.json"
    monkeypatch.setattr(bridge, "ADDITIONAL_MEDICARE_PATH", str(path))

    def write(amounts=AMOUNTS, **metadata):
        fields = {k: run["metadata"][k] for k in bridge.RUN_FIELDS}
        path.write_text(
            json.dumps(
                {
                    "metadata": {**fields, **metadata},
                    "additional_medicare_tax_change_b": amounts,
                }
            )
        )

    return write


def test_additional_medicare_is_optional(run, medicare_file):
    assert bridge.load_additional_medicare(run) is None
    medicare_file()
    assert bridge.load_additional_medicare(run) == AMOUNTS


def test_additional_medicare_must_come_from_the_same_run(run, medicare_file):
    for field in set(bridge.RUN_FIELDS) - {"certified_data_build_id"}:
        for value in ("another run", None):
            medicare_file(**{field: value})
            with pytest.raises(ValueError, match=field):
                bridge.load_additional_medicare(run)
    other = {"certified_data_build_id": None, "dataset_sha256": "0" * 64}
    for data, message in (
        ({"certified_data_build_id": "another build"}, "different data files"),
        ({"certified_data_build_id": None}, "doesn't record its data file"),
        (other, "different data files"),
        # A sha256 of its own overrides the release's build id.
        ({"dataset_sha256": "0" * 64}, "different data files"),
    ):
        medicare_file(**data)
        with pytest.raises(ValueError, match=message):
            bridge.load_additional_medicare(run)
    medicare_file(amounts={k: v for k, v in AMOUNTS.items() if "fixed" not in k})
    with pytest.raises(ValueError, match="shares fixed"):
        bridge.load_additional_medicare(run)


def test_additional_medicare_shows_both_ways(
    run, medicare_file, tmp_path, capsys, monkeypatch
):
    before, tables_before = _emitted(tmp_path / "a")
    assert not any("AddMed" in name for name in before)
    medicare_file()
    after, tables = _emitted(tmp_path / "b")
    # The comparison without the tax stays as it was.
    assert {k: v for k, v in after.items() if "AddMed" not in k} == before
    assert [t for t in tables if t not in tables_before] == [
        t for t in tables if t.startswith("This paper, with the Additional Medicare Tax")
    ]

    grid = bridge.load_theirs(bridge.THEIRS_PATH)
    for case in bridge.CASES:
        sides = bridge.compare(run, grid, "Rapid", case, AMOUNTS)
        for item, change in (("iit_net", 0), ("payroll", 1), ("total", 1)):
            moved = bridge.gap(sides["ours_with_additional_medicare"], sides["ours"], item)
            assert moved == pytest.approx(change * AMOUNTS[f"Rapid / {case}"], abs=1e-9)
    headline = bridge.compare(run, grid, "Rapid", "expansive", AMOUNTS)
    assert after["AddMedBridgeOursTotal"] == (
        f"{headline['ours_with_additional_medicare']['total']:+.0f}"
    )
    assert after["AddMedTriplet"] == "-2.0/+1.0/+4.0"

    capsys.readouterr()
    for source, found in ((bridge.OURS_PATH, True), (emit.JULY_INPUTS_FILE, False)):
        source = os.path.join(bridge.OUT, source)
        monkeypatch.setattr(sys, "argv", ["reconcile_budget_lab.py", source])
        bridge.main()
        assert ("payroll without" in capsys.readouterr().out) == found


# --- The site ---


def test_site_payload_carries_full_year_amounts(run):
    tax = ai_scenarios_website_payload(run)["metadata"]["rapidFederalTax"]
    grid = bridge.load_theirs(bridge.THEIRS_PATH)
    sides = bridge.compare(run, grid, "Rapid", "proportional")
    assert tax == {
        "oursFullYear": round(sides["ours"]["microsim_total"], 1),
        "budgetLabFullYear": round(sides["full_year"]["microsim_total"], 1),
        "budgetLabPublishedFiscalYear": round(sides["fiscal_year"]["microsim_total"], 1),
    }
    assert tax["budgetLabFullYear"] == 153.4
    assert json.loads(json.dumps(tax)) == tax
