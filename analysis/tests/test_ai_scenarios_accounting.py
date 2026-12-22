"""What the scenario runner moves and counts, on a model small enough to check by hand.

The fake model has three one-person households and keeps the parts of
policyengine-us 1.764.6 and policyengine-core that the runner depends on:

- each labor variable has a stored ``*_before_lsr`` input, and TANF reads only
  the stored ones;
- ``household_benefits`` adds ``tanf`` and ``household_state_benefits``, and
  the list ``household_state_benefits`` adds also names Massachusetts's TAFDC;
- ``adds`` lists are looked up on the simulation's tax-benefit system each time
  a variable is calculated, a branch shares that system, and each parameter
  node caches the values it has read at an instant.

The last tests run the same checks on policyengine-us itself where it is
installed.
"""

import copy
import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest

from analysis import ai_scenarios, health_tanf
from analysis import compute_ai_scenarios as runner
from analysis.ai_scenarios import (
    CAPITAL_INCOME_VARS,
    LABOR_INCOME_VARS,
    PASSTHROUGH_CAPITAL_SHARE,
    PASSTHROUGH_VAR,
    TARGET_YEAR,
    WINDFALL_LABOR_INCOME_VARS,
    apply_ai_scenario,
    build_scenario,
    default_scenario_grid,
    modelled_factor_shares,
)

STATES = np.array(["MA", "MA", "CA"])
WEIGHTS = np.array([1e6, 2e6, 3e6])
TAKES_UP_TANF = np.array([1.0, 0.0, 1.0])
INPUTS = {
    "employment_income": np.array([4_000.0, 6_000.0, 50_000.0]),
    "self_employment_income": np.array([0.0, 1_000.0, -500.0]),
    "sstb_self_employment_income": np.array([2_000.0, 0.0, 90_000.0]),
    PASSTHROUGH_VAR: np.array([0.0, 0.0, 80_000.0]),
    "long_term_capital_gains": np.array([0.0, 0.0, 10_000.0]),
    "rental_income": np.array([0.0, 500.0, -3_000.0]),
}


class Series:
    """The part of a MicroSeries the runner's own code reads."""

    def __init__(self, values, weights):
        self.values = np.asarray(values)
        self.weights = weights

    def __array__(self, dtype=None, copy=None):
        return np.array(self.values, dtype=dtype)

    def sum(self):
        return float((self.values * self.weights).sum())


class Node:
    """A parameter node with policyengine-core's caching."""

    def __init__(self, **children):
        self.parent = None
        self.children = children
        self.cache = {}
        for name, child in children.items():
            setattr(self, name, child)
            child.parent = self

    def __call__(self, instant):
        if instant not in self.cache:
            self.cache[instant] = SimpleNamespace(
                **{name: child(instant) for name, child in self.children.items()}
            )
        return self.cache[instant]

    def clear_parent_cache(self):
        self.cache.clear()
        if self.parent is not None:
            self.parent.clear_parent_cache()


class Parameter:
    def __init__(self, dated):
        self.values_list = [
            SimpleNamespace(instant_str=instant, value=list(names))
            for instant, names in sorted(dated.items(), reverse=True)
        ]

    def __call__(self, instant):
        return next(v.value for v in self.values_list if v.instant_str <= instant)


class TanfVariable:
    adds = None


class System:
    def __init__(self, state_benefits, benefits=("snap", "tanf", "household_state_benefits")):
        self.parameters = Node(
            gov=Node(
                household=Node(
                    household_benefits=Parameter({"2022-01-01": benefits}),
                    household_state_benefits=Parameter(state_benefits),
                )
            )
        )
        plain = SimpleNamespace(adds=None)
        self.variables = {
            **dict.fromkeys(INPUTS, plain),
            **{f"{var}_before_lsr": plain for var in LABOR_INCOME_VARS},
            "tanf": TanfVariable(),
            "household_state_benefits": SimpleNamespace(
                adds="gov.household.household_state_benefits"
            ),
            "household_benefits": SimpleNamespace(adds="gov.household.household_benefits"),
        }
        self.modified = 0

    def modify_parameters(self, modifier):
        self.parameters = modifier(self.parameters)
        self.modified += 1

    def clone(self):
        return copy.deepcopy(self)


DUPLICATED = {
    "2023-01-01": ["ma_state_supplement", "ma_tafdc"],
    "2026-01-01": ["ma_state_supplement", "ma_eaedc", "ma_tafdc"],
}
SINGLE = {"2023-01-01": ["ma_state_supplement", "ma_eaedc"]}


class Simulation:
    default_tax_benefit_system_instance = None

    def __init__(self, system, inputs=None):
        self.tax_benefit_system = system
        self.inputs = {} if inputs is None else inputs
        self.calculated = {}
        self.branches = {}
        if inputs is None:
            for name, values in INPUTS.items():
                self.inputs[name] = values
                if name in LABOR_INCOME_VARS:
                    self.inputs[f"{name}_before_lsr"] = values

    def get_branch(self, name):
        branch = type(self)(self.tax_benefit_system, dict(self.inputs))
        self.branches[name] = branch
        return branch

    def set_input(self, name, year, values):
        self.inputs[name] = np.asarray(values, dtype=np.float32)

    def get_holder(self, name):
        known = [2030] if name in self.calculated else []
        return SimpleNamespace(get_known_periods=lambda: known)

    def _added(self, names):
        return sum((self._values(name) for name in names), np.zeros(3))

    def _values(self, name):
        if name in self.inputs:
            return self.inputs[name]
        if name not in self.calculated:
            self.calculated[name] = self._formula(name)
        return self.calculated[name]

    def _formula(self, name):
        stored = self._added(f"{var}_before_lsr" for var in LABOR_INCOME_VARS)
        household = self.tax_benefit_system.parameters("2030-01-01").gov.household
        if name in ("ma_tafdc", "ca_tanf"):
            # Eligibility and amount, with no take-up test.
            return np.where(
                STATES == name[:2].upper(), np.maximum(9_000 - 0.5 * stored, 0), 0
            )
        if name == "tanf":
            return self._added(["ca_tanf", "ma_tafdc"]) * TAKES_UP_TANF
        if name == "household_state_benefits":
            return self._added(household.household_state_benefits)
        if name == "household_benefits":
            return self._added(household.household_benefits)
        if name == "household_market_income":
            return self._added(INPUTS)
        if name == "household_net_income":
            return self._added(["household_market_income", "household_benefits"])
        return np.zeros(3)

    def calculate(self, name, period=None, map_to=None):
        if name == "state_code_str":
            return Series(STATES, WEIGHTS)
        if name == "household_weight":
            return Series(WEIGHTS, WEIGHTS)
        return Series(self._values(name), WEIGHTS)


@pytest.fixture(autouse=True)
def fake_tanf_module(monkeypatch):
    """``health_tanf`` reads the state TANF programs beside the ``tanf`` variable."""
    module = types.ModuleType("fake_tanf_module")
    module.STATE_TANF_VARIABLES = ["ca_tanf", "ma_tafdc"]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(TanfVariable, "__module__", module.__name__)


def _state_lists(system):
    node = system.parameters.gov.household.household_state_benefits
    return [dated.value for dated in node.values_list]


def _run(monkeypatch, state_benefits=DUPLICATED, scenarios=None, **kwargs):
    def metrics(sim, label, year):
        net = sim.calculate("household_net_income", period=year)
        return {"mean_net_income": net.sum() / net.weights.sum()}

    monkeypatch.setattr(runner, "extract_results", metrics)
    monkeypatch.setattr(runner, "_metrics_row", dict)
    monkeypatch.setattr(runner, "social_security_cap_diagnostics", lambda *args: {})
    monkeypatch.setattr(runner, "runtime_fingerprint", lambda: {"digest": "x"})
    return runner.run_ai_scenarios(
        scenarios=scenarios or default_scenario_grid(),
        microsim_factory=lambda: Simulation(System(state_benefits)),
        checkpoint_path=None,
        **kwargs,
    )


def _all_rows(result):
    return result["scenarios"] + [
        row for rows in result["sensitivities"].values() for row in rows
    ]


# --- 1. Specified service self-employment income ----------------------------------


def test_specified_service_income_is_labor_income():
    assert LABOR_INCOME_VARS == (
        "employment_income",
        "self_employment_income",
        "sstb_self_employment_income",
    )


@pytest.mark.parametrize("inequality", ["none", "compressive", "expansive"])
def test_the_shock_moves_specified_service_income_and_its_stored_input(inequality):
    scenario = build_scenario("Rapid", inequality=inequality)
    baseline = Simulation(System(SINGLE))
    branch, diagnostics = apply_ai_scenario(baseline, "ai", scenario)

    assert diagnostics["labor_income_vars"] == list(LABOR_INCOME_VARS)
    assert diagnostics["labor_stored_inputs_set"] == [
        f"{var}_before_lsr" for var in LABOR_INCOME_VARS
    ]
    before = {var: np.maximum(INPUTS[var], 0) for var in LABOR_INCOME_VARS}
    after = {var: np.maximum(branch.inputs[var], 0) for var in LABOR_INCOME_VARS}
    for var in LABOR_INCOME_VARS:
        np.testing.assert_array_equal(branch.inputs[f"{var}_before_lsr"], branch.inputs[var])
    total = {k: sum(v.values()) @ WEIGHTS for k, v in (("before", before), ("after", after))}
    assert diagnostics["baseline_positive_labor"] == pytest.approx(total["before"])
    assert total["after"] / total["before"] - 1 == pytest.approx(
        scenario.labor_growth, abs=1e-6
    )
    # One spread transform on each person's combined labor income, so a
    # person's service income moves by the same factor as their wages.
    service = after["sstb_self_employment_income"][2] / 90_000
    assert service == pytest.approx(after["employment_income"][2] / 50_000, rel=1e-6)
    assert service != pytest.approx(1, abs=1e-4)


@pytest.mark.parametrize("built_only", [True, False])
def test_windfall_keeps_its_own_two_labor_sources(built_only):
    """``compute_windfall_scenarios`` passes ``legacy_built_labor_only`` for every unit."""
    assert WINDFALL_LABOR_INCOME_VARS == ("employment_income", "self_employment_income")
    baseline = Simulation(System(SINGLE))
    scenario = build_scenario("Rapid", inequality="expansive")
    branch, diagnostics = apply_ai_scenario(
        baseline, "ai", scenario, legacy_built_labor_only=built_only
    )
    for name in ("sstb_self_employment_income", "sstb_self_employment_income_before_lsr"):
        np.testing.assert_array_equal(
            branch.inputs[name], INPUTS["sstb_self_employment_income"]
        )
    assert diagnostics["labor_stored_inputs_set"] == (
        [] if built_only else [f"{var}_before_lsr" for var in WINDFALL_LABOR_INCOME_VARS]
    )
    two = sum(np.maximum(INPUTS[var], 0) for var in WINDFALL_LABOR_INCOME_VARS) @ WEIGHTS
    assert diagnostics["baseline_positive_labor"] == pytest.approx(two)


def test_windfall_baseline_context_keeps_its_own_labor_total(monkeypatch):
    monkeypatch.setattr(runner, "social_security_cap_diagnostics", lambda *args: {})
    sim = Simulation(System(SINGLE))
    # As compute_windfall_scenarios calls it.
    context = runner._baseline_context(sim, TARGET_YEAR, CAPITAL_INCOME_VARS)
    expected = modelled_factor_shares(
        sim, labor_income_vars=("employment_income", "self_employment_income")
    )
    assert context["positive_labor_income_t"] * 1e12 == pytest.approx(
        expected["positive_labor_income"]
    )


# --- 2. State TANF counted once ---------------------------------------------------


def test_count_tanf_once_drops_the_program_from_every_dated_list():
    system = System(DUPLICATED)
    sim = Simulation(system)
    # A cached read before the edit must not outlive it.
    assert "ma_tafdc" in system.parameters("2030-01-01").gov.household.household_state_benefits
    assert runner.count_tanf_once(sim, 2030) == {
        "parameter": "gov.household.household_state_benefits",
        "programs_removed": ["ma_tafdc"],
    }
    assert _state_lists(system) == [
        ["ma_state_supplement", "ma_eaedc"],
        ["ma_state_supplement"],
    ]
    tanf = np.array([6_000.0, 0.0, 0.0])
    for simulation in (sim.get_branch("ai"), sim):
        np.testing.assert_array_equal(simulation._values("tanf"), tanf)
        np.testing.assert_array_equal(simulation._values("household_state_benefits"), 0)
        np.testing.assert_array_equal(simulation._values("household_benefits"), tanf)


def test_count_tanf_once_does_nothing_when_no_program_is_listed_twice():
    system = System(SINGLE)
    lists = _state_lists(system)
    record = runner.count_tanf_once(Simulation(system), 2030)
    assert record["programs_removed"] == []
    assert system.modified == 0
    assert _state_lists(system) == lists


def test_count_tanf_once_leaves_the_engines_shared_system_alone(monkeypatch):
    shared = System(DUPLICATED)
    monkeypatch.setattr(Simulation, "default_tax_benefit_system_instance", shared)
    sim = Simulation(shared)
    assert runner.count_tanf_once(sim, 2030)["programs_removed"] == ["ma_tafdc"]
    assert sim.tax_benefit_system is not shared
    assert sim._values("household_state_benefits").sum() == 0
    assert all("ma_tafdc" in names for names in _state_lists(shared))
    # So a second simulation in the process starts from the duplicate too.
    assert runner.count_tanf_once(Simulation(shared), 2030)["programs_removed"] == ["ma_tafdc"]


def test_count_tanf_once_refuses_what_it_would_get_wrong():
    late = Simulation(System(DUPLICATED))
    late.calculate("household_benefits")
    with pytest.raises(ValueError, match="already calculated"):
        runner.count_tanf_once(late, 2030)

    branched = Simulation(System(DUPLICATED))
    branched.get_branch("ai")
    with pytest.raises(ValueError, match="before making a branch"):
        runner.count_tanf_once(branched, 2030)

    # Without tanf in household_benefits, the state list holds the only copy.
    only_copy = Simulation(System(DUPLICATED, benefits=("household_state_benefits",)))
    with pytest.raises(ValueError, match="would not count them once"):
        runner.count_tanf_once(only_copy, 2030)


def test_the_run_counts_tafdc_once_everywhere(monkeypatch):
    """Benefits are TANF alone here, so every total can be read off ``tanf``."""
    duplicated = _run(monkeypatch)
    baseline_tanf = 6_000 * 1e6
    baseline = Simulation(System(SINGLE))
    market = baseline.calculate("household_market_income").sum()
    assert duplicated["baseline"]["mean_net_income"] == pytest.approx(
        (market + baseline_tanf) / WEIGHTS.sum()
    )
    moved = 0
    for row in _all_rows(duplicated):
        tanf = row["tanf_change_b"]
        moved += abs(tanf) > 1e-6
        assert row["benefits_change_b"] == pytest.approx(tanf, abs=1e-12)
        assert row["total_rev_change_b"] == pytest.approx(-tanf, abs=1e-12)
        assert row["state_benefits_change_b"] == 0
        assert row["state_deltas"]["MA"]["state_benefits_change_b"] == 0
        assert row["state_deltas"]["MA"]["state_net_change_b"] == 0
        assert row["identity_residual_b"] == pytest.approx(0, abs=1e-9)
        assert row["net_income_change_b"] - row["market_income_change_b"] == (
            pytest.approx(tanf, abs=1e-9)
        )
    assert moved

    # The same totals as a model that never listed the program twice.
    single = _run(monkeypatch, SINGLE)
    for row, other in zip(_all_rows(duplicated), _all_rows(single), strict=True):
        assert {k: v for k, v in row.items() if k != "tanf_counted_once"} == {
            k: v for k, v in other.items() if k != "tanf_counted_once"
        }


def test_the_run_records_what_it_removed(monkeypatch):
    scenarios = [build_scenario("Rapid")]
    small = {"realization_sweep": (), "include_capital_scope_sensitivity": False}
    result = _run(monkeypatch, scenarios=scenarios, **small)
    record = result["metadata"]["tanf_counted_once"]
    assert record["parameter"] == "gov.household.household_state_benefits"
    assert record["programs_removed"] == ["ma_tafdc"]
    # $6,000 for a million families that take TANF up, and $5,500 for the two
    # million that don't: the second copy had no take-up test.
    assert record["amount_removed_b"] == pytest.approx(6 + 11)
    assert result["metadata"]["labor_income_vars"] == list(LABOR_INCOME_VARS)
    assert result["scenarios"][0]["tanf_counted_once"]["programs_removed"] == ["ma_tafdc"]

    result = _run(monkeypatch, SINGLE, scenarios=scenarios, **small)
    assert result["metadata"]["tanf_counted_once"] == {
        "parameter": "gov.household.household_state_benefits",
        "programs_removed": [],
        "amount_removed_b": 0,
    }


# --- 3. Labor and capital totals of a scenario ------------------------------------


def test_exported_factor_totals_grow_at_the_scenarios_rates(monkeypatch):
    """Both factors, over the scenario grid, the realization sweep and both scopes."""
    result = _run(monkeypatch)
    everything = modelled_factor_shares(Simulation(System(SINGLE)))
    narrow = modelled_factor_shares(
        Simulation(System(SINGLE)),
        capital_income_vars=ai_scenarios.CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    )
    context = result["baseline"]["context"]
    for factor in ("labor", "capital"):
        assert context[f"positive_{factor}_income_t"] * 1e12 == pytest.approx(
            everything[f"positive_{factor}_income"]
        )
    rows = _all_rows(result)
    assert len(rows) == 20
    for row in rows:
        excluded = "taxable_pension_income" not in row["diagnostics"]["capital_income_vars"]
        base = narrow if excluded else everything
        shares, scenario = row["factor_shares"], row["scenario"]
        capital, labor = shares["positive_capital_income"], shares["positive_labor_income"]
        assert capital / base["positive_capital_income"] - 1 == pytest.approx(
            scenario["effective_capital_growth"], abs=1e-6
        ), scenario["label"]
        assert labor / base["positive_labor_income"] - 1 == pytest.approx(
            scenario["labor_growth"], abs=1e-6
        ), scenario["label"]
        assert shares["modelled_capital_share"] == pytest.approx(capital / (capital + labor))
        assert row["diagnostics"]["shocked_positive_capital"] == pytest.approx(
            capital, rel=1e-6
        )


def test_the_baseline_split_keeps_the_fixed_passthrough_share():
    shares = modelled_factor_shares(Simulation(System(SINGLE)))
    passthrough = 80_000 * 3e6
    gains_and_rent = 10_000 * 3e6 + 500 * 2e6
    assert shares["positive_capital_income"] == pytest.approx(
        gains_and_rent + PASSTHROUGH_CAPITAL_SHARE * passthrough
    )
    labor = sum(np.maximum(INPUTS[var], 0) for var in LABOR_INCOME_VARS) @ WEIGHTS
    assert shares["positive_labor_income"] == pytest.approx(
        labor + (1 - PASSTHROUGH_CAPITAL_SHARE) * passthrough
    )


def test_parts_from_another_branch_are_refused():
    baseline = Simulation(System(SINGLE))
    rapid, _ = apply_ai_scenario(baseline, "rapid", build_scenario("Rapid"))
    _, slow = apply_ai_scenario(baseline, "slow", build_scenario("Slow"))
    with pytest.raises(ValueError, match="passthrough parts add up"):
        modelled_factor_shares(rapid, passthrough_parts=slow["passthrough_parts"])


# --- Checkpoints ------------------------------------------------------------------


@pytest.mark.parametrize("revision", [0, 1])
def test_units_from_before_these_changes_are_not_resumed(monkeypatch, revision):
    scenario = build_scenario("Rapid")

    def keys():
        return (
            runner.baseline_checkpoint_key(2030, CAPITAL_INCOME_VARS),
            runner.scenario_checkpoint_key("u", scenario, CAPITAL_INCOME_VARS),
        )

    current = keys()
    monkeypatch.setattr(runner, "SHOCK_REVISION", revision)
    assert not set(current) & set(keys())


# --- Against policyengine-us ------------------------------------------------------


@pytest.fixture
def engine_simulation():
    pytest.importorskip("policyengine_us")
    from policyengine_us import Microsimulation

    from analysis.tests.test_health_tanf import PEOPLE, _people_dataset

    return lambda: Microsimulation(dataset=_people_dataset(PEOPLE))


def _household(sim, variable):
    return np.asarray(sim.calculate(variable, map_to="household", period=2026), dtype=float)


def test_the_engine_counts_tanf_once(engine_simulation):
    before, sim = engine_simulation(), engine_simulation()
    listed = health_tanf.adds(before, "household_state_benefits", 2026)
    programs = health_tanf.tanf_programs_in_state_benefits(
        health_tanf.state_tanf_variables(before), listed
    )
    assert runner.count_tanf_once(sim, 2026)["programs_removed"] == programs
    second_copy = sum((_household(before, p) for p in programs), np.zeros(6))
    if programs:
        assert second_copy.any()
    for simulation in (sim.get_branch("ai"), sim):
        for name in ("household_state_benefits", "household_benefits", "household_net_income"):
            np.testing.assert_allclose(
                _household(simulation, name), _household(before, name) - second_copy, atol=0.1
            )
        # SPM resources never held the second copy.
        for name in ("tanf", "spm_unit_benefits"):
            np.testing.assert_allclose(_household(simulation, name), _household(before, name))
    # The package's shared system still has its own list.
    fresh = engine_simulation()
    assert health_tanf.adds(fresh, "household_state_benefits", 2026) == listed


def test_the_engine_stores_specified_service_income(engine_simulation):
    sim = engine_simulation()
    _, diagnostics = apply_ai_scenario(sim, "ai", build_scenario("Rapid"), year=2026)
    assert diagnostics["labor_stored_inputs_set"] == [
        f"{var}_before_lsr" for var in LABOR_INCOME_VARS
    ]
