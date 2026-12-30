"""Exercise grouped 2030 scenarios with the engine on made-up states."""

import gc
import json
import resource
import subprocess
import tempfile
import time
import weakref
from copy import deepcopy
from dataclasses import asdict
from functools import partial
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

pytest.importorskip("tables")
pytest.importorskip("policyengine_us")

from analysis import ai_scenarios as ai, check_scenario_groups as check
from analysis import compute_ai_scenarios as runner, join_scenario_units as joining
from analysis import compute_state_exposure as exposure, ingest_rerun
from analysis import national_constants, run_scenario_unit as unit, scenario_list, state_groups, upload
from analysis.tests import made_up_states

GRID = [ai.build_scenario("Rapid", inequality=kind)
        for kind in ("proportional", "expansive", "compressive")]
GRID.append(ai.AIScenario("Contraction", -0.01, 0.56, inequality="explicit", explicit_lambda=0.8))
OPTIONS = dict(scenarios=GRID, realization_sweep=[0.5])
UNITS = runner.scenario_units(**OPTIONS)
KEY = UNITS[1][0]


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("scenarios")
    work = state_groups.check_work_dir(root / "work", root / "out")
    with tempfile.TemporaryDirectory(dir=root) as source:
        path = made_up_states.write(Path(source) / "made.h5", made_up_states.tables())
        whole, columns, details = check.whole_run(path, **OPTIONS)
        upload.write(whole, root / "out/whole.json", upload.AI_SCENARIOS)
        plan = state_groups.cut(path, work, 6)
        try:
            constants = national_constants.first_pass(plan, "ai_scenarios", 2030, UNITS)
            upload.write(constants, root / "out/constants.json", upload.AI_CONSTANTS)
            saved, gaps, parts, tasks = [], [], [], []

            def run(task):
                start = time.monotonic()
                if task["intervals"]:
                    original = unit.shared.household_columns
                    stages = iter(("scenario", "baseline"))
                    simulate, made = unit._simulation, []

                    def one_at_a_time(task):
                        assert all(sim() is None for sim in made), "two simulations in memory"
                        sim = simulate(task)
                        made.append(weakref.ref(sim))
                        return sim

                    def measure(*args):
                        data = original(*args)
                        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                        print(f"after {next(stages)} peak KiB {peak}")
                        return data

                    with (patch.object(unit, "_simulation", one_at_a_time),
                          patch.object(unit.shared, "household_columns", measure)):
                        unit.run_group(task)
                    assert len(made) == 2
                else:
                    unit.run_group(task)
                print(f"{key} group seconds {time.monotonic() - start:.2f}, "
                      f"process peak KiB {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}")
                if key == KEY:
                    tasks.append(task)
                    with open(task["sums"]) as f:
                        part = json.load(f)
                    with np.load(task["columns"]) as data:
                        with np.load(plan["groups"][len(parts)]["rows"]) as rows:
                            parts.append((part, {**data, "row": rows["row"]}))
                gc.collect()

            for key, reference in zip(unit.keys(UNITS), columns, strict=True):
                pooled = {}
                result = unit.run_unit(plan, constants, key, work, UNITS, keep_pooled=pooled,
                                       run=run, intervals=key == check.INTERVAL_KEY)
                output = root / f"out/unit{len(saved)}.json"
                upload.write(result, output, upload.AI_UNIT)
                saved.append(json.loads(output.read_text()))
                gaps.append(check.household_gap(reference, pooled))
            joined = joining.join(saved, UNITS, committed=False)
            assert check.compare_details(details, saved, joined) == 0
            yield whole, columns, plan, constants, saved, gaps, parts, tasks
        finally:
            state_groups.delete(plan)


def test_six_groups_match_the_whole_file(runs):
    whole, _, _, _, saved, gaps, _, _ = runs
    joined = joining.join(saved[::-1], UNITS, committed=False)
    upload.check(joined, upload.AI_SCENARIOS)
    runner.ai_scenarios_website_payload(joined)
    assert check.report(whole, joined, np.max(gaps)) == 0


def test_reports_from_saved_units(runs, tmp_path, monkeypatch):
    saved = runs[4]
    joined = joining.join(saved, UNITS, committed=False)
    base = tmp_path / "baseline.json"
    upload.write(saved[0], base, upload.AI_UNIT)
    for i, document in enumerate((runs[0], joined)):
        scenarios = tmp_path / f"scenarios{i}.json"
        upload.write(document, scenarios, upload.AI_SCENARIOS)
        result = exposure.build(
            scenarios_path=scenarios, baseline_unit=base, committed=False, verbose=False,
            website_output_path="none", output_path=tmp_path / f"states{i}.json",
        )
        assert len(result["states"]) == 51
    detail = joining.transfer_file(saved[::-1], joined)
    upload.write(detail, tmp_path / "r2-transfers/transfer_detail.json", upload.AI_TRANSFERS)
    monkeypatch.setattr(ingest_rerun, "check_metadata", lambda *args: None)
    assert ingest_rerun.load_transfers(tmp_path, joined) == detail


@pytest.mark.parametrize("fault, field", [
    ("interval", "interval"), ("state", "CA"), ("program", "program_totals"),
    ("aggregate", "program_totals"), ("amount", "household_benefits"),
])
def test_join_checks_even_without_extra_outputs(runs, fault, field):
    saved = deepcopy(runs[4])
    scenario = next(u for u in saved if "interval" in u)
    if fault == "interval":
        saved[1]["interval"] = scenario.pop("interval")
    elif fault == "state":
        del scenario["interval"]["states"]["CA"]["state_net_change_with_health_and_tanf_b"]
    elif fault == "program":
        del scenario["sums"]["program_totals"]["snap"]
    elif fault == "aggregate":
        del saved[0]["sums"]["program_totals"]["household_net_income"]
    else:
        scenario["sums"]["program_totals"]["household_benefits"] += 1e9
    with pytest.raises(ValueError, match=field):
        joining.join(saved, UNITS, committed=False)


@pytest.mark.parametrize("fault, message", [
    ("scenario", "baseline key"), ("state", "CA is missing"), ("dirty", "uncommitted"),
    ("listed", "program_totals"), ("null", "program_totals"),
    ("credits", "household_refundable_tax_credits"),
])
def test_state_exposure_refuses_a_bad_baseline(runs, tmp_path, fault, message):
    saved = runs[4]
    joined = joining.join(saved, UNITS, committed=False)
    base = deepcopy(saved[1] if fault == "scenario" else saved[0])
    totals = base["sums"]["program_totals"]
    if fault == "state":
        del base["other"]["states"]["CA"]
    elif fault == "dirty":
        base["metadata"]["code_commit"] = "a" * 40 + "-dirty"
    elif fault == "listed":
        del totals["snap"]
    elif fault == "null":
        totals["snap"] = None
    elif fault == "credits":
        totals["household_refundable_tax_credits"] += 1e9
    (tmp_path / "base.json").write_text(json.dumps(base))
    (tmp_path / "scenarios.json").write_text(json.dumps(joined))
    with pytest.raises(ValueError, match=message):
        exposure.build(
            scenarios_path=tmp_path / "scenarios.json", baseline_unit=tmp_path / "base.json",
            output_path=tmp_path / "states.json", website_output_path="none",
            verbose=False, committed=fault == "dirty",
        )
    assert not (tmp_path / "states.json").exists()


@pytest.mark.parametrize("name", ["_verify_narrow_tax_states", "_verify_scope_note"])
def test_the_baseline_checks_what_state_exposure_says(runs, tmp_path, monkeypatch, name):
    def refuse(*args):
        raise RuntimeError(name)

    monkeypatch.setattr(exposure, name, refuse)
    with tempfile.TemporaryDirectory(dir=tmp_path) as folder:
        task = dict(runs[7][0], key="baseline", scenario=None, normalization=None,
                    intervals=False, sums=folder + "/base.json", columns=folder + "/base.npz")
        with pytest.raises(RuntimeError, match=name):
            unit.run_group(task)


def test_local_normalization_fails(runs, tmp_path):
    _, _, plan, constants, _, _, parts, tasks = runs
    with tempfile.TemporaryDirectory(dir=tmp_path) as folder:
        task = dict(tasks[0], normalization=None, sums=folder + "/local.json",
                    columns=folder + "/local.npz")
        unit.run_group(task)
        with open(task["sums"]) as f:
            local = json.load(f)
    with pytest.raises(ValueError, match="shocked labor"):
        unit.assemble(plan, constants, KEY, [(local, parts[0][1]), *parts[1:]], UNITS)


def test_missing_or_foreign_group(runs):
    _, _, plan, constants, _, _, parts, _ = runs
    with pytest.raises(ValueError, match="first pass"):
        unit.assemble(plan, constants, KEY, parts[1:], UNITS)
    other = deepcopy(parts)
    other[0][0]["metadata"]["dataset_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="records differ in dataset_sha256"):
        unit.assemble(plan, constants, KEY, other, UNITS)


def test_the_commands_run_each_group_in_its_own_process(tmp_path, monkeypatch):
    started = []
    run = subprocess.run

    def record(command, **options):
        if "--one-group" in command:
            started.append(command[1:])
        return run(command, **options)

    monkeypatch.setattr(unit.shared.subprocess, "run", record)
    # The test may run on uncommitted code.
    monkeypatch.setattr(joining, "join", partial(joining.join, committed=False))
    path = made_up_states.write(tmp_path / "small.h5", made_up_states.tables(110, seed=1))
    work, out = tmp_path / "work", tmp_path / "out"
    source = tmp_path / "cases.json"
    key = "another key"
    entry = {"key": key, "scenario": asdict(GRID[0])}
    source.write_text(json.dumps([entry]))
    [(loaded_key, scenario, scope)] = scenario_list.load(source)
    assert (loaded_key, scenario, scope) == (key, GRID[0], ai.CAPITAL_INCOME_VARS)
    options = ["--dataset", str(path), "--groups", "2", "--work-dir", str(work),
               "--scenarios", str(source)]
    constants = str(out / "constants.json")
    assert national_constants.main(
        [*options, "--study", "ai_scenarios", "--output", constants]
    ) == 0
    assert json.loads(Path(constants).read_text())["totals"]["spreads"] == {}
    files = []
    for i, name in enumerate(("baseline", key)):
        files.append(str(out / f"{i}.json"))
        extra = [] if name == "baseline" else ["--intervals"]
        assert unit.main([*options, "--constants", constants, "--unit", name,
                          "--output", files[-1], *extra]) == 0
    # Two groups for each unit, each from a task of its own.
    assert len({command[-1] for command in started}) == len(started) == 4
    assert all(command[:2] == ["-m", "analysis.run_scenario_unit"] for command in started)
    assert list(work.iterdir()) == []
    intervals = out / "intervals.json"
    shock = json.loads(Path(files[1]).read_text())["sums"]["shock"]
    unit.check_shock(shock, scenario, None)
    args = [str(out / "part.json"), *files, "--units", f"baseline,{key}",
            "--scenarios", str(source), "--intervals-output", str(intervals)]
    assert joining.main(args) == 0
    joined = json.loads((out / "part.json").read_text())
    assert joined["scenarios"][0]["scenario"] == scenario.to_dict()
    for change in (dict(scenario=dict(entry["scenario"], annual_gdp_growth=0.05)),
                   dict(capital_income_vars=["taxable_interest_income"])):
        other = tmp_path / ("changed-" + next(iter(change)) + ".json")
        other.write_text(json.dumps([{**entry, **change}]))
        with pytest.raises(ValueError, match="checkpoint key differs"):
            joining.main([str(out / "changed.json"), *files, "--scenarios", str(other)])
    # A scenario that leaves partnership income alone has no split of it.
    [(_, changed, narrow)] = scenario_list.load(other)
    saved = json.loads(Path(files[1]).read_text())
    saved["checkpoint_key"] = unit.checkpoint(key, changed, narrow)
    saved["other"]["settings"]["capital_income_vars"] = list(narrow)
    del saved["sums"]["shock"]["passthrough_parts"]
    (out / "narrow.json").write_text(json.dumps(saved))
    assert joining.main([str(out / "changed.json"), files[0], str(out / "narrow.json"),
                         "--scenarios", str(other)]) == 0
    assert [row["scenario"]["label"] for row in joined["scenarios"]] == ["Rapid / proportional"]
    assert [row["key"] for row in json.loads(intervals.read_text())["intervals"]] == [key]
    check_unit = joining.check_baseline
    monkeypatch.setattr(joining, "check_baseline", lambda base, committed: check_unit(base, False))
    exposure.main(["--scenarios", str(out / "part.json"), "--baseline-unit", files[0],
                   "--output", str(out / "states.json"), "--website-output", "none"])
    assert len(json.loads((out / "states.json").read_text())["states"]) == 51


def test_wrong_order(runs):
    _, columns, _, _, _, _, parts, _ = runs
    wrong = {"household_id": np.concatenate([p["household_id"] for _, p in parts])}
    with pytest.raises(ValueError, match="order"):
        check.household_gap(columns[2], wrong)


def test_bad_rows_differ(runs):
    whole, _, _, _, saved, _, parts, _ = runs
    wrong = joining.join(saved, UNITS, committed=False)
    row = wrong["scenarios"][1]
    groups = [p["sums"] for p, _ in parts]
    row["net_gini"] = float(np.mean([
        unit.metrics.weighted_series(c["net_income"], c["weight"]).gini() for _, c in parts
    ]))
    row["factor_shares"]["modelled_labor_share"] = float(np.mean([
        ai.factor_shares(g["factors"])["modelled_labor_share"] for g in groups
    ]))
    row["diagnostics"]["achieved_labor_growth"] = ai.shock_diagnostics(
        groups[0]["shock"], parts[0][0]["other"]["settings"]
    )["achieved_labor_growth"]
    problems, _ = check.differences(whole, wrong)
    for field in ("net_gini", "modelled_labor_share", "achieved_labor_growth"):
        assert any(field in p for p in problems)


@pytest.mark.parametrize("fault, message", [
    ("state", "groups|states|CA"), ("parameter", "parameter_overrides"),
    ("unlisted", "doesn't list"), ("checkpoint", "checkpoint key"),
    ("amount", "states household_weight gap"),
])
def test_invalid_units_fail(runs, fault, message):
    saved = deepcopy(runs[4])
    bad = saved[2]
    if fault == "state":
        del bad["other"]["states"]["CA"]
    elif fault == "parameter":
        bad["metadata"]["runtime_fingerprint"]["parameter_overrides"] = {"gov.example": 1}
    elif fault == "unlisted":
        bad["sums"]["unlisted"] = 1
    elif fault == "amount":
        bad["other"]["states"]["CA"]["household_weight"] *= 2
    else:
        bad["checkpoint_key"] = saved[1]["checkpoint_key"]
    with pytest.raises(ValueError, match=message):
        joining.join(saved, UNITS, committed=False)


@pytest.mark.parametrize("part, field", [
    ("settings", "target_labor_growth"),
    ("settings", "target_capital_growth"),
    ("settings", "effective_capital_growth"),
    ("settings", "inequality_lambda"),
    ("settings", "labor_crossover_income"),
    ("shock", "shocked_positive_labor"),
    ("shock", "shocked_positive_capital"),
    ("program_totals", "snap"),
    ("program_totals", "ssi"),
    ("program_totals", "tanf"),
    ("program_totals", "wic"),
    ("program_totals", "household_net_income"),
    ("program_totals", "household_net_income_including_health_benefits"),
    ("metrics", "people_in_poverty"),
    ("metrics", "market_income_total"),
    ("metrics", "net_income_total"),
])
def test_scenario_amounts_must_agree(runs, part, field):
    saved = deepcopy(runs[4])
    bad = saved[3]
    data = bad["other"] if part == "settings" else bad["sums"]
    data[part][field] = -987654321
    with pytest.raises(ValueError) as error:
        joining.join(saved, UNITS, committed=False)
    message = str(error.value)
    assert message.startswith(bad["key"]) and field in message and "987654321" not in message


def test_swapped_results_with_original_labels(runs):
    saved = deepcopy(runs[4])
    for part in ("other", "sums"):
        saved[1][part], saved[3][part] = saved[3][part], saved[1][part]
    with pytest.raises(ValueError, match="settings.inequality_lambda"):
        joining.join(saved, UNITS, committed=False)


def test_swapped_states_keep_national_totals(runs):
    saved = deepcopy(runs[4])
    states = saved[1]["other"]["states"]
    low, *_, high = sorted(states, key=lambda s: states[s]["household_weight"])
    states[low], states[high] = states[high], states[low]
    with pytest.raises(ValueError, match="household_weight differs from baseline"):
        joining.join(saved, UNITS, committed=False)
