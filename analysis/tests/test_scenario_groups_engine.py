"""Exercise grouped 2030 scenarios with the engine on made-up states."""

import gc
import json
import resource
import subprocess
import tempfile
import time
from copy import deepcopy
from functools import partial
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("tables")
pytest.importorskip("policyengine_us")

from analysis import ai_scenarios as ai, check_scenario_groups as check
from analysis import compute_ai_scenarios as runner, join_scenario_units as joining
from analysis import national_constants, run_scenario_unit as unit, state_groups, upload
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
        whole, columns = check.whole_run(path, **OPTIONS)
        upload.write(whole, root / "out/whole.json", upload.AI_SCENARIOS)
        plan = state_groups.cut(path, work, 6)
        try:
            constants = national_constants.first_pass(plan, "ai_scenarios", 2030, UNITS)
            upload.write(constants, root / "out/constants.json", upload.AI_CONSTANTS)
            saved, gaps, parts, tasks = [], [], [], []

            def run(task):
                start = time.monotonic()
                unit.run_group(task)
                print(f"group seconds {time.monotonic() - start:.2f}, "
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
                result = unit.run_unit(plan, constants, key, work, UNITS, keep_pooled=pooled, run=run)
                output = root / f"out/unit{len(saved)}.json"
                upload.write(result, output, upload.AI_UNIT)
                saved.append(json.loads(output.read_text()))
                gaps.append(check.household_gap(reference, pooled))
            yield whole, columns, plan, constants, saved, gaps, parts, tasks
        finally:
            state_groups.delete(plan)


def test_six_groups_match_the_whole_file(runs):
    whole, _, _, _, saved, gaps, _, _ = runs
    joined = joining.join(saved[::-1], UNITS, committed=False)
    upload.check(joined, upload.AI_SCENARIOS)
    runner.ai_scenarios_website_payload(joined)
    assert check.report(whole, joined, np.max(gaps)) == 0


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
    options = ["--dataset", str(path), "--groups", "2", "--work-dir", str(work)]
    constants = str(out / "constants.json")
    assert national_constants.main(
        [*options, "--study", "ai_scenarios", "--output", constants]
    ) == 0
    key = "grid:Rapid / compressive"
    files = []
    for i, name in enumerate(("baseline", key)):
        files.append(str(out / f"{i}.json"))
        assert unit.main([*options, "--constants", constants, "--unit", name,
                          "--output", files[-1]]) == 0
    # Two groups for each unit, each from a task of its own.
    assert len({command[-1] for command in started}) == len(started) == 4
    assert all(command[:2] == ["-m", "analysis.run_scenario_unit"] for command in started)
    assert list(work.iterdir()) == []
    assert joining.main([str(out / "part.json"), *files, "--units", f"baseline,{key}"]) == 0
    joined = json.loads((out / "part.json").read_text())
    assert [row["scenario"]["label"] for row in joined["scenarios"]] == ["Rapid / compressive"]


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
