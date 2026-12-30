"""Check the national transform and the rules for combining state groups."""

import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from analysis import ai_scenarios as ai, check_scenario_groups as check
from analysis import national_constants as national, run_scenario_unit as unit
from analysis import compute_state_exposure as exposure, join_scenario_units as joining, upload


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


def _part():
    return {
        "metadata": {"run_date": "2030-01-01"},
        "health_gaps": {"health": {"residual": 0.6e6, "scale": 1e9}},
        "sums": {"removed_b": 1},
        "other": {"states": {}, "drift": 0.0, "cap": 1, "local_lines": True,
                  "settings": {"labor_stored_inputs_set": [], "labor_crossover_income": 5.0}},
    }


def test_small_health_gaps_add_up():
    with pytest.raises(AssertionError, match="health"):
        unit.combine([_part(), _part()])


@pytest.mark.parametrize("name, value, path", [
    ("cap", 2, "cap"), ("local_lines", False, "local_lines"),
    ("settings", {"labor_stored_inputs_set": [], "labor_crossover_income": 6.0},
     "settings.labor_crossover_income"),
])
def test_groups_with_other_settings_fail(name, value, path):
    parts = [_part(), _part()]
    for part in parts:
        part["health_gaps"] = {}
    unit.combine(deepcopy(parts))
    parts[1]["other"][name] = value
    with pytest.raises(ValueError, match=f"settings differ in {path}$"):
        unit.combine(parts)


@pytest.mark.parametrize("factor", ["labor", "capital"])
def test_a_factor_that_misses_its_growth_fails(factor):
    scenario = ai.build_scenario("Slow")
    shock = {"labor_power_change": 0.0, "baseline_positive_labor": 1e12,
             "baseline_positive_capital": 1e12,
             "shocked_positive_labor": 1e12 * (1 + scenario.labor_growth),
             "shocked_positive_capital": 1e12 * (1 + scenario.effective_capital_growth)}
    unit.check_shock(shock, scenario, None)
    shock[f"shocked_positive_{factor}"] += 2e3
    with pytest.raises(ValueError, match=factor):
        unit.check_shock(shock, scenario, None)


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
    assert not check.differences(whole, dict(whole, amount=1e12 + 50))[0]
    assert check.differences(whole, dict(whole, amount=1e12 + 200))[0]
    assert check.differences(whole, dict(whole, amount_t=1.00000001))[0]
    assert check.report(whole, whole, 0.01) == 1


def test_a_failing_household_gap_prints_no_income(capsys):
    def incomes(*values):
        return {"household_id": np.array([1, 2]),
                **dict.fromkeys(check.INCOMES, np.array(values, dtype=np.float32))}

    gap = check.household_gap(incomes(0, 54_321), incomes(54_321, 0))
    assert check.report({"metadata": {}}, {"metadata": {}}, gap) == 1
    printed = capsys.readouterr().out
    assert "a household's income: no match" in printed
    assert not {"54321", "54,321"} & set(printed.replace(".", " ").split())


def test_household_gap_allows_rounding_only():
    def incomes(*values):
        return {"household_id": np.array([1, 2]),
                **dict.fromkeys(check.INCOMES, np.array(values, dtype=np.float32))}

    whole = incomes(20_000, 5_000_000)
    assert check.household_gap(whole, incomes(20_000, 5_000_000.5)) == 0
    assert check.household_gap(whole, incomes(20_000.05, 5_000_000)) > 0.01
    assert check.household_gap(whole, incomes(20_000, 5_000_010)) > 0.01


def _no_engine(*args, **kwargs):
    raise AssertionError("consulted the local engine")


@pytest.fixture
def reports(monkeypatch):
    monkeypatch.setattr(exposure.branch_arrays, "metadata", _no_engine)
    monkeypatch.setattr(exposure, "reports_local_lines", _no_engine)
    monkeypatch.setattr(exposure, "managed_us_run", _no_engine)
    digest = "a" * 64
    fingerprint = {"digest": "a" * 16, "dataset_sha256": digest}
    metadata = {
        "run_date": "2030-01-02", "runtime_fingerprint": fingerprint,
        "branch_arrays": {}, "dataset_sha256": digest, "year": 2030,
        "policyengine_bundle": {"model_version": "2.247.2", "policyengine_version": "6.31.4",
                                "runtime_dataset_uri": "whole.h5"},
        "code_commit": "b" * 40,
    }
    base = {
        "key": "baseline", "checkpoint_key": "base", "year": 2030, "dataset_end_year": 2030,
        "metadata": metadata, "sums": {"program_totals": {"snap": 1.0}},
        "other": {"states": {}, "local_lines": True, "benefit_programs": ["snap"],
                  "health_programs": ["chip"]},
    }
    groups = {"units": [{"key": "baseline", "checkpoint_key": "base"}],
              "code_commit": metadata["code_commit"], "dataset_end_year": 2030}
    scenarios = {
        "year": 2030, "scenarios": [],
        "metadata": {**deepcopy(metadata), "shock_revision": exposure.SHOCK_REVISION,
                     "state_groups": groups},
    }
    return base, scenarios


def test_transfer_metadata_without_engine(reports):
    base, scenarios = reports
    rapid = [dict(base, key=f"grid:Rapid / {v}") for v in reversed(joining.transfers.VARIANTS)]
    rapid[0]["metadata"] = dict(base["metadata"], run_date="2030-01-01")
    result = joining.transfer_file([base, *rapid], scenarios)
    upload.check(result, upload.AI_TRANSFERS)
    assert list(result["scenarios"]) == joining.transfers.VARIANTS
    assert result["metadata"]["dataset_uri"] == "whole.h5"
    assert result["metadata"]["run_date"] == "2030-01-01"
    with pytest.raises(ValueError, match="Rapid"):
        joining.transfer_file([base], scenarios)
    with pytest.raises(ValueError, match="no unit"):
        joining.interval_file([base], scenarios)


@pytest.mark.parametrize("fault, message", [
    (None, None), ("dataset_sha256", "dataset_sha256"), ("parameter", "runtime"),
    ("engine", "runtime"), ("shock_revision", "shock_revision"), ("year", "year"),
    ("checkpoint_key", "checkpoint_key"), ("code_commit", "code_commit"),
    ("dataset_end_year", "dataset_end_year"),
])
def test_baseline_matches_scenarios(reports, tmp_path, monkeypatch, fault, message):
    base, scenarios = reports
    monkeypatch.setattr(joining, "check_baseline", lambda unit, committed: None)
    meta = scenarios["metadata"]
    if fault == "parameter":
        base["metadata"]["runtime_fingerprint"] = unit.runtime_fingerprint(
            meta["dataset_sha256"], {"gov.example": 2}
        )
    elif fault == "engine":
        meta["runtime_fingerprint"]["digest"] = "b" * 16
    elif fault == "dataset_sha256":
        base["metadata"][fault] = "b" * 64
    elif fault == "checkpoint_key":
        meta["state_groups"]["units"][0][fault] = "other"
    elif fault in ("code_commit", "dataset_end_year"):
        del meta["state_groups"][fault]
    elif fault:
        meta[fault] += 1
    path = tmp_path / "base.json"
    source = tmp_path / "scenarios.json"
    path.write_text(json.dumps(base))
    source.write_text(json.dumps(scenarios))

    def build():
        return exposure.build(scenarios_path=source, baseline_unit=path, verbose=False,
                              output_path=tmp_path / "states.json", website_output_path="none")

    if message:
        with pytest.raises(ValueError, match=message):
            build()
    else:
        assert build()["scope_note"] == exposure.scope_note(True)


def test_join_filters_in_file_order(tmp_path, monkeypatch):
    source = tmp_path / "cases.json"
    scenario = dict(name="Example", annual_gdp_growth=0.03, target_labor_share=0.5)
    source.write_text(json.dumps([dict(key=k, scenario=scenario) for k in ("c", "b", "a")]))
    saved = tmp_path / "unit.json"
    saved.write_text("{}")
    selected = []

    def collect(saved, units):
        selected.extend(key for key, _, _ in units)
        return {}

    monkeypatch.setattr(joining, "join", collect)
    joining.main([str(tmp_path / "out.json"), str(saved), "--scenarios", str(source),
                  "--units", "baseline,a,c"])
    assert selected == ["c", "a"]


def test_file_options_before_data(tmp_path, capsys):
    source = tmp_path / "cases.json"
    source.write_text(json.dumps([dict(key="private", scenario=dict(
        name="Example", annual_gdp_growth=0.03, target_labor_share=0.5))]))
    custom = ["--scenarios", str(source)]
    options = ["--dataset", "missing.h5", "--work-dir", str(tmp_path / "work"),
               "--output", "result.json"]
    run = [*options, "--constants", "missing.json", "--unit"]
    for main, args, expected in (
        (national.main, options + custom, "--study ai_scenarios"),
        (unit.main, run + ["unknown"], "grid:Rapid / proportional"),
        (unit.main, run + ["unknown", *custom], "2 units"),
        (unit.main, run + ["baseline", "--intervals", *custom], "baseline"),
        (joining.main, ["ai_scenarios.json", "missing", *custom], "published"),
        (joining.main, ["out", "missing", *custom, "--intervals-output", "ai_scenarios.json"],
         "published"),
        (joining.main, ["ai_scenarios.json", "missing", "--units", "baseline"], "every unit"),
        (joining.main, ["out", "missing", *custom, "--transfer-output", "extra"], "transfer"),
        (joining.main, ["out", "missing", *custom, "--units", "baseline,unknown"], "known"),
    ):
        with pytest.raises(SystemExit) as error:
            main(args)
        assert error.value.code == 2
        message = capsys.readouterr().err
        assert expected in message and "private" not in message
    source.write_text(json.dumps([dict(key="wide", scenario=dict(
        name="Example", annual_gdp_growth=0.03, target_labor_share=0.5,
        inequality="explicit", explicit_lambda=1.1))]))
    constants = tmp_path / "constants.json"
    constants.write_text(json.dumps({"study": "ai_scenarios", "year": 2030,
                                     "dataset_end_year": 2030, "totals": {"spreads": {}}}))
    with pytest.raises(ValueError, match="this lambda"):
        unit.main([*options, *custom, "--constants", str(constants), "--unit", "wide"])
    with pytest.raises(SystemExit):
        unit.main(["--help"])
    assert "grid:Rapid / proportional" in " ".join(capsys.readouterr().out.split())


def test_baseline_key_and_options(reports, tmp_path):
    base, scenarios = reports
    with pytest.raises(ValueError, match="baseline key"):
        joining.check_baseline(dict(base, key="grid:Rapid / expansive"))
    source = tmp_path / "scenarios.json"
    source.write_text(json.dumps(scenarios))
    for options in ({"dataset": "x"}, {"allow_unmanaged": True}, {"cache_path": ""}):
        with pytest.raises(ValueError, match="--baseline-unit"):
            exposure.build(scenarios_path=source, baseline_unit="unused", **options)


def test_intervals_refuse_no_pair_before_simulation(tmp_path):
    constants = {"study": "ai_scenarios", "year": 2030}
    for key, message in (("baseline", "baseline"), ("grid:Rapid / proportional", "survey")):
        with pytest.raises(ValueError, match=message):
            unit.run_unit({"survey_households": None}, constants, key, tmp_path,
                          intervals=True, run=_no_engine)


def test_program_limits():
    upload.check({f"program_{i}": 1 for i in range(120)}, upload.PROGRAM_TOTALS)
    with pytest.raises(ValueError, match="120"):
        upload.check({f"program_{i}": 1 for i in range(121)}, upload.PROGRAM_TOTALS)
    with pytest.raises(ValueError, match="program name"):
        upload.check({"SNAP": 1}, upload.PROGRAM_TOTALS)
    with pytest.raises(ValueError, match="60"):
        upload.check(["snap"] * 61, upload.PROGRAM_LISTS["benefit_programs"])


@pytest.mark.parametrize("field", ["baseline_poverty_percent", "change_points"])
def test_interval_refusal_names_only_the_measure(field):
    interval = {
        "poverty": {"baseline_poverty_percent": 10, "change_points": 1},
        "revenue": {"total_rev_change_with_health_b": 2},
        "states": {},
    }
    row = {"spm_poverty_rate": 0.11, "total_rev_change_with_health_b": 2, "state_deltas": {}}
    baseline = {"spm_poverty_rate": 0.1}
    joining.check_interval(interval, baseline, row)
    interval["poverty"][field] = 12.345
    with pytest.raises(ValueError, match="poverty") as error:
        joining.check_interval(interval, baseline, row)
    assert "12.345" not in str(error.value)


def test_missing_report_leaves_no_output(tmp_path, monkeypatch, reports):
    base, scenarios = reports
    source, output = tmp_path / "unit.json", tmp_path / "part.json"
    source.write_text(json.dumps(base))
    monkeypatch.setattr(joining, "join", lambda *args: scenarios)
    for option in ("--transfer-output", "--intervals-output"):
        with pytest.raises(ValueError, match="Rapid|interval"):
            joining.main([str(output), str(source), option, str(tmp_path / "extra.json")])
        assert not output.exists()


def test_a_refused_unit_names_its_file_and_no_amount(tmp_path):
    path = tmp_path / "rapid.json"
    path.write_text(json.dumps({"year": "12345.678"}))
    with pytest.raises(ValueError, match="rapid.json") as error:
        joining.main([str(tmp_path / "ai_scenarios.json"), str(path)])
    assert "12345" not in str(error.value)


def test_a_scenario_s_interval_needs_no_payroll_block():
    codes = sorted(upload.STATES)
    columns = {name: np.ones(len(codes)) for name in unit.shared.INTERVAL_COLUMNS}
    columns |= {"survey_household": np.arange(len(codes)), "state": codes}
    interval = unit.interval_summary(columns)
    upload.check(interval, upload.AI_INTERVAL)
    assert upload.missing(interval, upload.AI_INTERVAL, "interval") == []
