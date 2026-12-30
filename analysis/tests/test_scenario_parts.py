"""Check the scenario totals on people and on whole states."""

import gc
from collections import defaultdict
from types import SimpleNamespace

import numpy as np
import pytest
from hypothesis import given, strategies as st

from analysis import compute_ai_scenarios as runner
from analysis.tests.test_ai_scenarios_accounting import Series


def _add(groups):
    first = groups[0]
    if isinstance(first, dict):
        assert all(group.keys() == first.keys() for group in groups)
        return {key: _add([group[key] for group in groups]) for key in first}
    return sum(groups)


def test_units_in_run_order():
    units = runner.scenario_units()
    assert [key for key, _, _ in units] == [
        *(f"grid:{s.label}" for s in runner.default_scenario_grid()),
        *(f"realization:{rate}" for rate in runner.REALIZATION_SWEEP),
        "capital_scope:Slow",
        "capital_scope:Moderate",
        "capital_scope:Rapid",
    ]
    assert len(units) == 20
    assert all(scope == runner.CAPITAL_INCOME_VARS for _, _, scope in units[:17])
    assert all(
        scope == runner.CAPITAL_INCOME_VARS_EXCL_RETIREMENT for _, _, scope in units[17:]
    )


def _people_sums(people):
    wages, rent, weights = np.array(people).T
    incomes = {"employment_income": wages, "rental_income": rent}
    cap = SimpleNamespace(cap=100_000)
    payroll = SimpleNamespace(social_security=cap)
    gov = SimpleNamespace(irs=SimpleNamespace(payroll=payroll))
    sim = SimpleNamespace(
        calculate=lambda name, period: Series(incomes[name], weights),
        tax_benefit_system=SimpleNamespace(parameters=lambda date: SimpleNamespace(gov=gov)),
    )
    context, cap = runner.context_sums(sim, 2030, ["rental_income"], ["employment_income"])
    income = Series(wages + rent, weights)
    series = defaultdict(lambda: Series(np.zeros(len(weights)), weights))
    series.update(
        market_income=income,
        net_income=income,
        net_income_including_health_benefits=income,
        in_poverty=Series(income.values < 15_000, weights),
    )
    return {
        "context": context,
        "metrics": runner.result_sums(series),
        "removed_b": 0,
        "revenue": dict.fromkeys((key for _, key in runner.HEALTH_LEVELS), 0),
    }, cap


person = st.tuples(st.integers(-500, 250_000), st.integers(-500, 50_000), st.integers(1, 10))


@given(st.lists(st.lists(person, min_size=1, max_size=8), min_size=2, max_size=5))
def test_baseline_from_groups(groups):
    whole, cap = _people_sums([person for group in groups for person in group])
    sums = _add([_people_sums(group)[0] for group in groups])
    distribution = defaultdict(float)
    distribution["decile_shares"] = [0] * 10
    distribution["decile_shares_including_health_benefits"] = [0] * 10
    other = {
        "cap": cap,
        "drift": None,
        "distribution": distribution,
        "states": {},
        "metadata": {"tanf_counted_once": {}},
        "medicaid_denominator_by_state": None,
    }
    assert runner.baseline_payload(sums, other) == runner.baseline_payload(whole, other)


def _parts(path, scenario):
    factory, fingerprint = runner.managed_us_run(dataset=path, allow_unmanaged=True)
    args = runner.TARGET_YEAR, runner.CAPITAL_INCOME_VARS
    baseline = runner.baseline_sums(factory(), *args, fingerprint)
    gc.collect()
    denominators = baseline[1]["medicaid_denominator_by_state"]
    shocked = runner.scenario_sums(factory(), scenario, *args, denominators)
    gc.collect()
    return baseline, shocked


def _join(parts, distribution):
    sums, others = zip(*parts)
    states = {key: row for other in others for key, row in other["states"].items()}
    assert len(states) == sum(len(other["states"]) for other in others) == 51
    return _add(sums), {
        **others[0],
        "states": states,
        "drift": max(other["drift"] for other in others),
        "distribution": distribution,
    }


def _compare(actual, expected):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key in expected:
            _compare(actual[key], expected[key])
    elif isinstance(expected, float):
        # A dollar total in the trillions has no digit at 1e-6.
        assert actual == pytest.approx(expected, abs=1e-6, rel=1e-12)
    else:
        assert actual == expected


def test_rapid_in_two_groups(tmp_path):
    pytest.importorskip("policyengine_us")
    from analysis import state_groups
    from analysis.tests import made_up_states

    made = made_up_states.tables()
    path = made_up_states.write(tmp_path / "made_up.h5", made)
    plan = state_groups.cut(path, tmp_path / "groups", 2)
    scenario = runner.build_scenario("Rapid", inequality="proportional")
    whole = runner.run_with_deep_stack(_parts, path, scenario)
    groups = [
        runner.run_with_deep_stack(_parts, group["file"], scenario)
        for group in plan["groups"]
    ]
    # Supply the same pooled distribution to both rows.
    joined = [
        _join(parts, reference[1]["distribution"])
        for parts, reference in zip(zip(*groups), whole)
    ]

    def rows(parts):
        baseline = runner.baseline_payload(*parts[0])
        row = runner.scenario_row(
            scenario, *parts[1], baseline["revenue"], baseline["states"]
        )
        return {"baseline": baseline["row"], "scenario": row}

    _compare(rows(joined), rows(whole))
