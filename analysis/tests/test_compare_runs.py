"""Every published figure beside a rerun's, with each changed sign and rank."""

import csv
import hashlib
import io
import json
import subprocess
from pathlib import Path

import pytest

from analysis import compare_runs as runs
from analysis.compare_runs import Member, Place

ROOT = Path(__file__).resolve().parents[2]


def _column(name, figures, absent=()):
    return name, {("f.json", path): value for path, value in figures.items()}, list(absent)


def _state(code, field="net_b"):
    return ("states", Member("state", code), field)


def _compare(*columns, **options):
    return runs.compare([_column(*column) for column in columns], **options)


# ------------------------------------------------------------ what counts as a change


def test_a_figure_that_the_new_run_lacks_is_an_error():
    found = _compare(("published", {("a",): 1.0, ("b",): 2.0}), ("bridge", {("a",): 1.0, ("b",): 2.0}),
                     ("new", {("a",): 1.0}))
    assert found["errors"] == ["f.json: b: in published, missing from new"]
    table = io.StringIO()
    runs.write_table(found, table)
    assert "MISSING" in table.getvalue()


def test_a_figure_that_only_the_bridge_lacks_is_an_error_too():
    columns = (("published", {("a",): 1.0}), ("bridge", {}), ("new", {("a",): 1.0}))
    assert _compare(*columns)["errors"]
    assert not _compare(*columns, partial=["bridge"])["errors"]
    with pytest.raises(ValueError, match="middle"):
        _compare(*columns, partial=["new"])


def test_a_figure_first_published_in_a_middle_run_must_reach_the_new_one():
    found = _compare(("live", {}), ("paper", {("a",): 1.0}), ("new", {}))
    assert found["errors"] == ["f.json: a: in paper, missing from new"]


def test_a_retired_figure_needs_a_reason_and_a_match():
    columns = (("published", {("old",): 1.0}), ("new", {}))
    found = _compare(*columns, retired={"f.json: old": "the July inputs are archived"})
    assert not found["errors"]
    assert found["retired"] == [
        {"figure": "f.json: old", "reason": "the July inputs are archived"}
    ]
    assert _compare(*columns, retired={"f.json: other": "typo"})["errors"] == [
        "f.json: old: in published, missing from new", "retired pattern matches no figure: f.json: other",
    ]


def test_each_sign_change_names_its_step():
    found = _compare(
        ("published", {("model",): 1.0, ("data",): 1.0, ("back",): 1.0, ("same",): 1.0}),
        ("bridge", {("model",): -1.0, ("data",): 1.0, ("back",): -1.0, ("same",): 9.0}),
        ("new", {("model",): -2.0, ("data",): -1.0, ("back",): 1.0, ("same",): 0.1}),
    )
    assert {c["figure"]: (c["steps"], c["lasts"]) for c in found["signs"]} == {
        "model": (["published to bridge"], True),
        "data": (["bridge to new"], True),
        "back": (["published to bridge", "bridge to new"], False),
    }


@pytest.mark.parametrize("before, after, changed", [
    (0.0, 9e-7, False), (-9e-7, 9e-7, False), (0.0, 2e-6, True), (0.5, 0.0, True),
])
def test_rounding_is_no_sign_change_but_leaving_zero_is(before, after, changed):
    found = _compare(("published", {("a",): before}), ("new", {("a",): after}))
    assert bool(found["signs"]) is changed


def test_changed_ranks_name_the_new_top_and_everyone_who_moved():
    found = _compare(
        ("published", {_state("CA"): 3.0, _state("MA"): 2.0, _state("NY"): -1.0}),
        ("new", {_state("CA"): 2.0, _state("MA"): 3.0, _state("NY"): -5.0}),
    )
    (change,) = found["ranks"]
    assert change["figure"] == "states / each state / net_b"
    assert change["highest"] == {"published": ["CA"], "new": ["MA"]}
    assert change["lowest"] == {"published": ["NY"], "new": ["NY"]}
    assert change["moved"] == {"CA": {"published": 1, "new": 2}, "MA": {"published": 2, "new": 1}}
    assert not found["signs"]


def test_changes_that_last_come_first():
    columns = [
        ("published", {("a",): 1.0, ("b",): 1.0, ("t",): "CA", ("u",): "CA"}),
        ("bridge", {("a",): -1.0, ("b",): 1.0, ("t",): "NY", ("u",): "CA"}),
        ("new", {("a",): 1.0, ("b",): -1.0, ("t",): "CA", ("u",): "NY"}),
    ]
    found = _compare(*columns)
    for kind, order in (("signs", ["b", "a"]), ("texts", ["u", "t"])):
        assert [(c["figure"], c["lasts"]) for c in found[kind]] == [(order[0], True), (order[1], False)]
    back = _compare(
        ("published", {_state("CA"): 3.0, _state("MA"): 2.0}),
        ("bridge", {_state("CA"): 1.0, _state("MA"): 2.0}),
        ("new", {_state("CA"): 3.0, _state("MA"): 2.0}),
    )
    assert [c["lasts"] for c in back["ranks"]] == [False]


def test_a_study_needs_two_columns_with_their_own_names():
    one = ("published", {("a",): 1.0})
    for columns in ((one,), (one, one)):
        with pytest.raises(ValueError, match="at least two columns, each once"):
            _compare(*columns)


def test_two_figures_under_one_name_are_refused(tmp_path):
    row = {"shift_pct": 10, "lines": 1.0}
    path = tmp_path / "src/data/revenueLines.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"lines": [row, row]}))
    with pytest.raises(ValueError, match="twice"):
        runs.read_figures(Place(tmp_path), "shift")


def test_a_tie_shares_a_rank():
    found = _compare(
        ("published", {_state("CA"): 1.0, _state("MA"): 1.0 + 1e-9}),
        ("new", {_state("CA"): 1.0 + 1e-9, _state("MA"): 1.0}),
    )
    assert not found["ranks"]


def test_lines_of_one_national_total_rank_against_each_other():
    ten = Member("shift", "10%")
    found = _compare(
        ("published", {(ten, "snap_change_b"): 9.0, (ten, "eitc_change_b"): 6.0}),
        ("new", {(ten, "snap_change_b"): 5.0, (ten, "eitc_change_b"): 6.0}),
    )
    assert [c["figure"] for c in found["ranks"]] == ["10% / each revenue and spending line"]


def test_changed_texts_are_listed():
    found = _compare(("published", {("first who",): "CA"}), ("new", {("first who",): "NY"}))
    assert [c["values"] for c in found["texts"]] == [{"published": "CA", "new": "NY"}]


def test_a_number_that_becomes_text_is_an_error():
    found = _compare(("published", {("a",): 1.0}), ("new", {("a",): "n/a"}))
    assert "a number in one run and text in another" in found["errors"][0]


# --------------------------------------------------------------------- readers


@pytest.mark.parametrize("name, text, expected", [
    ("genRapidPropRev", "+273", [("", 273.0)]),
    ("genRapidPropPovPp", "-0.17", [("", -0.17)]),
    ("genSSCap", "214,200", [("", 214200.0)]),
    ("genBridgeTripletOurs", "+262/+303/+347", [(" 1", 262.0), (" 2", 303.0), (" 3", 347.0)]),
    ("genStateFirst", "CA +11.6", [(" who", "CA"), ("", 11.6)]),
    ("genZeroStatesList", "Florida and Wyoming", [("", "Florida and Wyoming")]),
    ("genRapidShareKeptPct", "46", [("", 46.0)]),
    ("genModelVersion", "1.764.6", [("", "1.764.6")]),
    ("code_commit", "3176491", [("", "3176491")]),
    ("dec10_d1", "−0.2", [("", -0.2)]),
])
def test_printed_values(name, text, expected):
    assert runs.parse_value(name, text) == expected


def test_the_papers_values_file():
    text = 'v:\n  tot10: "152"\n  dec10_d5_usd: "3,705"\n  pe_version: "6.28.5"\n'
    assert dict(runs.yaml_figures(text, None)) == {
        ("tot10",): 152.0, ("dec10_d5_usd",): 3705.0, ("pe_version",): "6.28.5",
    }
    with pytest.raises(ValueError, match="can't read"):
        list(runs.yaml_figures("v:\n  a:\n    - 1\n", None))


def test_every_value_in_the_older_paper_is_read():
    text = (ROOT / "paper/values_generated.tex").read_text()
    names = {path[0].split(" ")[0] for path, _ in runs.tex_figures(text, None)}
    assert len(names) == text.count("\\newcommand{") > 200


# ---------------------------------------------------------- the committed results


@pytest.fixture(scope="module")
def published():
    """Each study's figures from this checkout."""
    place = Place(ROOT)
    return {study: runs.read_figures(place, study) for study in runs.STUDIES}


def test_the_committed_files_cover_both_studies(published):
    for study, files in (
        ("shift", {runs.SWEEP, "src/data/revenueLines.json",
                   "analysis/outputs/esi_sensitivity/summary.json"}),
        ("scenarios", {runs.SCENARIOS, "src/data/stateExposureData.json",
                       "analysis/outputs/additional_medicare_tax.json",
                       "analysis/outputs/data_sensitivity.json", "paper/values_generated.tex"}),
    ):
        assert files <= {file for file, _ in published[study][0]}


def _numbers(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _numbers(value, (*path, key))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _numbers(value, (*path, i))
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        yield path, node


@pytest.mark.parametrize("study, file", [("shift", runs.SWEEP), ("scenarios", runs.SCENARIOS)])
def test_no_result_field_is_left_out_unnoticed(published, study, file):
    """Every numeric field in a result row is a figure or is skipped by name."""
    held = {str(path[-1]) for name, path in published[study][0] if name == file}
    run = json.loads((ROOT / file).read_text())
    for row in run["scenarios"]:
        for path, _ in _numbers(row):
            named = [part for part in path if isinstance(part, str)]
            if any(runs.SKIPPED.search(part) for part in named) or path[0] in ("scenario", "shift_pct"):
                continue
            if study == "shift" and named == ["market_income_change_b"]:
                continue
            assert named[-1] in held or isinstance(path[-1], int), path


def test_the_figures_carry_the_published_sizes(published):
    figures = published["scenarios"][0]
    rapid = Member("scenario", "Rapid / proportional")
    assert round(figures[runs.SCENARIOS, (rapid, "total_rev_change_b")]) == 273
    change = figures[runs.SCENARIOS, (rapid, "spm_poverty_rate, change from baseline")]
    assert round(100 * change, 2) == -0.17
    against = ("against the Budget Lab", rapid, "ours over theirs less one, microsim_total")
    assert round(100 * figures[runs.SCENARIOS, against]) == 49
    shift = published["shift"][0]
    ten = Member("shift", "10%")
    assert shift[runs.SWEEP, (ten, "cents lost for each dollar moved")] == pytest.approx(12.95, abs=0.01)


def test_the_page_prints_no_scenario_field_that_the_table_lacks(published):
    """The wage at which a wider or narrower spread leaves pay unchanged, among others."""
    figures = published["scenarios"][0]
    rapid = Member("scenario", "Rapid / compressive")
    assert figures[runs.SCENARIOS, (rapid, "diagnostics", "labor_crossover_income")] == (
        pytest.approx(146_169, abs=1)
    )
    held = {round(value, 9) for value in figures.values() if not isinstance(value, str)}
    page = json.loads((ROOT / "src/data/aiScenariosData.json").read_text())
    for path, value in _numbers(page["scenarios"]):
        assert round(value, 9) in held, path


def test_income_groups_are_ranked():
    def group(name):
        return ("market", "groups", Member("group", name), "capital_share")

    found = _compare(("published", {group("Top 1%"): 3.0, group("Bottom 10%"): 2.0}),
                     ("new", {group("Top 1%"): 1.0, group("Bottom 10%"): 2.0}))
    assert [c["figure"] for c in found["ranks"]] == ["market / groups / each group / capital_share"]


def test_payroll_taxes_from_another_run_are_refused():
    row = {"shift_pct": 10, "employee_state_payroll_tax_change_b": -3.0}
    taxes = dict(zip(runs.STATE_PAYROLL, (-3.0, -2.0, -0.5)))
    payroll = {"scenarios": [{"shift_pct": 10, "states": {"NY": taxes}}]}
    assert runs.own_payroll_taxes(payroll, row) == {"NY": -5.5}
    with pytest.raises(ValueError, match="not one run"):
        runs.own_payroll_taxes(payroll, {**row, "employee_state_payroll_tax_change_b": -3.1})


@pytest.mark.parametrize("metadata", [
    {}, {"country_model_version": "2.0.0"}, {"certified_data_artifact_sha256": "a"},
])
def test_a_result_without_its_engine_and_data_has_no_identity(metadata):
    with pytest.raises(ValueError, match="doesn't name"):
        runs.run_identity({"metadata": metadata})


def test_figures_the_paper_derives_from_a_sweep(tmp_path):
    def row(shift, total, market, net):
        return {"shift_pct": shift, "total_rev_change_b": total, "market_gini": market,
                "net_gini": net, "employee_state_payroll_tax_change_b": -0.3,
                "state_deltas": {"NY": {"state_net_change_b": 0.4}}}

    sweep = {"metadata": {"baseline_facts": {"positive_labor_income_t": 10.0}},
             "scenarios": [row(0, 0.0, 0.5, 0.4), row(10, -120.0, 0.53, 0.42),
                           row(20, -230.0, 0.57, 0.45)]}
    taxes = dict(zip(runs.STATE_PAYROLL, (-0.3, -0.2, -0.1)))
    path = tmp_path / runs.PAYROLL
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"scenarios": [
        {"shift_pct": shift, "states": {"NY": taxes}} for shift in (10, 20)]}))
    figures = dict(runs.sweep_figures(sweep, Place(tmp_path)))
    twenty = Member("shift", "20%")
    for name, value in (
        (("cents lost for each dollar moved",), 11.5),
        (("market Gini's rise less net Gini's",), 0.02),
        (("total_rev_change_b, change from the shift before",), -110.0),
        (("net_gini, change from baseline",), 0.05),
        (("state change with its own payroll taxes", Member("state", "NY")), -0.2),
    ):
        assert figures[(twenty, *name)] == pytest.approx(value), name


def test_the_budget_lab_comparison_follows_the_runs_inputs(published):
    names = {path[-1] for file, path in published["scenarios"][0] if file == runs.SCENARIOS}
    assert {"our tax on added capital income", "our added capital income"} <= names
    run = json.loads((ROOT / runs.SCENARIOS).read_text())
    run["metadata"]["budget_lab_version"] = "v9"
    with pytest.raises(ValueError, match="no Budget Lab results for v9"):
        list(runs.budget_lab_figures(run))


def _edited(published, edits):
    figures = dict(published["scenarios"][0])
    for key, value in edits.items():
        assert key in figures
        figures[key] = value
    return runs.compare([("published", published["scenarios"][0], []),
                         ("bridge", published["scenarios"][0], []), ("new", figures, [])])


def test_the_same_run_changes_nothing(published):
    found = _edited(published, {})
    assert not any(found[kind] for kind in ("errors", "signs", "ranks", "texts", "added"))


def test_a_scenario_that_changes_direction_is_listed_on_its_own(published):
    slow = Member("scenario", "Slow / proportional")
    poverty = (runs.SCENARIOS, (slow, "spm_poverty_rate, change from baseline"))
    revenue = (runs.SCENARIOS, (slow, "total_rev_change_b"))
    payroll = (runs.SCENARIOS, (Member("scenario", "Rapid / proportional"), "payroll_change_b"))
    found = _edited(published, {poverty: -0.001, revenue: -2.0, payroll: -1.0})
    listed = {c["figure"] for c in runs.changed_directions(found)}
    assert listed == {
        "Slow / proportional / total_rev_change_b",
        "Slow / proportional / spm_poverty_rate, change from baseline",
    }
    assert len(found["signs"]) == 3
    assert all(c["steps"] == ["bridge to new"] for c in found["signs"])
    printed = runs.report("scenarios", found)
    assert "Scenarios that change direction in revenue or poverty: 2" in printed


def test_the_table_has_one_row_for_each_published_figure(published):
    found = _edited(published, {})
    handle = io.StringIO()
    runs.write_table(found, handle)
    rows = list(csv.reader(io.StringIO(handle.getvalue())))
    assert rows[0] == ["file", "figure", "published", "bridge", "new", "published to bridge",
                       "bridge to new", "published to new", "changed"]
    assert len(rows) - 1 == len(published["scenarios"][0])


# ---------------------------------------------------------------------- places


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "a.json").write_text(json.dumps(_record(country_model_version="2.0.0")))
    git("add", "a.json")
    git("commit", "-q", "-m", "one")
    (tmp_path / "a.json").write_text(json.dumps(_record(country_model_version="3.0.0")))
    return tmp_path


def test_a_place_reads_a_folder_or_a_revision(repo):
    folder, revision = Place(repo), Place("git:HEAD", root=repo)
    assert "policyengine-us 3.0.0" in folder.stamp("a.json")
    assert "policyengine-us 2.0.0" in revision.stamp("a.json")
    for place in (folder, revision):
        assert place.read_optional("b.json") is None
        with pytest.raises(FileNotFoundError):
            place.read("b.json")


def test_a_wrong_place_is_refused(repo):
    with pytest.raises(ValueError, match="no such revision"):
        Place("git:nowhere", root=repo)
    with pytest.raises(ValueError, match="no such folder"):
        Place(repo / "nowhere")


def _record(**changes):
    return {"metadata": {"country_model_version": "1", "dataset_sha256": "a" * 64, **changes}}


def test_current_run_identity_and_joined_stamp(tmp_path):
    doc = _record(state_groups={"code_commit": "123456789"})
    (tmp_path / "run.json").write_text(json.dumps(doc))
    stamp = Place(tmp_path).stamp("run.json")
    assert "aaaaaaaaaaaa" in stamp and "1234567" in stamp
    assert runs.run_identity(doc) == ("1", "a" * 64)
    with pytest.raises(ValueError, match="dataset_sha256"):
        runs.run_identity(_record(policyengine_bundle={"runtime_dataset_sha256": "b" * 64}))
    with pytest.raises(ValueError, match="engine"):
        runs.run_identity(_record(country_model_version=" "))
    meta = {"country_model_version": "1", "certified_data_artifact_sha256": "b" * 64}
    with pytest.raises(ValueError, match="sha256"):
        runs.run_identity({"metadata": meta})
    meta["certified_data_build_id"] = "build"
    assert runs.run_identity({"metadata": meta}) == ("1", "b" * 64)


@pytest.mark.parametrize("file", [
    runs.PAYROLL, runs.CHARTS, "src/data/stateExposureData.json",
    "analysis/outputs/data_sensitivity.json", "analysis/outputs/fix_sizes.json",
])
def test_companion_record(file):
    for other in (_record(country_model_version="2"), _record(dataset_sha256="b" * 64)):
        with pytest.raises(ValueError, match="not one run"):
            runs.check_record(file, other, _record())
    runs.check_record(file, _record(), _record(), new=True)
    if file in runs.NO_RECORD:
        runs.check_record(file, {}, _record())
    with pytest.raises(ValueError, match="engine"):
        runs.check_record(file, {}, _record(), new=True)


def test_json_inventory_and_sampling(published):
    sources = {file for _, file, _ in runs.SOURCES}
    for folder in ("analysis/outputs", "src/data"):
        for path in (ROOT / folder).rglob("*.json"):
            name = str(path.relative_to(ROOT))
            assert (name in sources) != (name in runs.NOT_COMPARED), name
    figures = published["scenarios"][0]
    assert any(file == runs.TRANSFER for file, _ in figures)
    for key in ("clusters", "clusters_that_move"):
        assert ("analysis/outputs/data_sensitivity.json", (key,)) in figures


@pytest.mark.parametrize("health", [True, False])
def test_page_bands(health):
    row = {"shift_pct": 10, "fed_income_tax_before_refundable_credits_change_b": 20,
           "dependent_income_tax_change_b": 1, "refundable_credits_change_b": 6,
           "state_refundable_credits_change_b": 2, "local_refundable_credits_change_b": 1,
           "benefits_change_b": 10, "state_benefits_change_b": 3, "local_benefits_change_b": 1,
           "tanf_change_b": 2, "employer_payroll_change_b": 3, "employee_ss_tax_change_b": 1,
           "employee_medicare_tax_change_b": 2, "self_employment_tax_change_b": 1,
           "state_deltas": {"NY": {"state_tax_before_refundable_credits_change_b": 9,
               "state_refundable_credits_change_b": 2, "state_benefits_change_b": 3,
               "tanf_in_state_benefits_change_b": 1, "tanf_change_b": 2, "state_health_change_b": 4}}}
    if health:
        row["federal_health_change_b"] = 5
    bands = list(runs._chart(row))
    federal = {p[-1]: v for p, v in bands if p[1] == "federal chart"}
    state = {p[-1]: v for p, v in bands if p[1] == "state chart"}
    assert federal == {"rev_fed_income_tax_net": 18, "rev_payroll_all": 7,
                       "rev_fed_benefits": -4 if health else -6, "revenue": 16 if health else 19,
                       **({"rev_fed_health": -5} if health else {})}
    assert state == {"rev_state_income_tax_net": 7, "rev_state_benefits": -2 if health else -3,
                     "revenue": -1 if health else 4,
                     **({"rev_state_tanf": -2, "rev_state_health": -4} if health else {})}


def test_both_transfer_names_feed_one_figure(tmp_path):
    for file in (runs.TRANSFER, runs.PUBLISHED_TRANSFER):
        folder = tmp_path / Path(file).stem
        path = folder / file
        path.parent.mkdir(parents=True)
        main = json.loads((ROOT / runs.SCENARIOS).read_text())
        main["metadata"].update(_record()["metadata"])
        (folder / runs.SCENARIOS).write_text(json.dumps(main))
        path.write_text(json.dumps({**_record(), "baseline_totals": {"snap": 2}}))
        figures, absent = runs.read_figures(Place(folder), "scenarios")
        assert figures[runs.TRANSFER, ("baseline_totals", "snap")] == 2.0
        assert runs.TRANSFER not in absent


def test_joined_payroll_cannot_borrow_the_sweeps_total(tmp_path):
    sweep = _record(baseline_facts={"positive_labor_income_t": 1})
    sweep["scenarios"] = [{"shift_pct": 0}]
    for file, doc in [(runs.SWEEP, sweep), (runs.PAYROLL, _record(dataset_sha256="b" * 64))]:
        path = tmp_path / file
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="state_payroll_by_state.*not one run"):
        runs.read_figures(Place(tmp_path), "shift")


def test_tilt_costs():
    rows = [{"scenario": {"name": "X", "hold_shares_fixed": fixed, "inequality": "proportional"},
             "total_rev_change_b": rev, "market_income_change_b": market}
            for fixed, rev, market in [(True, 4, 10), (False, 6, 5)]]
    assert {p[-1]: v for p, v in runs._tilt(rows)} == {"revenueCostB": -2, "marketIncomeCostB": 5}


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_names_file_and_figure(tmp_path, value):
    with pytest.raises(ValueError, match="amount"):
        list(runs.flatten({"amount": value}))
    (tmp_path / "file.json").write_text(json.dumps({"amount": value}))
    with pytest.raises(ValueError, match="file.json.*amount"):
        Place(tmp_path).read("file.json")
    with pytest.raises(ValueError, match="amount"):
        runs.parse_value("amount", str(value))


def test_partial_column_cannot_hide_a_rank_change():
    a, b, c = map(_state, ("NY", "CA", "MA"))
    result = _compare(("old", {a: 3., b: 2., c: 1.}), ("mid", {b: 1., c: 2.}),
                      ("new", {a: 0., b: 2., c: 1.}), partial=["mid"])
    rank, = result["ranks"]
    assert rank["lasts"] and rank["moved"]["NY"]["new"] == 3
    assert rank["steps"] == ["old to mid", "mid to new"]
    assert rank["pair_ranks"]["old to mid"]["CA"] == [1, 2]
    assert rank["pair_ranks"]["old to new"]["CA"] == [2, 1]


def test_empty_first_place_and_bad_retirements(tmp_path):
    args = ["--shift", f"old={tmp_path}", "--shift", f"new={tmp_path}"]
    assert runs.main(args) == 1
    path = tmp_path / "retired.json"
    for pattern, reason in [("unknown: a", "gone"), (runs.SWEEP + ": a", " ")]:
        path.write_text(json.dumps({pattern: reason}))
        with pytest.raises(ValueError, match="source|reason"):
            runs.main([*args, "--retired", str(path)])


def test_the_command_fails_on_a_missing_file(tmp_path, capsys):
    before, after = tmp_path / "before", tmp_path / "after"
    source = ROOT / runs.SWEEP
    for folder in (before, after):
        (folder / runs.SWEEP).parent.mkdir(parents=True)
        (folder / runs.SWEEP).write_bytes(source.read_bytes())
    arguments = ["--shift", f"published={before}", "--shift", f"new={after}"]
    out, changes = tmp_path / "table.csv", tmp_path / "changes.json"
    assert runs.main([*arguments, "--out", str(out), "--json", str(changes)]) == 0
    assert "policyengine-us 2.201.4" in capsys.readouterr().out
    assert json.loads(changes.read_text())["shift"]["errors"] == []
    assert len(out.read_text().splitlines()) > 1000
    (after / runs.SWEEP).unlink()
    assert runs.main(arguments) == 1


def test_the_published_files_match_themselves(capsys):
    for study in runs.STUDIES:
        assert runs.main([f"--{study}", f"a={ROOT}", f"--{study}", f"b={ROOT}"]) == 0


def test_the_rank_line_names_the_leaders_in_the_columns_order():
    a, b = _state("CA"), _state("MA")
    found = _compare(("published", {a: 3., b: 2.}), ("bridge", {a: 3., b: 2.}), ("new", {a: 1., b: 2.}))
    assert "highest: CA, then CA, then MA" in runs.report("shift", found)


def test_a_rank_step_skips_a_column_without_the_file():
    a, b = _state("CA"), _state("MA")
    found = _compare(("live", {a: 3., b: 2.}), ("paper", {}), ("bridge", {a: 1., b: 2.}),
                     ("new", {a: 1., b: 2.}), partial=["paper"])
    assert found["ranks"][0]["steps"] == ["live to bridge"]


@pytest.mark.parametrize("study, file, document", [
    ("scenarios", "src/data/stateExposureData.json", {"dataset_sha256": "b" * 64}),
    ("scenarios", runs.TRANSFER, {"country_model_version": "2"}),
    ("scenarios", "src/data/stateExposureData.json", {"metadata": {
        "country_model_version": "1.764.6", "certified_data_build_id": "another"}}),
    ("scenarios", "analysis/outputs/data_sensitivity.json", {"policyengine_us": "2"}),
    ("shift", "src/data/revenueLines.json", {"provenance": {"country_model_version": "2"}}),
    ("shift", "src/data/revenueLines.json", {"provenance": {
        "country_model_version": "2.201.4", "sweep_sha256": "b" * 64}}),
])
def test_a_companion_of_another_run_stops_the_reader(tmp_path, study, file, document):
    main = runs.SWEEP if study == "shift" else runs.SCENARIOS
    if len(document) == 1 and document.keys() <= {"dataset_sha256", "country_model_version"}:
        engine, data = runs.run_identity(Place(ROOT).read(main))
        document = {"metadata": {
            "country_model_version": engine, "dataset_sha256": data, **document}}
    for path, text in ((main, (ROOT / main).read_text()), (file, json.dumps(document))):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    with pytest.raises(ValueError, match="not one run|data sha256"):
        runs.read_figures(Place(tmp_path), study)


def test_the_command_holds_the_last_column_to_the_record(tmp_path):
    sweep = json.loads((ROOT / runs.SWEEP).read_text())
    sweep["metadata"]["run_date"] = "2030-01-01"
    for path, data in ((runs.SWEEP, json.dumps(sweep).encode()),
                       (runs.CHARTS, (ROOT / runs.CHARTS).read_bytes())):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(data)
    with pytest.raises(ValueError, match="incomeDistributionData"):
        runs.main(["--shift", f"old={ROOT}", "--shift", f"new={tmp_path}"])


def _repeat(folder, **changed):
    """A copy of the published sweep, with companions given as JSON."""
    files = {runs.SWEEP: (ROOT / runs.SWEEP).read_bytes(),
             **{getattr(runs, name): json.dumps(doc).encode() for name, doc in changed.items()}}
    for path, data in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(data)
    return Place(folder)


def test_a_changed_companion_beside_the_published_sweep_needs_a_record(tmp_path):
    charts = json.loads((ROOT / runs.CHARTS).read_text())
    charts["added"] = 1
    place = _repeat(tmp_path, CHARTS=charts)
    with pytest.raises(ValueError, match="incomeDistributionData"):
        runs.read_figures(place, "shift", published=Place(ROOT))


@pytest.mark.parametrize("made_from", [None, ""])
def test_a_new_runs_revenue_lines_must_name_their_sweep(tmp_path, made_from):
    lines = json.loads((ROOT / runs.REVENUE_LINES).read_text())
    lines["provenance"]["sweep_sha256"] = made_from
    place = _repeat(tmp_path, REVENUE_LINES=lines)
    with pytest.raises(ValueError, match="sweep_sha256 is missing"):
        runs.read_figures(place, "shift", published=Place(ROOT))


def test_the_sweeps_hash_covers_its_own_bytes(tmp_path):
    sweep = (ROOT / runs.SWEEP).read_bytes().replace(b"\n", b"\r\n")
    lines = json.loads((ROOT / runs.REVENUE_LINES).read_text())
    lines["provenance"]["sweep_sha256"] = hashlib.sha256(sweep).hexdigest()
    place = _repeat(tmp_path, REVENUE_LINES=lines)
    (tmp_path / runs.SWEEP).write_bytes(sweep)
    assert runs.read_figures(place, "shift")[0]


def test_the_multiplier_summary_must_repeat_its_sweep(tmp_path):
    summary = json.loads((ROOT / runs.ESI_SUMMARY).read_text())
    summary["published"]["total_rev_change_b"] += 1
    place = _repeat(tmp_path, ESI_SUMMARY=summary)
    with pytest.raises(ValueError, match="summary.json: the sweep's total_rev_change_b"):
        runs.read_figures(place, "shift")


@pytest.mark.parametrize("fault", ["missing", "different", "whitespace"])
def test_summary_sweep_bytes(tmp_path, fault):
    summary = Place(ROOT).read(runs.ESI_SUMMARY)
    sweep = (ROOT / runs.SWEEP).read_bytes()
    if fault != "missing":
        summary["sweep_sha256"] = hashlib.sha256(sweep).hexdigest()
    if fault == "different":
        summary["sweep_sha256"] = "a" * 64
    place = _repeat(tmp_path, ESI_SUMMARY=summary)
    if fault == "whitespace":
        (tmp_path / runs.SWEEP).write_bytes(sweep + b" ")
    with pytest.raises(ValueError, match="summary.json: sweep_sha256"):
        runs.read_figures(place, "shift", published=Place(ROOT))
