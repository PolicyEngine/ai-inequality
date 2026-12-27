"""Check scenario files without the engine."""

import json
from dataclasses import asdict

import pytest

from analysis import compute_ai_scenarios as runner, scenario_list, upload
from analysis.ai_scenarios import AIScenario, CAPITAL_INCOME_VARS

SCENARIO = dict(name="Fast growth", annual_gdp_growth=0.03, target_labor_share=0.5)
ENTRY = dict(key="fast growth", scenario=SCENARIO)
CAPITAL = ["long_term_capital_gains", "taxable_interest_income"]


def read(tmp_path, entries):
    path = tmp_path / "list.json"
    path.write_text(entries if isinstance(entries, str) else json.dumps(entries))
    return scenario_list.load(path)


def test_example(tmp_path):
    data = dict(SCENARIO, inequality="explicit", explicit_lambda=1.1)
    entries = [dict(ENTRY, scenario=data, capital_income_vars=CAPITAL),
               dict(key="other", scenario=data, capital_income_vars=CAPITAL[::-1])]
    assert read(tmp_path, entries) == [
        (key, AIScenario(**data), tuple(CAPITAL)) for key in ("fast growth", "other")
    ]


def test_published_units(tmp_path):
    expected = []
    entries = []
    for i, (key, scenario, scope) in enumerate(runner.scenario_units()):
        if key.startswith(("realization:", "capital_scope:")):
            key = f"extra {i}"
        entries.append(dict(key=key, scenario=asdict(scenario), capital_income_vars=scope))
        expected.append((key, scenario, scope))
    assert read(tmp_path, entries) == expected


def test_limit(tmp_path):
    units = read(tmp_path, [dict(ENTRY, key=f"case {i}") for i in range(59)])
    assert len(units) == 59
    assert all(scope == CAPITAL_INCOME_VARS for _, _, scope in units)
    rows = [{"key": "baseline", "checkpoint_key": runner.baseline_checkpoint_key(
        2030, CAPITAL_INCOME_VARS)}]
    rows.extend({"key": key, "checkpoint_key": runner.scenario_checkpoint_key(key, s, scope)}
                for key, s, scope in units)
    upload.check({"metadata": {"state_groups": {"units": rows}}}, upload.AI_SCENARIOS)


def refused(tmp_path, entries, field):
    with pytest.raises(ValueError) as error:
        read(tmp_path, entries)
    message = str(error.value)
    assert field in message
    # A traceback would print the first error, which can repeat a value.
    assert error.value.__suppress_context__ or error.value.__context__ is None
    for value in ("private", "Fast growth", "fast growth", "0.03", "0.5", "12345", *CAPITAL):
        assert value not in message
    assert message.partition(": ")[2] in {
        "", "expected an object", "missing field", "unknown field", "repeated field",
        "invalid, reserved or repeated", "invalid list", "invalid type or value",
        "invalid scenario", "invalid result", "calculation failed",
    }
    return message


@pytest.mark.parametrize("entries", [
    {}, None, [], "private",
    pytest.param("[" * 100_000, id="nested"),
    [dict(ENTRY, key=f"private {i}") for i in range(60)],
])
def test_file(tmp_path, entries):
    refused(tmp_path, entries, "JSON" if isinstance(entries, str) else "list")


@pytest.mark.parametrize("entry,field", [
    ([], "expected an object"), (dict(ENTRY, private=10), "unknown field"),
    ({"scenario": SCENARIO}, "key"), ({"key": "private"}, "scenario"),
    (dict(ENTRY, scenario=[]), "scenario"),
    (dict(ENTRY, scenario=dict(SCENARIO, private=10)), "scenario: unknown field"),
    *((dict(ENTRY, scenario={k: v for k, v in SCENARIO.items() if k != name}), name)
      for name in SCENARIO),
    *((dict(ENTRY, capital_income_vars=names), "capital_income_vars")
      for names in ([], {}, 10, "private", ["private"], [True], [[]], CAPITAL * 2)),
])
def test_fields(tmp_path, entry, field):
    assert field in refused(tmp_path, [entry], "Entry 1")


@pytest.mark.parametrize("field", ["key", "scenario", "capital_income_vars", "name"])
def test_repeated_json_field(tmp_path, field):
    entry = json.dumps(dict(ENTRY, capital_income_vars=CAPITAL))
    token = f'"{field}":'
    repeated = entry.replace(token, f'{token} "private", {token}')
    refused(tmp_path, f"[{repeated}]", f".{field}: repeated")


@pytest.mark.parametrize("key", ["baseline", "realization:private", "capital_scope:private",
                                 "fast growth"])
def test_reserved_or_repeated_key(tmp_path, key):
    message = refused(tmp_path, [ENTRY, dict(ENTRY, key=key)], "Entry 2.key")
    assert key not in message


@pytest.mark.parametrize("value", [None, 10, "", "x" * 81, " private", "private ",
                                   "private!", "private\n", "a12345b"])
@pytest.mark.parametrize("field", ["key", "scenario.name"])
def test_labels(tmp_path, value, field):
    entry = (dict(ENTRY, key=value) if field == "key" else
             dict(ENTRY, scenario=dict(SCENARIO, name=value)))
    refused(tmp_path, [entry], f"Entry 1.{field}")


@pytest.mark.parametrize("changes,field", [
    *[(dict(annual_gdp_growth=x), "annual_gdp_growth")
      for x in (True, "private", None, 10**400, float("nan"), float("inf"), -float("inf"))],
    (dict(target_labor_share=False), "target_labor_share"),
    (dict(horizon_years=True), "horizon_years"), (dict(horizon_years=1.5), "horizon_years"),
    (dict(horizon_years=0), "horizon_years"), (dict(hold_shares_fixed=1), "hold_shares_fixed"),
    (dict(inequality=[]), "inequality"), (dict(inequality="private"), "inequality"),
    (dict(inequality="explicit"), "explicit_lambda"), (dict(explicit_lambda=1), "explicit_lambda"),
    (dict(inequality="explicit", explicit_lambda=0), "explicit_lambda"),
    (dict(inequality="compressive", annual_gdp_growth=0), "inequality"),
    (dict(realization_rate=10), "realization_rate"), (dict(target_labor_share=10), "target_labor_share"),
    (dict(cbo_growth_factor=0), "gdp_growth"), (dict(annual_gdp_growth=1e100), "gdp_growth"),
    (dict(inequality="compressive", cbo_growth_factor=0), "gdp_growth"),
    (dict(baseline_labor_share=0), "labor_growth"), (dict(target_labor_share=0), "labor_growth"),
    (dict(baseline_labor_share=1), "effective_capital_growth"),
    (dict(target_labor_share=1), "effective_capital_growth"),
    (dict(inequality="expansive", annual_gdp_growth=1, inequality_sensitivity=1e308),
     "inequality_lambda"),
])
def test_settings(tmp_path, changes, field):
    entry = dict(ENTRY, scenario=dict(SCENARIO, **changes))
    refused(tmp_path, [entry], f"Entry 1.scenario.{field}")
