"""Check the gains calculation and the four units without an engine."""

from copy import deepcopy
from math import fsum

import numpy as np
import pytest

from analysis import join_units, run_unit, shift_drivers, upload
from analysis import large_gains_check as check
from analysis import national_constants as nc
from analysis import shift_alternatives as alt
from analysis.esi_sensitivity import PARAMETER
from analysis.tests.test_shift_alternatives import People, refuse_options
from analysis.tests.test_state_groups import _unit


def reference(gains, weights):
    rows = list(zip(gains, weights))
    total = fsum(g * w for g, w in rows if g > 0 and w > 0)
    cap = total / 1000

    def amounts(rate):
        result = []
        for g, w in rows:
            if g <= 0 or w <= 0:
                result.append(g)
            else:
                result.append(min(cap / w, g * rate))
        return result

    def short(rate):
        return fsum(g * w for g, w in zip(amounts(rate), weights) if g > 0 and w > 0) < total * (1 - 1e-15)

    low = high = 1
    while short(high):
        low, high = high, high * 2
    while low < (mid := (low + high) / 2) < high:
        low, high = (mid, high) if short(mid) else (low, mid)
    return amounts(high)


@pytest.mark.parametrize("groups", [1, 6])
@pytest.mark.parametrize("case", ["over", "equal", "unchanged", "short"])
def test_definition(groups, case):
    gains = np.full(1200, 2e6)
    weights = np.ones(len(gains))
    if case == "over":
        gains[:6] = [8e7, 1e6, 0, -20, 4e6, 3e6]
        weights[:6] = [1, 0.8, 4, 2, 0, 0.5]
        weights[10:30] = 3
        gains[6:9], weights[6:9] = [9e5, 9e5, 1.5e6], [3, 2, 0.5]
    elif case in ("equal", "short"):
        weights[1000:] = 0
        gains[0] = 4e6
        if case == "short":
            weights[999] = 0
    order = np.random.default_rng(groups).permutation(len(gains))
    chunks = np.array_split(order, groups)
    parts = [(gains[i], weights[i]) for i in chunks]
    settings = alt.spread_settings(parts)
    if case == "short":
        assert settings is None
        return
    assert settings == alt.spread_settings([(gains, weights)])
    if case == "equal":
        assert settings["factor"] == 1.001
    if case == "unchanged":
        assert settings["factor"] == 1
    actual = np.empty_like(gains)
    for indices, part in zip(chunks, parts):
        actual[indices] = alt.spread_values(*part, settings)
    np.testing.assert_allclose(actual, reference(gains, weights), rtol=1e-13)


def test_a_factor_that_rounds_the_last_record_to_the_limit():
    gains = np.array([1.0] * 998 + [1.5, 0.5, 2.0**-60])
    settings = alt.spread_settings([(gains, np.ones(1001))])
    assert settings == {"limit": 1, "factor": 2, "total": 1000}


@pytest.mark.parametrize("levels, options", [
    ("10", []), ("0", []), ("10,0", []), ("0,9", []), ("0,10,20", []),
    ("0,10", ["--intervals"]), ("0,10", ["--keep-groups"]), ("0,10", ["--base-unit", "x"]),
])
def test_options(levels, options):
    refuse_options(alt.SPREAD, levels, options)


@pytest.fixture
def pairs():
    base = _unit([0, 10])
    base["metadata"]["policyengine_bundle"] = {}
    spread = {k: deepcopy(base[k]) for k in upload.SPREAD_UNIT if k in base}
    spread.update(alternative=alt.SPREAD, labor_income_change_b=-1, capital_income_change_b=1)
    spread["levels"] = [{k: row[k] for k in upload.SPREAD_LEVEL} for row in spread["levels"]]
    units = [("ordinary", base), ("spread", spread)]
    for name, unit in list(units):
        raised = deepcopy(unit)
        raised["metadata"]["policyengine_bundle"]["parameter_overrides"] = {PARAMETER: 1.0}
        units.append((name + "_full", raised))
    return units


def test_four_units(pairs):
    expected = check.combine(pairs)
    pairs[1][1]["metadata"]["policyengine_bundle"]["parameter_overrides"] = {PARAMETER: 0.22}
    assert check.combine(reversed(pairs)) == expected
    with pytest.raises(ValueError):
        shift_drivers.combine(pairs[:2])
    with pytest.raises(ValueError):
        upload.check(pairs[1][1], upload.UNIT)


def test_results_by_hand(pairs):
    for i, (_, unit) in enumerate(pairs, 1):
        unit["metadata"]["run_date"] = f"2027-01-0{i}"
        after = unit["levels"][1]
        for part, key in ((after["components"], "state_tax_before_refundable_credits"),
                          (after["states"]["CA"], "household_state_tax_before_refundable_credits")):
            part[key] += i * 1e9
        for part in (after["components"], after["states"]["TX"]):
            part["tanf_charge"] += i * 1e8
        after["payroll_states"]["NY"]["employer_local_payroll_tax"] -= (2 - i % 2) * 1e9
        after["components"]["employer_payroll_tax"] -= (2 - i % 2) * 1e9
    result = check.combine(pairs)
    for i, (key, kind) in enumerate((("0.22", "as_run"), ("0.22", "states"),
                                     ("1.00", "as_run"), ("1.00", "states")), 1):
        expected = dict.fromkeys(upload.STATES, 0) | {"CA": i, "TX": -i / 10, "NY": i % 2 - 2}
        assert result["multipliers"][key][kind] == pytest.approx(expected)
        assert result["metadata"]["run_dates"][key][kind] == f"2027-01-0{i}"


@pytest.mark.parametrize("field", check.OWN_PAYROLL)
def test_payroll_rounding_passes(pairs, field):
    for _, unit in pairs[2:]:
        state = unit["levels"][1]["payroll_states"]["CA"]
        state[field] = np.nextafter(state[field], 2)
    check.combine(pairs)


@pytest.mark.parametrize("fault, field", [
    ("commit", "uncommitted changes"), ("bundle", "policyengine_bundle"), ("sum", "eitc"),
])
def test_a_refusal_names_its_field(pairs, fault, field):
    unit = pairs[-1][1]
    if fault == "commit":
        for part in (unit, unit["constants"]):
            part["metadata"]["code_commit"] += "-dirty"
    elif fault == "bundle":
        unit["metadata"]["policyengine_bundle"]["policyengine_version"] = "1.0.0"
    else:
        unit["levels"][0]["states"]["CA"]["eitc"] += 987_654
    with pytest.raises(ValueError, match=field) as error:
        check.combine(pairs)
    assert "spread_full" in str(error.value) and "987" not in str(error.value)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "unknown", "dirty", "override", "multiplier",
                                   "constants", "record", "levels", "payroll", "state", "extra"])
def test_refusals(pairs, fault):
    unit = pairs[-1][1]
    meta = unit["metadata"]
    overrides = meta["policyengine_bundle"]["parameter_overrides"]
    if fault == "missing":
        pairs.pop()
    elif fault == "duplicate":
        pairs.append(("copy", deepcopy(unit)))
    elif fault == "unknown":
        unit["alternative"] = alt.HIGH
    elif fault == "dirty":
        meta["code_commit"] += "-dirty"
        unit["constants"]["metadata"]["code_commit"] = meta["code_commit"]
    elif fault == "override":
        overrides["gov.other"] = 1
    elif fault == "multiplier":
        overrides[PARAMETER] = 0.5
    elif fault == "constants":
        unit["constants"]["totals"]["capital_income"][alt.GAINS] *= 1.001
    elif fault == "record":
        meta["policyengine_us_version"] = unit["constants"]["metadata"]["policyengine_us_version"] = "2.1.0"
    elif fault == "levels":
        unit["levels"][0]["shift_pct"] = 5
    elif fault == "payroll":
        del unit["levels"][1]["payroll_states"]["CA"]
    elif fault == "state":
        unit["levels"][0]["states"]["CA"]["eitc"] += 1e6
    else:
        unit["levels"][0]["results"] = {}
    with pytest.raises(ValueError):
        check.combine(pairs)


@pytest.mark.parametrize("index", [2, 3])
@pytest.mark.parametrize("field", check.OWN_PAYROLL)
def test_payroll_changes(pairs, index, field):
    states = pairs[index][1]["levels"][1]["payroll_states"]
    states["CA"][field] += 1e6
    states["NY"][field] -= 1e6
    with pytest.raises(ValueError, match="payroll_states"):
        check.combine(pairs)


def test_private_state_error(pairs, capsys):
    pairs[-1][1]["levels"][1]["payroll_states"]["CA"]["employee_state_payroll_tax"] += 81726354e9
    with pytest.raises(ValueError, match="spread_full.*state net") as error:
        check.combine(pairs)
    logs = capsys.readouterr()
    assert "81726354" not in str(error.value) + logs.err + logs.out


def simulation():
    data = {k: np.full(1100, 200.) for k in (*alt.LABOR_VARS, *alt.CAPITAL_INCOME_VARS)}
    data[alt.GAINS] = np.full(1100, 2e6)
    data[alt.GAINS][0] = 81726354
    data[alt.STORED] = data[alt.GAINS].copy()
    sim = People(data, np.ones(1100))
    sim.input_variables = list(data)
    return sim


@pytest.mark.parametrize("field", ["capital_gains", "net_capital_gains"])
def test_shadow_inputs(field):
    sim = simulation()
    sim.input_variables.append(field)
    with pytest.raises(ValueError, match=field):
        alt.collect(sim, alt.SPREAD, None)


@pytest.mark.parametrize("fault, message", [
    ("original", "original shift_totals"), ("limit", "inputs"),
    (alt.STORED, "inputs"), (alt.GAINS, "inputs"),
    ("labor", "income factors"), ("capital", "income factors"),
])
def test_group_faults(monkeypatch, fault, message):
    sim = simulation()
    totals = nc.shift_totals(sim)
    task = {"alternative": alt.SPREAD, "number": 1, "file": "group", "original": totals,
            "national": nc.national_totals(totals),
            "settings": alt.spread_settings([alt.collect(sim, alt.SPREAD, None)])}
    monkeypatch.setattr(run_unit, "check_engine_list", lambda: None)
    monkeypatch.setattr(run_unit, "_simulation", lambda task: simulation())
    monkeypatch.setattr(run_unit, "_alternative_metadata", lambda sim: {})
    monkeypatch.setattr(run_unit, "_alternative_level", lambda *args: {})
    monkeypatch.setattr(run_unit, "totals_by_state", lambda branch: {})
    if fault == "original":
        totals["labor_income"][alt.WAGE] += 81726354
    elif fault == "limit":
        monkeypatch.setattr(alt, "spread_values", lambda gains, *args: gains)
    elif fault in (alt.STORED, alt.GAINS):
        set_input = People.set_input

        def corrupt(self, key, year, values):
            set_input(self, key, year, values)
            if key == fault:
                self.data[key][1] = 0

        monkeypatch.setattr(People, "set_input", corrupt)

    def shift(sim, name, pct, national):
        branch = sim.get_branch(name)
        for key in alt.LABOR_VARS:
            branch.data[key] = sim.data[key] * (1 if fault == "labor" else 1 - pct)
        for key in alt.CAPITAL_INCOME_VARS:
            rate = 0.1 if fault == "capital" else pct * national.labor / national.capital
            branch.data[key] = sim.data[key] * (1 + rate)
        return branch, pct * national.labor

    monkeypatch.setattr(run_unit, "_apply_shift", shift)
    with pytest.raises(run_unit.AlternativeError, match=message):
        run_unit._spread_group(task)


@pytest.mark.parametrize("fault, message", [
    ("constants", "shift_totals"), ("short", "too few records can take the gains"),
    ("first", "first pass"), ("process", "group process"),
    ("baseline", "national long_term"), ("shift", "national long_term"),
])
def test_private_failures(fault, message, monkeypatch, tmp_path, capsys):
    from types import SimpleNamespace

    marker = "81726354"
    sim = simulation()
    if fault == "short":
        sim.weights[900:] = 0
    constants = _unit([0, 10])["constants"]
    constants["totals"] = nc.shift_totals(sim)
    if fault == "constants":
        constants["totals"]["labor_income"][alt.WAGE] += 1
    plan = {"groups": [{"file": "group", "sha256": "a" * 64}], "source": {}}
    monkeypatch.setattr(run_unit.state_groups, "cut", lambda *args: plan)
    monkeypatch.setattr(shift_drivers, "read", lambda path: constants)
    monkeypatch.setattr(run_unit, "_national_metadata", lambda *args: constants["metadata"])
    calls = []

    def simulate(task):
        if fault == "first":
            print(marker)
            raise ValueError(marker)
        return sim

    def process(command, **kwargs):
        import json

        assert marker not in str(command)
        calls.append(kwargs["input"])
        task = json.loads(calls[-1])
        if fault == "process":
            return SimpleNamespace(returncode=1, stderr=marker, stdout=marker)
        changed = [task["settings"]["total"]] * 2
        changed[int(fault == "shift")] += float(marker)
        part = {"metadata": {}, "totals": task["original"], "changed": changed}
        return SimpleNamespace(returncode=0, stdout=json.dumps(part))

    monkeypatch.setattr(run_unit, "_simulation", simulate)
    monkeypatch.setattr(run_unit.subprocess, "run", process)
    work = tmp_path / "work"
    out = tmp_path / "out" / "unit.json"
    with pytest.raises(SystemExit) as error:
        run_unit.main(["--alternative", alt.SPREAD, "--levels", "0,10", "--constants", "x",
                       "--dataset", "x", "--work-dir", str(work), "--output", str(out)])
    assert message in str(error.value)
    logs = capsys.readouterr()
    assert marker not in str(error.value) + logs.out + logs.err
    assert not out.exists() and not list(work.iterdir())
    if fault == "process":
        assert len(calls) == 2 and calls[0] == calls[1]
    elif fault in ("short", "first", "constants"):
        assert not calls


def test_join_refuses_spread(tmp_path, pairs):
    path = tmp_path / "spread.json"
    upload.write(pairs[1][1], path, upload.SPREAD_UNIT)
    with pytest.raises(ValueError):
        join_units.main([str(tmp_path / "sweep.json"), str(path), "--levels", "0,10"])


def test_incomplete_output(pairs, monkeypatch):
    monkeypatch.setattr(check.conclusion_rules, "_state_nets", lambda *args: {})
    with pytest.raises(ValueError, match="missing"):
        check.combine(pairs)


def test_cli_private_error(tmp_path, pairs, capsys):
    paths = []
    for name, unit in pairs:
        path = tmp_path / f"{name}.json"
        fields = upload.SPREAD_UNIT if "alternative" in unit else upload.UNIT
        if name == "ordinary_full":
            unit["levels"][1]["payroll_states"]["CA"]["employee_state_payroll_tax"] += 81726354e9
        upload.write(unit, path, fields)
        paths.append(str(path))
    out = tmp_path / "result.json"
    with pytest.raises(SystemExit):
        check.main([str(out), *paths])
    logs = capsys.readouterr()
    assert "ordinary_full" in logs.err and "81726354" not in logs.err + logs.out
    assert not out.exists()
