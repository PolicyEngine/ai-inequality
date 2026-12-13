"""Tests for the ESI-multiplier sensitivity checks, on made-up sweep results.

A result at multiplier m has health spending a + b * m, split between federal
and state, a total that nets it out of an unchanged pre-health line, tax lines
that ignore m, and a Gini that moves nonlinearly (ratios are exempt from the
linearity check). The checks must pass such results and catch each way a run
can break: a control that misses the published row or records the wrong
multiplier, a tax line that moves, a total that doesn't net health, a line
that isn't linear in m, a missing control or two runs at one multiplier.
"""

import copy
import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from analysis import esi_sensitivity as esi

PARAM = esi.PARAMETER


def result(m, a=30.0, b=10.0, *, record=True, gini_bend=0.01):
    health = a + b * m
    before_health = -125.9
    row = {
        "shift_pct": 10,
        "label": "10% shift",
        "net_gini_including_health_benefits": 0.46 + gini_bend * m * m,
        "total_rev_change_b": before_health - health,
        "total_rev_change_excluding_health_b": before_health,
        "household_tax_change_b": -31.2,
        "health_change_b": health,
        "federal_health_change_b": 0.76 * health,
        "state_health_change_b": 0.24 * health,
        "state_deltas": {
            "CA": {
                "state_net_change_b": 5.0 - 0.1 * health,
                "state_net_excluding_health_tanf_change_b": 5.0,
                "state_health_change_b": 0.1 * health,
                "federal_health_change_b": 0.2 * health,
                "household_tax_before_refundable_credits_change_b": -3.0,
                "household_weight": 1000.0,
            }
        },
    }
    bundle = {"model_version": "2.201.4"}
    if record:
        bundle["parameter_overrides"] = {PARAM: m}
    return {
        "year": 2026,
        "metadata": {"policyengine_bundle": bundle},
        "scenarios": [{"shift_pct": 0, "label": "Baseline"}, row],
    }


def published():
    return result(0.22, record=False)


def test_a_matching_control_passes():
    assert esi.check_control(published(), result(0.22)) == []


def test_a_control_that_moves_a_field_fails():
    control = result(0.22)
    control["scenarios"][1]["state_deltas"]["CA"]["state_health_change_b"] += 1e-3
    problems = esi.check_control(published(), control)
    assert problems == [
        "state_deltas.CA.state_health_change_b: published 3.22, control 3.221"
    ]


def test_a_control_at_the_wrong_multiplier_or_unrecorded_fails():
    assert esi.check_control(published(), result(0.22, record=False))
    wrong = result(0.22)
    wrong["metadata"]["policyengine_bundle"]["parameter_overrides"][PARAM] = 0.5
    assert any("not 0.22" in p for p in esi.check_control(published(), wrong))


def test_a_published_sweep_with_an_override_fails():
    assert esi.check_control(result(0.22), result(0.22))


def test_a_field_on_one_side_only_fails():
    control = result(0.22)
    control["scenarios"][1]["extra_b"] = 1.0
    assert esi.check_control(published(), control) == ["extra_b is on one side only"]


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
    summary = esi.summarize(result(0.22, a, b, record=False), runs)
    assert summary["problems"] == []
    assert summary["multipliers"] == sorted([0.22, *others])
    health = next(line for line in summary["table"] if line["field"] == "health_change_b")
    assert health["values"] == pytest.approx([a + b * m for m in summary["multipliers"]])


def test_reports_what_moved():
    summary = esi.summarize(published(), [result(0.22), result(0.5), result(1.0)])
    assert "health_change_b" in summary["fields_moved"]
    assert "state_deltas.CA.state_health_change_b" in summary["fields_moved"]
    assert "total_rev_change_excluding_health_b" not in summary["fields_moved"]
    assert "household_tax_change_b" not in summary["fields_moved"]


def _tweak(run, path, delta):
    run = copy.deepcopy(run)
    node = run["scenarios"][1]
    *parents, leaf = path.split(".")
    for part in parents:
        node = node[part]
    node[leaf] += delta
    return run


@pytest.mark.parametrize(
    "path, expected",
    [
        ("household_tax_change_b", "household_tax_change_b moved"),
        ("total_rev_change_excluding_health_b", "total_rev_change_excluding_health_b moved"),
        (
            "state_deltas.CA.household_tax_before_refundable_credits_change_b",
            "household_tax_before_refundable_credits_change_b moved",
        ),
        (
            "state_deltas.CA.state_net_excluding_health_tanf_change_b",
            "state_net_excluding_health_tanf_change_b moved",
        ),
        ("total_rev_change_b", "the total moved"),
        ("federal_health_change_b", "not linear"),
    ],
)
def test_catches_each_broken_invariant(path, expected):
    runs = [result(0.22), _tweak(result(0.5), path, 0.5), result(1.0)]
    problems = esi.summarize(published(), runs)["problems"]
    assert any(expected in problem for problem in problems), problems


def test_ratios_need_not_be_linear():
    runs = [result(m, gini_bend=0.5) for m in (0.22, 0.5, 1.0)]
    assert esi.summarize(published(), runs)["problems"] == []


def test_needs_a_control_and_distinct_multipliers():
    with pytest.raises(ValueError, match="no control"):
        esi.summarize(published(), [result(0.5), result(1.0)])
    with pytest.raises(ValueError, match="two runs"):
        esi.summarize(published(), [result(0.22), result(0.5), result(0.5)])
    with pytest.raises(ValueError, match="records no"):
        esi.summarize(published(), [result(0.22), result(0.5, record=False)])


def test_main_exit_codes_and_summary_file(tmp_path, capsys):
    paths = {}
    for name, data in {
        "published": published(),
        "control": result(0.22),
        "half": result(0.5),
        "full": result(1.0),
        "bad_control": _tweak(result(0.22), "health_change_b", 1.0),
    }.items():
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_text(json.dumps(data))
    out = tmp_path / "summary.json"

    assert esi.main([str(paths["published"]), str(paths["control"])]) == 0
    assert esi.main([str(paths["published"]), str(paths["bad_control"]), str(paths["half"])]) == 1
    assert "CONTROL FAIL" in capsys.readouterr().out
    assert esi.main(
        [str(paths["published"]), str(paths["control"]), str(paths["half"]),
         str(paths["full"]), "--out", str(out)]
    ) == 0
    summary = json.loads(out.read_text())
    assert summary["multipliers"] == [0.22, 0.5, 1.0]
    assert summary["problems"] == []
