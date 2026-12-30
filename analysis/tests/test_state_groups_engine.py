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


@pytest.fixture(scope="module")
def alternatives(tmp_path_factory, request):
    """Read branch incomes during each run and keep the resulting units."""
    import gc
    import time
    from unittest.mock import patch

    from analysis import shift_alternatives as alt, shift_drivers as drivers
    from analysis.tests.test_shift_alternatives import ALL, reference

    root = tmp_path_factory.mktemp("alternatives")
    path = made_up_states.write(root / "states.h5", made_up_states.tables(102, seed=1))
    one = state_groups.cut(path, root / "one", 1)
    two = state_groups.cut(path, root / "two", 2)
    constants = national_constants.first_pass(one, dataset_end_year=YEAR)
    base = run_unit.run_unit(one, constants, [0, 10], root, run=run_unit.run_group)
    before, after = drivers.ordinary_levels(base)
    savings = before["employer_payroll_tax"] - after["employer_payroll_tax"]
    apply = alt.apply
    expected = {}
    reporter = request.config.pluginmanager.getplugin("terminalreporter")

    def inspect(sim, name, settings):
        branch, changes = apply(sim, name, settings)
        data = {key: alt.amounts(sim, key) for key in (*ALL, "person_id")}
        ids = data["person_id"].astype(int) - 1
        if name not in expected:
            weights = np.asarray(sim.calculate(alt.WAGE, period=YEAR).weights, dtype=float)
            expected[name] = reference(data, weights, name, savings)
        values = expected[name]
        for key in (alt.WAGE, alt.GAINS, alt.PARTNERS):
            np.testing.assert_allclose(alt.amounts(branch, key), values[key][ids], rtol=1e-6)
        delta = sum(values[k][ids] - data[k] for k in ALL)
        homes = np.asarray(sim.calculate("household_id", period=YEAR, map_to="person"))
        rows = np.searchsorted(alt.amounts(sim, "household_id"), homes)
        market = "household_market_income"
        np.testing.assert_allclose(
            alt.amounts(branch, market), alt.amounts(sim, market) + np.bincount(rows, delta),
            rtol=2e-6, atol=0.1,
        )
        payroll.append(float(branch.calculate("employer_payroll_tax", period=YEAR).sum()))
        return branch, changes

    def run(task):
        gc.collect()
        return run_unit.run_with_deep_stack(run_unit._alternative_group, task)

    def comparable(unit):
        unit = copy.deepcopy(unit)
        del unit["groups"], unit["metadata"]["run_date"]

        def billions(value):
            if isinstance(value, dict):
                return {k: billions(v) for k, v in value.items()}
            return value / 1e9 if isinstance(value, (int, float)) else value

        level = unit["levels"][0]
        for key in ("components", "states", "health_gaps", "federal_match_check"):
            level[key] = billions(level[key])
        return unit

    units = {"base": base}
    with patch.object(alt, "apply", inspect):
        for name in alt.NAMES:
            pair, payroll = [], []
            for plan in (one, two):
                start = time.monotonic()
                unit = run_unit.run_alternative(
                    plan, constants, name, {}, base if name in alt.PAYROLL else None, run
                )
                if plan is one:
                    elapsed = time.monotonic() - start
                upload.check(unit, upload.ALTERNATIVE_UNIT)
                pair.append(comparable(unit))
            found, gap = check_state_groups.differences(*pair)
            reporter.write_line(f"{name} one group {elapsed:.2f}s, largest gap {gap:.4g}")
            assert found == []
            # The unit reports the branch's taxes, not the baseline's.
            reported = unit["levels"][0]["components"]["employer_payroll_tax"]
            assert reported == pytest.approx(payroll[0], rel=1e-6)
            assert abs(reported - before["employer_payroll_tax"]) > 1e-4 * reported
            units[name] = unit
    return units


def test_drivers_and_conclusions(alternatives, tmp_path):
    from analysis import conclusion_rules as rules, join_units, shift_drivers

    paths = []
    for name, unit in alternatives.items():
        path = tmp_path / (name + ".json")
        upload.write(unit, path, upload.UNIT if name == "base" else upload.ALTERNATIVE_UNIT)
        paths.append(str(path))
    shift_drivers.main([str(tmp_path / rules.DRIVERS), *reversed(paths)])
    sweep = join_units.sweep_file({"base": alternatives["base"]})
    upload.write(sweep, tmp_path / rules.SWEEP, upload.SWEEP)
    place = rules.Place(tmp_path)
    result = place.read(rules.DRIVERS)
    assert rules.shift_numbers(place)["alternatives_b"] == {
        name: result["alternatives"][name]["total_rev_change_b"] for name in rules.ALTERNATIVES
    }
    assert result["base_total_rev_change_b"] == sweep["scenarios"][1]["total_rev_change_b"]


def test_private_failures(tmp_path, monkeypatch, capfd):
    """Observe the actual pipes, retries and temporary files before cleanup."""
    from pathlib import Path
    from analysis import shift_alternatives as alt

    marker = "81726354"
    data = made_up_states.tables(102, seed=1)
    data["person"].loc[0, "employment_income_before_lsr"] = float(marker)
    path = made_up_states.write(tmp_path / "synthetic.h5", data)
    work = tmp_path / "work"
    out = tmp_path / "out" / "unit.json"
    plan = state_groups.cut(path, tmp_path / "source", 1)
    constants = national_constants.first_pass(plan, dataset_end_year=YEAR)
    state_groups.delete(plan)
    record = tmp_path / "constants.json"
    upload.write(constants, record, upload.CONSTANTS)
    args = ["--dataset", path, "--constants", str(record), "--groups", "1",
            "--work-dir", str(work), "--output", str(out), "--levels", "10",
            "--alternative", alt.HIGH]
    actual = run_unit.subprocess.run
    cleanup = run_unit.tempfile.TemporaryDirectory.cleanup
    attempts, seen, leaks = [], set(), []

    def scan():
        for file in work.rglob("*"):
            if not file.is_file():
                continue
            seen.add(file.name)
            content = file.read_bytes()
            if file.suffix not in (".npz", ".h5") and marker.encode() in content:
                leaks.append(file.name)

    def observe(command, **kwargs):
        if "--alternative-group" not in command:
            return actual(command, **kwargs)
        scan()
        attempts.append(kwargs["input"])
        if marker in str(command) or marker in str(kwargs.get("env")):
            leaks.append("command")
        result = actual(command, **kwargs)
        scan()
        if marker in result.stderr or "Traceback" in result.stderr or marker in result.stdout:
            leaks.append("child")
        return result

    def inspect(folder):
        if Path(folder.name).parent == work:
            scan()
        cleanup(folder)

    def fail(*args, **kwargs):
        print(marker)
        raise ValueError(marker)

    original = alt.national_settings

    def settings(*args):
        values = original(*args)
        values["line"] = float(marker)
        del values["rate"]
        return values

    monkeypatch.setattr(run_unit.subprocess, "run", observe)
    monkeypatch.setattr(run_unit.tempfile.TemporaryDirectory, "cleanup", inspect)
    for owner, field, replacement, check in (
        (alt, "collect", fail, "first pass"),
        (alt, "national_settings", settings, "income inputs"),
        (national_constants, "total_problems", fail, "total_problems"),
        (upload, "write", fail, "upload"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(owner, field, replacement)
            with pytest.raises(SystemExit) as error:
                run_unit.main(args)
        message = str(error.value)
        assert check in message and alt.HIGH in message and "group" in message
        captured = capfd.readouterr()
        assert marker not in message + captured.out + captured.err
        assert not out.exists() and not list(work.iterdir())
    assert len(attempts) == 4 and attempts[0] == attempts[1] and marker in attempts[0]
    assert seen == {"plan.json", "group_00.h5", "group_00.npz"}
    assert not leaks


@pytest.fixture(scope="module")
def gains_units(tmp_path_factory, request):
    import time
    from unittest.mock import patch

    from analysis import esi_sensitivity as esi
    from analysis import shift_alternatives as alt
    from analysis.tests.test_large_gains_check import reference

    root = tmp_path_factory.mktemp("spread")
    data = made_up_states.tables(1200, seed=23)
    people = data["person"]
    first = ~people.person_household_id.duplicated()
    people[alt.STORED] = np.where(first & (people.person_household_id <= 1100), 2e6, 0.)
    people.loc[0, alt.STORED] = 8e7
    data["household"]["household_weight"] = 100.
    path = made_up_states.write(root / "states.h5", data)
    one = state_groups.cut(path, root / "one", 1)
    two = state_groups.cut(path, root / "two", 2)
    constants = national_constants.first_pass(one, dataset_end_year=YEAR)
    national = national_constants.national_totals(constants["totals"])
    factor = 1 + 0.1 * national.labor / national.capital
    expected = None
    collect, fiscal = alt.collect, run_unit._alternative_level
    seen = []

    def original(sim, name, path):
        nonlocal expected
        gains, weights = collect(sim, name, path)
        if expected is None:
            expected = np.asarray(reference(gains, weights))
            assert not np.array_equal(expected, gains)
        return gains, weights

    def inspect(sim, branch, pct):
        ids = alt.amounts(sim, "person_id").astype(int) - 1
        for key in (alt.GAINS, alt.STORED):
            np.testing.assert_allclose(alt.amounts(sim, key), expected[ids], rtol=1e-6)
        if pct:
            np.testing.assert_allclose(alt.amounts(branch, alt.GAINS), expected[ids] * factor, rtol=1e-6)
        seen.append(pct)
        return fiscal(sim, branch, pct)

    def spread(plan, overrides):
        return run_unit.run_alternative(
            plan, constants, alt.SPREAD, overrides,
            run=lambda task: run_unit.run_with_deep_stack(run_unit._alternative_group, task),
        )

    def comparable(unit):
        def billions(node):
            if isinstance(node, dict):
                return {k: billions(v) for k, v in node.items()}
            return None if node is None else node / 1e9

        result = copy.deepcopy(unit)
        del result["groups"], result["metadata"]["run_date"]
        for level in result["levels"]:
            for key in ("components", "states", "health_gaps", "federal_match_check", "payroll_states"):
                level[key] = billions(level[key])
        return result

    units = {}
    with patch.object(alt, "collect", original), patch.object(run_unit, "_alternative_level", inspect):
        start = time.monotonic()
        whole = spread(one, {})
        elapsed = time.monotonic() - start
        grouped = spread(two, {})
        found, gap = check_state_groups.differences(comparable(whole), comparable(grouped))
        reporter = request.config.pluginmanager.getplugin("terminalreporter")
        reporter.write_line(f"gains_spread one group {elapsed:.2f}s, largest gap {gap:.4g}")
        assert found == []
        assert grouped["capital_income_change_b"] == 0.1 * national.labor / 1e9
        assert grouped["labor_income_change_b"] == -grouped["capital_income_change_b"]
        units["0.22", "states"] = grouped
        units["1.00", "states"] = spread(one, {esi.PARAMETER: 1.0})
    assert seen == [0, 10] * 4
    for key, overrides in (("0.22", {}), ("1.00", {esi.PARAMETER: 1.0})):
        units[key, "as_run"] = run_unit.run_unit(
            one, constants, [0, 10], root, parameter_overrides=overrides, run=run_unit.run_group,
        )
    return units


def test_gains_conclusions(gains_units, tmp_path):
    from analysis import conclusion_rules as rules
    from analysis import join_units
    from analysis import large_gains_check as check
    from analysis.state_payroll_by_state import OWN_PAYROLL

    def net(level, code):
        state = level["states"][code]
        return (
            state["household_state_tax_before_refundable_credits"]
            - state["household_refundable_state_tax_credits"]
            - state["household_state_benefits"] - state["tanf_charge"] - state["state_health"]
            + sum(level["payroll_states"][code][key] for key in OWN_PAYROLL)
        )

    paths = []
    for (key, kind), unit in gains_units.items():
        path = tmp_path / f"{kind}_{key}.json"
        upload.write(unit, path, upload.UNIT if kind == "as_run" else upload.SPREAD_UNIT)
        paths.append(str(path))
        if kind == "as_run":
            target = rules.SWEEP if key == "0.22" else rules.MULTIPLIER_RUNS[1]
            upload.write(join_units.sweep_file({"unit": unit}), tmp_path / target, upload.SWEEP)
            if key == "0.22":
                upload.write(join_units.payroll_file({"unit": unit}), tmp_path / rules.PAYROLL, upload.PAYROLL)
    out = tmp_path / rules.LARGE_GAINS
    check.main([str(out), *reversed(paths)])
    place = rules.Place(tmp_path)
    numbers = rules.shift_numbers(place)
    assert not numbers.get("spread_errors")
    result = place.read(rules.LARGE_GAINS)
    for (key, kind), unit in gains_units.items():
        before, after = unit["levels"]
        expected = {s: (net(after, s) - net(before, s)) / 1e9 for s in upload.STATES}
        assert result["multipliers"][key][kind] == pytest.approx(expected, abs=1e-12)
        name = "states_b" if kind == "as_run" else "states_gains_spread_b"
        assert numbers[name][key] == pytest.approx(expected, abs=1e-12)
    result["multipliers"]["1.00"]["as_run"]["CA"] += 1
    from unittest.mock import patch

    read = place.read_optional
    def wrong(self, path):
        return result if path == rules.LARGE_GAINS else read(path)

    with patch.object(type(place), "read_optional", wrong), pytest.raises(ValueError, match="CA"):
        rules.shift_numbers(place)
