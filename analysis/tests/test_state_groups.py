"""Runs in groups of whole states: the parts that need no engine.

``test_state_groups_engine.py`` compares groups with one run on policyengine-us.
"""

import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from analysis import (
    check_state_groups,
    fiscal,
    health_tanf,
    income_distribution_breakdown as breakdown,
    join_units,
    metrics,
    national_constants,
    run_unit,
    sampling_interval,
    state_groups,
    upload,
)
from analysis.compute_decile_impacts import _decile_stats, baseline_deciles
from analysis.labor_capital_shift import _apply_shift
from analysis.labor_inputs import LABOR_VARS
from analysis.tests import made_up_states
from analysis.tests.test_extract_results import FakeSeries as ResultSeries
from analysis.tests.test_extract_results import FakeSimulation as ResultSimulation
from analysis.tests.test_modeling_regressions import FakeSeries, FakeSimulation

COMMIT = "c" * 40


# --- Planning and cutting ------------------------------------------------------


def test_the_largest_states_go_first_into_the_smallest_group():
    people = {6: 50, 48: 40, 12: 30, 36: 20, 1: 10}
    assert state_groups.plan_groups(people, groups=2) == [[1, 6, 36], [12, 48]]
    with pytest.raises(ValueError, match="80 people, over the limit of 79"):
        state_groups.plan_groups(people, groups=2, max_people=79)
    with pytest.raises(ValueError, match="can't make 6 groups of 5 states"):
        state_groups.plan_groups(people, groups=6)


def test_the_states_are_the_fifty_and_dc():
    assert len(state_groups.STATES) == 51
    assert {1, 11, 56} <= state_groups.STATES
    assert not {3, 60, 72} & state_groups.STATES


@pytest.fixture
def made():
    return made_up_states.tables(120)


def _file(made, tmp_path):
    pytest.importorskip("tables")
    return made_up_states.write(tmp_path / "made_up.h5", made)


def test_the_cut_keeps_every_record_once_and_in_order(made, tmp_path):
    path = _file(made, tmp_path)
    plan = state_groups.cut(path, tmp_path / "groups", groups=6)
    assert sorted(s for group in plan["groups"] for s in group["states"]) == sorted(
        state_groups.STATES
    )
    assert plan["source"]["sha256"] == state_groups.sha256(path)
    rows, survey = [], {}
    for group in plan["groups"]:
        assert group["sha256"] == state_groups.sha256(group["file"])
        with np.load(group["rows"]) as saved:
            row, ids, numbers = (saved[k] for k in ("row", "household_id", "survey_household"))
        household = pd.read_hdf(group["file"], "household")
        expected = made["household"].iloc[row].reset_index(drop=True)
        pd.testing.assert_frame_equal(household, expected)
        assert household["household_id"].tolist() == ids.tolist()
        assert set(household["state_fips"]) == set(group["states"])
        person = pd.read_hdf(group["file"], "person")
        of_group = made["person"]["person_household_id"].isin(ids)
        pd.testing.assert_frame_equal(person, made["person"][of_group].reset_index(drop=True))
        assert len(person) == group["people"]
        rows += row.tolist()
        survey |= dict(zip(row.tolist(), numbers.tolist()))
    assert sorted(rows) == list(range(120))
    # One number for each pair of survey year and survey household, over the
    # whole file, whichever groups its copies fall in.
    first = made["person"].groupby("person_household_id")["source_year"].first()
    keys = list(zip(first, made["household"]["household_source_id"]))
    assert len(set(zip(keys, (survey[i] for i in range(120))))) == len(set(keys))
    assert len(set(survey.values())) == len(set(keys)) == plan["survey_households"]
    # The same folder serves a second step, and refuses another cut.
    assert state_groups.cut(path, tmp_path / "groups", groups=6) == plan
    with pytest.raises(ValueError, match="holds another cut"):
        state_groups.cut(path, tmp_path / "groups", groups=5)
    state_groups.delete(plan)
    assert list((tmp_path / "groups").iterdir()) == []


def test_survey_households_are_numbered_in_the_order_of_the_people():
    """The published interval's order, which the seed's draws depend on."""
    person = pd.DataFrame({"source_year": [2023, 2022, 2022, 2023]})
    household = pd.DataFrame({"household_source_id": [7, 7, 9]})
    # The file's first person lives in its third household.
    home = np.array([2, 0, 0, 1])
    found = state_groups.survey_households(person, household, home)
    assert found.tolist() == [1, 2, 0]
    assert state_groups.survey_households(person[[]], household, home) is None


@pytest.mark.parametrize("missing", [None, np.nan])
def test_a_household_without_a_survey_name_is_refused(missing):
    # Two of them would otherwise count as one survey household.
    person = pd.DataFrame({"source_year": [2022, 2022, 2022]})
    household = pd.DataFrame({"household_source_id": [missing, missing, 9]})
    home = np.array([0, 1, 2])
    with pytest.raises(ValueError, match="names no survey household"):
        state_groups.survey_households(person, household, home)
    household = pd.DataFrame({"household_source_id": [7, 8, 9]})
    with pytest.raises(ValueError, match="names no survey household"):
        state_groups.survey_households(
            pd.DataFrame({"source_year": [2022, missing, 2022]}), household, home
        )
    # A household's first person can't speak for people of another year.
    with pytest.raises(ValueError, match="different source_years"):
        state_groups.survey_households(
            pd.DataFrame({"source_year": [2022, 2023, 2022]}), household, np.array([0, 0, 1])
        )


@pytest.mark.parametrize("fails", ["to_hdf", "savez", "plan"])
def test_a_cut_that_fails_leaves_no_file(fails, made, tmp_path, monkeypatch):
    calls = []

    def second_time(original):
        def wrapped(*args, **kwargs):
            calls.append(True)
            if len(calls) > 1:
                raise OSError("no space left")
            return original(*args, **kwargs)

        return wrapped

    path = _file(made, tmp_path)
    if fails == "to_hdf":
        monkeypatch.setattr(pd.HDFStore, "put", second_time(pd.HDFStore.put))
    if fails == "savez":
        monkeypatch.setattr(np, "savez", second_time(np.savez))
    if fails == "plan":
        calls.append(True)
        monkeypatch.setattr(state_groups.json, "dump", second_time(json.dump))
    with pytest.raises(OSError, match="no space left"):
        state_groups.cut(path, tmp_path / "groups", 6)
    assert list((tmp_path / "groups").iterdir()) == []


@pytest.mark.parametrize("name", ["row", "survey_household"])
def test_a_row_file_that_changed_since_the_cut_is_refused(name, tmp_path):
    ids = np.arange(4)
    own = {"row": np.arange(4), "household_id": ids, "survey_household": np.arange(4)}
    np.savez(tmp_path / "group.npz", **own)
    np.savez(tmp_path / "result.npz", household_id=ids)
    (tmp_path / "result.json").write_text("{}")
    path = str(tmp_path / "group.npz")
    plan = {"groups": [{"rows": path, "rows_sha256": state_groups.sha256(path)}]}
    tasks = [{"sums": tmp_path / "result.json", "columns": tmp_path / "result.npz"}]
    ((_, columns),) = run_unit.load_groups(plan, tasks)
    assert columns["row"].tolist() == [0, 1, 2, 3]
    # The households are the same ones, so only the sha256 shows it.
    np.savez(tmp_path / "group.npz", **{**own, name: own[name][::-1]})
    with pytest.raises(ValueError, match="changed since it was cut"):
        run_unit.load_groups(plan, tasks)


def _drop_a_state(made):
    gone = made["household"].loc[made["household"]["state_fips"] == 56, "household_id"]
    person = made["person"][~made["person"]["person_household_id"].isin(gone)]
    out = {"person": person}
    for unit in state_groups.UNITS:
        kept = person[f"person_{unit}_id"]
        out[unit] = made[unit][made[unit][f"{unit}_id"].isin(kept)]
    return {name: table.reset_index(drop=True) for name, table in out.items()}


def _join_two_units(unit):
    def change(made):
        person = made["person"]
        column = f"person_{unit}_id"
        home = person["person_household_id"]
        first, second = (person.loc[home == h, column].iloc[0] for h in (1, 2))
        person.loc[person[column] == second, column] = first
        made[unit] = made[unit][made[unit][f"{unit}_id"] != second].reset_index(drop=True)
        return made

    return change


def _claim_from_next_door(made):
    made["person"]["medicaid_claiming_tax_unit_id"] = 0
    made["person"].loc[0, "medicaid_claiming_tax_unit_id"] = 2
    return made


def _repeat_a_household(made):
    made["household"] = pd.concat(
        [made["household"], made["household"].iloc[[0]].assign(state_fips=6)], ignore_index=True
    )
    return made


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_drop_a_state, r"lacks \[56\], and 0 households name no state"),
        *((_join_two_units(u), f"a {u} crosses households") for u in state_groups.UNITS[1:]),
        (_claim_from_next_door, "medicaid_claiming_tax_unit_id crosses households"),
        (_repeat_a_household, "household_id must be unique"),
    ],
)
def test_the_cut_refuses_a_file_it_would_split(made, tmp_path, change, message):
    path = _file(change(made), tmp_path)
    with pytest.raises(ValueError, match=message):
        state_groups.cut(path, tmp_path / "groups", groups=6)


def test_a_wrong_state_column_is_counted_and_not_repeated(made, tmp_path):
    for value in ("household_8675309", 8675309.0, 6.5, np.nan):
        text = isinstance(value, str)
        states = made["household"]["state_fips"].astype(str if text else float)
        states.iloc[-3:] = value
        path = _file({**made, "household": made["household"].assign(state_fips=states)}, tmp_path)
        with pytest.raises(ValueError, match="3 households name no state") as refused:
            state_groups.cut(path, tmp_path / "groups", groups=6)
        assert "8675309" not in str(refused.value)


def test_the_cut_refuses_weights_in_a_table_of_their_own(made, tmp_path):
    path = _file({**made, "state_weights": made["household"]}, tmp_path)
    with pytest.raises(ValueError, match="weights in a table of their own"):
        state_groups.cut(path, tmp_path / "groups", groups=6)


# --- The first pass ------------------------------------------------------------


TOTALS = {
    "labor_income": {"employment_income": 9e12, "self_employment_income": 1e12},
    "capital_income": {"long_term_capital_gains": 2e12},
}


def test_totals_add_up_across_groups_and_must_match_the_first_pass():
    halves = [
        {
            "labor_income": {"employment_income": wages, "self_employment_income": 5e11},
            "capital_income": {"long_term_capital_gains": 1e12},
        }
        for wages in (4e12, 5e12)
    ]
    totals = national_constants.add_up(halves)
    assert totals == TOTALS
    assert national_constants.national_totals(totals) == (1e13, 2e12)
    assert national_constants.total_problems(totals, TOTALS) == []
    # One part in a billion passes and a missing state doesn't.
    near = copy.deepcopy(TOTALS)
    near["labor_income"]["employment_income"] *= 1 + 0.9e-9
    assert national_constants.total_problems(near, TOTALS) == []
    near["labor_income"]["employment_income"] *= 1 - 5e-9
    assert "labor_income.employment_income: the groups hold" in national_constants.total_problems(
        near, TOTALS
    )[0]
    fewer = {**TOTALS, "labor_income": {"employment_income": 1e13}}
    assert "other variables" in national_constants.total_problems(fewer, TOTALS)[0]
    with pytest.raises(ValueError, match="different numbers"):
        national_constants.add_up([TOTALS, fewer])
    with pytest.raises(ValueError, match="isn't a finite number"):
        national_constants.add_up([{"a": 1.0}, {"a": float("nan")}])


CAPITAL = {
    "long_term_capital_gains": [10.0, -5.0, 5.0, 40.0],
    "short_term_capital_gains": [0.0, 3.0, 0.0, 1.0],
    "taxable_interest_income": [2.0, 0.0, 0.0, 6.0],
    "qualified_dividend_income": [3.0, 1.0, 0.0, 0.0],
    "non_qualified_dividend_income": [0.0, 0.0, 2.0, 0.0],
    "rental_income": [-8.0, 0.0, 0.0, 9.0],
}
LABOR = {
    "employment_income": [100.0, 50.0, 0.0, 70.0],
    "self_employment_income": [20.0, -10.0, 10.0, 0.0],
    "sstb_self_employment_income": [0.0, 0.0, 30.0, 0.0],
}
WEIGHTS = np.array([1.0, 2.0, 1.0, 3.0])


def _simulation(rows):
    series = {
        name: FakeSeries(np.array(values)[rows], WEIGHTS[rows])
        for name, values in {**CAPITAL, **LABOR}.items()
    }
    sim = FakeSimulation(series)
    sim.tax_benefit_system = SimpleNamespace(variables=dict.fromkeys(series))
    return sim


def test_groups_shift_as_the_whole_country_does():
    whole = _simulation(slice(None))
    expected, freed = _apply_shift(whole, "shift", 0.5)
    halves = [_simulation(slice(0, 2)), _simulation(slice(2, 4))]
    totals = national_constants.add_up([national_constants.shift_totals(sim) for sim in halves])
    national = national_constants.national_totals(totals)
    branches = []
    for sim in halves:
        branch, national_freed = _apply_shift(sim, "shift", 0.5, national)
        assert national_freed == pytest.approx(freed)
        branches.append(branch)
    for name in expected.inputs:
        together = np.concatenate([branch.inputs[name] for branch in branches])
        assert together.tolist() == pytest.approx(expected.inputs[name].tolist()), name
    # Alone, a group would use its own factor.
    alone, _ = _apply_shift(_simulation(slice(0, 2)), "shift", 0.5)
    gains = "long_term_capital_gains"
    assert abs(alone.inputs[gains][0] - expected.inputs[gains][0]) > 1
    with pytest.raises(ValueError, match="must be positive"):
        _apply_shift(halves[0], "shift", 0.5, national._replace(capital=0.0))


def test_sums_over_groups_give_the_whole_run_s_results():
    r = np.random.default_rng(0)
    weights = r.uniform(1, 9, 40)
    whole = {
        name: r.uniform(0, 1e5, 40)
        for name in (
            "household_net_income",
            "household_net_income_including_health_benefits",
            "household_market_income",
            "income_tax",
            "state_income_tax",
            "healthcare_benefit_value",
            "medicaid_cost",
            "per_capita_chip",
            "assigned_aca_ptc",
        )
    }
    poverty = "spm_unit_is_in_spm_poverty"
    whole[poverty] = (r.random(40) < 0.3) * 1.0
    # Poverty counts people, who have weights of their own.
    weight_of = {name: r.uniform(1, 9, 40) if name == poverty else weights for name in whole}

    def simulation(rows):
        return ResultSimulation(
            {
                name: ResultSeries(values[rows], weight_of[name][rows])
                for name, values in whole.items()
            }
        )

    expected = metrics.extract_results(simulation(slice(None)), "10% shift")
    for field, name in (
        ("spm_poverty_rate", poverty),
        ("mean_net_income", "household_net_income"),
        ("mean_market_income", "household_market_income"),
    ):
        average = np.average(whole[name], weights=weight_of[name])
        assert expected[field] == pytest.approx(average), field
    sums = national_constants.add_up(
        [
            metrics.result_sums(metrics.result_series(simulation(rows)))
            for rows in (slice(0, 13), slice(13, 40))
        ]
    )
    series = metrics.result_series(simulation(slice(None)))
    distribution = metrics.distribution_measures(
        *(
            series[name]
            for name in ("net_income", "net_income_including_health_benefits", "market_income")
        )
    )
    found = metrics.results("10% shift", sums, distribution)
    assert found.keys() == {name for name in expected if not name.startswith("_")}
    for name, value in found.items():
        assert value == (pytest.approx(expected[name]) if name != "label" else "10% shift"), name


def test_small_health_gaps_in_every_group_fail_together():
    """Each group may miss by under $1 million; twenty of them together may not."""
    name = "the shares differ"
    group = {name: {"residual": 0.9e6, "scale": 1e10}}
    health_tanf.check_national_gaps(group)
    with pytest.raises(AssertionError, match=r"the shares differ \(\$18,000,000 weighted\)"):
        health_tanf.check_national_gaps(national_constants.add_up([group] * 20))
    # A millionth of the spending is still rounding.
    large = {name: {"residual": 0.9e6, "scale": 1e12}}
    health_tanf.check_national_gaps(national_constants.add_up([large] * 20))


# --- What may leave the machine ------------------------------------------------


def test_an_upload_holds_the_listed_totals_and_nothing_else(tmp_path):
    level = {
        "shift_pct": 0,
        "results": {"people": 3.0},
        "states": {"CA": {"snap": 1.0}},
        "deciles": [{"decile": i, "weight": 1.0, "mean_net": 2.0} for i in range(1, 11)],
        "federal_match_check": None,
    }
    path = tmp_path / "unit.json"
    upload.write({"levels": [level]}, path, upload.UNIT)
    assert json.loads(path.read_text()) == {"levels": [level]}
    path.unlink()

    people = [{"household_id": i, "income": 1.0} for i in range(3)]
    for name, unit in {
        "a short list of households": {"households": people},
        "a few draws by name": {"interval": {"draw_1": 0.1}},
        "blocks of draws": {"rows": [{"draws": [0.1] * 60}] * 60},
        "households in a known list": {"levels": people},
        "a household beside a total": {"levels": [{**level, "household_id": 7}]},
        "households as a total": {"levels": [{**level, "results": {"people": [1.0, 2.0]}}]},
        "households as deciles": {"levels": [{**level, "deciles": level["deciles"] * 2}]},
        "households as states": {"levels": [{**level, "states": {"7": {"snap": 1.0}}}]},
        "a field one state has": {"levels": [{**level, "states": {"CA": {"id": 1.0}}}]},
        "draws as an interval": {"interval": {"revenue": {"interval_95_b": [0.1, 0.2, 0.3]}}},
        "records in the constants": {"constants": {"households": people}},
        "an unknown income": {"constants": {"totals": {"labor_income": {"id_1": 1.0}}}},
        "numbers in the engine's record": {"metadata": {"policyengine_bundle": {"ids": [1, 2]}}},
        "a long engine's record": {"metadata": {"policyengine_bundle": {"ids": ["1"] * 500}}},
        "households as parameters": {
            "metadata": {"policyengine_bundle": {"parameter_overrides": {"17": 1.0}}}
        },
        "a long text": {"study": "1,2,3," * 1000},
        "an array": {"year": np.zeros(3)},
        "a missing number": {"year": float("nan")},
    }.items():
        with pytest.raises(ValueError):
            upload.write(unit, path, upload.UNIT)
        assert not path.exists(), name
    # The engine's record: overrides sit in one place, count as entries, and hold numbers.
    many = {f"gov.x{i}": 1.0 for i in range(20)}
    for name, record in {
        "tables of overrides": {f"t{i}": {"parameter_overrides": many} for i in range(100)},
        "an override inside a table": {"spm": {"parameter_overrides": {"gov.x": 1.0}}},
        "too many overrides": {"parameter_overrides": {f"gov.x{i}": 1.0 for i in range(201)}},
        "a table as an override": {"parameter_overrides": {"gov.x": {"gov.y": 1.0}}},
        "a text as an override": {"parameter_overrides": {"gov.x": "1"}},
        "a number": {"spm": 1.0},
        "ids as names": {"spm": {"17": "x"}},
        "a number as a name": {17: "x"},
        "a long name": {"x" * 3000: "x"},
        "a list": ["x"],
    }.items():
        with pytest.raises(ValueError):
            upload.check({"metadata": {"policyengine_bundle": record}}, upload.UNIT)
            pytest.fail(name)
    with pytest.raises(ValueError):
        upload.check(
            {"metadata": {"branch_arrays": {"parameter_overrides": {"gov.x": 1.0}}}}, upload.UNIT
        )
    # What a sensitivity run and the engine say of themselves passes.
    record = {
        "parameter_overrides": {"gov.hhs.medicaid.x": 0.5},
        "legacy_input_renames": {"old_name": "new_name"},
        "runtime_packages": {"policyengine-core": "3.49.44"},
        "certified_by": None,
    }
    upload.check({"metadata": {"policyengine_bundle": record}}, upload.UNIT)


HOUSEHOLD = {"household_id": "8675309", "income": "51234.56"}


@pytest.mark.parametrize(
    "metadata",
    [
        {"policyengine_bundle": {"preview": HOUSEHOLD}},
        {"policyengine_bundle": {"spm": HOUSEHOLD}},
        {"policyengine_bundle": {"runtime_packages": HOUSEHOLD}},
        {"policyengine_bundle": {"legacy_input_renames": HOUSEHOLD}},
        {"policyengine_bundle": {"legacy_input_renames": {"household_8675309": "income"}}},
        {"policyengine_bundle": {"net_income_excluded_benefits": ["8675309", "51234.56"]}},
        {"policyengine_bundle": {"model_version": "household 8675309"}},
        {"health_tanf_programs": {"preview": [HOUSEHOLD]}},
        {"health_tanf_programs": {"state": ["8675309"]}},
        {"branch_arrays": HOUSEHOLD},
        {"labor_income_vars": ["8675309"]},
        {"run_date": "8675309"},
        {"code_commit": "8675309"},
        {"dataset_sha256": "8675309"},
    ],
)
def test_a_household_written_as_text_is_no_part_of_a_run_s_record(metadata):
    with pytest.raises(ValueError) as refused:
        upload.check({"metadata": metadata}, upload.UNIT)
    assert "8675309" not in str(refused.value) and "51234" not in str(refused.value)


MARKER = "household_8675309"


@pytest.mark.parametrize(
    "unit",
    [
        {MARKER: 1.0},
        {"levels": [{"states": {MARKER: {}}}]},
        {"metadata": {"policyengine_bundle": {MARKER: 1.0}}},
        {"metadata": {"policyengine_bundle": {"spm": {MARKER + " x": "y"}}}},
        {"metadata": {"policyengine_bundle": {"parameter_overrides": {MARKER: 1.0}}}},
        {"metadata": {"policyengine_bundle": {"parameter_overrides": {"gov." + MARKER: "y"}}}},
        {"study": MARKER * 1000},
        {"year": MARKER},
    ],
)
def test_a_refusal_repeats_no_name_or_value_it_refused(unit):
    with pytest.raises(ValueError) as refused:
        upload.check(unit, upload.UNIT)
    assert "8675309" not in str(refused.value)


def test_a_saved_file_is_checked_before_a_comparison_prints_it(tmp_path, capsys):
    # A unit and a saved whole run come from another step, and problems print parts of them.
    (tmp_path / "unit.json").write_text(json.dumps({**_unit([0]), MARKER: 8675309}))
    with pytest.raises(ValueError, match="doesn't list"):
        join_units.main([str(tmp_path / "sweep.json"), str(tmp_path / "unit.json")])
    (tmp_path / check_state_groups.WHOLE).write_text(json.dumps({"sweep": {MARKER: 8675309}}))
    with pytest.raises(ValueError, match="doesn't list"):
        check_state_groups._load_whole(tmp_path, tmp_path, [0])
    (tmp_path / "constants.json").write_text(json.dumps({**_constants(), MARKER: 8675309}))
    options = ["--dataset", "x.h5", "--work-dir", str(tmp_path / "work"), "--levels", "0"]
    options += ["--constants", str(tmp_path / "constants.json"), "--output", str(tmp_path / "u")]
    with pytest.raises(ValueError, match="doesn't list"):
        run_unit.main(options)
    assert "8675309" not in capsys.readouterr().out


def test_household_records_stay_out_of_the_folder_that_is_uploaded(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (tmp_path / "link").symlink_to(out)
    totals = {"labor_income": {"employment_income": 1.0}, "capital_income": {"rental_income": 1.0}}
    (tmp_path / "constants.json").write_text(json.dumps(_constants(totals=totals)))
    monkeypatch.setattr(state_groups, "cut", lambda *a, **k: pytest.fail("it cut the file"))
    monkeypatch.setattr(check_state_groups, "whole_run", lambda *a: pytest.fail("it ran"))
    unit = ["--constants", str(tmp_path / "constants.json"), "--levels", "0"]
    for work in (out, out / "work", out / "a" / ".." / "work", tmp_path / "link" / "work"):
        shared = ["--dataset", "x.h5", "--work-dir", str(work)]
        for main, options in (
            (check_state_groups.main, ["--output-dir", str(out), "--whole-only"]),
            (check_state_groups.main, ["--output-dir", str(out)]),
            (national_constants.main, ["--output", str(out / "c.json"), "--keep-groups"]),
            (run_unit.main, [*unit, "--output", str(out / "u.json")]),
        ):
            with pytest.raises(ValueError, match="--work-dir takes household records"):
                main([*shared, *options])
    assert list(out.iterdir()) == []
    # Beside it, above it, or under a name that only starts the same.
    for work in (tmp_path / "work", tmp_path, tmp_path / "out-work"):
        assert state_groups.check_work_dir(work, out) == str(work.resolve())


def test_household_records_go_to_the_folder_that_was_checked(tmp_path, monkeypatch):
    """``out/current/..`` is ``scratch`` to the system and ``out`` once shortened."""
    out, scratch = tmp_path / "out", tmp_path / "scratch"
    out.mkdir()
    (scratch / "job").mkdir(parents=True)
    (out / "current").symlink_to(scratch / "job")
    (tmp_path / "constants.json").write_text(json.dumps(_constants()))
    used = []

    class Used(Exception):
        pass

    def stop(folder):
        used.append(folder)
        raise Used

    monkeypatch.setattr(state_groups, "cut", lambda path, folder, *a, **k: stop(folder))
    monkeypatch.setattr(check_state_groups, "whole_run", lambda path, levels, work, *a: stop(work))
    shared = ["--dataset", "x.h5", "--work-dir", f"{out}/current/.."]
    constants = ["--constants", str(tmp_path / "constants.json")]
    for main, options in (
        (check_state_groups.main, ["--output-dir", str(out), "--whole-only"]),
        (national_constants.main, ["--output", str(out / "c.json"), "--keep-groups"]),
        (run_unit.main, [*constants, "--levels", "0", "--output", str(out / "u.json")]),
    ):
        with pytest.raises(Used):
            main([*shared, *options])
    for folder in used:
        assert Path(folder).is_relative_to(scratch.resolve()), folder
        assert ".." not in Path(folder).parts
    assert len(used) == 3


def test_a_unit_takes_only_the_listed_parts_of_the_constants():
    totals = {"labor_income": {"employment_income": 1.0}, "capital_income": {"rental_income": 1.0}}
    constants = {**_constants(totals=totals), "households": [{"household_id": 1}]}
    kept = upload.only(constants, upload.CONSTANTS)
    assert kept == _constants(totals=totals)
    constants["metadata"] = {**constants["metadata"], "household_id": 1}
    with pytest.raises(ValueError, match="doesn't list"):
        upload.only(constants, upload.CONSTANTS)


# --- Adding up the groups ------------------------------------------------------


def test_a_relative_index_takes_the_largest_group_and_not_the_sum():
    assert run_unit._largest_drift([0.1, 0.3, 0.2]) == 0.3
    assert run_unit._largest_drift([0.0, 0.0]) == 0.0
    assert run_unit._largest_drift([None, None]) is None


def test_every_group_must_scale_capital_by_the_country_s_factor():
    national = national_constants.NationalTotals(labor=1e13, capital=2e12)
    before = [
        {"long_term_capital_gains": 5e11, "rental_income": 5e11},
        {"long_term_capital_gains": 1e12, "rental_income": 0.0},
    ]
    after = [{k: v * 1.5 for k, v in group.items()} for group in before]
    run_unit.check_one_factor(10, national, before, after)
    run_unit.check_one_factor(0, national, before, before)
    after[1]["long_term_capital_gains"] = 1.6e12
    with pytest.raises(ValueError, match="group 2 scaled capital income by 1.600000"):
        run_unit.check_one_factor(10, national, before, after)


def _interval_and_levels():
    """An interval, and the two levels whose reported changes it should hold."""
    components = {
        name: 0.0
        for name in (
            "household_tax_before_refundable_credits",
            "employer_payroll_tax",
            "household_refundable_tax_credits",
            "household_benefits",
            "household_market_income",
            "household_net_income",
            # The charts' lines, which net_fiscal_impact also adds up.
            "fed_income_tax_before_refundable_credits",
            "employee_social_security_tax",
            "employee_medicare_tax",
            "self_employment_tax",
            "state_tax_before_refundable_credits",
            "state_refundable_credits",
            "state_benefits",
            "tanf",
            *fiscal.HEALTH_TANF_KEYS,
        )
    }
    state = dict.fromkeys(
        (
            "household_state_tax_before_refundable_credits",
            "household_refundable_state_tax_credits",
            "household_state_benefits",
            *fiscal.HEALTH_TANF_KEYS,
        ),
        0.0,
    )
    before = {
        "results": {"people_in_poverty": 10.0, "people": 100.0},
        "components": components,
        "states": {"CA": state, "NY": state},
        "payroll_states": {code: dict.fromkeys(run_unit.OWN_PAYROLL, 0.0) for code in ("CA", "NY")},
    }
    after = {
        "results": {"people_in_poverty": 12.0, "people": 100.0},
        "components": {**components, "employer_payroll_tax": 5e9},
        "payroll_states": {
            "CA": dict.fromkeys(run_unit.OWN_PAYROLL, 1e9),
            "NY": before["payroll_states"]["NY"],
        },
        "states": {
            "CA": {**state, "household_state_tax_before_refundable_credits": 2e9},
            "NY": state,
        },
    }
    interval = {
        "states_with_payroll": {
            "CA": {"state_net_change_with_payroll_b": 5.0},
            "NY": {"state_net_change_with_payroll_b": 0.0},
        },
        "revenue": {"total_rev_change_b": 5.0},
        "poverty": {"baseline_poverty_percent": 10.0, "change_points": 2.0},
        "states": {"CA": {"state_net_change_b": 2.0}, "NY": {"state_net_change_b": 0.0}},
    }
    return interval, before, after


@pytest.mark.parametrize("credit_in_lines", [False, True])
def test_a_household_s_net_revenue_counts_each_program_once(credit_in_lines, monkeypatch):
    values = {
        "household_tax_before_refundable_credits": 10_000.0,
        "employer_payroll_tax": 2_000.0,
        "household_refundable_tax_credits": 900.0,
        health_tanf.PTC_IN_FORCE: 400.0,
        "household_benefits": 700.0,
        "household_state_tax_before_refundable_credits": 3_000.0,
        "household_refundable_state_tax_credits": 50.0,
        "household_state_benefits": 60.0,
    }
    frame = {
        "tanf_in_state_benefits": 7.0,
        "health_total": 1_100.0,
        "tanf_charge": 5.0,
        "state_health": 300.0,
    }
    monkeypatch.setattr(health_tanf, "ptc_in_credit_lines", lambda sim, year: credit_in_lines)
    sim = SimpleNamespace(calculate=lambda variable, map_to, period: [values[variable]])
    everyone, state = fiscal.household_net_revenue(sim, 2026, frame)
    # Taxes less credits, benefits and health. State benefits can repeat part of
    # TANF, which counts once, and the health line can hold the premium credit.
    credits = 500 if credit_in_lines else 900
    assert everyone.tolist() == [10_000 + 2_000 - credits - 700 + 7 - 1_100]
    assert state.tolist() == [3_000 - 50 - 60 - 5 - 300]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda i: i["revenue"].update(total_rev_change_b=5.00001), "revenue change: the house"),
        (lambda i: i["states"]["CA"].update(state_net_change_b=1.9), "CA change: the house"),
        (lambda i: i["states_with_payroll"]["CA"].update(state_net_change_with_payroll_b=2.0),
         "CA change with payroll"),
        (lambda i: i["states"].pop("NY"), "covers other states"),
        (lambda i: i["poverty"].update(baseline_poverty_percent=10.1), "poverty rate"),
        (lambda i: i["poverty"].update(change_points=-2.0), "poverty change"),
    ],
)
def test_an_interval_around_another_change_is_refused(change, message):
    interval, before, after = _interval_and_levels()
    run_unit.check_interval_measures_the_line(interval, before, after)
    change(interval)
    with pytest.raises(ValueError, match=message):
        run_unit.check_interval_measures_the_line(interval, before, after)


def test_pooling_restores_the_file_s_order_and_finds_each_household_once():
    parts = [
        {"row": np.array([1, 3]), "income": np.array([10.0, 30.0])},
        {"row": np.array([0, 2]), "income": np.array([0.0, 20.0])},
    ]
    assert run_unit.pool(parts, 4)["income"].tolist() == [0.0, 10.0, 20.0, 30.0]
    with pytest.raises(ValueError, match="each of the file's 5 households once"):
        run_unit.pool(parts, 5)
    parts[1]["row"] = np.array([0, 1])
    with pytest.raises(ValueError, match="each of the file's 4 households once"):
        run_unit.pool(parts, 4)


def test_group_order_would_change_the_deciles():
    """Many households tie at zero income, and ties fall in row order."""
    income = np.array([0.0] * 12 + [5.0] * 8)
    net = np.arange(20.0)
    weight = np.ones(20)
    in_order = _decile_stats(net, weight, baseline_deciles(income, weight))
    group_order = np.concatenate([np.arange(0, 20, 2), np.arange(1, 20, 2)])
    shuffled = _decile_stats(
        net[group_order], weight, baseline_deciles(income[group_order], weight)
    )
    found, _ = check_state_groups.differences(in_order, shuffled)
    assert any("mean_net" in problem for problem in found)


def test_a_failed_group_runs_once_more_and_then_stops_the_unit(tmp_path, monkeypatch):
    codes = []

    def run(command, cwd):
        assert command[-2] == "--one-group"
        return SimpleNamespace(returncode=codes.pop(0))

    monkeypatch.setattr(run_unit.subprocess, "run", run)
    task = {"file": "group_00.h5", "sums": str(tmp_path / "result_00.json")}
    codes = [1, 0]
    run_unit._run_in_process_of_its_own(task)
    assert codes == []
    codes = [1, 1, 0]
    with pytest.raises(RuntimeError, match="group_00.h5 failed twice"):
        run_unit._run_in_process_of_its_own(task)
    assert codes == [0]
    assert list(tmp_path.iterdir()) == []


def test_a_group_file_that_changed_since_the_cut_is_refused(tmp_path, monkeypatch):
    # The results name the source file, so nothing later would show the change.
    from analysis import policyengine_runtime

    path = tmp_path / "group_00.h5"
    path.write_bytes(b"as cut")
    cut = state_groups.sha256(path)
    monkeypatch.setattr(
        policyengine_runtime,
        "managed_us_microsimulation",
        lambda dataset, **options: SimpleNamespace(
            policyengine_bundle={"runtime_dataset_source": str(dataset)}
        ),
    )
    national_constants.simulate(str(path), sha256=cut)
    path.write_bytes(b"something else")
    with pytest.raises(RuntimeError, match="changed since it was cut"):
        national_constants.simulate(str(path), sha256=cut)

    # The first pass and every group of a unit ask for the check.
    asked = []

    def simulate(path, *args, sha256=None, **options):
        asked.append(sha256)
        raise RuntimeError("stop")

    monkeypatch.setattr(national_constants, "simulate", simulate)
    plan = {"groups": [{"file": str(path), "sha256": cut}]}
    with pytest.raises(RuntimeError, match="stop"):
        national_constants.first_pass(plan)
    constants = {"totals": TOTALS, "dataset_end_year": 2026}
    (task,) = run_unit._group_tasks(plan, constants, [0], str(tmp_path), False, {})
    with pytest.raises(RuntimeError, match="stop"):
        run_unit._run_group(task)
    assert asked == [cut, cut]


@pytest.mark.parametrize("part", ["components", "states"])
def test_a_field_the_lists_lack_stops_the_first_group_at_its_first_level(
    part, tmp_path, monkeypatch
):
    levels = []

    def simulate_level(simulate, level, national, intervals):
        assert not intervals
        levels.append(level)
        sums = {"components": {"snap": 1.0}, "states": {"CA": {"snap": 1.0}}}
        (sums[part] if part == "components" else sums[part]["CA"])["new_credit"] = 1.0
        return None, sums, {}

    monkeypatch.setattr(run_unit, "_simulate_level", simulate_level)
    monkeypatch.setattr(run_unit.compute_shift_sweep, "_metadata", lambda sim, facts: {})
    plan = {"groups": [{"file": "group_00.h5", "sha256": "a" * 64}]}
    constants = {"totals": TOTALS, "dataset_end_year": 2026}
    (task,) = run_unit._group_tasks(plan, constants, [0, 10], str(tmp_path), False, {})
    with pytest.raises(ValueError, match=f"first level's {part}.* doesn't list"):
        run_unit._run_group(task)
    assert levels == [0] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("fails", ["the second group", "adding up"])
def test_household_columns_do_not_outlive_a_unit_that_fails(fails, tmp_path, monkeypatch):
    plan = {"groups": [{"file": f"group_0{i}.h5", "sha256": str(i) * 64} for i in (0, 1)]}
    constants = {"totals": TOTALS, "dataset_end_year": 2026}

    def run(task):
        for name in ("sums", "columns"):
            with open(task[name], "w") as out:
                out.write("records")
        if fails == "the second group" and task["file"] == "group_01.h5":
            raise RuntimeError(fails)

    def load_groups(plan, tasks):
        assert len(list(tmp_path.iterdir())) == 4
        raise RuntimeError(fails)

    monkeypatch.setattr(run_unit, "load_groups", load_groups)
    with pytest.raises(RuntimeError, match=fails):
        run_unit.run_unit(plan, constants, [0], str(tmp_path), run=run)
    assert list(tmp_path.iterdir()) == []


def test_two_groups_may_not_hold_one_state():
    with pytest.raises(ValueError, match="two groups hold"):
        run_unit._join_states([{"CA": {}}, {"CA": {}}])


def test_an_engine_that_adds_up_across_households_somewhere_new_is_refused():
    known = run_unit.STATE_AGGREGATES | {"household_income_decile"}
    run_unit.check_engine_list(known)
    with pytest.raises(RuntimeError, match="new_national_rank"):
        run_unit.check_engine_list(known | {"new_national_rank"})


# --- The sampling interval -----------------------------------------------------


def _interval_columns(n=400, seed=1):
    r = np.random.default_rng(seed)
    people = r.uniform(500, 5000, n)
    poor = r.random(n) < 0.2
    leave = poor & (r.random(n) < 0.1)
    enter = ~poor & (r.random(n) < 0.02)
    return {
        "survey_household": np.arange(n) % 300,
        "state": r.choice(["CA", "NY", "WY"], n),
        "people": people,
        "poor_before": people * poor,
        "leave_poverty": people * leave,
        "enter_poverty": people * enter,
        "revenue_change": r.normal(-1e6, 5e6, n),
        "state_net_change": r.normal(-1e5, 1e6, n),
    }


def test_payroll_uses_the_same_survey_households_and_preserves_every_other_field():
    columns = _interval_columns()
    original = sampling_interval.summary(columns, draws=200, seed=7)
    assert "states_with_payroll" not in original
    columns["payroll_change"] = np.random.default_rng(3).normal(0, 1e6, 400)
    found = sampling_interval.summary(columns, draws=200, seed=7)
    states = found.pop("states_with_payroll")
    assert found == original

    frame = pd.DataFrame(columns)
    people = frame.groupby("survey_household").people.sum()
    total = frame.state_net_change + frame.payroll_change
    by_state = total.groupby([frame.survey_household, frame.state]).sum().unstack(fill_value=0)
    assert set(states) == set(by_state)
    rng = np.random.default_rng(7)
    samples = []
    for _ in range(200):
        rows = rng.integers(0, len(people), len(people))
        samples.append(by_state.iloc[rows].sum() / people.iloc[rows].sum() * people.sum() / 1e9)
    for code, row in states.items():
        values = pd.DataFrame(samples)[code]
        assert row["state_net_change_with_payroll_b"] == pytest.approx(by_state[code].sum() / 1e9)
        assert row["standard_error_b"] == pytest.approx(values.std())
        assert row["interval_95_b"] == pytest.approx(np.percentile(values, [2.5, 97.5]))


def test_the_interval_repeats_a_plain_resampling():
    columns = _interval_columns()
    found = sampling_interval.summary(columns, draws=200, seed=7)
    frame = pd.DataFrame(columns)
    by_survey = frame.drop(columns="state").groupby("survey_household").sum()
    change = by_survey["enter_poverty"] - by_survey["leave_poverty"]
    population = by_survey["people"].sum()
    rng = np.random.default_rng(7)
    rates, revenues, wyoming = [], [], []
    in_wyoming = (
        frame["state_net_change"].where(frame["state"] == "WY", 0).groupby(
            frame["survey_household"]
        ).sum()
    )
    for _ in range(200):
        drawn = rng.integers(0, 300, 300)
        people = by_survey["people"].iloc[drawn].sum()
        rates.append(100 * change.iloc[drawn].sum() / people)
        revenues.append(by_survey["revenue_change"].iloc[drawn].sum() / people * population / 1e9)
        wyoming.append(in_wyoming.iloc[drawn].sum() / people * population / 1e9)
    assert found["clusters"] == 300
    poverty, revenue = found["poverty"], found["revenue"]
    assert poverty["change_points"] == pytest.approx(100 * change.sum() / population)
    assert poverty["change_points"] == pytest.approx(
        poverty["enter_poverty_points"] - poverty["leave_poverty_points"]
    )
    assert poverty["interval_95_points"] == pytest.approx(np.percentile(rates, [2.5, 97.5]))
    assert poverty["clusters_that_move"] == int(
        ((by_survey["enter_poverty"] + by_survey["leave_poverty"]) > 0).sum()
    )
    assert revenue["interval_95_b"] == pytest.approx(np.percentile(revenues, [2.5, 97.5]))
    assert revenue["standard_error_b"] == pytest.approx(np.std(revenues, ddof=1))
    assert found["states"]["WY"]["interval_95_b"] == pytest.approx(
        np.percentile(wyoming, [2.5, 97.5])
    )
    # The summary may leave the machine. The draws behind it may not.
    upload.check(found, upload.INTERVAL)


# --- Joining units -------------------------------------------------------------


def _metadata(**changes):
    return {
        "run_date": "2027-01-22",
        "dataset_sha256": "a" * 64,
        "code_commit": COMMIT,
        "policyengine_version": "6.31.4",
        "policyengine_us_version": "2.247.2",
        "policyengine_core_version": "3.49.44",
        "labor_income_vars": list(LABOR_VARS),
        **changes,
    }


def _complete(fields):
    """The smallest value with everything ``fields`` lists."""
    if isinstance(fields, upload.Rows):
        return [_complete(fields.each) for _ in range(fields.least)]
    if isinstance(fields, upload.By):
        return {name: _complete(fields.each) for name in fields.names}
    if isinstance(fields, dict):
        return {name: _complete(each) for name, each in fields.items()}
    return {upload.NUMBER: 1.0, upload.TEXT: "text", upload.FLAG: True}[fields]


#: Ten households in each state, or 51 in each decile.
HOUSEHOLDS = 510.0


def _chart_frame():
    """The columns the charts read, for as many households, with incomes that differ."""
    income = np.arange(HOUSEHOLDS) * 1e7
    frame = pd.DataFrame(
        {
            **dict.fromkeys(breakdown.REQUIRED_BASELINE_COLUMNS, 0.0),
            "household_weight": np.ones(len(income)),
            "household_market_income": income,
            "household_net_income": 0.9 * income,
            "employment_income": 0.7 * income,
            "long_term_capital_gains": 0.2 * income,
            "market": income,
            "benefits": 0.1 * income,
            "refundableCredits": 0.05 * income,
            "taxes": -0.25 * income,
        }
    )
    breakdown._add_income_groups(frame)
    return frame


def _level(shift):
    """A level with every part, whose states and deciles add up to the nation."""
    frame = _chart_frame()
    level = {**_complete(upload.LEVEL), "shift_pct": shift}
    # As January's engine: no repaid advance credit.
    for part in (level["components"], *level["states"].values()):
        for name in upload.REPAID_CREDIT:
            part.pop(name, None)
    net = float(frame["household_net_income"].sum())
    market = float(frame["household_market_income"].sum())
    level["results"].update(households=HOUSEHOLDS, net_income_total=net, market_income_total=market)
    level["distribution"].update(
        decile_shares=[0.1] * 10, decile_shares_including_health_benefits=[0.1] * 10
    )
    level["components"].update(
        dict.fromkeys(join_units.IN_STATES, 51e6),
        health_total=102e6,
        employee_state_payroll_tax=51,
        additional_medicare_tax=51,
        employer_payroll_tax=155,
        household_market_income=market,
        household_net_income=net,
    )
    for state in level["states"].values():
        state.update(dict.fromkeys(join_units.IN_STATES.values(), 1e6),
                     household_weight=10.0, health_total=2e6)
    for i, row in enumerate(level["deciles"]):
        row.update(decile=i + 1, weight=51.0, mean_net=net / HOUSEHOLDS)
    return level


def _with_an_interval(unit):
    """``unit``, of the baseline and one shift, with an interval around its change."""
    before, after = unit["levels"]
    interval = {**_complete(upload.INTERVAL), "shift_pct": after["shift_pct"]}
    line = fiscal.net_fiscal_impact(after["components"], before["components"])
    interval["revenue"]["total_rev_change_b"] = line["total_change_with_health_tanf"] / 1e9
    interval["poverty"].update(baseline_poverty_percent=100.0, change_points=0.0)
    for state in interval["states"].values():
        state["state_net_change_b"] = 0.0
    for state in interval["states_with_payroll"].values():
        state["state_net_change_with_payroll_b"] = 0.0
    return {**unit, "interval": interval}


def _unit(shifts, **changes):
    metadata = _metadata()
    frame = _chart_frame()
    charts = breakdown.payload_from_frames(frame, frame, {"year": 2026})
    return {
        "groups": [
            {"states": [state], "households": 1, "people": 2}
            for state in sorted(state_groups.STATES)
        ],
        "baseline_fact_sums": {
            "households": HOUSEHOLDS,
            "households_with_positive_capital_income": HOUSEHOLDS / 2,
            **{f"positive_{k}": sum(v.values()) for k, v in _all_totals().items()},
        },
        **({"income_charts": charts} if 0 in shifts else {}),
        "study": "income_shift",
        "year": 2026,
        "dataset_end_year": 2026,
        "constants": _constants(metadata=metadata),
        "levels": [_level(shift) for shift in shifts],
        **changes,
        # The first pass's record names no year.
        "metadata": {"year": 2026, **changes.get("metadata", metadata)},
    }


def test_null_state_reports_the_missing_state():
    unit = _unit([0, 10])
    unit["levels"][0]["states"]["CA"] = None
    assert any("CA is missing" in error for error in join_units._incomplete(unit))


def test_units_of_one_run_join():
    units = {"a": _unit([0, 10]), "b": _unit([20], metadata=_metadata(run_date="2027-01-23"))}
    assert join_units.problems_in(units, [0, 10, 20]) == []


def _all_totals(**changes):
    return {
        kind: {**_complete(incomes), **TOTALS[kind], **changes.get(kind, {})}
        for kind, incomes in upload.TOTALS.items()
    }


def _constants(**changes):
    return {
        "study": "income_shift",
        "year": 2026,
        "dataset_end_year": 2026,
        "totals": _all_totals(),
        "metadata": _metadata(),
        **changes,
    }


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            {"dataset_end_year": 2036, "constants": _constants(dataset_end_year=2036)},
            "differ in constants.dataset_end_year, dataset_end_year",
        ),
        ({"dataset_end_year": 2036}, "dataset_end_year: 2036 here and 2026 in the first pass"),
        ({"metadata": _metadata(dataset_sha256="b" * 64)}, "differ in metadata.dataset_sha256"),
        ({"metadata": _metadata(policyengine_us_version="2.247.3")}, "policyengine_us_version"),
        ({"metadata": _metadata(code_commit="d" * 40)}, "differ in metadata.code_commit"),
        ({"metadata": _metadata(code_commit=COMMIT + "-dirty")}, "uncommitted changes"),
        ({"metadata": _metadata(code_commit=None)}, "metadata.code_commit is missing"),
        (
            {"metadata": _metadata(policyengine_bundle={"parameter_overrides": {"gov.m": 1.0}})},
            "parameter_overrides",
        ),
        (
            {
                "constants": _constants(
                    totals=_all_totals(capital_income={"long_term_capital_gains": 2.1e12})
                )
            },
            "differ in constants.totals.capital_income.long_term_capital_gains",
        ),
        (
            {"constants": _constants(metadata=_metadata(policyengine_core_version="3.30.3"))},
            "b: policyengine_core_version: '3.49.44' here and '3.30.3' in the first pass",
        ),
        ({"metadata": _metadata(policyengine_core_version=None)}, "core_version is missing"),
        ({"constants": _constants(study="scenarios")}, "study: the first pass ran 'scenarios'"),
        ({"constants": _constants(year=2030)}, "year: 2026 here and 2030 in the first pass"),
        ({"levels": [_level(10)]}, r"hold levels \[0, 10, 10\]"),
        ({"levels": [_level(0), _level(20)]}, "expected one baseline, found 2"),
    ],
)
def test_units_of_different_runs_do_not_join(changes, message, tmp_path, capsys):
    units = {"a": _unit([0, 10]), "b": _unit([20], **changes)}
    found = "\n".join(join_units.problems_in(units, [0, 10, 20]))
    assert re.search(message, found), found
    paths = []
    for name, unit in units.items():
        paths.append(str(tmp_path / f"{name}.json"))
        (tmp_path / f"{name}.json").write_text(json.dumps(unit))
    out = tmp_path / "sweep.json"
    assert join_units.main([str(out), *paths, "--levels", "0,10,20"]) == 1
    assert "NOT JOINED" in capsys.readouterr().out
    assert not out.exists()


def test_jobs_may_keep_one_data_file_at_different_paths():
    def at(path, digest="a" * 64):
        record = _metadata(
            dataset_uri=path,
            dataset_sha256=digest,
            # policyengine names a local file's dataset after the file.
            dataset_name=Path(path).stem,
            policyengine_bundle={
                "runtime_dataset": Path(path).stem,
                "runtime_dataset_uri": path,
                "runtime_dataset_source": path,
            },
        )
        return {"metadata": record, "constants": _constants(metadata=record)}

    units = {"a": _unit([0, 10], **at("/a/people.h5")), "b": _unit([20], **at("/b/renamed.h5"))}
    assert join_units.problems_in(units, [0, 10, 20]) == []
    for other in (at("/a/people.h5", "b" * 64), at("hf://policyengine/people.h5")):
        found = join_units.problems_in({**units, "b": _unit([20], **other)}, [0, 10, 20])
        assert any("a and b differ in" in problem for problem in found)
    # Two placeholders don't make one file.
    units = {"a": _unit([0, 10], **at("/a", "unknown")), "b": _unit([20], **at("/a", "unknown"))}
    assert any("not a sha256" in p for p in join_units.problems_in(units, [0, 10, 20]))


def test_only_the_national_totals_may_differ_by_rounding():
    def units(price, share=1.0):
        made = [_unit(shifts, metadata=_metadata(policyengine_bundle={
            "parameter_overrides": {"gov.m": price if shifts == [20] else 0.22}}))
            for shifts in ([0, 10], [20])]
        for total in made[1]["constants"]["totals"].values():
            if isinstance(total, dict):
                total.update({k: v * share for k, v in total.items() if isinstance(v, float)})
        return dict(zip("ab", made))

    assert join_units.problems_in(units(0.22, 1 + 1e-12), [0, 10, 20]) == []
    (found,) = join_units.problems_in(units(0.22 * (1 + 1e-12)), [0, 10, 20])
    assert "parameter_overrides" in found


def test_the_constants_need_their_date():
    units = {"a": _unit([0, 10]), "b": _unit([20])}
    units["b"]["constants"]["metadata"] = {
        k: v for k, v in units["b"]["constants"]["metadata"].items() if k != "run_date"}
    assert join_units.problems_in(units, [0, 10, 20]) == ["b: constants.metadata.run_date is missing"]


def _without(*path):
    def change(unit):
        *parents, last = path
        for key in parents:
            unit = unit[key]
        del unit[last]

    return change


def _with(value, *path):
    def change(unit):
        *parents, last = path
        for key in parents:
            unit = unit[key]
        unit[last] = value

    return change


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_without("levels", 1, "states", "CA"), "level 10: states: CA is missing"),
        (_without("levels", 0, "states", "CA"), "level 0: states: CA is missing"),
        (_without("levels", 1, "states", "CA", "snap"), "level 10: states: CA: snap is missing"),
        (_with(None, "levels", 1, "states", "CA", "snap"), "states: CA: snap is missing"),
        (_without("levels", 1, "payroll_states", "NY"), "payroll_states: NY is missing"),
        (_without("levels", 1, "components", "eitc"), "components: eitc is missing"),
        (_without("levels", 1, "results", "people"), "results: people is missing"),
        (_without("levels", 1, "federal_match_check"), "federal_match_check is missing"),
        (_without("levels", 1, "deciles", 4), "deciles has 9 rows, not 10"),
        (_with(9, "levels", 1, "deciles", 4, "decile"), "its deciles aren't 1 to 10"),
        (_without("groups", 3), "the groups don't hold each state once"),
        (_with([], "groups", 3, "states"), "states has 0 rows, not 1"),
        (_without("baseline_fact_sums", "households"), "households is missing"),
        (_without("income_charts", "market"), "income_charts: market is missing"),
        (_with(2030, "year"), "year is 2030, and its constants say 2026"),
        (_with(2030, "metadata", "year"), "metadata.year is 2030, not 2026"),
        (_with("scenarios", "study"), "study is 'scenarios', and its constants say"),
        (_with({"shift_pct": 10}, "interval"), "interval: revenue is missing"),
        (_with({"shift_pct": 30}, "interval"), "its interval isn't for its shift"),
        (_with(0, "interval", "shift_pct"), "its interval isn't for its shift"),
        (
            _with(3.0, "interval", "revenue", "total_rev_change_b"),
            "interval: revenue change: the households add up to another amount",
        ),
        (_without("interval", "states_with_payroll"), "interval: states_with_payroll is missing"),
        (_with(3.0, "interval", "states_with_payroll", "CA", "state_net_change_with_payroll_b"),
         "interval: CA change with payroll"),
        (_with(3.0, "interval", "states", "CA", "state_net_change_b"), "interval: CA change"),
        (_without("income_charts", "net", "components", 3), "net.components (rows) isn't"),
        (_with("Wages", "income_charts", "market", "components", 0, "label"), "[0].label isn't"),
        (
            lambda unit: _with(
                unit["income_charts"]["market"]["groups"][4], "income_charts", "market", "groups", 5
            )(unit),
            "market.groups[5].lower_percentile isn't",
        ),
        (_with([], "income_charts", "capitalBenchmarks", "local"), "local (rows) isn't"),
        (_without("income_charts", "capitalBenchmarks", "external", 2), "external (rows) isn't"),
        (_with(2030, "income_charts", "year"), "income_charts: year isn't"),
        (_with(1.0, "income_charts", "net", "total_b"), "net.total_b doesn't add up"),
        (
            _with(1.0, "income_charts", "market", "groups", 5, "components_b", "capital"),
            "market.groups[5].components_b doesn't add up",
        ),
        (
            _with(1.0, "income_charts", "net", "groups", 5, "household_weight"),
            "net.groups[5].household_weight doesn't add up",
        ),
        (
            _with(1.0, "income_charts", "net", "groups", 5, "mean_per_household"),
            "net.groups[5].mean doesn't add up",
        ),
        (
            _with(
                0.9, "income_charts", "capitalBenchmarks", "local", 1, "shares", "top1", "share"
            ),
            "local[1].shares.top1.share doesn't add up",
        ),
        (_with(5e6, "levels", 1, "states", "CA", "snap"), "level 10: the states' snap don't"),
        (_with(11.0, "levels", 1, "states", "CA", "household_weight"), "the states' households"),
        (_with(5e6, "levels", 1, "states", "CA", "state_health"), "the states' state_health"),
        (
            _with(
                5e6, "levels", 1, "states", "CA", "household_state_tax_before_refundable_credits"
            ),
            "the states' household_state_tax_before_refundable_credits",
        ),
        (_with(1.0, "levels", 1, "deciles", 4, "mean_net"), "level 10: the deciles' income"),
        (_with(52.0, "levels", 1, "deciles", 4, "weight"), "the deciles' households"),
    ],
)
def test_a_unit_that_lacks_a_part_does_not_join(change, message, tmp_path, capsys):
    unit = copy.deepcopy(_with_an_interval(_unit([0, 10])))
    unit["constants"] = _constants()
    assert join_units.problems_in({"a": unit}, [0, 10]) == []
    change(unit)
    found = "\n".join(join_units.problems_in({"a": unit}, [0, 10]))
    assert message in found, found
    (tmp_path / "a.json").write_text(json.dumps(unit))
    out = tmp_path / "sweep.json"
    assert join_units.main([str(out), str(tmp_path / "a.json"), "--levels", "0,10"]) == 1
    assert message in capsys.readouterr().out
    assert not out.exists()


def test_charts_of_gains_and_losses_that_cancel_join():
    frame = _chart_frame()
    frame["long_term_capital_gains"] = np.where(np.arange(len(frame)) % 2, 1e9, -1e9)
    breakdown._add_income_groups(frame)
    unit = _unit([0, 10], income_charts=breakdown.payload_from_frames(frame, frame, {}))
    local = unit["income_charts"]["capitalBenchmarks"]["local"][0]["shares"]
    assert {share["total_b"] for share in local.values()} == {0}
    assert join_units.problems_in({"a": unit}, [0, 10]) == []
    # The share is still checked: without a total it must be zero.
    local["top1"]["share"] = 0.5
    (found,) = join_units.problems_in({"a": unit}, [0, 10])
    assert "local[0].shares.top1.share doesn't add up" in found


def test_a_repaid_advance_credit_is_in_every_part_or_in_none():
    """policyengine-us reports it from 2.273.0. ``fiscal`` names the fields."""
    repaid, tax = fiscal.REPAID_ADVANCE_PTC, "household_tax_before_refundable_credits_model"
    assert set(upload.REPAID_CREDIT) == {repaid, tax}

    def unit(shifts):
        found = _unit(shifts)
        for level in found["levels"]:
            level["components"].update({repaid: 51e6, tax: 102e6})
            for state in level["states"].values():
                state[repaid] = 1e6
        return found

    upload.check(unit([0, 10]), upload.UNIT)
    assert join_units.problems_in({"a": unit([0, 10]), "b": unit([20])}, [0, 10, 20]) == []
    some = "the repaid advance credit is in only some of its parts"
    for change in (
        _without("levels", 0, "components", repaid),
        _without("levels", 1, "components", repaid),
        _without("levels", 1, "components", tax),
        _without("levels", 1, "states", "CA", repaid),
    ):
        broken = unit([0, 10])
        change(broken)
        assert any(some in p for p in join_units.problems_in({"a": broken}, [0, 10]))
    broken = _unit([0, 10])
    broken["levels"][0]["states"]["CA"][repaid] = 1e6
    assert any(some in p for p in join_units.problems_in({"a": broken}, [0, 10]))
    broken = unit([0, 10])
    broken["levels"][1]["states"]["CA"][repaid] = 5e6
    (found,) = join_units.problems_in({"a": broken}, [0, 10])
    assert found == f"a: level 10: the states' {repaid} don't add up to the nation's"
    (found,) = join_units.problems_in({"a": unit([0, 10]), "b": _unit([20])}, [0, 10, 20])
    assert "a and b differ in repays_credit" in found


def test_charts_and_intervals_need_the_baseline_in_their_unit():
    charts = _unit([0])["income_charts"]
    units = {"a": _unit([0, 10]), "b": _unit([20], income_charts=charts)}
    (found,) = join_units.problems_in(units, [0, 10, 20])
    assert found == "b: it holds the baseline's income charts and not the baseline"
    interval = _with_an_interval(_unit([0, 10]))["interval"]
    units = {"a": _unit([0, 10, 20], interval=interval)}
    (found,) = join_units.problems_in(units, [0, 10, 20])
    assert found == "a: an interval needs the baseline and one shift in its unit"


def test_a_refused_interval_names_no_poverty_rate():
    unit = _with_an_interval(_unit([0, 10]))
    unit["interval"]["poverty"]["baseline_poverty_percent"] = 86.75309
    (found,) = join_units.problems_in({"a": unit}, [0, 10])
    assert "poverty rate" in found and "86.7" not in found and "100" not in found


def test_a_federal_match_the_engine_does_not_test_can_be_none():
    unit = _unit([0, 10])
    for level in unit["levels"]:
        level["federal_match_check"] = level["medicaid_relative_index_max_abs_diff"] = None
    assert join_units.problems_in({"a": unit}, [0, 10]) == []


def test_the_comparison_runs_both_sides_from_the_lowest_level_up(tmp_path, monkeypatch):
    class Used(Exception):
        pass

    def whole_run(dataset, levels, *rest):
        raise Used(levels)

    monkeypatch.setattr(check_state_groups, "whole_run", whole_run)
    options = ["--dataset", "x.h5", "--work-dir", str(tmp_path / "work"), "--whole-only"]
    options += ["--output-dir", str(tmp_path / "out"), "--levels", "0,29,10"]
    with pytest.raises(Used) as used:
        check_state_groups.main(options)
    assert used.value.args == ([0, 10, 29],)


def test_levels_run_from_the_lowest_up_however_they_are_listed():
    assert run_unit.check_levels([0, 29, 10], False) == [0, 10, 29]
    assert run_unit.check_levels([10, 0], True) == [0, 10]
    with pytest.raises(ValueError, match="compares level 0 with one shift"):
        run_unit.check_levels([10, 20], True)


def test_a_level_asked_for_or_held_twice_does_not_join():
    # Asking for it twice must not make holding it twice right.
    units = {"a": _unit([0, 10]), "b": _unit([10])}
    found = join_units.problems_in(units, [0, 10, 10])
    assert any("the levels asked for" in problem for problem in found)
    assert "more than one unit holds [10]" in found
    assert "more than one unit holds [10]" in join_units.problems_in(units, [0, 10])


# --- The comparison ------------------------------------------------------------


def test_the_comparison_walks_every_number():
    whole = {
        "scenarios": [{"net_gini": 0.5, "total_rev_change_b": -150.0, "label": "10% shift"}],
        "facts": {"labor_income_t": 11.0},
    }
    assert check_state_groups.differences(whole, copy.deepcopy(whole)) == ([], 0.0)

    def gaps(change):
        other = copy.deepcopy(whole)
        change(other)
        return check_state_groups.differences(whole, other)[0]

    row = lambda o: o["scenarios"][0]  # noqa: E731
    # A text that differs is named by its place and not repeated.
    (told,) = gaps(lambda o: row(o).update(label="household 8675309"))
    assert "label" in told and "8675309" not in told
    # So is a number: a poverty rate mustn't reach a public log.
    (told,) = gaps(lambda o: row(o).update(net_gini=0.8675309))
    assert "net_gini: the two files differ by 0.368" in told and "86753" not in told
    assert gaps(lambda o: row(o).update(net_gini=0.5 + 0.9e-6)) == []
    assert gaps(lambda o: row(o).update(total_rev_change_b=-150 + 0.9e-6)) == []
    assert len(gaps(lambda o: row(o).update(net_gini=0.5 + 1.1e-6))) == 1
    assert len(gaps(lambda o: row(o).update(total_rev_change_b=-150 + 1.1e-6))) == 1
    # $1,000 in a field in trillions.
    assert len(gaps(lambda o: o["facts"].update(labor_income_t=11 + 1.1e-9))) == 1
    assert len(gaps(lambda o: row(o).update(label="20% shift"))) == 1
    assert len(gaps(lambda o: row(o).update(new_field=0.0))) == 1
    assert len(gaps(lambda o: row(o).pop("net_gini"))) == 1


@pytest.mark.parametrize("gap", [100.0, 0.01, float("nan"), float("inf")])
def test_the_comparison_fails_on_a_household_s_income(gap, capsys):
    # One household's gap can cancel another's in every total.
    assert check_state_groups.report({}, {}, 0.009) == 0
    capsys.readouterr()
    assert check_state_groups.report({}, {}, gap) == 1
    printed = capsys.readouterr().out
    assert "DIFFERS a household's income" in printed
    assert str(gap) not in printed and f"{gap:,.6f}" not in printed


def test_a_missing_income_is_a_gap():
    def incomes(last):
        return {name: np.array([1.0, last]) for name in check_state_groups.INCOMES}

    ids = {"household_id": np.array([1, 2])}
    whole = {0: {**ids, **incomes(2.0)}, 10: {**ids, **incomes(2.0)}}
    for level in (0, 10):
        pooled = {**ids}
        for each in (0, 10):
            last = np.nan if each == level else 2.0
            pooled |= {f"{name}_{each}": values for name, values in incomes(last).items()}
        assert np.isnan(check_state_groups.household_gap(whole, pooled, [0, 10]))


@pytest.mark.parametrize("fails", ["the whole run", "the groups"])
def test_the_comparison_leaves_no_household_record(fails, tmp_path, monkeypatch):
    work = tmp_path / "work"

    def whole(command, check):
        folder = command[len(command) - 1 - command[::-1].index("--work-dir") + 1]
        assert folder != str(work)
        (Path(folder) / check_state_groups.HOUSEHOLDS).write_text("records")
        if fails == "the whole run":
            raise RuntimeError(fails)

    def cut(*args, **kwargs):
        raise RuntimeError(fails)

    monkeypatch.setattr(check_state_groups.subprocess, "run", whole)
    monkeypatch.setattr(check_state_groups, "_load_whole", lambda *args: ({}, {}))
    monkeypatch.setattr(state_groups, "cut", cut)
    options = ["--dataset", "x.h5", "--work-dir", str(work), "--output-dir", str(tmp_path / "out")]
    with pytest.raises(RuntimeError, match=fails):
        check_state_groups.main(options)
    assert list(work.iterdir()) == []


def test_the_whole_side_alone_keeps_the_incomes_and_not_the_export(tmp_path, monkeypatch):
    def whole_run(dataset, levels, folder, intervals):
        (Path(folder) / "baseline.csv.gz").write_text("records")
        own = {name: np.ones(2) for name in ("household_id", *check_state_groups.INCOMES)}
        return {}, {level: own for level in levels}

    monkeypatch.setattr(check_state_groups, "whole_run", whole_run)
    options = ["--dataset", "x.h5", "--work-dir", str(tmp_path / "work")]
    options += ["--output-dir", str(tmp_path / "out"), "--whole-only"]
    assert check_state_groups.main(options) == 0
    assert [p.name for p in (tmp_path / "work").iterdir()] == [check_state_groups.HOUSEHOLDS]


def test_a_missing_income_stops_a_mean():
    series = ResultSeries([1.0, np.nan], [1.0, 1.0])
    with pytest.raises(ValueError, match="is missing"):
        metrics._weighted_total(series)


@pytest.mark.parametrize("path, field", [
    ("results", "market_income_total"),
    ("components", "household_net_income"),
    ("results", "people_in_poverty"),
    ("distribution", "decile_shares"),
    ("distribution", "decile_shares_including_health_benefits"),
    ("payroll_states.CA", "employee_state_payroll_tax"),
    ("payroll_states.CA", "additional_medicare_tax"),
    ("payroll_states.CA", "employer_local_payroll_tax"),
    ("components", "employer_payroll_tax"),
    ("states.CA", "capital_gains_tax"),
    ("states.CA", "alternative_minimum_tax"),
    ("states.CA", "net_investment_income_tax"),
    ("baseline_fact_sums", "positive_capital_income"),
    ("baseline_fact_sums", "positive_labor_income"),
    ("baseline_fact_sums", "households_with_positive_capital_income"),
])
def test_shift_amounts_must_agree(path, field):
    unit = _unit([0, 10])
    assert not join_units.problems_in({"a": unit}, [0, 10])
    part = unit if path == "baseline_fact_sums" else unit["levels"][1]
    for key in path.split("."):
        part = part[key]
    if path == "distribution":
        part[field][0] = 987654321
    else:
        part[field] = 987654321
    message, = join_units.problems_in({"a": unit}, [0, 10])
    expected = "employer_payroll_tax" if field.startswith("employer_") else field
    assert message.startswith("a:") and expected in message and "987654321" not in message


def test_state_weights_across_shift_units():
    units = {"base": _unit([0]), "other": _unit([10])}
    for unit in units.values():
        states = unit["levels"][0]["states"]
        states["NY"]["household_weight"] = 9
        states["CA"]["household_weight"] = 11
    assert not join_units.problems_in(units, [0, 10])
    states["NY"], states["CA"] = states["CA"], states["NY"]
    messages = join_units.problems_in(units, [0, 10])
    assert len(messages) == 2
    assert all("other:" in m and "household_weight" in m for m in messages)


@pytest.mark.parametrize("place", ["nation", "CA"])
def test_health_parts_even_when_state_totals_agree(place):
    unit = _unit([0, 10])
    level = unit["levels"][1]
    if place == "nation":
        level["components"]["health_total"] += 2000
        for row in level["states"].values():
            row["health_total"] += 2000 / 51
    else:
        level["states"]["CA"]["health_total"] += 2000
        level["states"]["NY"]["health_total"] -= 2000
    messages = join_units.problems_in({"a": unit}, [0, 10])
    assert any(f"{place} federal_health" in m and "health_total" in m for m in messages)


def test_negative_shares_and_zero_totals_join():
    unit = _unit([0, 10])
    level = unit["levels"][1]
    level["distribution"]["decile_shares"] = [-1.0] + [0.0] * 8 + [2.0]
    level["results"]["net_income_including_health_benefits_total"] = 0
    level["distribution"]["decile_shares_including_health_benefits"] = [0.0] * 10
    assert not join_units.problems_in({"a": unit}, [0, 10])
    unit["baseline_fact_sums"]["households_with_positive_capital_income"] = -1
    message, = join_units.problems_in({"a": unit}, [0, 10])
    assert "households_with_positive_capital_income" in message
