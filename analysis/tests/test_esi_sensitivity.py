"""Tests for the ESI-multiplier sensitivity checks.

Each result is the published sweep's real 10% row with Medicaid spending moved
the way the multiplier moves it: health spending rises by k * (m - 0.22),
split between federal and state as the nation splits it and among the states
by their share of it, the value to households rises with it, and the totals
fall by it, nationally and in each state. Every accounting identity the sweep
checks still holds. The health-inclusive Gini bends (ratios are exempt from
the linearity check).

The checks must pass such results and catch each way a run can break: a control
that misses the published row, records the wrong multiplier or another
override; a run that overrides another parameter or records a non-finite
multiplier; a field outside the allowed list that moves, the separately priced
coverage lines and the federal match flags included; a field missing from one
run, or not a number; a non-finite value; a row, in any run, that breaks the
sweep's accounting or its Medicaid index check; totals that each pass that
check but don't move with health across runs; a line, national or by state,
more than $1,000 off a straight line in m, even where no run moves it past
$1,000; a residual that grows or sits high in every run; a run from another
year, dataset or model, or with a baseline that departs from the published one;
a ratio outside [0, 1]; a run whose override moved nothing; an entry the
published row lacks; a missing control or two runs at one multiplier. Each
check that applies to one run is tried in more than one position.
"""

import copy
import json
import math
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from analysis import esi_sensitivity as esi

PARAM = esi.PARAMETER
PUBLISHED = json.loads(
    (Path(__file__).resolve().parents[2] / "src" / "data" / "shiftSweepData.json").read_text()
)
ROW = esi.row_at(PUBLISHED)
BASELINE = esi.row_at(PUBLISHED, 0)
#: Near the slope the real 0.22 and 0.50 runs give, in $B per unit of m.
SLOPE = 20.25


def result(m, k=SLOPE, *, overrides="esi", bend=0.01, source=ROW):
    row = copy.deepcopy(source)
    d = k * (m - 0.22)
    federal_share = row["federal_health_change_b"] / row["health_change_b"]
    row["health_change_b"] += d
    row["federal_health_change_b"] += federal_share * d
    row["state_health_change_b"] += (1 - federal_share) * d
    row["health_value_change_b"] += d
    row["total_rev_change_b"] -= d
    row["revenue_change_b"] -= d
    row["net_gini_including_health_benefits"] += bend * (m - 0.22) ** 2
    states = row["state_deltas"]
    total = sum(s["health_change_b"] for s in states.values())
    for s in states.values():
        share = s["health_change_b"] / total
        s["health_change_b"] += share * d
        s["federal_health_change_b"] += share * federal_share * d
        s["state_health_change_b"] += share * (1 - federal_share) * d
        s["state_net_change_b"] -= share * (1 - federal_share) * d
        if "federal_health_split_change_b" in s:
            s["federal_health_split_change_b"] += share * federal_share * d
            s["state_health_split_change_b"] += share * (1 - federal_share) * d
    bundle = {"model_version": "2.201.4"}
    if overrides == "esi":
        bundle["parameter_overrides"] = {PARAM: m}
    elif overrides is not None:
        bundle["parameter_overrides"] = overrides
    return {
        "year": 2026,
        "metadata": {"policyengine_bundle": bundle},
        "scenarios": [copy.deepcopy(BASELINE), row],
    }


def published(source=ROW):
    return result(0.22, overrides=None, source=source)


def with_split(row):
    """``row`` with each state's Medicaid, CHIP and Medicare Savings Programs
    split, which sweeps write from 86ef861 (made-up shares of its health)."""

    row = copy.deepcopy(row)
    for s in row["state_deltas"].values():
        s["federal_health_split_change_b"] = 0.7 * s["federal_health_change_b"]
        s["state_health_split_change_b"] = 0.9 * s["state_health_change_b"]
    return row


def without_split(row):
    """``row`` as a sweep from before 86ef861 writes it: no Medicaid split."""

    row = copy.deepcopy(row)
    for s in row["state_deltas"].values():
        s.pop("federal_health_split_change_b", None)
        s.pop("state_health_split_change_b", None)
    return row


def _set(run, path, value=None, delta=None, remove=False, pct=esi.SHIFT_PCT):
    run = copy.deepcopy(run)
    node = esi.row_at(run, pct)
    *parents, leaf = path.split(".")
    for part in parents:
        node = node[part]
    if remove:
        del node[leaf]
    elif delta is not None:
        node[leaf] += delta
    else:
        node[leaf] = value
    return run


def _get(run, path):
    node = run["scenarios"][1]
    for part in path.split("."):
        node = node[part]
    return node


def problems(*runs):
    return esi.summarize(published(), list(runs))["problems"]


def _move_health(run, state, amount, federal_share):
    """Add ``amount`` of health spending to a state, split federal/state,
    with its net moving by minus the state part: every identity still holds.
    A row with the Medicaid split moves it by the same shares, as
    ``result`` does."""

    moves = [
        ("health_change_b", amount),
        ("federal_health_change_b", federal_share * amount),
        ("state_health_change_b", (1 - federal_share) * amount),
        ("state_net_change_b", -(1 - federal_share) * amount),
    ]
    if "federal_health_split_change_b" in esi.row_at(run)["state_deltas"][state]:
        moves += [
            ("federal_health_split_change_b", federal_share * amount),
            ("state_health_split_change_b", (1 - federal_share) * amount),
        ]
    for field, delta in moves:
        run = _set(run, f"state_deltas.{state}.{field}", delta=delta)
    return run


def three():
    return [result(m) for m in (0.22, 0.5, 1.0)]


def test_the_fixture_keeps_the_sweeps_accounting():
    for run in three():
        assert esi.accounting_problems(esi.row_at(run)) == []


# The control


def test_a_matching_control_passes():
    assert esi.check_control(published(), result(0.22)) == []


def test_a_control_that_moves_a_field_fails():
    control = _set(result(0.22), "state_deltas.CA.state_health_change_b", delta=1e-3)
    found = esi.check_control(published(), control)
    assert found[0].startswith("state_deltas.CA.state_health_change_b: published")
    # Its own accounting breaks too: California's health parts no longer add up.
    assert any(p.startswith("10% CA: state_net_change_b") for p in found[1:]), found


def test_the_control_gets_the_index_check_on_its_own():
    control = _set(result(0.22), "medicaid_relative_index_max_abs_diff", value=1e-7)
    found = esi.check_control(published(), control)
    assert any("Medicaid relative cost index differs" in p for p in found), found


def test_the_control_gets_the_accounting_check_on_its_own():
    # $750 on the total and minus $750 on its alias: each within $1,000 of
    # the published row, $1,500 apart.
    control = _set(result(0.22), "total_rev_change_b", delta=7.5e-7)
    control = _set(control, "revenue_change_b", delta=-7.5e-7)
    found = esi.check_control(published(), control)
    assert any("revenue_change_b" in p and "differs from total_rev_change_b" in p for p in found), found


def test_the_control_gets_the_residual_check_on_its_own():
    pub = _set(published(), "identity_residual_b", value=2e-3)
    control = _set(result(0.22), "identity_residual_b", value=2e-3)
    assert any("identity_residual_b reaches" in p for p in esi.check_control(pub, control))


def test_an_extra_entry_in_the_control_is_reported_not_raised():
    control = _set(result(0.22), "state_deltas.XX", value=None)
    assert "state_deltas.XX is not in the published row" in esi.check_control(published(), control)


@pytest.mark.parametrize(
    "overrides",
    [None, {PARAM: 0.5}, {PARAM: 0.22, "gov.irs.other": 1.0}],
    ids=["unrecorded", "wrong-value", "another-override"],
)
def test_a_control_with_other_overrides_fails(overrides):
    assert esi.check_control(published(), result(0.22, overrides=overrides))


def test_a_published_sweep_with_an_override_fails():
    assert esi.check_control(result(0.22), result(0.22))


def test_a_field_on_one_side_only_fails():
    control = _set(result(0.22), "extra_b", value=1.0)
    assert esi.check_control(published(), control) == ["extra_b is on one side only"]


def test_a_nonfinite_control_fails():
    control = _set(result(0.22), "health_change_b", value=math.nan)
    assert "health_change_b is not finite" in esi.check_control(published(), control)


@pytest.mark.parametrize("kept_in", ["policyengine_bundle", "metadata"])
def test_a_run_may_keep_the_data_at_another_path(kept_in):
    def at(run, path, digest):
        run = copy.deepcopy(run)
        bundle = run["metadata"]["policyengine_bundle"]
        bundle.pop("runtime_dataset_sha256", None)
        run["metadata"].pop("dataset_sha256", None)
        run["metadata"]["dataset_uri"] = bundle["runtime_dataset_uri"] = path
        bundle["runtime_dataset_source"] = path
        if kept_in == "metadata":
            run["metadata"]["dataset_sha256"] = digest
        else:
            bundle["runtime_dataset_sha256"] = digest
        return run

    ours = at(published(), "/a/people.h5", "a" * 64)
    assert esi.check_control(ours, at(result(0.22), "/b/people.h5", "a" * 64)) == []
    assert esi.check_control(ours, at(result(0.22), "/a/people.h5", "b" * 64))
    # Without a sha256 on both sides, the path has to match.
    unhashed = at(published(), "/a/people.h5", None)
    assert esi.check_control(unhashed, at(result(0.22), "/a/people.h5", None)) == []
    assert esi.check_control(unhashed, at(result(0.22), "/b/people.h5", None))
    assert esi.check_control(unhashed, at(result(0.22), "/b/people.h5", "a" * 64))
    # The sweep's older results have no field for it, so only the path tells.
    for holder in (unhashed["metadata"], unhashed["metadata"]["policyengine_bundle"]):
        for key in ("dataset_sha256", "runtime_dataset_sha256"):
            holder.pop(key, None)
    found = esi.check_control(unhashed, at(result(0.22), "/b/people.h5", "a" * 64))
    assert any("dataset_uri differs" in problem for problem in found)


# Runs at other values


@settings(max_examples=100, deadline=None)
@given(
    # Health spending must move for the run to count, so k can't be ~0.
    k=st.floats(-100, 100).filter(lambda k: abs(k) > 0.01),
    others=st.lists(
        st.floats(0, 1).filter(lambda m: abs(m - 0.22) > 1e-3), min_size=1, max_size=4, unique=True
    ),
)
def test_linear_runs_pass(k, others):
    runs = [result(m, k) for m in [0.22, *others]]
    summary = esi.summarize(published(), runs)
    assert summary["problems"] == []
    assert summary["multipliers"] == sorted([0.22, *others])
    health = next(line for line in summary["table"] if line["field"] == "health_change_b")
    expected = [ROW["health_change_b"] + k * (m - 0.22) for m in summary["multipliers"]]
    assert health["values"] == pytest.approx(expected)


def test_the_medicaid_split_moves_with_the_price():
    # The Medicaid price moves each state's split of Medicaid, CHIP and the
    # Medicare Savings Programs as it moves the state's health spending.
    source = with_split(ROW)
    runs = [result(m, source=source) for m in (0.22, 0.5, 1.0)]
    assert esi.check_control(published(source), runs[0]) == []
    summary = esi.summarize(published(source), runs)
    assert summary["problems"] == []
    moved = set(summary["fields_moved"])
    assert {
        "state_deltas.TX.federal_health_split_change_b",
        "state_deltas.TX.state_health_split_change_b",
    } <= moved
    # A control with the split doesn't match a published sweep without it.
    assert any(
        p == "state_deltas.TX.federal_health_split_change_b is on one side only"
        for p in esi.check_control(published(without_split(ROW)), runs[0])
    )


def test_reports_what_moved():
    summary = esi.summarize(published(), three())
    moved = set(summary["fields_moved"])
    assert {
        "health_change_b",
        "revenue_change_b",
        "health_value_change_b",
        "state_deltas.CA.state_health_change_b",
        "state_deltas.CA.state_net_change_b",
        "net_gini_including_health_benefits",
    } <= moved
    assert all(esi.may_move(path) for path in moved)


OUTSIDE_THE_LIST = [
    # Taxes, benefits and totals before health, whatever their names.
    "fed_revenue_b",
    "fed_main_rates_change_b",
    "fed_amt_change_b",
    "fed_niit_change_b",
    "benefits_change_b",
    "household_tax_change_b",
    "total_rev_change_published_definition_b",
    "total_rev_change_excluding_health_b",
    "net_income_change_b",
    "net_gini",
    "spm_poverty_rate",
    "medicaid_relative_index_max_abs_diff",
    # Coverage priced apart from the multiplier, nationally and by state.
    "state_only_coverage_change_b",
    "healthier_oregon_overlap_change_b",
    "excluded_health_programs_change_b",
    "unfunded_federal_coverage_change_b",
    "unfunded_state_coverage_change_b",
    "state_deltas.CA.state_only_coverage_change_b",
    "state_deltas.OR.healthier_oregon_overlap_change_b",
    "state_deltas.CA.excluded_health_programs_change_b",
    "state_deltas.CA.unfunded_federal_coverage_change_b",
    "state_deltas.CA.unfunded_state_coverage_change_b",
    # Costs the model books for people its immigration tests bar.
    "federal_match_flags.medicaid",
    "federal_match_flags.chip_child",
    "federal_match_flags.chip_pregnant_standard",
    "federal_match_flags.msp",
    # State lines before health.
    "state_deltas.CA.household_tax_before_refundable_credits_change_b",
    "state_deltas.CA.state_net_excluding_health_tanf_change_b",
    "state_deltas.CA.tanf_state_charge_change_b",
    "state_deltas.TX.household_weight",
]


@pytest.mark.parametrize("path", OUTSIDE_THE_LIST)
def test_a_field_outside_the_list_that_moves_linearly_fails(path):
    # It moves by 0.5 per unit of the multiplier in every run, so only the
    # list catches it.
    runs = [_set(result(m), path, delta=0.5 * (m - 0.22)) for m in (0.22, 0.36, 0.5)]
    assert f"{path} moved with the multiplier" in problems(*runs)


@pytest.mark.parametrize("index, m", [(1, 0.5), (2, 1.0)])
def test_a_field_outside_the_list_that_moves_in_one_run_fails(index, m):
    runs = three()
    runs[index] = _set(runs[index], "fed_revenue_b", delta=1e-3)
    assert "fed_revenue_b moved with the multiplier" in problems(*runs)


def test_a_nested_national_field_may_not_move_whatever_its_name():
    assert esi.may_move("federal_match_flags.health_change_b") is None
    pub = _set(published(), "federal_match_flags.health_change_b", value=0.0)
    runs = [_set(result(m), "federal_match_flags.health_change_b", value=0.5 * (m - 0.22)) for m in (0.22, 0.5, 1.0)]
    found = esi.summarize(pub, runs)["problems"]
    assert "federal_match_flags.health_change_b moved with the multiplier" in found


def test_a_field_missing_from_one_run_fails():
    runs = three()
    runs[1] = _set(runs[1], "household_tax_change_b", remove=True)
    assert "at 0.5: household_tax_change_b is on one side only" in problems(*runs)


@pytest.mark.parametrize(
    "path", ["health_change_b", "total_rev_change_b", "state_deltas.CA.state_net_change_b"]
)
def test_a_missing_table_field_is_reported_not_raised(path):
    runs = three()
    runs[1] = _set(runs[1], path, remove=True)
    summary = esi.summarize(published(), runs)
    assert f"at 0.5: {path} is on one side only" in summary["problems"]
    line = next(line for line in summary["table"] if line["field"] == path)
    assert line["values"][1] is None


@pytest.mark.parametrize("index, m", [(1, 0.5), (2, 1.0)])
@pytest.mark.parametrize(
    "path", ["health_change_b", "net_gini_including_health_benefits"]
)
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_a_nonfinite_run_fails(value, path, index, m):
    runs = three()
    runs[index] = _set(runs[index], path, value=value)
    assert f"at {m}: {path} is not finite" in problems(*runs)


@pytest.mark.parametrize("multiplier", [math.nan, math.inf, "0.5", True])
def test_a_run_that_records_no_finite_multiplier_fails(multiplier):
    runs = three()
    runs[1] = result(0.5, overrides={PARAM: multiplier})
    with pytest.raises(ValueError, match="not a finite number"):
        esi.summarize(published(), runs)


def test_a_bent_middle_run_cannot_hide_behind_a_nan_multiplier():
    runs = [result(0.22), result(0.36, k=SLOPE + 2), result(0.5)]
    assert any("not linear" in p for p in problems(*runs))
    runs[1]["metadata"]["policyengine_bundle"]["parameter_overrides"] = {PARAM: math.nan}
    with pytest.raises(ValueError, match="not a finite number"):
        esi.summarize(published(), runs)


@pytest.mark.parametrize("index, m", [(1, 0.5), (2, 1.0)])
def test_a_run_with_another_override_fails(index, m):
    runs = three()
    runs[index] = result(m, overrides={PARAM: m, "calibration.other": 2.0})
    assert f"the run at {m} also overrides ['calibration.other']" in problems(*runs)


@pytest.mark.parametrize("index, m", [(1, 0.5), (2, 1.0)])
@pytest.mark.parametrize(
    "change, expected",
    [
        (lambda run: run.update(year=2027), "year 2027"),
        (lambda run: run["metadata"].update(dataset_name="another"), "metadata.dataset_name differs"),
        (
            lambda run: run["metadata"].update(health_tanf_programs={"medicaid_priced_from_root_index": False}),
            "metadata.health_tanf_programs differs",
        ),
        (
            lambda run: run["metadata"]["policyengine_bundle"].update(runtime_dataset_sha256="0" * 64),
            "metadata.policyengine_bundle differs",
        ),
        (lambda run: run["scenarios"].pop(0), "baseline: expected one 0% row"),
        (
            lambda run: run["scenarios"][0].update(medicaid_relative_index_max_abs_diff=1e-7),
            "baseline 0%: the branch's Medicaid relative cost index differs",
        ),
        (lambda run: run["scenarios"][0].update(health_change_b=1.0), "baseline health_change_b: published 0"),
        (lambda run: run["scenarios"][0].update(extra="x"), "baseline extra is not in the published baseline"),
    ],
    ids=["year", "dataset", "health-programs", "bundle", "no-baseline", "baseline-drift", "baseline-health", "baseline-extra"],
)
def test_a_run_from_another_setup_fails(change, expected, index, m):
    runs = three()
    change(runs[index])
    found = problems(*runs)
    assert any(p.startswith(f"at {m}: {expected}") for p in found), found


def test_the_control_gets_the_setup_checks_too():
    control = result(0.22)
    control["year"] = 2027
    assert any(p.startswith("year 2027") for p in esi.check_control(published(), control))


def test_the_baseline_may_move_only_its_health_inclusive_gini():
    runs = three()
    runs[2]["scenarios"][0]["net_gini_including_health_benefits"] -= 0.004
    assert problems(*runs) == []


@pytest.mark.parametrize("index, m", [(1, 0.5), (2, 1.0)])
@pytest.mark.parametrize("value", [-1.0, 1.5])
def test_a_ratio_outside_zero_and_one_fails(value, index, m):
    runs = three()
    runs[index] = _set(runs[index], "net_gini_including_health_benefits", value=value)
    assert any(p.startswith(f"at {m}: net_gini_including_health_benefits is") for p in problems(*runs))


def test_runs_whose_override_moved_nothing_fail():
    # The control, relabeled as the two other runs.
    runs = [result(0.22, overrides={PARAM: m}) for m in (0.22, 0.5, 1.0)]
    found = problems(*runs)
    for m in (0.5, 1.0):
        assert f"at {m}: health spending matches the control's, so the override may not have taken effect" in found


@pytest.mark.parametrize("index, m", [(0, 0.22), (1, 0.5), (2, 1.0)])
def test_an_extra_entry_is_reported_not_raised(index, m):
    runs = three()
    runs[index] = _set(runs[index], "state_deltas.XX", value=None)
    assert f"at {m}: state_deltas.XX is not in the published row" in problems(*runs)


@pytest.mark.parametrize(
    "paths, how, expected",
    [
        # The revenue alias left at the control's value.
        (["revenue_change_b"], "control", "revenue_change_b"),
        # The value to households left at the control's value.
        (["health_value_change_b"], "control", "healthcare_benefit_value"),
        # California's federal health spending inflated alone.
        (["state_deltas.CA.federal_health_change_b"], 0.5, "CA: health_change_b"),
        # The national total and its alias moved together, without health spending.
        (
            ["total_rev_change_b", "revenue_change_b"],
            0.5,
            "differs from the total without health less health spending",
        ),
        # A state's net moved without its health spending.
        (["state_deltas.TX.state_net_change_b"], 0.5, "TX: state_net_change_b"),
        # Federal health spending moved without the total.
        (["federal_health_change_b"], 0.5, "federal plus state health spending"),
    ],
)
def test_a_row_that_breaks_the_sweeps_accounting_fails(paths, how, expected):
    runs = three()
    for path in paths:
        if how == "control":
            runs[1] = _set(runs[1], path, value=_get(runs[0], path))
        else:
            runs[1] = _set(runs[1], path, delta=how)
    found = problems(*runs)
    assert any(p.startswith("at 0.5:") and expected in p for p in found), found


@pytest.mark.parametrize("index, m", [(0, 0.22), (1, 0.5), (2, 1.0)])
def test_every_run_gets_the_accounting_check(index, m):
    # $500,000 on the revenue alias, in each run in turn.
    runs = three()
    runs[index] = _set(runs[index], "revenue_change_b", delta=5e-4)
    found = problems(*runs)
    assert any(
        p.startswith(f"at {m}:") and "revenue_change_b" in p and "differs from total_rev_change_b" in p
        for p in found
    ), found


def test_the_states_must_add_up_to_the_nation():
    # $500,000 moved between national federal and state health spending: the
    # nation's health line still adds up, but no longer matches the states'.
    runs = three()
    runs[1] = _set(runs[1], "federal_health_change_b", delta=5e-4)
    runs[1] = _set(runs[1], "state_health_change_b", delta=-5e-4)
    found = problems(*runs)
    assert any(
        p.startswith("at 0.5:") and "differs from the states' federal_health_change_b added up" in p
        for p in found
    ), found


@pytest.mark.parametrize("index, m", [(1, 0.5), (2, 1.0)])
@pytest.mark.parametrize(
    "total, name",
    [("total_rev_change_b", "all governments"), ("state_deltas.TX.state_net_change_b", "TX")],
)
def test_the_totals_must_net_health_across_runs(total, name, index, m):
    # Each row is off by $750, inside the sweep's $1,000 accounting check, but
    # in opposite directions, so the total moves $1,500 more than health.
    paths = [total] + (["revenue_change_b"] if total == "total_rev_change_b" else [])
    runs = three()
    for path in paths:
        runs[0] = _set(runs[0], path, delta=-7.5e-7)
        runs[index] = _set(runs[index], path, delta=7.5e-7)
    found = problems(*runs)
    assert not any("differs from" in p for p in found), found
    assert any(p.startswith(f"at {m}: the total for {name} moved") for p in found), found


def test_each_state_line_must_be_linear():
    # $2 million of federal health spending moved from Texas to California at
    # 0.5: the nation's lines and every row's accounting still hold.
    runs = three()
    for state, sign in (("CA", 1), ("TX", -1)):
        for field in ("health_change_b", "federal_health_change_b"):
            runs[1] = _set(runs[1], f"state_deltas.{state}.{field}", delta=sign * 2e-3)
    found = problems(*runs)
    assert not any(p.startswith("at ") for p in found), found
    for state in ("CA", "TX"):
        assert any(p.startswith(f"state_deltas.{state}.health_change_b is not linear") for p in found)


def test_a_bend_in_a_line_no_run_moves_past_1000_fails():
    # Round 4's case: New Hampshire's lines stay within $1,000 of the control
    # in every run, $878 below at 0.5 and $617 above at 1.0, a $1,100 bend.
    # California and Texas take the other side; every identity holds.
    runs = three()
    control = runs[0]
    share = ROW["federal_health_change_b"] / ROW["health_change_b"]
    for index in (1, 2):
        # Hold New Hampshire at the control's values, California absorbing it.
        moved = _get(runs[index], "state_deltas.NH.health_change_b") - _get(control, "state_deltas.NH.health_change_b")
        runs[index] = _move_health(runs[index], "NH", -moved, share)
        runs[index] = _move_health(runs[index], "CA", moved, share)
    runs[1] = _move_health(runs[1], "NH", -8.78e-7, 0.5)
    runs[1] = _move_health(runs[1], "CA", 4.39e-7, 0.5)
    runs[1] = _move_health(runs[1], "TX", 4.39e-7, 0.5)
    runs[2] = _move_health(runs[2], "NH", 6.17e-7, 0.5)
    runs[2] = _move_health(runs[2], "CA", -6.17e-7, 0.5)
    summary = esi.summarize(published(), runs)
    assert not any(p.startswith("state_deltas.NH") for p in summary["fields_moved"])
    assert not any(p.startswith("at ") for p in summary["problems"]), summary["problems"]
    assert any(
        p.startswith("state_deltas.NH.health_change_b is not linear") for p in summary["problems"]
    ), summary["problems"]


def test_a_bend_at_any_multiplier_fails():
    # $2,000 off the line at the third of four multipliers.
    runs = [result(m) for m in (0.22, 0.5, 0.75, 1.0)]
    runs[2] = _set(runs[2], "health_value_change_b", delta=2e-6)
    found = problems(*runs)
    assert any(p.startswith("health_value_change_b is not linear") and "at 0.75" in p for p in found), found


def test_a_small_bend_fails():
    # $2,000 off the line, in a field no accounting check ties to the others.
    runs = three()
    runs[1] = _set(runs[1], "health_value_change_b", delta=2e-6)
    found = problems(*runs)
    assert any(p.startswith("health_value_change_b is not linear") for p in found), found


@pytest.mark.parametrize("index, m", [(0, 0.22), (1, 0.5), (2, 1.0)])
def test_medicaid_index_drift_fails(index, m):
    runs = three()
    runs[index] = _set(runs[index], "medicaid_relative_index_max_abs_diff", value=1e-7)
    found = problems(*runs)
    assert any(
        p.startswith(f"at {m}:") and "Medicaid relative cost index differs" in p and "1e-07" in p
        for p in found
    ), found


@pytest.mark.parametrize(
    "path, value",
    [("ptc_value_not_in_force_change_b", None), ("health_change_b", "37.81")],
)
@pytest.mark.parametrize("index, m", [(1, 0.5), (2, 1.0)])
def test_a_field_that_is_not_a_number_is_reported_not_raised(path, value, index, m):
    runs = three()
    runs[index] = _set(runs[index], path, value=value)
    assert f"at {m}: {path} is missing or not a number" in problems(*runs)


def test_a_line_that_bends_fails():
    runs = [result(0.22), result(0.5, k=SLOPE + 1), result(1.0)]
    assert any(p.startswith("health_change_b is not linear") for p in problems(*runs))


@pytest.mark.parametrize("path", ["identity_residual_b", "chart_identity_residual_b"])
@pytest.mark.parametrize("index, m", [(0, 0.22), (1, 0.5), (2, 1.0)])
def test_a_residual_may_wobble_but_not_grow(index, m, path):
    wobble = three()
    wobble[index] = _set(wobble[index], path, value=1e-5)
    assert problems(*wobble) == []
    grown = three()
    grown[index] = _set(grown[index], path, value=0.01)
    assert any(p.startswith(f"at {m}: {path} reaches") for p in problems(*grown))


@pytest.mark.parametrize("path", ["identity_residual_b", "chart_identity_residual_b"])
def test_a_residual_high_in_every_run_fails(path):
    # $2 million everywhere, the published row included: nothing moves.
    pub = _set(published(), path, value=2e-3)
    runs = [_set(run, path, value=2e-3) for run in three()]
    found = esi.summarize(pub, runs)["problems"]
    for m in (0.22, 0.5, 1.0):
        assert any(p.startswith(f"at {m}: {path} reaches") for p in found), found


def test_ratios_need_not_be_linear():
    runs = [result(m, bend=0.5) for m in (0.22, 0.5, 1.0)]
    assert problems(*runs) == []


def test_needs_a_control_and_distinct_multipliers():
    with pytest.raises(ValueError, match="no control"):
        esi.summarize(published(), [result(0.5), result(1.0)])
    with pytest.raises(ValueError, match="two runs"):
        esi.summarize(published(), [result(0.22), result(0.5), result(0.5)])
    with pytest.raises(ValueError, match="records no"):
        esi.summarize(published(), [result(0.22), result(0.5, overrides=None)])


def test_main_exit_codes_and_summary_file(tmp_path, capsys):
    paths = {}
    for name, data in {
        "published": published(),
        "control": result(0.22),
        "half": result(0.5),
        "full": result(1.0),
        "bad_control": _set(result(0.22), "health_change_b", delta=1.0),
        "drifted_control": _set(result(0.22), "medicaid_relative_index_max_abs_diff", value=1e-7),
        "nan_half": _set(result(0.5), "health_change_b", value=math.nan),
        "nan_multiplier": result(0.5, overrides={PARAM: math.nan}),
    }.items():
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_text(json.dumps(data))
    out = tmp_path / "summary.json"

    def run(*names, extra=()):
        return esi.main([str(paths[name]) for name in names] + list(extra))

    assert run("published", "control") == 0
    assert run("published", "drifted_control") == 1
    assert "CONTROL FAIL" in capsys.readouterr().out
    assert run("published", "bad_control", "half") == 1
    assert "CONTROL FAIL" in capsys.readouterr().out
    assert run("published", "control", "nan_half", "full") == 1
    assert "SUMMARY OK" not in capsys.readouterr().out
    assert run("published", "control", "nan_multiplier", "full") == 1
    assert "SUMMARY FAIL" in capsys.readouterr().out
    assert run("published", "control", "half", "full", extra=["--out", str(out)]) == 0
    summary = json.loads(out.read_text())
    assert summary["multipliers"] == [0.22, 0.5, 1.0]
    assert summary["problems"] == []


# Full sweep at 1.0. Preserve the real metadata and move each nonzero row's
# health lines in the same way as the independent 10% fixture.


@pytest.fixture
def full_run():
    run = copy.deepcopy(PUBLISHED)
    run["metadata"]["policyengine_bundle"]["parameter_overrides"] = {PARAM: 1.0}
    run["scenarios"][0]["net_gini_including_health_benefits"] -= 0.004
    for index, row in enumerate(PUBLISHED["scenarios"][1:], start=1):
        run["scenarios"][index] = esi.row_at(result(1.0, source=row), row["shift_pct"])
    return run


def independent_run():
    """The separate 10% run at 1.0, on the published sweep's setup."""
    run = result(1.0)
    run["metadata"] = copy.deepcopy(PUBLISHED["metadata"])
    run["metadata"]["policyengine_bundle"]["parameter_overrides"] = {PARAM: 1.0}
    return run


def test_full_sweep_allows_health_and_small_rounding_changes(full_run):
    esi.row_at(full_run, 50)["fed_revenue_b"] += 0.9 * esi.TOLERANCE
    esi.row_at(full_run, 80)["identity_residual_b"] += 1e-5
    esi.row_at(full_run)["health_value_change_b"] += 0.9 * esi.TOLERANCE
    assert esi.check_full_sweep(PUBLISHED, full_run, independent_run()) == []


@pytest.mark.parametrize(
    "pct, path",
    [
        (20, "fed_revenue_b"),
        (70, "federal_match_flags.medicaid"),
        (100, "state_deltas.TX.household_weight"),
    ],
)
def test_full_sweep_rejects_movement_outside_the_list(full_run, pct, path):
    full_run = _set(full_run, path, delta=1.1 * esi.TOLERANCE, pct=pct)
    found = esi.check_full_sweep(PUBLISHED, full_run, independent_run())
    assert any(p.startswith(f"{pct}%: {path}: published") for p in found), found


@pytest.mark.parametrize(
    "path",
    [
        "health_value_change_b",
        "net_gini_including_health_benefits",
        "identity_residual_b",
        "state_deltas.CA.state_net_change_b",
    ],
)
def test_full_sweep_checks_even_allowed_fields_against_the_independent_run(full_run, path):
    ten = _set(independent_run(), path, delta=1.1 * esi.TOLERANCE)
    found = esi.check_full_sweep(PUBLISHED, full_run, ten)
    assert any(p.startswith(f"10%: {path}: independent run") for p in found), found


@pytest.mark.parametrize(
    "change, expected",
    [
        (lambda ten: ten["scenarios"].pop(), "independent run: expected one 10% row"),
        (lambda ten: esi.row_at(ten).update(health_change_b=True), "health_change_b is on one side only"),
        (lambda ten: esi.row_at(ten).update(health_change_b=math.nan), "health_change_b: independent run nan"),
        (
            lambda ten: esi.row_at(ten)["state_deltas"].update(XX=None),
            "unexpected state_deltas.XX in independent run",
        ),
    ],
)
def test_full_sweep_reports_malformed_independent_run(full_run, change, expected):
    ten = independent_run()
    change(ten)
    found = esi.check_full_sweep(PUBLISHED, full_run, ten)
    assert any(expected in p for p in found), found


@pytest.mark.parametrize("overrides", [None, {PARAM: 0.5}, {PARAM: True}, {PARAM: 1.0, "extra": 2}])
def test_full_sweep_requires_exactly_the_one_override(full_run, overrides):
    full_run["metadata"]["policyengine_bundle"]["parameter_overrides"] = overrides
    found = esi.check_full_sweep(PUBLISHED, full_run, independent_run())
    assert any(f"override only {PARAM}=1.0" in p for p in found), found


@pytest.mark.parametrize(
    "change, expected",
    [
        (lambda run: run.pop("metadata"), "missing or malformed metadata.policyengine_bundle"),
        (lambda run: run["scenarios"].append(None), "expected a list of scenario rows"),
        (lambda run: run.update(year=2027), "year 2027"),
        (
            lambda run: run["metadata"].update(country_model_version="other"),
            "metadata.country_model_version differs",
        ),
        (lambda run: run["metadata"].update(health_tanf_programs={}), "metadata.health_tanf_programs differs"),
        (
            lambda run: run["metadata"]["policyengine_bundle"].update(model_version="other"),
            "metadata.policyengine_bundle differs",
        ),
        (lambda run: esi.row_at(run, 0).update(health_value_change_b=1), "baseline health_value_change_b"),
        (lambda run: run["scenarios"].pop(6), "expected one 60% row"),
        (lambda run: run["scenarios"].append(esi.row_at(run, 40)), "expected one 40% row"),
        (lambda run: run["scenarios"].append({"shift_pct": 15}), "expected 11 shifts"),
        (lambda run: esi.row_at(run, 80).update(revenue_change_b=1), "differs from total_rev_change_b"),
        (
            lambda run: esi.row_at(run, 90).update(medicaid_relative_index_max_abs_diff=1e-7),
            "90%: the branch's Medicaid relative cost index differs",
        ),
        (
            lambda run: esi.row_at(run, 30).update(chart_identity_residual_b=0.01),
            "30%: chart_identity_residual_b reaches",
        ),
        (
            lambda run: esi.row_at(run, 50).update(net_gini_including_health_benefits=-0.1),
            "outside [0, 1]",
        ),
        (lambda run: esi.row_at(run, 60).pop("health_change_b"), "60%: health_change_b is missing"),
        (
            lambda run: esi.row_at(run, 70)["state_deltas"]["CA"].update(state_net_change_b="0"),
            "70%: state_deltas.CA.state_net_change_b is missing or not a number",
        ),
        (
            lambda run: esi.row_at(run, 80).update(health_value_change_b=math.nan),
            "80%: health_value_change_b is not finite",
        ),
        (
            lambda run: esi.row_at(run, 90)["state_deltas"].update(XX=None),
            "90%: state_deltas.XX is not in the published row",
        ),
        (
            lambda run: esi.row_at(run, 100)["state_deltas"].update(XX=1),
            "100%: state_deltas.XX is not in the published row",
        ),
    ],
)
def test_full_sweep_reports_each_defect(full_run, change, expected):
    change(full_run)
    found = esi.check_full_sweep(PUBLISHED, full_run, independent_run())
    assert any(expected in p for p in found), found


def test_a_full_sweep_may_run_on_a_renamed_copy_of_the_data(full_run):
    # The published sweep records its local file's sha256, and policyengine names
    # a local file's dataset after the file.
    full_run["metadata"]["dataset_name"] = "data"
    full_run["metadata"]["policyengine_bundle"]["runtime_dataset"] = "data"
    assert esi.check_full_sweep(PUBLISHED, full_run, independent_run()) == []
    full_run["metadata"]["policyengine_bundle"]["runtime_dataset_sha256"] = "b" * 64
    found = esi.check_full_sweep(PUBLISHED, full_run, independent_run())
    assert any("metadata.dataset_name differs" in p for p in found), found


@pytest.mark.parametrize("overrides", [None, {PARAM: 0.22}, {PARAM: True}, {PARAM: 1.0, "extra": 2}])
def test_full_sweep_requires_the_same_override_of_the_independent_run(full_run, overrides):
    ten = independent_run()
    ten["metadata"]["policyengine_bundle"]["parameter_overrides"] = overrides
    found = esi.check_full_sweep(PUBLISHED, full_run, ten)
    assert any(f"independent 10% run must override only {PARAM}=1.0" in p for p in found), found


@pytest.mark.parametrize(
    "change, expected",
    [
        (lambda m: m.update(policyengine_us_version="2.0.0"), "policyengine_us_version differs"),
        (lambda m: m["policyengine_bundle"].update(runtime_dataset_sha256="b"), "policyengine_bundle differs"),
        (lambda m: m.update(dataset_sha256="b"), "dataset_sha256 differs between"),
        (lambda m: m.update(labor_income_vars=["wages"]), "labor_income_vars differs between"),
    ],
)
def test_full_sweep_checks_the_independent_runs_setup(full_run, change, expected):
    ten = independent_run()
    change(ten["metadata"])
    found = esi.check_full_sweep(PUBLISHED, full_run, ten)
    assert any(expected in p for p in found), found
    # The full sweep gets the same check against the published one.
    published = copy.deepcopy(PUBLISHED)
    published["metadata"].update(dataset_sha256="a", labor_income_vars=["pay"])
    for key in ("dataset_sha256", "labor_income_vars"):
        assert f"metadata.{key} differs from the published sweep's" in esi.check_full_sweep(
            published, full_run, independent_run()
        )


def test_full_sweep_needs_an_independent_run_and_a_published_reference(full_run):
    found = esi.check_full_sweep(PUBLISHED, full_run, full_run)
    assert any("the independent run must hold only the 0% and 10% rows" in p for p in found), found
    found = esi.check_full_sweep(full_run, full_run, independent_run())
    assert "the published sweep records a parameter override" in found


@pytest.mark.parametrize("pct", [20, 90])
def test_full_sweep_refuses_a_row_from_the_published_sweep(full_run, pct):
    # The published row keeps every identity and moves nothing it shouldn't.
    index = [row["shift_pct"] for row in full_run["scenarios"]].index(pct)
    full_run["scenarios"][index] = copy.deepcopy(esi.row_at(PUBLISHED, pct))
    found = esi.check_full_sweep(PUBLISHED, full_run, independent_run())
    assert found == [
        f"{pct}%: health spending matches the published sweep's, so the override may not "
        "have taken effect"
    ]


@pytest.mark.parametrize("payer", ["federal", "state"])
def test_full_sweep_ties_each_payers_split_to_its_health_total(full_run, payer):
    published, split = copy.deepcopy(PUBLISHED), f"{payer}_health_split_change_b"
    for run in (published, full_run):
        texas = esi.row_at(run, 90)["state_deltas"]["TX"]
        texas[split] = texas[f"{payer}_health_change_b"] + 3.0
    reference, row = esi.row_at(published, 90), esi.row_at(full_run, 90)
    assert esi.split_problems(reference, row) == []
    row["state_deltas"]["TX"][split] += 100.0
    found = esi.check_full_sweep(published, full_run, independent_run())
    assert any(p.startswith(f"90%: state_deltas.TX.{split} moved") for p in found), found


def test_full_sweep_cli_refuses_the_same_file_twice(tmp_path, capsys, full_run):
    for name, data in (("published", PUBLISHED), ("full", full_run)):
        (tmp_path / f"{name}.json").write_text(json.dumps(data))
    (tmp_path / "ten.json").symlink_to(tmp_path / "full.json")
    paths = [str(tmp_path / f"{name}.json") for name in ("published", "full", "ten")]
    assert esi.main(["--check-full-sweep", *paths]) == 1
    assert "must be three files" in capsys.readouterr().out


def test_full_sweep_cli(tmp_path, capsys, full_run):
    args = ["--check-full-sweep"]
    for name, data in (("published", PUBLISHED), ("full", full_run), ("ten", independent_run())):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(data))
        args.append(str(path))
    assert esi.main(args) == 0
    assert "FULL SWEEP OK" in capsys.readouterr().out
    bad_ten = _set(independent_run(), "health_change_b", remove=True)
    (tmp_path / "ten.json").write_text(json.dumps(bad_ten))
    assert esi.main(args) == 1
    assert "health_change_b is on one side only" in capsys.readouterr().out


def test_summary_hashes_input_bytes(tmp_path):
    import hashlib

    paths = [tmp_path / str(i) for i in range(4)]
    for path, doc in zip(paths, [published(), result(0.22), result(0.5), result(1.0)]):
        path.write_bytes(json.dumps(doc).encode() + b"\r\n")
    out = tmp_path / "summary"
    assert esi.main([*map(str, paths), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["sweep_sha256"] == hashlib.sha256(paths[0].read_bytes()).hexdigest()
