"""Check the national transform and the rules for combining state groups."""

from pathlib import Path

import numpy as np
import pytest

from analysis import ai_scenarios as ai, check_scenario_groups as check
from analysis import national_constants as national, run_scenario_unit as unit


@pytest.mark.parametrize("lam", [0.5, 0.8, 0.999999999, 1.00001, 1.3, 2.0])
def test_national_transform(lam):
    rng = np.random.default_rng(2030)
    for growth in [-0.65, *rng.uniform(-0.65, 0.47, 12), 0.47]:
        y = rng.lognormal(10, 2, 200)
        y[:20] = 0
        weights = rng.integers(0, 15, len(y))
        weights[20:40] = 0
        groups = list(zip(np.split(y, 10), np.split(weights, 10)))
        pair = national.add_up([ai.spread_totals(x, w, lam) for x, w in groups])
        scenario = ai.build_scenario("Rapid", inequality="explicit", explicit_lambda=lam)
        constants = {"study": "ai_scenarios", "year": 2030,
                     "totals": {"spreads": {repr(lam): pair}}}
        norm = unit.normalization(constants, scenario)
        assert np.exp(norm) == pytest.approx(
            np.exp(ai._labor_log_normalization(y, weights, lam)), rel=1e-9, abs=0
        )
        grouped = np.concatenate([ai.rescale_labor_income(x, w, growth, lam, norm)
                                  for x, w in groups])
        whole = ai.rescale_labor_income(y, weights, growth, lam)
        assert np.allclose(grouped, whole, rtol=1e-9, atol=0)


def test_no_weighted_income_or_wrong_lambda():
    scenario = ai.build_scenario("Rapid", inequality="explicit", explicit_lambda=0.8)
    constants = {"study": "ai_scenarios", "year": 2030,
                 "totals": {"spreads": {"0.8": {"base": 0, "change": 0}}}}
    assert unit.normalization(constants, scenario) is None
    assert ai.labor_crossover_income([10], [0], 0.1, 0.8) is None
    assert ai.rescale_labor_income([10], [0], 0.1, 0.8)[0] == 11
    with pytest.raises(ValueError, match="lambda"):
        unit.normalization(constants, ai.build_scenario("Slow", inequality="compressive"))


def test_health_totals_and_maximum():
    def group(n):
        return {
            "metadata": {"run_date": "2030-01-01"}, "health_gaps": {},
            "sums": {"flags": {"medicaid": n * 2}, "removed_b": n},
            "other": {"states": {}, "drift": n / 10,
                      "settings": {"labor_stored_inputs_set": ["a", "b"][:n]}},
        }

    parts = [group(1), group(2)]
    result = unit.combine(parts)
    assert result["sums"] == {"flags": {"medicaid": 6}, "removed_b": 3}
    assert result["other"]["drift"] == 0.2
    assert result["other"]["settings"]["labor_stored_inputs_set"] == ["a"]
    parts[0]["other"]["drift"] = None
    with pytest.raises(ValueError, match="drift"):
        unit.combine(parts)


def test_group_failure_removes_columns(tmp_path, monkeypatch):
    monkeypatch.setattr(unit, "runtime_fingerprint", lambda *args: {})
    plan = {"source": {"sha256": "a" * 64}, "groups": [{"file": "x", "sha256": "b" * 64}]}
    constants = {"study": "ai_scenarios", "year": 2030,
                 "dataset_end_year": 2030, "totals": {"spreads": {}}}

    def fail(task):
        for key in ("sums", "columns"):
            Path(task[key]).touch()
        raise RuntimeError("failed group")

    with pytest.raises(RuntimeError, match="failed group"):
        unit.run_unit(plan, constants, "baseline", tmp_path, run=fail)
    assert not list(tmp_path.iterdir())


def test_field_units_and_income_limit():
    whole = {"metadata": {}, "amount": 1e12, "amount_t": 1.0}
    assert not check.differences(whole, dict(whole, amount=1e12 + 0.5))[0]
    assert check.differences(whole, dict(whole, amount_t=1.00000001))[0]
    assert check.report(whole, whole, 0.01) == 1
