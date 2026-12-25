"""Joining the sweep files that separate jobs run, and refusing files that hold different runs.

The files here split the site's own sweep into jobs, with the record a new run
saves added to it.
"""

import copy
import json
import math
from pathlib import Path

import pytest

from analysis import join_sweep
from analysis.compare_shift_sweeps import SHIFT_GRID, check_sweep

SITE_SWEEP = Path(__file__).resolve().parents[2] / "src" / "data" / "shiftSweepData.json"
COMMIT = "c" * 40
SPLITS = ((10, 20), (30, 40), (50, 60), (70, 80), (90, 100))


@pytest.fixture(scope="module")
def whole():
    sweep = json.loads(SITE_SWEEP.read_text())
    sweep["metadata"].update(
        run_date="2027-01-22",
        code_commit=COMMIT,
        dataset_sha256="a" * 64,
        labor_income_vars=["employment_income"],
    )
    return sweep


def _shard(whole, shifts, date="2027-01-22"):
    shard = copy.deepcopy(whole)
    held = {0, *shifts}
    shard["scenarios"] = [row for row in shard["scenarios"] if row["shift_pct"] in held]
    impacts = shard["metadata"]["baseline_facts"]["decile_impacts"]
    impacts["scenarios"] = [row for row in impacts["scenarios"] if row["shift_pct"] in held]
    shard["metadata"]["run_date"] = date
    return shard


@pytest.fixture
def shards(whole):
    return {f"{shifts[0]}.json": _shard(whole, shifts) for shifts in SPLITS}


def test_a_placeholder_is_no_data_digest(shards):
    # The same placeholder in every file would hide different data.
    for shard in shards.values():
        shard["metadata"]["dataset_sha256"] = "unknown"
    _, problems = join_sweep.join(shards)
    assert any("dataset_sha256 is 'unknown', not a sha256" in problem for problem in problems)


def _zero(sweep):
    return next(row for row in sweep["scenarios"] if row["shift_pct"] == 0)


def test_five_jobs_join_into_the_sweep_they_split(whole, shards):
    # In any order, and across midnight: the earliest date stands.
    shards["10.json"]["metadata"]["run_date"] = "2027-01-23"
    names = ["50.json", "10.json", "90.json", "30.json", "70.json"]
    joined, problems = join_sweep.join({name: shards[name] for name in names})
    assert problems == []
    assert [row["shift_pct"] for row in joined["scenarios"]] == SHIFT_GRID
    assert joined["metadata"].pop("joined_from")[1] == {
        "shift_pcts": [0, 10, 20],
        "run_date": "2027-01-23",
    }
    assert joined == whole
    assert check_sweep(joined, expect_commit=COMMIT) == []


def test_two_machines_rounding_passes_and_a_gap_does_not(shards):
    other = shards["30.json"]
    zero = _zero(other)
    revenue = zero["fed_revenue_b"]
    # One part in a million of trillions is more than $1,000.
    zero["fed_revenue_b"] = revenue * (1 + 0.9e-6)
    zero["identity_residual_b"] += 0.9e-6
    zero["net_gini"] *= 1 + 0.9e-6
    zero["federal_match_flags"]["medicaid"] += 0.9e-6
    zero["spm_poverty_rate"] *= 1 - 0.9e-6
    zero["medicaid_relative_index_max_abs_diff"] += 0.9e-9
    other["metadata"]["baseline_facts"]["positive_labor_income_t"] *= 1 - 0.9e-6
    joined, problems = join_sweep.join(shards)
    assert problems == []
    # The first file's 0% row stands.
    assert _zero(joined)["fed_revenue_b"] == revenue


def _raise_a_baseline_decile(shard):
    """Another baseline mean for decile 5, with every shift measured against it."""
    impacts = shard["metadata"]["baseline_facts"]["decile_impacts"]
    before = impacts["baseline_mean_net_by_decile"][4]["mean_net"] * (1 + 2e-6)
    impacts["baseline_mean_net_by_decile"][4]["mean_net"] = before
    for row in impacts["scenarios"]:
        entry = row["deciles"][4]
        if row["shift_pct"] == 0:
            entry["mean_net"] = before
        entry["baseline_mean_net"] = before
        entry["delta_mean_net"] = entry["mean_net"] - before
        entry["pct_change"] = (entry["mean_net"] / before - 1) * 100


def _zero_row(**changes):
    return lambda shard: _zero(shard).update(
        {key: change(_zero(shard)[key]) for key, change in changes.items()}
    )


def _metadata(**changes):
    return lambda shard: shard["metadata"].update(changes)


def _bundle(**changes):
    return lambda shard: shard["metadata"]["policyengine_bundle"].update(changes)


def test_jobs_may_keep_one_data_file_at_different_paths(shards):
    # A release's file sits in each machine's cache; an explicit file is its own address.
    for name, shard in shards.items():
        _bundle(runtime_dataset_source=f"/{name}/people.h5")(shard)
    assert join_sweep.join(shards)[1] == []
    for name, shard in shards.items():
        _metadata(dataset_uri=f"/{name}/people.h5")(shard)
        _bundle(runtime_dataset_uri=f"/{name}/people.h5")(shard)
    joined, problems = join_sweep.join(shards)
    assert problems == []
    assert joined["metadata"]["dataset_uri"].endswith("/people.h5")
    # Another release's address is another run, and another sha256 another file.
    _metadata(dataset_uri="hf://policyengine/people.h5")(shards["30.json"])
    assert any("dataset_uri differs" in problem for problem in join_sweep.join(shards)[1])
    _metadata(dataset_uri="/x/people.h5", dataset_sha256="b" * 64)(shards["30.json"])
    assert any("dataset_sha256 differs" in problem for problem in join_sweep.join(shards)[1])


@pytest.mark.parametrize(
    "change, expected",
    [
        # The 0% rows and baseline facts.
        (_zero_row(fed_revenue_b=lambda x: x * (1 + 1.1e-6)), "0% row: fed_revenue_b"),
        (_zero_row(health_change_b=lambda x: x + 1.1e-6), "0% row: health_change_b"),
        (_zero_row(spm_poverty_rate=lambda x: x * (1 + 1.1e-6)), "0% row: spm_poverty_rate"),
        # Zero on both sides but for rounding, where the number isn't money.
        (
            _zero_row(medicaid_relative_index_max_abs_diff=lambda x: x + 1.1e-9),
            "0% row: medicaid_relative_index_max_abs_diff",
        ),
        (_zero_row(net_gini=lambda x: math.nan), "0% row: net_gini isn't finite"),
        (_zero_row(label=lambda x: "Base"), "0% row: label"),
        (lambda s: _zero(s).pop("wic_change_b"), "0% row: wic_change_b is in one file only"),
        (
            lambda s: _zero(s)["federal_match_flags"].update(medicaid=9.0),
            "0% row: federal_match_flags.medicaid",
        ),
        (
            lambda s: s["metadata"]["baseline_facts"].update(positive_capital_income_t=1.0),
            "baseline facts: positive_capital_income_t",
        ),
        (
            lambda s: s["metadata"]["baseline_facts"].update(
                labor_income_t=s["metadata"]["baseline_facts"]["labor_income_t"] * (1 + 1.1e-6)
            ),
            "baseline facts: labor_income_t",
        ),
        (
            _raise_a_baseline_decile,
            "baseline facts: decile_impacts.baseline_mean_net_by_decile[4].mean_net",
        ),
        (lambda s: s["metadata"]["baseline_facts"].pop("decile_impacts"), "is in one file only"),
        # The engine, data, code and definitions.
        (_metadata(policyengine_us_version="2.247.3"), "metadata.policyengine_us_version differs"),
        (_metadata(dataset_sha256="b" * 64), "metadata.dataset_sha256 differs"),
        (_metadata(code_commit="d" * 40), "metadata.code_commit differs"),
        (_metadata(labor_income_vars=["tips"]), "metadata.labor_income_vars[0] differs"),
        (
            _bundle(runtime_packages={"policyengine-core": "3.49.45"}),
            "metadata.policyengine_bundle.runtime_packages.policyengine-core differs",
        ),
        (_bundle(parameter_overrides={"x": 1.0}), "parameter_overrides.x differs: None and 1.0"),
        (lambda s: s.update(year=2027), "year differs"),
        # What a file must record.
        (_metadata(code_commit=None), "30.json: metadata.code_commit is missing"),
        (_metadata(code_commit=COMMIT + "-dirty"), "had uncommitted changes"),
        (lambda s: s["metadata"].pop("dataset_sha256"), "metadata.dataset_sha256 is missing"),
        (_metadata(baseline_facts={}), "metadata.baseline_facts is missing"),
        # Its rows.
        (lambda s: s["scenarios"].pop(0), "expected one 0% row, found 0"),
        (lambda s: s["scenarios"].append(_zero(s)), "expected one 0% row, found 2"),
        (lambda s: s["scenarios"].pop(), "the decile impacts cover other shifts"),
        (
            lambda s: s["scenarios"][1]["state_deltas"].pop("WY"),
            "30% row: not the same numbers as the first shifted row",
        ),
        (
            lambda s: s["scenarios"][2].update(total_rev_change_b=math.inf),
            "40% row: total_rev_change_b isn't finite",
        ),
    ],
)
def test_it_refuses_files_from_different_runs(shards, change, expected):
    change(shards["30.json"])
    joined, problems = join_sweep.join(shards)
    assert joined is None
    assert any(expected in problem for problem in problems), problems


@pytest.mark.parametrize(
    "key",
    [
        "run_date",
        "policyengine_us_version",
        "policyengine_version",
        "dataset_sha256",
        "code_commit",
        "labor_income_vars",
        "baseline_facts",
    ],
)
def test_it_refuses_a_record_that_every_file_lacks(shards, key):
    # The files agree with each other, so only the requirement catches it.
    for shard in shards.values():
        del shard["metadata"][key]
    joined, problems = join_sweep.join(shards)
    assert joined is None
    assert problems == [f"{name}: metadata.{key} is missing" for name in shards]


def test_it_refuses_a_field_that_only_the_first_file_lacks(shards):
    first = shards["10.json"]
    del _zero(first)["wic_change_b"], first["metadata"]["data_version"]
    problems = join_sweep.join(shards)[1]
    for name in list(shards)[1:]:
        pair = f"10.json and {name}: "
        assert pair + "0% row: wic_change_b is in one file only" in problems
        assert any(p.startswith(pair + "metadata.data_version differs") for p in problems)


def test_it_refuses_a_missing_or_repeated_shift(whole, shards):
    del shards["90.json"]
    joined, (problem,) = join_sweep.join(shards)
    assert joined is None and "not [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]" in problem
    assert join_sweep.join(shards, levels=range(0, 81, 10))[1] == []
    shards["again.json"] = _shard(whole, (80, 90, 100))
    joined, (problem,) = join_sweep.join(shards)
    assert joined is None and "70, 80, 80, 90" in problem


def test_the_command_writes_only_a_sound_join(shards, tmp_path, capsys):
    paths = []
    for name, shard in shards.items():
        (tmp_path / name).write_text(json.dumps(shard))
        paths.append(str(tmp_path / name))
    out = tmp_path / "joined.json"
    assert join_sweep.main([str(out), *paths[:4]]) == 1
    assert "NOT JOINED" in capsys.readouterr().out
    assert not out.exists()
    assert join_sweep.main([str(out), *paths]) == 0
    assert [row["shift_pct"] for row in json.loads(out.read_text())["scenarios"]] == SHIFT_GRID
    out.unlink()
    assert join_sweep.main([str(out), *paths[:2], "--levels", "0,10,20,30,40"]) == 0
    with pytest.raises(SystemExit):
        join_sweep.main([str(out), paths[0], paths[0]])


@pytest.mark.parametrize("field, gaps", [("identity_residual_b", (0.0, -0.9e-6, 0.9e-6))])
def test_every_two_files_must_match_in_any_order(shards, field, gaps):
    # The last two sit $1,800 apart, though each lies within $1,000 of the first.
    for shard, gap in zip(shards.values(), (*gaps, 0.0, 0.0)):
        _zero(shard)[field] = gap
    for names in (list(shards), list(shards)[::-1]):
        joined, problems = join_sweep.join({name: shards[name] for name in names})
        assert joined is None
        assert len(problems) == 1 and f"0% row: {field}" in problems[0]
        assert {"30.json", "50.json"} == {n for n in shards if n in problems[0]}


def _decile(shard, shift, number):
    impacts = shard["metadata"]["baseline_facts"]["decile_impacts"]
    row = next(row for row in impacts["scenarios"] if row["shift_pct"] == shift)
    return row["deciles"][number - 1]


@pytest.mark.parametrize(
    "shift, changes, expected",
    [
        (40, {"baseline_mean_net": 5_000}, "decile 3: baseline_mean_net"),
        (40, {"weight": 100}, "decile 3: weight"),
        (40, {"delta_mean_net": 1}, "decile 3: delta_mean_net"),
        (40, {"pct_change": 0.01}, "decile 3: pct_change"),
        (40, {"mean_net": math.nan}, "decile 3 lacks a finite mean or weight"),
        (40, {"decile": 1}, "not deciles 1 to 10"),
        (0, {"mean_net": 1, "delta_mean_net": 1}, "decile 3: mean_net"),
    ],
)
def test_a_decile_that_leaves_its_baseline_is_refused(shards, shift, changes, expected):
    entry = _decile(shards["30.json"], shift, 3)
    for key, change in changes.items():
        entry[key] += change
    joined, problems = join_sweep.join(shards)
    assert joined is None
    assert any(p.startswith("30.json") and expected in p for p in problems), problems


def test_a_decile_missing_from_a_shift_is_refused(shards):
    impacts = shards["30.json"]["metadata"]["baseline_facts"]["decile_impacts"]
    impacts["scenarios"][-1]["deciles"].pop()
    assert any("not deciles 1 to 10" in p for p in join_sweep.join(shards)[1])
