"""Six groups of whole states give what one run of the whole file gives.

Runs the sweep on made-up households in all 51 states with policyengine-us,
once whole and once in groups, and compares every number the two write. Then
breaks the grouped run in each way it could go wrong and expects a refusal or a
difference. ``test_state_groups.py`` holds the cases that need no engine.
"""

import copy
import json

import numpy as np
import pytest

pytest.importorskip("tables")
chunked = pytest.importorskip("policyengine_us.tools.calculate_chunked")

from analysis import (  # noqa: E402
    check_state_groups,
    income_distribution_breakdown,
    national_constants,
    run_unit,
    state_groups,
    upload,
)
from analysis.constants import YEAR  # noqa: E402
from analysis.labor_capital_shift import _apply_shift  # noqa: E402
from analysis.tests import made_up_states  # noqa: E402

#: int(0.29 * 100) is 28, so 29% also checks that both sides name a level alike.
LEVELS = [0, 29]
GROUPS = 6


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """The whole run, and the groups' results before the unit adds them up."""
    folder = tmp_path_factory.mktemp("states")
    path = made_up_states.write(folder / "made_up.h5", made_up_states.tables())
    whole, whole_columns = check_state_groups.whole_run(path, LEVELS, str(folder), True)
    # The charts as their own script builds them, from the sweep's export.
    own_charts = income_distribution_breakdown.build_income_distribution_payload(
        folder / "whole" / "baseline.csv.gz",
        folder / "whole" / "manifest.json",
        dataset=path,
        allow_unmanaged=True,
    )
    plan = state_groups.cut(path, folder / "groups", GROUPS)
    constants = national_constants.first_pass(plan, dataset_end_year=YEAR)
    tasks = list(run_unit._group_tasks(plan, constants, LEVELS, str(folder), True, {}))
    for task in tasks:
        run_unit.run_group(task)
    return {
        "whole": json.loads(json.dumps(whole)),
        "own_charts": json.loads(json.dumps(own_charts)),
        "whole_columns": whole_columns,
        "plan": plan,
        "constants": constants,
        "tasks": tasks,
        "groups": run_unit.load_groups(plan, tasks),
    }


def _assemble(runs, groups=None, keep_pooled=None):
    unit = run_unit.assemble(
        runs["plan"],
        runs["constants"],
        LEVELS,
        runs["groups"] if groups is None else groups,
        True,
        keep_pooled,
    )
    upload.check(unit, upload.UNIT)
    joined = check_state_groups.joined_files({"unit": unit}, True)
    upload.check(joined, upload.COMPARED)
    return json.loads(json.dumps(joined))


def _differences(whole, grouped):
    return check_state_groups.differences(
        *(check_state_groups.without_own_record(files) for files in (whole, grouped))
    )


def test_groups_give_what_one_run_gives(runs):
    pooled = {}
    grouped = _assemble(runs, keep_pooled=pooled)
    found, largest = _differences(runs["whole"], grouped)
    gap = check_state_groups.household_gap(runs["whole_columns"], pooled, LEVELS)
    print(f"largest gap {largest:.3g}; largest household gap ${gap:.6f}")
    assert found == []
    # Both sides ran on one processor, so only the order of adding up differs.
    assert largest < 1e-9
    assert gap < 0.01

    # The comparison covered a shift that moves what the study reports.
    row = grouped["sweep"]["scenarios"][1]
    assert len(row["state_deltas"]) == 51
    for field in ("total_rev_change_b", "health_change_b", "tanf_change_b", "snap_change_b"):
        assert abs(row[field]) > 0.1, field
    assert grouped["sweep"]["scenarios"][0]["spm_poverty_rate"] != row["spm_poverty_rate"]
    assert grouped["intervals"]["intervals"][0]["poverty"]["clusters_that_move"] > 0
    assert set(grouped) == {"sweep", "payroll", "charts", "intervals"}
    # Every field the engine makes is on the upload's list.
    upload.check(runs["whole"], upload.COMPARED)
    upload.check(runs["constants"], upload.CONSTANTS)


def test_state_intervals_include_only_the_states_own_payroll(runs):
    files = _assemble(runs)
    interval = files["intervals"]["intervals"][0]
    payroll = files["payroll"]["scenarios"][1]["states"]
    sweep = files["sweep"]["scenarios"][1]["state_deltas"]
    equal = set()
    for code, state in interval["states_with_payroll"].items():
        point = state["state_net_change_with_payroll_b"]
        taxes = sum(payroll[code][f"{name}_change_b"] for name in run_unit.OWN_PAYROLL)
        assert point == pytest.approx(sweep[code]["state_net_change_b"] + taxes, abs=1e-6)
        if point == interval["states"][code]["state_net_change_b"]:
            equal.add(code)
    assert "CA" not in equal
    assert "AL" in equal
    assert all(payroll["AL"][f"{name}_change_b"] == 0 for name in run_unit.OWN_PAYROLL)


def test_the_charts_are_what_their_own_script_builds(runs):
    grouped = _assemble(runs)["charts"]
    found, _ = _differences(runs["own_charts"], grouped)
    assert found == []
    # The source says the same of the run, less the export a grouped run doesn't keep.
    own, ours = runs["own_charts"]["source"], grouped["source"]
    export = {"microdata_created_at", "baseline_microdata_file", "baseline_microdata_path"}
    assert own.keys() - ours.keys() == export
    # A grouped run ages the data to the study's year, and names the same file and engine.
    assert {k: own[k] for k in ours} == ours


def test_a_group_with_its_own_capital_factor_fails(runs, monkeypatch):
    monkeypatch.setattr(
        run_unit,
        "_apply_shift",
        lambda sim, name, share, national: _apply_shift(sim, name, share),
    )
    task = {**runs["tasks"][0]}
    for name in ("sums", "columns"):
        task[name] = task[name].replace("result_00", "own_factor")
    run_unit.run_group(task)
    first = {**runs["plan"], "groups": runs["plan"]["groups"][:1]}
    groups = [*run_unit.load_groups(first, [task]), *runs["groups"][1:]]
    with pytest.raises(ValueError, match="group 1 scaled capital income by"):
        _assemble(runs, groups)
    # The comparison sees it too.
    monkeypatch.setattr(run_unit, "check_one_factor", lambda *args: None)
    found, _ = _differences(runs["whole"], _assemble(runs, groups))
    assert any("net_gini" in problem for problem in found)
    assert any("total_rev_change_b" in problem for problem in found)


def test_a_missing_group_fails(runs):
    with pytest.raises(ValueError, match="the groups hold .* and the first pass"):
        _assemble(runs, runs["groups"][1:])


def test_pooling_in_group_order_fails(runs):
    start, groups = 0, []
    for sums, columns in runs["groups"]:
        size = len(columns["row"])
        groups.append((sums, {**columns, "row": np.arange(start, start + size)}))
        start += size
    found, _ = _differences(runs["whole"], _assemble(runs, groups))
    assert any("decile_impacts" in problem and "mean_net" in problem for problem in found)


def test_a_relative_index_that_is_summed_fails(runs, monkeypatch):
    field = "medicaid_relative_index_max_abs_diff"
    whole = copy.deepcopy(runs["whole"])
    whole["sweep"]["scenarios"][1][field] = 0.25
    groups = copy.deepcopy(runs["groups"])
    for sums, _ in groups:
        sums["levels"]["29"][field] = 0.25
    assert _differences(whole, _assemble(runs, groups))[0] == []
    monkeypatch.setattr(run_unit, "_largest_drift", sum)
    found, _ = _differences(whole, _assemble(runs, groups))
    assert len(found) == 1 and field in found[0]


def test_constants_from_another_horizon_fail(runs):
    constants = {**runs["constants"], "dataset_end_year": None}
    problems = national_constants.record_problems(
        constants, runs["groups"][0][0]["metadata"], YEAR
    )
    assert any("dataset_end_year" in problem for problem in problems)


def test_the_engine_adds_up_across_households_only_where_we_know():
    assert set(chunked.POPULATION_AGGREGATE_VARIABLES) == run_unit.STATE_AGGREGATES | {
        "household_income_decile",
        "spm_unit_income_decile",
    }
    run_unit.check_engine_list()


def test_a_formula_that_depends_on_the_states_present_is_refused(runs):
    sim = run_unit.refuse_cross_state_formulas(
        national_constants.simulate(runs["plan"]["groups"][0]["file"], YEAR)
    )
    branch = sim.get_branch("shifted")
    # A renamed variable would slip past the refusal.
    assert run_unit.CROSS_STATE_VARIABLES <= sim.tax_benefit_system.variables.keys()
    for variable in run_unit.CROSS_STATE_VARIABLES:
        for each in (sim, branch):
            with pytest.raises(RuntimeError, match="depends on which states"):
                each.calculate(variable, period=YEAR)


def test_the_command_runs_each_group_in_its_own_process(tmp_path, capfd):
    """The command that checks a real file, start to finish on a small made-up one."""
    path = made_up_states.write(tmp_path / "small.h5", made_up_states.tables(110, seed=1))
    work, out = tmp_path / "work", tmp_path / "out"
    code = check_state_groups.main(
        ["--dataset", path, "--groups", "2", "--intervals"]
        + ["--work-dir", str(work), "--output-dir", str(out)]
    )
    printed = capfd.readouterr().out
    assert "0 differences" in printed, printed
    assert code == 0
    assert "group 2 of 2" in printed
    assert {file.name for file in out.iterdir()} == {"whole.json", "unit.json", "grouped.json"}
    # No group's household columns outlive the run.
    assert list(work.iterdir()) == []
