"""Tests for the ESI-multiplier sensitivity checks, on made-up sweep results.

A result at multiplier m has health spending a + b * m, split between federal
and state; totals that net it out of unchanged pre-health lines, nationally and
in each state; federal match flags that scale with it; tax, benefit and rate
lines that ignore m; a Gini that counts health and bends (ratios are exempt
from the linearity check); and a near-zero identity residual.

The checks must pass such results and catch each way a run can break: a control
that misses the published row, records the wrong multiplier or another
override; a run that overrides another parameter; a field that moves outside
the allowed list (whatever its name); a field missing from one run; a
non-finite value; a total that doesn't net health; a line that isn't linear in
m; a residual that grows; a missing control or two runs at one multiplier.
"""

import copy
import json
import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from analysis import esi_sensitivity as esi

PARAM = esi.PARAMETER


def result(m, a=30.0, b=10.0, *, overrides="esi", gini_bend=0.01):
    health = a + b * m
    before_health = -125.9
    row = {
        "shift_pct": 10,
        "label": "10% shift",
        "net_gini": 0.49,
        "net_gini_including_health_benefits": 0.46 + gini_bend * m * m,
        "spm_poverty_rate": 0.155,
        "total_rev_change_b": before_health - health,
        "revenue_change_b": before_health - health,
        "total_rev_change_excluding_health_b": before_health,
        "total_rev_change_published_definition_b": before_health,
        "household_tax_change_b": -31.2,
        "fed_main_rates_change_b": -151.65,
        "fed_amt_change_b": 2.69,
        "benefits_change_b": 13.8,
        "health_change_b": health,
        "health_value_change_b": 1.01 * health,
        "federal_health_change_b": 0.76 * health,
        "state_health_change_b": 0.24 * health,
        "identity_residual_b": -2e-5,
        "federal_match_flags": {"medicaid": 0.001 * health, "msp": 0.0},
        "state_deltas": {
            "CA": {
                "state_net_change_b": 5.0 - 0.1 * health - 0.2,
                "state_net_excluding_health_tanf_change_b": 5.0,
                "tanf_state_charge_change_b": 0.2,
                "state_health_change_b": 0.1 * health,
                "federal_health_change_b": 0.2 * health,
                "health_change_b": 0.3 * health,
                "household_tax_before_refundable_credits_change_b": -3.0,
                "household_weight": 1000.0,
            },
            "TX": {
                "state_net_change_b": -0.5 - 0.02 * health,
                "state_net_excluding_health_tanf_change_b": -0.5,
                "tanf_state_charge_change_b": 0.0,
                "state_health_change_b": 0.02 * health,
                "federal_health_change_b": 0.05 * health,
                "health_change_b": 0.07 * health,
                "household_tax_before_refundable_credits_change_b": -1.0,
                "household_weight": 900.0,
            },
        },
    }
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


def problems(*runs):
    return esi.summarize(published(), list(runs))["problems"]


# The control


def test_a_matching_control_passes():
    assert esi.check_control(published(), result(0.22)) == []


def test_a_control_that_moves_a_field_fails():
    control = _set(result(0.22), "state_deltas.CA.state_health_change_b", delta=1e-3)
    assert esi.check_control(published(), control) == [
        "state_deltas.CA.state_health_change_b: published 3.22, control 3.221"
    ]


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


@settings(max_examples=200, deadline=None)
@given(
    a=st.floats(-100, 100),
    b=st.floats(-100, 100),
    others=st.lists(
        st.floats(0, 1).filter(lambda m: abs(m - 0.22) > 1e-3), min_size=1, max_size=4, unique=True
    ),
)
def test_linear_runs_pass(a, b, others):
    runs = [result(m, a, b) for m in [0.22, *others]]
    summary = esi.summarize(result(0.22, a, b, overrides=None), runs)
    assert summary["problems"] == []
    assert summary["multipliers"] == sorted([0.22, *others])
    health = next(line for line in summary["table"] if line["field"] == "health_change_b")
    assert health["values"] == pytest.approx([a + b * m for m in summary["multipliers"]])


def test_reports_what_moved():
    summary = esi.summarize(published(), [result(0.22), result(0.5), result(1.0)])
    moved = set(summary["fields_moved"])
    assert {"health_change_b", "state_deltas.CA.state_health_change_b",
            "federal_match_flags.medicaid", "net_gini_including_health_benefits"} <= moved
    assert not moved & {"total_rev_change_excluding_health_b", "household_tax_change_b",
                        "fed_main_rates_change_b", "identity_residual_b"}


@pytest.mark.parametrize(
    "path",
    [
        # Named like taxes, benefits or rates, or not like anything: any field
        # outside the allowed list that moves fails, linearly or not.
        "fed_main_rates_change_b",
        "fed_amt_change_b",
        "benefits_change_b",
        "household_tax_change_b",
        "total_rev_change_published_definition_b",
        "total_rev_change_excluding_health_b",
        "net_gini",
        "spm_poverty_rate",
        "state_deltas.CA.household_tax_before_refundable_credits_change_b",
        "state_deltas.CA.state_net_excluding_health_tanf_change_b",
        "state_deltas.TX.household_weight",
    ],
)
def test_a_field_outside_the_allowed_list_that_moves_fails(path):
    runs = [result(0.22), _set(result(0.5), path, delta=0.5), result(1.0)]
    assert f"{path} moved with the multiplier" in problems(*runs)


def test_a_field_that_moves_linearly_outside_the_list_still_fails():
    runs = [_set(result(m), "fed_niit_change_b", value=37.0 + m) for m in (0.22, 0.5, 1.0)]
    summary = esi.summarize(_set(published(), "fed_niit_change_b", value=37.22), runs)
    assert "fed_niit_change_b moved with the multiplier" in summary["problems"]


def test_a_field_missing_from_one_run_fails():
    runs = [result(0.22), _set(result(0.5), "household_tax_change_b", remove=True), result(1.0)]
    assert "at 0.5: household_tax_change_b is on one side only" in problems(*runs)


def test_a_nonfinite_run_fails():
    runs = [result(0.22), _set(result(0.5), "health_change_b", value=math.nan), result(1.0)]
    found = problems(*runs)
    assert "at 0.5: health_change_b is not finite" in found


def test_a_run_with_another_override_fails():
    runs = [result(0.22), result(0.5, overrides={PARAM: 0.5, "calibration.other": 2.0}), result(1.0)]
    assert "the run at 0.5 also overrides ['calibration.other']" in problems(*runs)


@pytest.mark.parametrize(
    "path, expected",
    [
        ("total_rev_change_b", "the total for all governments moved"),
        ("state_deltas.TX.state_net_change_b", "the total for TX moved"),
        ("federal_health_change_b", "not linear"),
        ("federal_health_change_b", "federal plus state health differs"),
        ("federal_match_flags.medicaid", "not linear"),
    ],
)
def test_catches_each_broken_identity(path, expected):
    runs = [result(0.22), _set(result(0.5), path, delta=0.5), result(1.0)]
    assert any(expected in problem for problem in problems(*runs)), problems(*runs)


def test_a_residual_may_wobble_but_not_grow():
    wobble = [result(0.22), _set(result(0.5), "identity_residual_b", value=1e-5), result(1.0)]
    assert problems(*wobble) == []
    grown = [result(0.22), _set(result(0.5), "identity_residual_b", value=0.01), result(1.0)]
    assert any("identity_residual_b reaches" in p for p in problems(*grown))


def test_ratios_need_not_be_linear():
    runs = [result(m, gini_bend=0.5) for m in (0.22, 0.5, 1.0)]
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
    }.items():
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_text(json.dumps(data))
    out = tmp_path / "summary.json"

    assert esi.main([str(paths["published"]), str(paths["control"])]) == 0
    assert esi.main([str(paths["published"]), str(paths["bad_control"]), str(paths["half"])]) == 1
    assert "CONTROL FAIL" in capsys.readouterr().out
    assert esi.main([str(paths["published"]), str(paths["control"]), str(paths["nan_half"]),
                     str(paths["full"])]) == 1
    assert "SUMMARY OK" not in capsys.readouterr().out
    assert esi.main(
        [str(paths["published"]), str(paths["control"]), str(paths["half"]),
         str(paths["full"]), "--out", str(out)]
    ) == 0
    summary = json.loads(out.read_text())
    assert summary["multipliers"] == [0.22, 0.5, 1.0]
    assert summary["problems"] == []
