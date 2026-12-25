"""What the 2030 scenarios move, and the lines they report on each model.

The first tests run on small stand-ins. The rest run made-up households through
policyengine-us where it is installed.
"""

import functools
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from analysis import compute_ai_scenarios as runner
from analysis import compute_state_exposure as exposure
from analysis import compute_transfer_detail as detail
from analysis import fiscal, health_tanf
from analysis import income_columns as columns
from analysis import policyengine_runtime as runtime
from analysis import reconcile_budget_lab as bridge
from analysis.ai_scenarios import (
    CAPITAL_INCOME_VARS,
    LABOR_INCOME_VARS,
    PASSTHROUGH_VAR,
    apply_ai_scenario,
    build_scenario,
)
from analysis.labor_inputs import (
    BUSINESS_WAGE_BILLS,
    WAGE_COMPONENTS,
    WAGE_DEFERRALS,
)

RAPID = build_scenario("Rapid", inequality="expansive")
MEDICAID = "calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier"


# --- Stand-ins ---


class Values(np.ndarray):
    """An array with the weights the runner reads."""


def _values(array, weights):
    out = np.asarray(array, dtype=float).view(Values)
    out.weights = weights
    return out


def variable(unit="currency-USD", value_type=float, adds=None):
    return SimpleNamespace(unit=unit, value_type=value_type, adds=adds)


class Sim:
    """Stored inputs, and totals that add them, for two people."""

    def __init__(self, inputs, adds=None):
        adds = adds or {}
        self.inputs = {k: np.asarray(v, dtype=float) for k, v in inputs.items()}
        self.input_variables = list(inputs)
        self.weights = np.array([1.0, 3.0])
        names = {*inputs, *adds, *CAPITAL_INCOME_VARS, *LABOR_INCOME_VARS}
        self.tax_benefit_system = SimpleNamespace(
            variables={name: variable(adds=adds.get(name)) for name in names}
        )

    def calculate(self, name, period=None):
        if name in self.inputs:
            values = self.inputs[name]
        else:
            parts = self.tax_benefit_system.variables[name].adds or ()
            values = sum((self.calculate(p) for p in parts), np.zeros(2))
        return _values(values, self.weights)

    def set_input(self, name, year, values):
        self.inputs[name] = np.asarray(values, dtype=float)

    def get_branch(self, name):
        branch = object.__new__(Sim)
        branch.__dict__.update(self.__dict__, inputs=dict(self.inputs))
        return branch


STORED = {
    "employment_income": [50_000, 0],
    "self_employment_income": [0, 20_000],
    "tip_income": [5_000, 0],
    "fsla_overtime_premium": [1_000, 0],
    "traditional_401k_contributions_desired": [4_000, 0],
    "w2_wages_from_qualified_business": [0, 90_000],
    # A partner with one loss, and one whose losses exceed the gains.
    "partnership_income": [30_000, -40_000],
    "s_corp_income": [-10_000, 5_000],
    "passive_partnership_s_corp_income": [8_000, 0],
    "taxable_public_pension_income": [12_000, 0],
    "taxable_private_pension_income": [6_000, 7_000],
    "partnership_self_employment_net_earnings": [15_000, 0],
    "farm_income": [900, 900],
}
ADDS = {
    PASSTHROUGH_VAR: ["partnership_income", "s_corp_income"],
    "taxable_pension_income": [
        "taxable_public_pension_income",
        "taxable_private_pension_income",
    ],
}
RELATED = WAGE_COMPONENTS + WAGE_DEFERRALS + BUSINESS_WAGE_BILLS


# --- The lists ---


def test_each_column_is_on_one_list():
    lists = (
        columns.MOVED, columns.DERIVED, columns.HELD, columns.NOT_INCOME, columns.NOT_MONEY
    )
    assert sum(map(len, lists)) == len(frozenset().union(*lists))
    assert columns.MOVED == {*CAPITAL_INCOME_VARS, *LABOR_INCOME_VARS}
    for parts in (*columns.CAPITAL_PARTS.values(), *columns.CAPITAL_SUBSETS.values()):
        assert columns.DERIVED.issuperset(parts)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("employment_income", "moved"),
        ("partnership_income", "derived"),
        ("employment_income_before_lsr", "derived"),
        ("partnership_self_employment_net_earnings", "held"),
        ("home_equity", "not income"),
        # The ending is enough for an expense, but not where a word names income.
        ("solar_panel_expense", "not income"),
        ("ordinary_dividend_income_taxes", None),
        ("partnership_guaranteed_payments", None),
    ],
)
def test_the_list_of_a_column(name, expected):
    assert columns.list_of(name) == expected


def test_inputs_only_an_older_engine_leaves_without_a_unit_are_listed():
    # policyengine-us 1.764.6, which engine-tests.yml doesn't install.
    assert "average_home_energy_use_in_state" in columns.NOT_MONEY
    for name in ("oh_section_179_expense_add_back", "oh_other_add_backs", "in_other_add_backs"):
        assert columns.list_of(name) == "not income"


def test_an_unlisted_money_column_stops_the_run():
    columns.check_columns(Sim(STORED, ADDS))
    unlisted = Sim({**STORED, "new_partner_income": [1, 0]}, ADDS)
    with pytest.raises(ValueError, match=r"\['new_partner_income'\]"):
        columns.check_columns(unlisted)
    with pytest.raises(ValueError, match="new_partner_income"):
        apply_ai_scenario(unlisted, "ai", RAPID)
    # A column that isn't money can't be income.
    system = unlisted.tax_benefit_system
    for other in (variable(value_type=int), variable(unit="year"), variable(unit="/1")):
        system.variables["new_partner_income"] = other
        columns.check_columns(unlisted)
    # A number without a unit is money, whatever its name, until a list says otherwise.
    system.variables["new_partner_income"] = variable(unit=None)
    with pytest.raises(ValueError, match="new_partner_income"):
        columns.check_columns(unlisted)
    unnamed = Sim({**STORED, "e02000": [1, 0], "household_weight": [1, 1]}, ADDS)
    unnamed.tax_benefit_system.variables["e02000"] = variable(unit=None)
    unnamed.tax_benefit_system.variables["household_weight"] = variable(unit=None)
    with pytest.raises(ValueError, match=r"\['e02000'\]"):
        columns.check_columns(unnamed)


def test_a_part_the_lists_leave_out_stops_the_run():
    adds = {**ADDS, PASSTHROUGH_VAR: [*ADDS[PASSTHROUGH_VAR], "publicly_traded_income"]}
    with pytest.raises(ValueError, match="adds publicly_traded_income"):
        columns.check_parts(Sim({**STORED, "publicly_traded_income": [1, 1]}, adds))
    # The suffix of a stored labor input doesn't excuse a part of capital income.
    stored = "rental_income_before_lsr"
    with pytest.raises(ValueError, match=f"adds {stored}"):
        columns.check_parts(Sim({**STORED, stored: [1, 1]}, {**ADDS, "rental_income": [stored]}))


# --- The shock ---


def test_what_goes_with_the_income_moves_in_step():
    base = Sim(STORED, ADDS)
    branch, diagnostics = apply_ai_scenario(base, "ai", RAPID)

    def factor(name):
        before, after = np.asarray(base.calculate(name)), np.asarray(branch.calculate(name))
        return np.divide(after, before, out=np.ones(2), where=before != 0)

    wages = factor("employment_income")
    assert wages[0] != 1
    for name in ("tip_income", "fsla_overtime_premium", "traditional_401k_contributions_desired"):
        np.testing.assert_allclose(factor(name), wages, err_msg=name)
    assert factor("w2_wages_from_qualified_business")[1] == pytest.approx(
        1 + RAPID.labor_growth
    )
    for total, parts in (*columns.CAPITAL_PARTS.items(), *columns.CAPITAL_SUBSETS.items()):
        stored = [name for name in parts if name in STORED]
        for name in stored:
            moved = np.asarray(STORED[name]) != 0
            np.testing.assert_allclose(
                factor(name)[moved], factor(total)[moved], err_msg=name
            )
        if total in ADDS:
            np.testing.assert_allclose(
                branch.calculate(total), sum(branch.calculate(p) for p in ADDS[total])
            )
    # A net loss stays as it is, and so do its parts.
    assert factor(PASSTHROUGH_VAR)[0] > 1 and factor(PASSTHROUGH_VAR)[1] == 1
    for name in ("partnership_self_employment_net_earnings", "farm_income"):
        assert (factor(name) == 1).all()
    assert set(diagnostics["related_inputs_set"]) == {
        name for name in STORED if name in columns.DERIVED
    }


def test_a_shock_that_leaves_wages_out_moves_nothing_paid_as_wages():
    stored = {**STORED, "self_employment_income": [20_000, 0]}
    base = Sim(stored, ADDS)
    branch, diagnostics = apply_ai_scenario(
        base, "ai", RAPID, labor_income_vars=("self_employment_income",)
    )
    assert branch.calculate("self_employment_income")[0] != 20_000
    for name in ("employment_income", *(name for name in RELATED if name in stored)):
        np.testing.assert_array_equal(branch.calculate(name), base.calculate(name), name)
    # Capital's parts still move with their totals.
    assert "taxable_public_pension_income" in diagnostics["related_inputs_set"]
    assert not set(diagnostics["related_inputs_set"]) & set(RELATED)


@pytest.mark.parametrize("legacy", [True, False])
def test_the_windfall_study_moves_the_totals_alone(legacy):
    # It also runs on a file with a column the lists don't have.
    base = Sim({**STORED, "new_partner_income": [1, 0]}, ADDS)
    branch, diagnostics = apply_ai_scenario(
        base, "ai", RAPID, legacy_built_labor_only=legacy
    )
    assert diagnostics["related_inputs_set"] == []
    totals = {*CAPITAL_INCOME_VARS, "employment_income", "self_employment_income"}
    for name in base.inputs.keys() - totals:
        assert branch.inputs[name] is base.inputs[name]
    assert branch.inputs[PASSTHROUGH_VAR][0] > base.calculate(PASSTHROUGH_VAR)[0]


# --- The lines ---


def _delta(**amounts):
    keys = [key for _, key in runner.FISCAL_FIELDS + runner.LINE_FIELDS + runner.LOCAL_FIELDS]
    return {**dict.fromkeys(keys, 0.0), **{k: v * 1e9 for k, v in amounts.items()}}


def test_a_row_whose_lines_miss_its_total_is_refused():
    amounts = {
        "total_change": 100 + 4 + 2 - 9 - 5,
        "fed_income_tax_before_refundable_credits_change": 100,
        "dependent_income_tax_change": 4,
        "local_income_tax_before_refundable_credits_change": 2,
        "household_refundable_tax_credits_change": 9,
        "state_refundable_credits_change": 3,
        f"{fiscal.LOCAL_REFUNDABLE_CREDITS}_change": 1,
        "household_benefits_change": 5,
    }
    delta = _delta(**amounts)
    row = runner._line_row(delta, runner._fiscal_row(delta))
    assert row["dependent_income_tax_change_b"] == 4
    assert row["federal_refundable_credits_change_b"] == 5
    assert abs(row["lines_residual_b"]) < 1e-9
    # A tax in the total that no line holds.
    delta = _delta(**{**amounts, "total_change": amounts["total_change"] + 1})
    with pytest.raises(ValueError, match=r"miss the total by \$1\.0000B"):
        runner._line_row(delta, runner._fiscal_row(delta))


def test_the_matched_line_leaves_out_dependents_and_local_credits():
    row = {
        "fed_income_tax_change_b": 100.0,
        "dependent_income_tax_change_b": 7.0,
        "refundable_credits_change_b": 9.0,
        "state_refundable_credits_change_b": 3.0,
        "payroll_change_b": 10.0,
    }
    assert bridge.our_side(row)["iit_net"] == 94
    row["local_refundable_credits_change_b"] = 2.0
    assert bridge.our_side(row)["iit_net"] == 96


def test_the_comparison_prints_dependents_own_tax(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, "argv", ["reconcile"])
    bridge.main()
    before = capsys.readouterr().out
    assert "DEPENDENTS" not in before

    with open(bridge.OURS_PATH) as handle:
        ours = json.load(handle)
    for row in ours["scenarios"]:
        row["dependent_income_tax_change_b"] = 1.25
    path = tmp_path / "ours.json"
    path.write_text(json.dumps(ours))
    monkeypatch.setattr(sys, "argv", ["reconcile", str(path)])
    bridge.main()
    after = capsys.readouterr().out
    assert after.count("+1.2B") + after.count("+1.3B") >= len(ours["scenarios"])
    printed = after.splitlines()
    assert all(line in printed for line in before.splitlines())


# --- States and transfers ---


def test_the_scope_note_follows_the_model():
    assert exposure.scope_note(False) == exposure.SCOPE_NOTE
    note = exposure.scope_note(True)
    assert "New York's and Maryland's figures include" not in note
    assert "San Francisco" not in note
    assert "We leave out city and county income taxes and credits" in note
    assert "Medicaid, CHIP and TANF" in note
    assert note.startswith("Net = ") and note.endswith("through them.")


def _credit_sim(health, credits):
    names = {*health, *credits, "snap", *detail.AGGREGATES}
    adds = {
        "healthcare_benefit_value": list(health),
        "household_refundable_tax_credits": list(credits),
    }
    amounts = {"assigned_aca_ptc": 30.0, health_tanf.PTC_IN_FORCE: 30.0, "eitc": 5.0}
    sim = SimpleNamespace(
        tax_benefit_system=SimpleNamespace(
            variables={n: variable(adds=adds.get(n)) for n in names}
        )
    )

    def calculate(name, year):
        total = sum(amounts[part] for part in adds[name]) if name in adds else None
        return np.array([amounts.get(name, 0.0) if total is None else total])

    sim.calculate = calculate
    return sim


def test_transfers_count_the_premium_tax_credit_once():
    earlier = _credit_sim(["assigned_aca_ptc"], ["eitc"])
    health = detail.health_programs(earlier, 2030)
    assert health == ["assigned_aca_ptc"]
    before = detail.program_totals(earlier, 2030, ["snap"], health)
    assert before["household_refundable_tax_credits"] == 5
    assert health_tanf.PTC_IN_FORCE not in before

    later = _credit_sim(["assigned_aca_ptc"], ["eitc", health_tanf.PTC_IN_FORCE])
    after = detail.program_totals(later, 2030, ["snap"], health)
    assert after["household_refundable_tax_credits"] == 5
    assert after["household_refundable_tax_credits_model"] == 35
    assert after["healthcare_benefit_value"] == after["assigned_aca_ptc"] == 30


# --- --parameter ---


def test_the_command_passes_parameter_overrides(monkeypatch, tmp_path):
    seen = []

    def run(**kwargs):
        seen.append(kwargs)
        raise runner.UnitBudgetExhausted

    monkeypatch.setattr(runner, "run_ai_scenarios", run)
    own = ["--output", str(tmp_path / "o.json"), "--checkpoint", "none", "--no-website"]
    runner.main(own)
    assert seen[-1]["parameter_overrides"] is None
    runner.main([*own, "--parameter", f"{MEDICAID}=1"])
    assert seen[-1]["parameter_overrides"] == {MEDICAID: 1.0}
    for missing in (own[2:], own[:2] + own[4:], own[:4]):
        with pytest.raises(SystemExit):
            runner.main([*missing, "--parameter", f"{MEDICAID}=1"])
    assert len(seen) == 2


def test_an_override_changes_the_fingerprint():
    def digest(*overrides):
        return runtime.runtime_fingerprint("a" * 64, *overrides)["digest"]

    assert digest() == digest(None) == digest({})
    assert len({digest(), digest({MEDICAID: 1}), digest({MEDICAID: 0.5})}) == 3
    assert digest({MEDICAID: 1}) == digest({MEDICAID: 1.0})


def test_a_run_with_its_own_factory_refuses_overrides():
    with pytest.raises(ValueError, match="picks its own data file and parameters"):
        runner.run_ai_scenarios(
            microsim_factory=lambda: pytest.fail("a simulation started"),
            dataset_sha256="a" * 64,
            parameter_overrides={MEDICAID: 1.0},
            checkpoint_path=None,
        )


# --- Against policyengine-us ---

YEAR = 2030


@pytest.fixture
def made_up(monkeypatch, tmp_path):
    """A function that writes people to a file and returns the file and a simulation."""
    for name, module in list(sys.modules.items()):
        if name.split(".")[0].startswith("policyengine") and not getattr(
            module, "__file__", None
        ):
            monkeypatch.delitem(sys.modules, name)
    pytest.importorskip("policyengine_us")
    pytest.importorskip("policyengine.tax_benefit_models.us")
    from analysis.tests import made_up_file

    def simulate(people):
        path = made_up_file.write(tmp_path / "people.h5", people)
        factory, _ = runtime.managed_us_run(dataset=path, allow_unmanaged=True)
        return path, factory()

    return simulate


def _defines(name):
    from policyengine_us.system import system

    return name in system.variables


OWNER = {
    "employment_income_before_lsr": 60_000.0,
    "tip_income": 9_000.0,
    "fsla_overtime_premium": 2_000.0,
    "traditional_401k_contributions_desired": 3_000.0,
    "roth_401k_contributions_desired": 1_000.0,
    "traditional_403b_contributions_desired": 500.0,
    "roth_403b_contributions_desired": 400.0,
    "w2_wages_from_qualified_business": 80_000.0,
    "sstb_w2_wages_from_qualified_business": 10_000.0,
    "partnership_income": 70_000.0,
    "s_corp_income": 20_000.0,
    "taxable_public_pension_income": 15_000.0,
    "taxable_private_pension_income": 25_000.0,
    "long_term_capital_gains_before_response": 5_000.0,
}


def _people():
    """New Jersey, New York City and Texas families, with children who have income."""
    owner = dict(OWNER)
    if _defines("passive_partnership_s_corp_income"):
        owner["passive_partnership_s_corp_income"] = 30_000.0
    worker = {"employment_income_before_lsr": 24_000.0}
    child = {"taxable_interest_income": 40_000.0, "qualified_dividend_income": 5_000.0}
    return [
        (0, 34, 66, owner),
        (1, 36, 35, worker),
        (1, 36, 6, {}),
        (2, 48, 45, {"employment_income_before_lsr": 250_000.0}),
        (2, 48, 15, child),
    ]


def test_the_engines_parts_move_in_step(made_up):
    _, sim = made_up(_people())
    columns.check_parts(sim)
    stored = columns.stored_columns(sim)
    assert {name for name in OWNER if name in stored} == set(OWNER)
    branch, diagnostics = apply_ai_scenario(sim, "ai", RAPID, year=YEAR)

    def factor(name):
        before = float(np.asarray(sim.calculate(name, YEAR))[0])
        assert before > 0, name
        return float(np.asarray(branch.calculate(name, YEAR))[0]) / before

    wages = factor("employment_income")
    assert wages != pytest.approx(1, abs=1e-3)
    for name in (*WAGE_COMPONENTS, *WAGE_DEFERRALS, "employment_income_before_lsr"):
        assert factor(name) == pytest.approx(wages, rel=1e-5), name
    for name in BUSINESS_WAGE_BILLS:
        assert factor(name) == pytest.approx(1 + RAPID.labor_growth, rel=1e-5), name
    checked = set()
    for total, parts in (*columns.CAPITAL_PARTS.items(), *columns.CAPITAL_SUBSETS.items()):
        for name in filter(_defines, parts):
            assert factor(name) == pytest.approx(factor(total), rel=1e-5), name
            checked.add(name)
    assert checked | set(RELATED) >= set(diagnostics["related_inputs_set"])
    # New Jersey taxes partnership income from its parts on 2.x.
    if _defines("nj_partnership_s_corp_income"):
        before, after = (
            float(s.calculate("nj_partnership_s_corp_income", YEAR).sum())
            for s in (sim, branch)
        )
        assert after / before == pytest.approx(factor(PASSTHROUGH_VAR), rel=1e-4)
    held = "partnership_self_employment_net_earnings"
    assert columns.list_of(held) == "held"


def test_every_number_the_engine_gives_no_unit_is_classified(made_up):
    from policyengine_us.system import system

    # The public use file's columns stay off the lists: no file we use stores them.
    unlisted = [
        name
        for name, variable in system.variables.items()
        if variable.value_type is float
        and getattr(variable, "unit", None) is None
        and not (variable.formulas or getattr(variable, "adds", None))
        and name not in columns.NOT_MONEY
        and columns.list_of(name) is None
    ]
    assert [name for name in unlisted if not re.fullmatch(r"[ep]\d{5}", name)] == []


def test_the_engine_stops_on_an_unlisted_column(made_up, capsys):
    name = "ca_state_disability_insurance"
    wages = {"employment_income_before_lsr": 9e4}
    path, sim = made_up([(0, 6, 40, {**wages, name: 1_000.0})])
    with pytest.raises(ValueError, match=name):
        apply_ai_scenario(sim, "ai", RAPID, year=YEAR)
    # The command that lists a file's columns finds it without a simulation.
    assert columns.main([path]) == 1
    assert f"NOT LISTED  {name}" in capsys.readouterr().out
    path, _ = made_up([(0, 6, 40, wages)])
    assert columns.main([path]) == 0
    assert "derived     employment_income_before_lsr" in capsys.readouterr().out


def test_the_engines_lines_add_up(made_up, monkeypatch, tmp_path):
    """The command, end to end, on a file no release certifies."""
    path, sim = made_up(_people())
    one = functools.partial(
        runner.run_ai_scenarios,
        scenarios=[build_scenario("Rapid")],
        realization_sweep=(),
        include_capital_scope_sensitivity=False,
    )
    monkeypatch.setattr(runner, "run_ai_scenarios", one)
    output = tmp_path / "scenarios.json"
    run = [
        "--dataset", path, "--allow-unmanaged", "--no-website", "--checkpoint", "none",
        "--output", str(output),
    ]
    later = runner.reports_local_lines()
    # policyengine-us 1.764.6 has no Medicaid multiplier.
    overrides = {MEDICAID: 1.0} if later else None
    if later:
        run += ["--parameter", f"{MEDICAID}=1"]
    assert runner.main(run) == 0
    result = json.loads(output.read_text())
    metadata = result["metadata"]
    assert metadata["policyengine_bundle"].get("parameter_overrides") == overrides
    assert metadata["dataset_sha256"] == runtime.file_sha256(path)
    assert metadata["shock_revision"] == runner.SHOCK_REVISION

    (row,) = result["scenarios"]
    printed = sum(row[name] for name in runner.TAX_LINES) - sum(
        row.get(name, 0.0) for name in runner.TRANSFER_LINES
    )
    assert printed == pytest.approx(row["total_rev_change_b"], abs=runner.LINES_TOLERANCE_B)
    assert ("local_refundable_credits_change_b" in row) == later
    if later:
        # The child with $45,000 of interest and dividends pays tax alone.
        assert row["dependent_income_tax_change_b"] > 0.1
    else:
        assert row["dependent_income_tax_change_b"] == 0


def test_the_engines_credits_add_up(made_up):
    _, sim = made_up(_people())
    removed = runner.count_tanf_once(sim, YEAR)["programs_removed"]
    later = runner.reports_local_lines()
    if later:
        assert removed == []
    parts = fiscal.revenue_components(sim, YEAR, local_lines=later)
    federal = "income_tax_refundable_credits"
    if _defines(f"{federal}_in_force"):
        federal += "_in_force"
    total = (
        float(sim.calculate(federal, YEAR).sum())
        + parts["state_refundable_credits"]
        + parts.get(fiscal.LOCAL_REFUNDABLE_CREDITS, 0.0)
    )
    assert parts["household_refundable_tax_credits"] == pytest.approx(total, rel=1e-6)
    city = float(sim.calculate("nyc_refundable_credits", YEAR).sum())
    assert city > 0
    if later:
        assert parts[fiscal.LOCAL_REFUNDABLE_CREDITS] == pytest.approx(city)
    exposure._verify_scope_note(sim, YEAR, later)
    with pytest.raises(ValueError, match="scope note is wrong"):
        exposure._verify_scope_note(sim, YEAR, not later)
    health = detail.health_programs(sim, YEAR)
    totals = detail.program_totals(sim, YEAR, ["snap"], health)
    assert None not in totals.values()
    assert totals["household_refundable_tax_credits"] == pytest.approx(
        parts["household_refundable_tax_credits"], rel=1e-6
    )
    assert sum(totals[name] for name in health) == pytest.approx(
        totals["healthcare_benefit_value"], rel=1e-6, abs=1
    )


def test_transfer_detail_can_follow_the_scenarios_in_one_process(made_up, tmp_path):
    """In a new process, so the scenarios' own thread imports the engine first."""
    path, _ = made_up(_people())
    code = f"""
import json, sys
from analysis import compute_ai_scenarios as scenarios, compute_transfer_detail as detail
assert "policyengine_us" not in sys.modules
result = scenarios.run_ai_scenarios(
    scenarios=[scenarios.build_scenario("Rapid", inequality="proportional")],
    realization_sweep=(), include_capital_scope_sensitivity=False, checkpoint_path=None,
    dataset={path!r}, allow_unmanaged=True,
)
floor = getattr(sys.modules["policyengine_us"], "_RECURSION_LIMIT_FLOOR", 0)
assert sys.getrecursionlimit() >= floor
found = detail.run(
    verbose=False, output_path={str(tmp_path / "detail.json")!r}, checkpoint_path="none",
    dataset={path!r}, allow_unmanaged=True,
)
rows = [found["baseline_totals"], *(row["totals"] for row in found["scenarios"].values())]
assert all(value is not None for row in rows for value in row.values())
ours = found["scenarios"]["proportional"]["deltas_b"]["snap"]
assert abs(ours - result["scenarios"][0]["snap_change_b"]) < 1e-6
"""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-3000:]
