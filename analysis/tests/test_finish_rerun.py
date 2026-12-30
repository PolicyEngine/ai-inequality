"""Build complete result folders from synthetic units."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from analysis import compare_runs as runs, conclusion_rules as rules, esi_sensitivity as esi
from analysis import finish_rerun as finish, join_scenario_units as ai
from analysis import compute_state_exposure as exposure, reconcile_budget_lab as lab
from analysis import compute_ai_scenarios, run_scenario_unit as runner, upload
from analysis.tests import test_state_groups as shift


def bundle(record, price):
    return {
        "model_version": record["policyengine_us_version"],
        "policyengine_version": record["policyengine_version"],
        "runtime_dataset_sha256": record["dataset_sha256"],
        "runtime_dataset_uri": "made.h5",
        "parameter_overrides": {} if price is None else {esi.PARAMETER: price},
    }


def shift_units():
    pair = shift._unit([0, 10])
    rest = shift._unit(range(20, 101, 10))
    for price, full in [(None, True), (1.0, True), (0.22, False), (0.50, False), (1.0, False)]:
        for template in ([pair, rest] if full else [pair]):
            unit = deepcopy(template)
            meta = unit["metadata"]
            meta.update(country_model_version=meta["policyengine_us_version"],
                        policyengine_bundle=bundle(meta, price))
            for level in unit["levels"]:
                level["medicaid_relative_index_max_abs_diff"] = 0
                change = level["shift_pct"] * (price or 0.22) * 1e6
                for name in ("federal_health", "federal_health_split", "health_total", "health_value"):
                    level["components"][name] += change
                    level["states"]["CA"][name] += change
            if "income_charts" in unit:
                unit["income_charts"]["source"] = meta
                if full:
                    unit = shift._with_an_interval(unit)
            yield unit


def scenario_units():
    complete = shift._complete
    level = shift._level(0)
    record = shift._metadata(dataset_sha256="b" * 64, dataset_name="made", dataset_uri="made.h5")
    totals = complete({k: v for k, v in upload.AI_TOTALS.items() if k != "spreads"})
    totals["spreads"] = {repr(s.inequality_lambda): {"base": 1, "change": 0}
                         for _, s, _ in compute_ai_scenarios.scenario_units()}
    constants = dict(study="ai_scenarios", year=2030, dataset_end_year=2030, groups=1,
                     metadata=record, totals=totals)
    counted = {"parameter": "gov.example", "programs_removed": []}
    grid_units = compute_ai_scenarios.scenario_units()
    rapid = [u for u in grid_units if u[0] in {f"grid:Rapid / {s}" for s in lab.CASES[1:]}]
    for price, grid in [(None, grid_units), (1.0, rapid)]:
        model = bundle(record, price)
        fingerprint = dict(dataset_sha256=record["dataset_sha256"], digest="b" * 16,
                           parameter_overrides=model["parameter_overrides"], runtime_revision=1,
                           legacy_input_renames={}, net_income_excluded_benefits=[],
                           packages=dict.fromkeys(upload.FINGERPRINT["packages"], "1.0"))
        meta = {k: "text" for k, v in upload.AI_METADATA.items() if v == upload.TEXT}
        meta.update(record)
        meta.update(year=2030, capital_income_vars=list(runner.CAPITAL_INCOME_VARS),
                    country_model_version=record["policyengine_us_version"],
                    policyengine_bundle=model, runtime_fingerprint=fingerprint,
                    certified_data_artifact_sha256=None, certified_data_build_id=None,
                    legacy_input_renames={}, net_income_excluded_benefits=[], branch_arrays={},
                    health_programs=complete(upload.HEALTH_PROGRAMS), tanf_counted_once=counted)
        for index, (key, (scenario, scope)) in enumerate(runner.keys(grid).items()):
            revenue = dict(level["components"], additional_medicare_tax=123456789 * index)
            revenue["employee_medicare_tax"] = 4e9 - revenue["additional_medicare_tax"]
            programs = {k: revenue.get(k, 1) for k in [
                *ai.transfers.AGGREGATES, "snap", "ssi", "tanf", "wic", "chip"
            ]}
            programs["chip"] = 1e9 * (price or 0.22)
            sums = dict(program_totals=programs, metrics=level["results"], revenue=revenue,
                        removed_b=0, flags=complete(upload.MATCH_GROUPS))
            other = dict(states=level["states"], cap=1, drift=0,
                         distribution=level["distribution"], local_lines=True)
            if scenario:
                sums.update(shock=complete(upload.AI_SUMS["shock"]), factors=complete(upload.FACTORS),
                            wages=complete(upload.WAGES))
                if compute_ai_scenarios.PASSTHROUGH_VAR not in scope:
                    del sums["shock"]["passthrough_parts"]
                sums["shock"].update(
                    labor_power_change=0,
                    shocked_positive_labor=1 + scenario.labor_growth,
                    shocked_positive_capital=1 + scenario.effective_capital_growth,
                )
                other.update(counted_once=counted, settings={
                    **complete(upload.SETTINGS), "capital_income_vars": list(scope),
                    "target_labor_growth": scenario.labor_growth,
                    "target_capital_growth": scenario.capital_growth,
                    "effective_capital_growth": scenario.effective_capital_growth,
                    "inequality_lambda": scenario.inequality_lambda,
                    "labor_crossover_income": ai._crossover(
                        scenario.labor_growth, scenario.inequality_lambda, 0
                    ),
                    "labor_income_vars": list(compute_ai_scenarios.LABOR_INCOME_VARS)})
            else:
                sums["context"] = complete(upload.BASE_SUMS["context"])
                other.update(benefit_programs=["snap"], health_programs=["chip"])
            unit = dict(study="ai_scenarios", year=2030, dataset_end_year=2030, constants=constants,
                        metadata=meta, key=key, checkpoint_key=runner.checkpoint(key, scenario, scope),
                        groups=[dict(states=sorted(shift.state_groups.STATES), households=510, people=510)],
                        sums=sums, other=other)
            if price is None and key == "grid:Rapid / proportional":
                interval = complete(upload.AI_INTERVAL)
                interval["poverty"].update(baseline_poverty_percent=100, change_points=0)
                interval["revenue"]["total_rev_change_with_health_b"] = 0
                for state in interval["states"].values():
                    state["state_net_change_with_health_and_tanf_b"] = 0
                unit["interval"] = interval
            yield unit


@pytest.fixture(scope="module")
def files():
    return [json.dumps(unit) for unit in (*shift_units(), *scenario_units())]


@pytest.fixture
def folder(tmp_path, files):
    root = tmp_path / "units"
    for i, data in enumerate(files):
        path = root / str(i % 3) / f"x{i:02}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)
    return root


def contents(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_both_studies(files, folder, tmp_path, capsys):
    def checkout():
        return [p.read_bytes() if p.exists() else None for p in
                map(Path, (exposure.OUTPUT_PATH, exposure.WEBSITE_OUTPUT_PATH))]

    before = checkout()
    out = tmp_path / "out"
    other = tmp_path / "other"
    other.mkdir()
    for destination in (out, other):
        assert finish.main([str(folder), str(destination)]) == 0
        assert checkout() == before
    made = contents(out)
    assert len(made) == 18
    assert made == contents(other)
    captured = capsys.readouterr()
    assert not captured.err
    assert "0.123456789" not in captured.out
    assert all(f"{file} from " in captured.out for file in made)
    # Two runs, each with a line for each study and file, and nothing else.
    assert len(captured.out.splitlines()) == 2 * (2 + 18)
    assert all(str(path) in captured.out for path in folder.rglob("x*"))
    assert all(s in captured.out for s in ("a" * 64, "b" * 64, "c" * 40, "2.247.2"))
    assert set(made) <= {path for _, path, _ in runs.SOURCES} | runs.NOT_COMPARED.keys()
    place, published = runs.Place(out), runs.Place(runs.ROOT)
    for study in runs.STUDIES:
        figures, absent = runs.read_figures(place, study, published=published)
        assert figures
        assert set(absent) <= {"income-shift-paper/_values.yml", "paper/values_generated.tex",
                               "analysis/outputs/sep_sensitivity.json", "analysis/outputs/fix_sizes.json"}
    assert rules.shift_numbers(place)["intervals_b"]
    assert rules.scenario_numbers(place)["poverty_interval"]
    assert rules.main(["--run", str(out)]) == 1
    # Each file comes from the units at its own multiplier.
    sensitivity = "analysis/outputs/esi_sensitivity/sweep_10pct_esi_{}.json"
    for name, price in {runs.SWEEP: None, runs.PAYROLL: None, runs.SCENARIOS: None, runs.TRANSFER: None,
                        rules.MULTIPLIER_RUNS[0]: 1.0, rules.SCENARIOS_MULTIPLIER: 1.0,
                        **{sensitivity.format(p): float(p) for p in ("0.22", "0.50", "1.00")}}.items():
        assert esi.multiplier_of(place.read(name)) == price, name
    joined = place.read(runs.SCENARIOS)
    site = place.read(finish.SITE_SCENARIOS)
    assert site == json.loads(json.dumps(finish.ai_scenarios_website_payload(joined)))
    assert len(site["scenarios"]) == len(joined["scenarios"])
    saved = [u for u in map(json.loads, files) if u["study"] == "ai_scenarios"]
    detail, raised_detail = (json.loads(json.dumps(ai.transfer_file(units, joined))) for units in (
        [u for u in saved if not esi.overrides_of(u)], [u for u in saved if esi.overrides_of(u)]))
    assert place.read(runs.TRANSFER) == detail != raised_detail
    field = "additional_medicare_tax_change_b"
    expected = {r["scenario"]["label"]: r[field] for r in joined["scenarios"]
                if r["scenario"]["name"] == "Rapid"}
    assert len(expected) == 4
    assert lab.load_additional_medicare(joined, out / finish.MEDICARE) == expected
    data = place.read(rules.SCENARIO_SAMPLING)
    assert data["metadata"] == joined["metadata"]
    sampling = data["sampling"]
    assert sampling.keys() == published.read(rules.SCENARIO_SAMPLING)["sampling"].keys() - {"run"}
    interval, = place.read(rules.SCENARIO_INTERVALS)["intervals"]
    assert sampling == {**interval["poverty"], **{k: interval[k] for k in finish.shift_sampling.SAMPLING},
                        "scenario": "Rapid / proportional", "analysis_commit": shift.COMMIT}
    raised = place.read(rules.SCENARIOS_MULTIPLIER)
    assert {r["scenario"]["label"] for r in raised["scenarios"]} == {
        f"Rapid / {spread}" for spread in rules.SPREADS}


def refuse(folder, out, capsys, *options):
    if not out.exists():
        out.mkdir()
    before = contents(out)
    with pytest.raises(SystemExit) as exc:
        finish.main([str(folder), str(out), *options])
    assert exc.value.code == 1
    assert out.is_dir() and contents(out) == before
    captured = capsys.readouterr()
    assert not captured.out
    assert "Traceback" not in captured.err and "987654" not in captured.err
    # pytest puts the case's name in the folder's name.
    return captured.err.replace(str(folder.parent), "")


@pytest.mark.parametrize("fault,match", [
    ("array", "expected a unit with a study"),
    ("alternative", "analysis.shift_drivers"), ("constants", "national constants"),
    ("unknown", "study"), ("duplicate", "duplicate shift"), ("scenario-copy", "duplicate scenarios"),
    ("excluded", "excluded by --study"), ("occupied", "empty output"),
    ("missing", "missing units"), ("empty", "no study units"), ("json", "unit JSON"),
    ("schema", "unit schema"), ("level", "levels.shift_pct"), ("empty-levels", "levels.shift_pct"),
    ("no-interval", "share one interval"), ("extra-interval", "share one interval"),
    ("no-control", "share one interval"), ("extra-override", "unexpected parameter_overrides"),
    ("wrong-price", "independent"), ("null-price", "unexpected parameter_overrides"),
    ("scenario-price", "scenario parameter_overrides"), ("fingerprint", "runtime_fingerprint"),
    ("scenario-key", "unexpected scenarios full key"), ("scenario-interval", "wrong interval"),
    ("lost-interval", "wrong interval"), ("commit", "code_commit"), ("engine", "engine"),
    ("bundle", "policyengine_us_version"), ("data", "dataset_sha256"),
    ("dirty", "code_commit has uncommitted changes"), ("chart", "source engine"), ("control", "check_control"),
    ("two-units", "metadata"), ("half", "summarize"), ("full", "check_full_sweep"), ("full-row", "check_full_sweep"),
    ("default-shift", "independent"), ("default-scenarios", "scenario parameter_overrides"), ("sampling", "shift_sampling"),
    ("scenario-sums", "join_scenario_units"), ("checkpoint", "join_scenario_units"),
])
def test_refusal(tmp_path, files, capsys, fault, match):
    units = list(map(json.loads, files))
    ordinary, rest, raised, high, control, half, independent, base, *others = units
    last = others[-1]
    out, folder = tmp_path / "out", tmp_path / "units"
    folder.mkdir()
    options = []
    if fault == "array":
        units.append([])
    if fault == "alternative":
        units.append({"alternative": None, "levels": 987654})
    elif fault == "constants":
        units.append(base["constants"])
    elif fault == "unknown":
        units.append({"study": "other"})
    elif fault == "duplicate":
        units.append(rest)
    elif fault == "scenario-copy":
        units.append(base)
    elif fault == "excluded":
        options = ["--study", "shift"]
    elif fault == "occupied":
        out.mkdir()
        (out / "keep").write_text("keep")
    elif fault == "missing":
        units.remove(rest)
        units.remove(independent)
        units.remove(base)
        units.remove(last)
    elif fault == "empty":
        units.clear()
    elif fault == "json":
        (folder / "broken").write_text("{")
    elif fault == "schema":
        rest["levels"][0]["results"]["households"] = "987654"
    elif fault == "level":
        rest["levels"][0]["shift_pct"] = 21
    elif fault == "empty-levels":
        rest["levels"] = []
    elif fault == "no-interval":
        del ordinary["interval"]
    elif fault == "extra-interval":
        high["interval"] = raised["interval"]
    elif fault == "no-control":
        control["metadata"]["policyengine_bundle"]["parameter_overrides"] = {}
    elif fault == "extra-override":
        half["metadata"]["policyengine_bundle"]["parameter_overrides"]["gov.other"] = 1
    elif fault in ("wrong-price", "null-price"):
        price = None if fault == "null-price" else 0.6
        half["metadata"]["policyengine_bundle"]["parameter_overrides"][esi.PARAMETER] = price
    elif fault == "scenario-price":
        for name in ("policyengine_bundle", "runtime_fingerprint"):
            last["metadata"][name]["parameter_overrides"][esi.PARAMETER] = 0.5
    elif fault == "fingerprint":
        last["metadata"]["runtime_fingerprint"]["parameter_overrides"] = {}
    elif fault == "scenario-key":
        last["key"] = "grid:Rapid / shares fixed"
    elif fault == "scenario-interval":
        last["interval"] = next(u["interval"] for u in others if "interval" in u)
    elif fault == "lost-interval":
        del next(u for u in others if "interval" in u)["interval"]
    elif fault == "commit":
        last["metadata"]["code_commit"] = "d" * 40
    elif fault == "engine":
        meta = independent["metadata"]
        meta["country_model_version"] = meta["policyengine_us_version"] = "3.0"
        meta["policyengine_bundle"]["model_version"] = "3.0"
    elif fault == "bundle":
        half["metadata"]["policyengine_bundle"]["model_version"] = "3.0"
    elif fault == "data":
        meta = last["metadata"]
        meta["dataset_sha256"] = meta["policyengine_bundle"]["runtime_dataset_sha256"] = "d" * 64
    elif fault == "dirty":
        for unit in units:
            for record in (unit, unit["constants"]):
                record["metadata"]["code_commit"] = shift.COMMIT + "-dirty"
    elif fault == "chart":
        ordinary["income_charts"]["source"] = {}
    elif fault in ("control", "half", "full"):
        unit = {"control": control, "half": half, "full": high}[fault]
        unit["levels"][-1]["medicaid_relative_index_max_abs_diff"] = 987654
    elif fault == "full-row":
        # The full sweep agrees with itself, and not with the independent run.
        level = raised["levels"][1]
        for name in ("federal_health", "federal_health_split", "health_total", "health_value"):
            level["components"][name] += 5e6
            level["states"]["CA"][name] += 5e6
        raised.update(shift._with_an_interval(raised))
    elif fault == "default-shift":
        for unit in (ordinary, rest):
            unit["metadata"]["policyengine_bundle"]["parameter_overrides"] = {esi.PARAMETER: 0.22}
    elif fault == "default-scenarios":
        for unit in (base, *others):
            if not esi.overrides_of(unit):
                for name in ("policyengine_bundle", "runtime_fingerprint"):
                    unit["metadata"][name]["parameter_overrides"] = {esi.PARAMETER: 0.22}
    elif fault == "two-units":
        others[0]["metadata"]["model_url"] = "987654"
    elif fault == "sampling":
        raised["interval"]["seed"] += 1
    elif fault == "scenario-sums":
        last["sums"]["revenue"]["household_benefits"] += 987654
    elif fault == "checkpoint":
        base["checkpoint_key"] = "987654"
    for i, unit in enumerate(units):
        (folder / f"x{i:02}").write_text(json.dumps(unit))
    error = refuse(folder, out, capsys, *options)
    assert match in error
    if fault == "missing":
        assert all(key in error for key in ("ordinary 20", "ordinary 100", "ten 1.00",
                                             "ordinary baseline", last["key"]))
    if fault == "two-units":
        assert f"x{units.index(base):02}, " in error and f"x{units.index(others[0]):02}: " in error
    if fault in ("scenario-sums", "checkpoint"):
        assert f"x{units.index(last if fault == 'scenario-sums' else base):02}: " in error
    if fault in ("control", "half", "full"):
        assert "medicaid_relative_index_max_abs_diff" in error
    assert sorted(tmp_path.iterdir()) == [out, folder]


@pytest.mark.parametrize("study", runs.STUDIES)
def test_one_study(tmp_path, files, study):
    folder = tmp_path / "units"
    folder.mkdir()
    out = tmp_path / "out"
    for i, data in enumerate(files):
        if (i < 7) == (study == "shift"):
            (folder / str(i)).write_text(data)
    assert finish.main([str(folder), str(out), "--study", study]) == 0
    assert runs.read_figures(runs.Place(out), study, published=runs.Place(runs.ROOT))[0]
    assert (out / runs.SWEEP).exists() == (study == "shift")
    assert (out / runs.SCENARIOS).exists() == (study == "scenarios")


def test_late_failure_leaves_no_folder(folder, tmp_path, capsys):
    path = next(folder.rglob("x07"))
    base = json.loads(path.read_text())
    base["checkpoint_key"] = "987654"
    path.write_text(json.dumps(base))
    out = tmp_path / "out"
    with pytest.raises(SystemExit):
        finish.main([str(folder), str(out)])
    assert not out.exists()
    assert list(tmp_path.iterdir()) == [folder]
    assert "checkpoint" in capsys.readouterr().err


def test_unknown_study_precedes_unit_checks(folder, tmp_path, capsys):
    path = folder / "extra"
    path.write_text(json.dumps({"study": "other"}))
    assert "/units/extra: study failed" in refuse(folder, tmp_path / "out", capsys)


def test_a_linked_folder_is_refused(folder, tmp_path, capsys):
    (folder / "more").symlink_to(tmp_path)
    assert "/units/more: a link to a folder" in refuse(folder, tmp_path / "out", capsys)


@pytest.mark.parametrize("field", ["engine", "dataset_sha256", "code_commit", "runtime_fingerprint"])
def test_consistent_group_from_another_run(folder, tmp_path, capsys, field):
    for path in folder.rglob("x*"):
        unit = json.loads(path.read_text())
        if unit["study"] != "ai_scenarios" or not esi.overrides_of(unit):
            continue
        meta = unit["metadata"]
        constants = unit["constants"]["metadata"]
        model = meta["policyengine_bundle"]
        fingerprint = meta["runtime_fingerprint"]
        if field == "engine":
            constants["policyengine_us_version"] = meta["policyengine_us_version"] = "3.0"
            model["model_version"] = meta["country_model_version"] = "3.0"
            fingerprint["packages"]["policyengine-us"] = "3.0"
        elif field == "code_commit":
            constants[field] = meta[field] = "e" * 40
        elif field == "dataset_sha256":
            constants[field] = meta[field] = model["runtime_dataset_sha256"] = "e" * 64
            fingerprint[field] = meta[field]
        else:
            fingerprint["parameter_overrides"] = {}
        path.write_text(json.dumps(unit))
    error = refuse(folder, tmp_path / "out", capsys)
    assert f": scenarios {field} differs" in error or ": runtime_fingerprint parameter_overrides differ" in error


def rewrite(folder, change):
    """Apply ``change`` to each unit, given its number."""
    for path in sorted(folder.rglob("x*"), key=lambda path: path.name):
        unit = json.loads(path.read_text())
        change(int(path.name[1:]), unit)
        path.write_text(json.dumps(unit))


def test_each_job_may_work_out_the_constants_itself(folder, tmp_path):
    def change(number, unit):
        constants = unit["constants"]
        constants["metadata"]["run_date"] = f"2027-01-{number % 3 + 20}"
        constants["groups"] = 20 + number % 3
        for kind in ("labor_income", "capital_income"):
            for key, total in constants["totals"].get(kind, {}).items():
                constants["totals"][kind][key] = total * (1 + number * 1e-12)

    rewrite(folder, change)
    assert finish.main([str(folder), str(tmp_path / "out")]) == 0


@pytest.mark.parametrize("key", ["baseline", "grid:Rapid / proportional"])
def test_a_unit_without_its_other_results(folder, tmp_path, capsys, key):
    names = []

    def spoil(number, unit):
        if unit.get("key") == key and not esi.overrides_of(unit):
            unit["other"] = None
            names.append(f"/x{number:02}: ")

    rewrite(folder, spoil)
    error = refuse(folder, tmp_path / "out", capsys)
    assert len(names) == 1 and names[0] in error and "other" in error


def test_a_companion_run_shares_the_fingerprint(folder, tmp_path, capsys):
    def change(number, unit):
        if unit["study"] == "ai_scenarios" and esi.overrides_of(unit):
            unit["metadata"]["runtime_fingerprint"]["packages"]["spm-calculator"] = "9.9"

    rewrite(folder, change)
    error = refuse(folder, tmp_path / "out", capsys)
    assert "scenarios runtime_fingerprint.packages.spm-calculator differs" in error


def test_a_companion_run_has_its_own_digest(folder, tmp_path):
    def change(number, unit):
        if unit["study"] == "ai_scenarios" and esi.overrides_of(unit):
            unit["metadata"]["runtime_fingerprint"]["digest"] = "c" * 16

    rewrite(folder, change)
    assert finish.main([str(folder), str(tmp_path / "out")]) == 0


@pytest.mark.parametrize("change, message", [
    (lambda unit: unit["other"]["settings"].update(labor_income_vars=["employment_income"]),
     "labor_income_vars"),
    (lambda unit: unit["other"]["settings"]["capital_income_vars"].pop(), "capital_income_vars"),
    (lambda unit: unit["other"].update(settings=None), "settings"),
    (lambda unit: unit["other"].pop("settings"), "settings"),
    (lambda unit: unit["interval"]["poverty"].update(change_points=1), "change_points"),
    (lambda unit: unit["interval"]["poverty"].pop("baseline_poverty_percent"), "baseline_poverty_percent"),
])
def test_a_scenario_that_contradicts_itself(folder, tmp_path, capsys, change, message):
    names = []

    def spoil(number, unit):
        if unit.get("key") == "grid:Rapid / proportional" and "interval" in unit:
            change(unit)
            names.append(f"/x{number:02}: ")

    rewrite(folder, spoil)
    error = refuse(folder, tmp_path / "out", capsys)
    assert len(names) == 1 and names[0] in error and message in error
    assert error.count("/x") == 1


@pytest.mark.parametrize("field", ["dataset_end_year", "policyengine_core_version", "totals",
                                   "labor_income_vars", "capital_income_vars", "runtime_packages"])
@pytest.mark.parametrize("study", ["income_shift", "ai_scenarios"])
def test_a_companion_run_shares_the_settings(folder, tmp_path, capsys, study, field):
    """Every unit with an override differs from the ordinary ones, and they agree with each other."""
    if (study, field) == ("income_shift", "capital_income_vars"):
        pytest.skip("the income shift doesn't record it")

    def change(number, unit):
        if unit["study"] != study or not esi.overrides_of(unit):
            return
        constants = unit["constants"]
        if field == "dataset_end_year":
            unit[field] = constants[field] = 2035
        elif field == "totals":
            constants["totals"]["labor_income"]["employment_income"] *= 1.001
            if study == "income_shift":
                unit["baseline_fact_sums"]["positive_labor_income"] = sum(
                    constants["totals"]["labor_income"].values()
                )
        elif field == "runtime_packages":
            unit["metadata"]["policyengine_bundle"].setdefault(field, {})["spm-calculator"] = "9.9"
        elif field == "capital_income_vars":
            unit["metadata"][field] = unit["metadata"][field][:-1]
        else:
            value = "9.9" if field == "policyengine_core_version" else ["employment_income"]
            unit["metadata"][field] = constants["metadata"][field] = value

    rewrite(folder, change)
    error = refuse(folder, tmp_path / "out", capsys)
    assert study.split("_")[-1] in error and field in error and error.rstrip().endswith("differs")


@pytest.mark.parametrize("change, accepted", [(1 + 2e-16, True), (1 + 1e-6, False), (None, False)])
def test_settings_may_differ_in_the_last_digit(change, accepted):
    """Units come from Linux machines, and a Mac can round a logarithm another way."""
    from analysis import join_scenario_units as joining

    value = 123456.789
    saved = None if change is None else value * change
    assert joining._same(saved, value) is accepted
    assert joining._same(None, None)
