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
more than $1,000 off a straight line in m; a residual that grows; a missing
control or two runs at one multiplier.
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
#: Near the slope the real 0.22 and 0.50 runs give, in $B per unit of m.
SLOPE = 20.25


def result(m, k=SLOPE, *, overrides="esi", bend=0.01):
    row = copy.deepcopy(ROW)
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
    bundle = {"model_version": "2.201.4"}
    if overrides == "esi":
        bundle["parameter_overrides"] = {PARAM: m}
    elif overrides is not None:
        bundle["parameter_overrides"] = overrides
    return {
        "year": 2026,
        "metadata": {"policyengine_bundle": bundle},
        "scenarios": [{"shift_pct": 0, "label": "Baseline"}, row],
    }


def published():
    return result(0.22, overrides=None)


def _set(run, path, value=None, delta=None, remove=False):
    run = copy.deepcopy(run)
    node = run["scenarios"][1]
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
    assert len(found) == 1
    assert found[0].startswith("state_deltas.CA.state_health_change_b: published")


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


# Runs at other values


@settings(max_examples=100, deadline=None)
@given(
    k=st.floats(-100, 100),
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


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_a_nonfinite_run_fails(value):
    runs = three()
    runs[1] = _set(runs[1], "health_change_b", value=value)
    assert "at 0.5: health_change_b is not finite" in problems(*runs)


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


def test_a_run_with_another_override_fails():
    runs = three()
    runs[1] = result(0.5, overrides={PARAM: 0.5, "calibration.other": 2.0})
    assert "the run at 0.5 also overrides ['calibration.other']" in problems(*runs)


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


@pytest.mark.parametrize(
    "total, name",
    [("total_rev_change_b", "all governments"), ("state_deltas.TX.state_net_change_b", "TX")],
)
def test_the_totals_must_net_health_across_runs(total, name):
    # Each row is off by $750, inside the sweep's $1,000 accounting check, but
    # in opposite directions, so the total moves $1,500 more than health.
    paths = [total] + (["revenue_change_b"] if total == "total_rev_change_b" else [])
    runs = three()
    for path in paths:
        runs[0] = _set(runs[0], path, delta=-7.5e-7)
        runs[1] = _set(runs[1], path, delta=7.5e-7)
    found = problems(*runs)
    assert not any("differs from" in p for p in found), found
    assert any(p.startswith(f"at 0.5: the total for {name} moved") for p in found), found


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


def test_a_small_bend_fails():
    # $2,000 off the line, in a field no accounting check ties to the others.
    runs = three()
    runs[1] = _set(runs[1], "health_value_change_b", delta=2e-6)
    found = problems(*runs)
    assert any(p.startswith("health_value_change_b is not linear") for p in found), found


@pytest.mark.parametrize("index, m", [(0, 0.22), (1, 0.5)])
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
def test_a_field_that_is_not_a_number_is_reported_not_raised(path, value):
    runs = three()
    runs[1] = _set(runs[1], path, value=value)
    assert f"at 0.5: {path} is missing or not a number" in problems(*runs)


def test_a_line_that_bends_fails():
    runs = [result(0.22), result(0.5, k=SLOPE + 1), result(1.0)]
    assert any(p.startswith("health_change_b is not linear") for p in problems(*runs))


def test_a_residual_may_wobble_but_not_grow():
    wobble = three()
    wobble[1] = _set(wobble[1], "identity_residual_b", value=1e-5)
    assert problems(*wobble) == []
    grown = three()
    grown[1] = _set(grown[1], "identity_residual_b", value=0.01)
    assert any("identity_residual_b reaches" in p for p in problems(*grown))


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
        "nan_half": _set(result(0.5), "health_change_b", value=math.nan),
        "nan_multiplier": result(0.5, overrides={PARAM: math.nan}),
    }.items():
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_text(json.dumps(data))
    out = tmp_path / "summary.json"

    def run(*names, extra=()):
        return esi.main([str(paths[name]) for name in names] + list(extra))

    assert run("published", "control") == 0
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
