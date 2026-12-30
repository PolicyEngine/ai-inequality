"""What the scenario runner moves and counts, on a model small enough to check by hand.

The fake model has three one-person households and keeps the parts of
policyengine-us 1.764.6 and policyengine-core that the runner depends on:

- each labor variable has a stored ``*_before_lsr`` input, and TANF reads only
  the stored ones;
- ``household_benefits`` adds ``tanf`` and ``household_state_benefits``, and
  the list ``household_state_benefits`` adds also names Massachusetts's TAFDC;
- ``adds`` lists are looked up on the simulation's tax-benefit system each time
  a variable is calculated, a branch shares that system, and each parameter
  node caches the values it has read at an instant;
- a branch copies its parent's inputs and everything its parent has calculated;
- Medicaid enrolls people by their stored earnings and spreads each state's
  fixed spending over the enrollees in the same simulation. With
  ``LATER_MODEL``, it prices them from the root simulation instead, as
  policyengine-us does from 2.180.1.

The last tests run the same checks on policyengine-us itself where it is
installed.
"""

import copy
import inspect
import json
import sys
import threading
import types
from types import SimpleNamespace

import numpy as np
import pytest

from analysis import ai_scenarios, fiscal, health_tanf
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
#: Medicaid covers stored earnings up to the limit. The first household earns
#: $6,000 and enrolls in the baseline; the second earns $7,000 and enrolls once
#: a scenario cuts that below the limit; California's household never does.
MEDICAID_LIMIT = 6_950.0
MEDICAID_COST_INDEX = np.array([1.0, 2.0, 1.0])
MEDICAID_SPENDING = np.where(STATES == "MA", 12e9, 90e9)
#: So the baseline's Massachusetts denominator is 1 x 1e6, and an enrollee costs
#: $12,000 times their index at the baseline's price.
BASELINE_PRICE = np.array([12_000.0, 24_000.0, 0.0])
FEDERAL_MEDICAID_SHARE = 0.75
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


class Constant:
    def __init__(self, value):
        self.value = value

    def __call__(self, instant):
        return self.value


class TanfVariable:
    adds = None


HEALTH_PROGRAMS = [*health_tanf.FMAP_SPLIT_HEALTH, *health_tanf.FEDERAL_HEALTH]


class System:
    def __init__(
        self,
        state_benefits,
        benefits=("snap", "tanf", "household_state_benefits"),
        later_model=False,
    ):
        self.parameters = Node(
            gov=Node(
                household=Node(
                    household_benefits=Parameter({"2022-01-01": benefits}),
                    household_state_benefits=Parameter(state_benefits),
                    household_health_benefits=Constant(
                        ["medicaid", "msp_cost", "chip", "premium_tax_credit"]
                    ),
                    federal_benefit_cost=Constant(list(health_tanf.FEDERAL_SHARE_COSTS)),
                    state_benefit_cost=Constant(list(health_tanf.STATE_SHARE_COSTS)),
                ),
                irs=Node(credits=Node(refundable=Constant(["eitc"]))),
                simulation=Node(include_health_benefits_in_net_income=Constant(False)),
                hhs=Node(
                    medicaid=Node(
                        eligibility=Node(
                            eligible_immigration_statuses=Constant([]),
                            bar_exempt_immigration_statuses=Constant([]),
                            five_year_bar_years=Constant(5),
                            undocumented_immigrant=Constant(SimpleNamespace(CA=1, MA=0)),
                        )
                    ),
                    chip=Node(
                        fcep=Node(income_limit=Constant(SimpleNamespace(CA=3.0, MA=2.0)))
                    ),
                ),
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
            "household_refundable_tax_credits": SimpleNamespace(adds=["eitc"]),
            "healthcare_benefit_value": SimpleNamespace(adds=HEALTH_PROGRAMS),
        }
        if later_model:
            self.variables[health_tanf.MEDICAID_RELATIVE_INDEX] = plain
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
        self.root = self
        if inputs is None:
            for name, values in INPUTS.items():
                self.inputs[name] = values
                if name in LABOR_INCOME_VARS:
                    self.inputs[f"{name}_before_lsr"] = values

    def get_branch(self, name):
        branch = type(self)(self.tax_benefit_system, dict(self.inputs))
        branch.calculated = dict(self.calculated)
        branch.root = self.root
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
        if name == "medicaid_enrolled":
            return (stored <= MEDICAID_LIMIT).astype(float)
        if name == health_tanf.MEDICAID_DENOMINATOR:
            enrolled = WEIGHTS * MEDICAID_COST_INDEX * self._values("medicaid_enrolled")
            return np.array([enrolled[STATES == state].sum() for state in STATES])
        if name == "medicaid_cost_if_enrolled":
            later = health_tanf.MEDICAID_RELATIVE_INDEX in self.tax_benefit_system.variables
            priced_from = self.root if later else self
            total = priced_from._values(health_tanf.MEDICAID_DENOMINATOR)
            return np.divide(
                MEDICAID_SPENDING * MEDICAID_COST_INDEX, total, out=np.zeros(3), where=total > 0
            )
        if name == "medicaid_cost":
            return self._values("medicaid_cost_if_enrolled") * self._values("medicaid_enrolled")
        if name in ("medicaid_federal_cost", "medicaid_state_cost"):
            federal = name == "medicaid_federal_cost"
            share = FEDERAL_MEDICAID_SHARE if federal else 1 - FEDERAL_MEDICAID_SHARE
            return self._values("medicaid_cost") * share
        if name == "assigned_aca_ptc":
            return np.where(STATES == "CA", np.maximum(30_000 - 0.1 * stored, 0), 0)
        if name in ("federal_benefit_cost", "state_benefit_cost"):
            return self._added(getattr(household, name))
        if name == "healthcare_benefit_value":
            return self._added(HEALTH_PROGRAMS)
        return np.zeros(3)

    def map_result(self, values, source, target):
        return np.asarray(values)

    def calculate(self, name, period=None, map_to=None, decode_enums=False):
        if name == "state_code_str":
            return Series(STATES, WEIGHTS)
        if name == "immigration_status":
            return Series(np.array(["CITIZEN"] * 3), WEIGHTS)
        if name in ("household_weight", "person_weight"):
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


def _metrics(sim, label, year):
    """Two stand-ins for ``extract_results``: one reads Medicaid's cost, as the
    published Gini that counts health benefits does."""
    net = sim.calculate("household_net_income", period=year)
    health = sim.calculate("healthcare_benefit_value", period=year)
    return {
        "mean_net_income": net.sum() / net.weights.sum(),
        "net_gini_including_health_benefits": (net.sum() + health.sum()) / 1e12,
    }


def _run(
    monkeypatch, state_benefits=DUPLICATED, scenarios=None, later_model=False, **kwargs
):
    monkeypatch.setattr(runner, "_metric_parts", lambda sim, year: (_metrics(sim, "", year), {}))
    monkeypatch.setattr(runner, "results", lambda label, sums, distribution: sums)
    monkeypatch.setattr(runner, "_metrics_row", dict)
    monkeypatch.setattr(runner, "cap_sums", lambda *args, **kwargs: ({}, None))
    monkeypatch.setattr(runner, "cap_diagnostics", lambda *args: {})
    monkeypatch.setattr(runner, "runtime_fingerprint", lambda *args, **kwargs: {"digest": "x"})
    kwargs.setdefault("checkpoint_path", None)
    kwargs.setdefault("factory_settings", {})
    kwargs.setdefault(
        "microsim_factory",
        lambda: Simulation(System(state_benefits, later_model=later_model)),
    )
    return runner.run_ai_scenarios(
        scenarios=scenarios or default_scenario_grid(), **kwargs
    )


def _all_rows(result):
    return result["scenarios"] + [
        row for rows in result["sensitivities"].values() for row in rows
    ]


# --- 1. Specified service self-employment income ----------------------------------


@pytest.mark.parametrize("fixed", [False, True])
def test_explicit_spreads_have_distinct_labels_and_keys(fixed):
    labels, keys = set(), set()
    for value in (1.05, float(np.nextafter(1.05, 2))):
        scenario = build_scenario(
            "Rapid", inequality="explicit", explicit_lambda=value, hold_shares_fixed=fixed
        )
        payload = scenario.to_dict()
        assert payload.keys() == RAPID.to_dict().keys()
        assert payload["inequality"] == "explicit"
        assert payload["inequality_lambda"] == value
        prefix = "Rapid / shares fixed" if fixed else "Rapid"
        assert scenario.label == f"{prefix} / spread {value}"
        labels.add(scenario.label)
        keys.add(runner.scenario_checkpoint_key("u", scenario, CAPITAL_INCOME_VARS))
    assert len(labels) == len(keys) == 2


@pytest.mark.parametrize(
    "annual, share, spread", [(0, 0.45, 0.8), (0.03, 0.65, 1.2), (0, 0.56, 1.1)]
)
def test_explicit_spread_with_falling_output_or_capital(annual, share, spread):
    from analysis.labor_inputs import BUSINESS_WAGE_BILLS

    scenario = ai_scenarios.AIScenario(
        "Custom", annual, share, "explicit", explicit_lambda=spread
    )
    baseline = Simulation(System(SINGLE))
    for name in ("tip_income", *BUSINESS_WAGE_BILLS):
        baseline.tax_benefit_system.variables[name] = SimpleNamespace(adds=None)
        baseline.inputs[name] = np.array([100.0, 200.0, 300.0])
    branch, diagnostics = apply_ai_scenario(baseline, "ai", scenario)
    before = modelled_factor_shares(baseline)
    after = modelled_factor_shares(
        branch, passthrough_parts=diagnostics["passthrough_parts"]
    )
    for factor, growth in (
        ("labor", scenario.labor_growth), ("capital", scenario.capital_growth)
    ):
        key = f"positive_{factor}_income"
        assert after[key] == pytest.approx(before[key] * (1 + growth))
    ratios = branch.inputs["employment_income"] / INPUTS["employment_income"]
    assert (ratios[-1] > ratios[0]) == (spread > 1)
    np.testing.assert_allclose(
        branch.inputs["tip_income"], baseline.inputs["tip_income"] * ratios, rtol=1e-6
    )
    for name in BUSINESS_WAGE_BILLS:
        np.testing.assert_allclose(
            branch.inputs[name], baseline.inputs[name] * (1 + scenario.labor_growth)
        )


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
    monkeypatch.setattr(runner, "cap_sums", lambda *args, **kwargs: ({}, None))
    monkeypatch.setattr(runner, "cap_diagnostics", lambda *args: {})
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
    for row in _all_rows(duplicated):
        # With health, the total is still taxes less one count of TANF.
        assert row["total_rev_change_with_health_b"] == pytest.approx(
            -row["tanf_change_b"] - row["health_spending_change_b"], abs=1e-9
        )
        # A state's line holds no TANF until the line that counts health adds it.
        massachusetts = row["state_deltas"]["MA"]
        assert massachusetts["state_net_change_with_health_and_tanf_b"] == pytest.approx(
            -massachusetts["tanf_change_b"] - massachusetts["state_health_spending_change_b"],
            abs=1e-9,
        )
        assert sum(r["tanf_change_b"] for r in row["state_deltas"].values()) == (
            pytest.approx(row["tanf_change_b"], abs=1e-9)
        )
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


# --- 4. Health spending -----------------------------------------------------------

SMALL = {"realization_sweep": (), "include_capital_scope_sensitivity": False}
#: Wages spread, so the second household's $7,000 drops under Medicaid's limit
#: and California's household earns more.
SPREAD = build_scenario("Rapid", inequality="expansive")


def _shocked(scenario, state_benefits=DUPLICATED):
    """The branch the runner measures, with nothing calculated in it yet."""
    sim = Simulation(System(state_benefits))
    runner.count_tanf_once(sim, TARGET_YEAR)
    branch, _ = apply_ai_scenario(
        sim, "by_hand", scenario, labor_income_vars=LABOR_INCOME_VARS
    )
    return branch


def test_health_spending_by_hand(monkeypatch):
    result = _run(monkeypatch, scenarios=[SPREAD], **SMALL)
    context, row = result["baseline"]["context"], result["scenarios"][0]
    credit = (30_000 - 0.1 * (50_000 - 500 + 90_000)) * 3e6 / 1e9
    assert context["health_spending_b"] == pytest.approx(12 + credit)
    assert context["federal_health_spending_b"] == pytest.approx(9 + credit)
    assert context["state_health_spending_b"] == pytest.approx(3)
    assert context["premium_tax_credit_b"] == pytest.approx(credit)

    # Two million people enroll at $24,000 each, the baseline's price for them.
    enrolling = 48
    # The credit falls ten cents for each dollar of labor income California gains.
    labor = np.asarray(_shocked(SPREAD)._added(f"{v}_before_lsr" for v in LABOR_INCOME_VARS))
    credit_change = -0.1 * (labor[2] - 139_500) * 3e6 / 1e9
    assert credit_change < -0.1
    assert row["health_spending_change_b"] == pytest.approx(enrolling + credit_change)
    assert row["federal_health_spending_change_b"] == pytest.approx(36 + credit_change)
    assert row["state_health_spending_change_b"] == pytest.approx(12)
    assert row["premium_tax_credit_change_b"] == pytest.approx(credit_change)
    assert row["total_rev_change_with_health_b"] == pytest.approx(
        row["total_rev_change_b"] - enrolling - credit_change
    )
    # policyengine-us keeps health out of net income, so this stays zero.
    assert row["health_benefits_change_b"] == 0

    states = row["state_deltas"]
    assert states["MA"]["health_spending_change_b"] == pytest.approx(enrolling)
    assert states["MA"]["state_health_spending_change_b"] == pytest.approx(12)
    assert states["MA"]["premium_tax_credit_change_b"] == 0
    assert states["CA"]["health_spending_change_b"] == pytest.approx(credit_change)
    assert states["CA"]["state_health_spending_change_b"] == 0
    for name, _ in runner.HEALTH_FIELDS[1:]:
        assert sum(state[name] for state in states.values()) == pytest.approx(row[name])


def test_health_fields_leave_every_other_field_alone(monkeypatch):
    """Each earlier field equals what the runner computed before it counted health."""
    result = _run(monkeypatch)
    base = Simulation(System(DUPLICATED))
    runner.count_tanf_once(base, TARGET_YEAR)
    base_metrics = _metrics(base, "Baseline", TARGET_YEAR)
    base_revenue = fiscal.revenue_components(base, TARGET_YEAR, local_lines=False)
    base_states = fiscal.state_revenue_components(base, TARGET_YEAR)
    assert {k: result["baseline"][k] for k in base_metrics} == base_metrics

    repriced = 0
    grid = dict(
        zip([s.label for s in default_scenario_grid()], default_scenario_grid(), strict=True)
    )
    for row in result["scenarios"]:
        branch = _shocked(grid[row["scenario"]["label"]])
        metrics = _metrics(branch, "", TARGET_YEAR)
        delta = fiscal.net_fiscal_impact(
            fiscal.revenue_components(branch, TARGET_YEAR, local_lines=False), base_revenue
        )
        expected = {**metrics, **runner._fiscal_row(delta)}
        assert {k: row[k] for k in expected} == expected
        assert set(expected) == {
            *metrics, *(name for name, _ in runner.FISCAL_FIELDS), "payroll_change_b"
        }
        states = runner._state_delta_rows(
            fiscal.state_revenue_components(branch, TARGET_YEAR), base_states
        )
        for code, state in states.items():
            assert {k: row["state_deltas"][code][k] for k in state} == state
        # At its own price a branch with any enrollee spends the state's $12
        # billion, however many enroll. The published fields hold that price.
        at_own_price = branch.calculate("medicaid_cost").sum() / 1e9 - 12
        at_baseline_price = row["state_deltas"]["MA"]["health_spending_change_b"]
        repriced += abs(at_own_price - at_baseline_price) > 1
    assert repriced


def test_enrollees_cost_what_they_cost_in_the_baseline(monkeypatch):
    result = _run(monkeypatch)
    enrolled = []
    for row, scenario in zip(result["scenarios"], default_scenario_grid(), strict=True):
        people = _shocked(scenario)._values("medicaid_enrolled")
        enrolled.append(tuple(people))
        change = (people * BASELINE_PRICE) @ WEIGHTS / 1e9 - 12
        massachusetts = row["state_deltas"]["MA"]
        assert massachusetts["health_spending_change_b"] == pytest.approx(change, abs=1e-9)
        assert massachusetts["federal_health_spending_change_b"] == pytest.approx(
            FEDERAL_MEDICAID_SHARE * change, abs=1e-9
        )
    assert len(set(enrolled)) > 1


def test_a_later_model_prices_branches_itself(monkeypatch):
    """From policyengine-us 2.180.1 no denominator and no second branch is needed."""
    simulations = []

    def factory():
        simulations.append(Simulation(System(DUPLICATED, later_model=True)))
        # The model's index, constant here as the root's is in every branch.
        simulations[-1].inputs[health_tanf.MEDICAID_RELATIVE_INDEX] = np.ones(3)
        return simulations[-1]

    names = []
    get_branch = Simulation.get_branch
    monkeypatch.setattr(
        Simulation, "get_branch", lambda sim, name: names.append(name) or get_branch(sim, name)
    )
    later = _run(monkeypatch, scenarios=[SPREAD], microsim_factory=factory, **SMALL)
    assert names == ["ai_rapid___expansive"]
    names.clear()
    earlier = _run(monkeypatch, scenarios=[SPREAD], **SMALL)
    assert names == ["ai_rapid___expansive", runner.HEALTH_BRANCH]
    assert later["metadata"]["health_programs"]["medicaid_priced_from_root_index"]
    assert not earlier["metadata"]["health_programs"]["medicaid_priced_from_root_index"]
    drift = "medicaid_relative_index_max_abs_diff"
    assert later["baseline"][drift] == later["scenarios"][0][drift] == 0
    assert drift not in earlier["baseline"] and drift not in earlier["scenarios"][0]
    for name, _ in runner.HEALTH_FIELDS:
        assert later["scenarios"][0][name] == pytest.approx(earlier["scenarios"][0][name])


def test_the_health_branch_is_gone_before_the_published_fields_run(monkeypatch):
    """Only one branch at a time holds a full set of results."""
    seen = []

    def metrics(sim, label, year):
        seen.append(dict(sim.branches))
        return _metrics(sim, label, year)

    simulations = []

    def factory():
        simulations.append(Simulation(System(DUPLICATED)))
        return simulations[-1]

    _run(monkeypatch, scenarios=[SPREAD], microsim_factory=factory, **SMALL)
    monkeypatch.setattr(runner, "_metric_parts", lambda sim, year: (metrics(sim, "", year), {}))
    runner.run_ai_scenarios(
        scenarios=[SPREAD], microsim_factory=factory, checkpoint_path=None, **SMALL
    )
    assert seen == [{}, {}]
    # A scenario's parent calculates incomes alone, so the branches can't copy
    # a benefit, a tax or a Medicaid price from it.
    assert set(simulations[1].calculated) <= set(CAPITAL_INCOME_VARS)


def test_a_run_that_counts_tafdc_twice_is_refused(monkeypatch):
    skipped = {"parameter": runner.STATE_BENEFITS_PARAMETER, "programs_removed": []}
    monkeypatch.setattr(runner, "count_tanf_once", lambda sim, year: skipped)
    with pytest.raises(ValueError, match="still lists a state TANF program"):
        _run(monkeypatch, scenarios=[SPREAD], **SMALL)
    # A model that never listed it passes.
    _run(monkeypatch, SINGLE, scenarios=[SPREAD], **SMALL)


def test_the_run_uses_a_deep_stack(monkeypatch):
    threads = []

    def factory():
        threads.append(threading.current_thread().name)
        return Simulation(System(DUPLICATED))

    _run(monkeypatch, scenarios=[SPREAD], microsim_factory=factory, **SMALL)
    assert threads == ["deep-stack"] * 2


def test_the_runner_takes_every_setting_it_documents():
    inner = inspect.signature(runner._run_ai_scenarios.__wrapped__).parameters
    assert list(inner) == list(inspect.signature(runner.run_ai_scenarios).parameters)


def test_the_state_denominators_hold_the_whole_array():
    sim = Simulation(System(DUPLICATED))
    by_state = health_tanf.medicaid_denominator_by_state(sim, TARGET_YEAR)
    assert by_state == {"CA": 0.0, "MA": 1e6}
    np.testing.assert_array_equal(
        health_tanf.medicaid_denominator_from_states(
            sim, json.loads(json.dumps(by_state)), TARGET_YEAR
        ),
        health_tanf.medicaid_denominator(sim, TARGET_YEAR),
    )
    with pytest.raises(ValueError, match="no baseline .* for MA"):
        health_tanf.medicaid_denominator_from_states(sim, {"CA": 0.0}, TARGET_YEAR)
    sim.inputs[health_tanf.MEDICAID_DENOMINATOR] = np.array([1.0, 2.0, 3.0])
    with pytest.raises(ValueError, match="2 values in MA"):
        health_tanf.medicaid_denominator_by_state(sim, TARGET_YEAR)
    later = Simulation(System(DUPLICATED, later_model=True))
    assert health_tanf.medicaid_denominator_by_state(later, TARGET_YEAR) is None
    assert health_tanf.medicaid_denominator_from_states(later, None, TARGET_YEAR) is None


# --- Checkpoints ------------------------------------------------------------------


def _undated(result):
    metadata = {k: v for k, v in result["metadata"].items() if k != "run_date"}
    return json.loads(json.dumps({**result, "metadata": metadata}, default=float))


def test_a_run_resumed_unit_by_unit_equals_one_that_never_stopped(monkeypatch, tmp_path):
    path = tmp_path / "checkpoint.jsonl"
    scenarios = [SPREAD, build_scenario("Rapid", inequality="compressive")]
    small = {"include_capital_scope_sensitivity": False, "realization_sweep": (0.0,)}
    straight = _run(monkeypatch, scenarios=scenarios, **small)
    for units in range(1, 4):
        with pytest.raises(runner.UnitBudgetExhausted):
            _run(
                monkeypatch, scenarios=scenarios, checkpoint_path=str(path),
                max_new_units=1, **small,
            )
        assert len(path.read_text().splitlines()) == units
    resumed = _run(
        monkeypatch, scenarios=scenarios, checkpoint_path=str(path), max_new_units=1, **small
    )
    assert _undated(resumed) == _undated(straight)
    assert abs(resumed["scenarios"][0]["health_spending_change_b"]) > 1

    # What the scenarios need of the baseline's Medicaid is a number per state,
    # and neither the checkpoint nor the output holds a list of amounts.
    baseline = json.loads(path.read_text().splitlines()[0])["payload"]
    assert baseline["medicaid_denominator_by_state"] == {"CA": 0.0, "MA": 1e6}

    def lists(value):
        if isinstance(value, dict):
            value = list(value.values())
        elif isinstance(value, list):
            yield value
        else:
            return
        for item in value:
            yield from lists(item)

    records = [json.loads(line) for line in path.read_text().splitlines()]
    for found in lists([_undated(resumed), *(r["payload"] for r in records)]):
        assert not any(isinstance(item, (int, float)) for item in found), found


def test_a_scenario_refuses_enrollees_the_baseline_has_no_price_for(monkeypatch):
    """Spreading wages enrolls Massachusetts's second household. If nobody there
    enrolled in the baseline, the model would price that household at $0."""

    def run(denominators, scenario=SPREAD, state_benefits=DUPLICATED):
        monkeypatch.setattr(
            health_tanf, "medicaid_denominator_by_state", lambda sim, year: denominators
        )
        return _run(monkeypatch, state_benefits, scenarios=[scenario], **SMALL)

    with pytest.raises(ValueError, match="enrolls nobody in Medicaid in MA, so"):
        run({"CA": 0.0, "MA": 0.0})
    # California's denominator is zero and no scenario enrolls its household.
    run({"CA": 0.0, "MA": 1e6})
    # A person who stands for nobody costs nothing.
    monkeypatch.setitem(globals(), "WEIGHTS", np.array([0.0, 0.0, 3e6]))
    run({"CA": 0.0, "MA": 0.0})


def test_a_scenario_refuses_a_baseline_without_denominators(monkeypatch):
    with pytest.raises(ValueError, match="pass the baseline's medicaid_denominator"):
        runner._run_one(
            SPREAD, {}, {}, lambda: Simulation(System(DUPLICATED)), TARGET_YEAR,
            CAPITAL_INCOME_VARS, False,
        )


RAPID = build_scenario("Rapid")
#: What the runner on main called these two units on 24 December 2026 (21b96cd),
#: and the settings and scenario it made the names from. All three are written
#: out, because a later shock revision leaves that checkpoint as it was.
KEYS_BEFORE_HEALTH = ("baseline@00f80b61b790", "grid:Rapid / proportional@3e75563bcf53")
SETTINGS_BEFORE_HEALTH = {
    "shock_revision": 2,
    "year": 2030,
    "capital_income_vars": [
        "long_term_capital_gains",
        "short_term_capital_gains",
        "taxable_interest_income",
        "qualified_dividend_income",
        "non_qualified_dividend_income",
        "rental_income",
        "partnership_s_corp_income",
        "taxable_pension_income",
        "taxable_ira_distributions",
    ],
    "labor_income_vars": [
        "employment_income",
        "self_employment_income",
        "sstb_self_employment_income",
    ],
    "passthrough_var": "partnership_s_corp_income",
    "passthrough_capital_share": 0.25,
}
RAPID_BEFORE_HEALTH = {
    "name": "Rapid",
    "label": "Rapid / proportional",
    "annual_gdp_growth": 0.033,
    "target_labor_share": 0.52,
    "baseline_labor_share": 0.555,
    "inequality": "proportional",
    "realization_rate": 1.0,
    "hold_shares_fixed": False,
    "gdp_growth": 0.07166636378284252,
    "capital_growth": 0.15595472947362807,
    "effective_capital_growth": 0.15595472947362807,
    "labor_growth": 0.004083800301041524,
    "inequality_lambda": 1.0,
}


def test_a_checkpoint_from_before_health_is_not_resumed(monkeypatch, tmp_path):
    keys = (
        runner.baseline_checkpoint_key(TARGET_YEAR, CAPITAL_INCOME_VARS),
        runner.scenario_checkpoint_key(f"grid:{RAPID.label}", RAPID, CAPITAL_INCOME_VARS),
    )
    assert not set(keys) & set(KEYS_BEFORE_HEALTH)
    # The old keys are real ones: that runner's settings, which held no output
    # revision, give them.
    scenario = {"scenario": RAPID_BEFORE_HEALTH, **SETTINGS_BEFORE_HEALTH}
    assert KEYS_BEFORE_HEALTH == (
        f"baseline@{runner._digest(SETTINGS_BEFORE_HEALTH)}",
        f"grid:Rapid / proportional@{runner._digest(scenario)}",
    )

    path = tmp_path / "checkpoint.jsonl"
    old = {"row": {"context": {}}, "revenue": {}, "states": {}, "metadata": {}}
    for key, payload in zip(KEYS_BEFORE_HEALTH, (old, {"total_rev_change_b": 1.0}), strict=True):
        runner.append_checkpoint(str(path), key, payload, "x")
    result = _run(monkeypatch, scenarios=[RAPID], checkpoint_path=str(path), **SMALL)
    assert "health_spending_b" in result["baseline"]["context"]
    assert "total_rev_change_with_health_b" in result["scenarios"][0]
    written = [json.loads(line)["key"] for line in path.read_text().splitlines()]
    assert written == [*KEYS_BEFORE_HEALTH, *keys]


def test_a_new_output_revision_is_a_new_unit(monkeypatch):
    def keys():
        return (
            runner.baseline_checkpoint_key(2030, CAPITAL_INCOME_VARS),
            runner.scenario_checkpoint_key("u", RAPID, CAPITAL_INCOME_VARS),
        )

    current = keys()
    monkeypatch.setattr(runner, "OUTPUT_REVISION", runner.OUTPUT_REVISION + 1)
    assert not set(current) & set(keys())


@pytest.mark.parametrize(
    "setting, value",
    [
        ("LABOR_INCOME_VARS", ("employment_income",)),
        ("PASSTHROUGH_VAR", "another_income"),
        ("PASSTHROUGH_CAPITAL_SHARE", 0.5),
    ],
)
def test_a_changed_shock_setting_is_a_new_unit(monkeypatch, setting, value):
    def keys():
        return (
            runner.baseline_checkpoint_key(2030, CAPITAL_INCOME_VARS),
            runner.scenario_checkpoint_key("u", RAPID, CAPITAL_INCOME_VARS),
        )

    current = keys()
    assert getattr(runner, setting) != value
    monkeypatch.setattr(runner, setting, value)
    assert not set(current) & set(keys())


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


def test_engine_explicit_matches_expansive(engine_simulation):
    expansive = build_scenario("Rapid", inequality="expansive")
    explicit = build_scenario(
        "Rapid", inequality="explicit", explicit_lambda=expansive.inequality_lambda
    )
    sim = engine_simulation()
    _, expected = apply_ai_scenario(sim, "expansive", expansive, year=2026)
    _, actual = apply_ai_scenario(sim, "explicit", explicit, year=2026)
    assert actual == expected


def test_the_engine_stores_specified_service_income(engine_simulation):
    sim = engine_simulation()
    _, diagnostics = apply_ai_scenario(sim, "ai", build_scenario("Rapid"), year=2026)
    assert diagnostics["labor_stored_inputs_set"] == [
        f"{var}_before_lsr" for var in LABOR_INCOME_VARS
    ]


def _enrollment_people():
    """Four workers who live alone. A 20% pay cut puts the second under Medicaid's limit."""
    from analysis.tests.test_health_tanf import TAKE_UP

    workers = [(25, 30, 12_000.0), (25, 58, 24_000.0), (48, 45, 30_000.0), (6, 50, 90_000.0)]
    return [
        (household, fips, age, {"employment_income_before_lsr": wages, **TAKE_UP})
        for household, (fips, age, wages) in enumerate(workers)
    ]


def test_the_engine_prices_new_enrollees_at_the_baseline(monkeypatch):
    """Pay cuts enroll someone: they add cost, and the published fields don't notice."""
    pytest.importorskip("policyengine_us")
    from policyengine_us import Microsimulation

    from analysis.metrics import extract_results
    from analysis.tests.test_health_tanf import _people_dataset

    def factory():
        return Microsimulation(dataset=_people_dataset(_enrollment_people()))

    year = 2026
    scenario = build_scenario("Rapid")
    monkeypatch.setattr(type(scenario), "labor_growth", property(lambda self: -0.2))
    result = runner.run_ai_scenarios(
        scenarios=[scenario],
        year=year,
        microsim_factory=factory,
        dataset_sha256="a" * 64,
        checkpoint_path=None,
        **SMALL,
    )
    row = result["scenarios"][0]

    base = factory()
    runner.count_tanf_once(base, year)
    sim = factory()
    runner.count_tanf_once(sim, year)
    branch, _ = apply_ai_scenario(sim, "alone", scenario, year=year)
    metrics = runner._metrics_row(extract_results(branch, "", year=year))
    assert {k: row[k] for k in metrics} == metrics
    delta = fiscal.net_fiscal_impact(
        fiscal.revenue_components(branch, year, local_lines=False),
        fiscal.revenue_components(base, year, local_lines=False),
    )
    expected = runner._fiscal_row(delta)
    assert {k: row[k] for k in expected} == expected

    enrolled = np.asarray(branch.calculate("medicaid_enrolled", year), dtype=float)
    before = np.asarray(base.calculate("medicaid_enrolled", year), dtype=float)
    assert (enrolled - before).max() == 1
    price = np.asarray(base.calculate("medicaid_cost_if_enrolled", year), dtype=float)
    weight = np.asarray(base.calculate("person_weight", year), dtype=float)
    change = ((enrolled - before) * price) @ weight / 1e9
    # A thousand new enrollees cost over a million dollars on every release.
    assert change > 1e-3
    # The rest is every other health program, such as Massachusetts's premium
    # subsidy on later releases, which the new enrollee leaves.
    others = [
        name
        for name in health_tanf.adds(base, health_tanf.HEALTH_VALUE_VARIABLE, year)
        if name not in ("medicaid_cost", health_tanf.PTC_VALUE)
    ]
    rest = sum(
        branch.calculate(name, year).sum() - base.calculate(name, year).sum()
        for name in others
    )
    assert row["health_spending_change_b"] - row["premium_tax_credit_change_b"] == (
        pytest.approx(change + rest / 1e9, rel=1e-5)
    )
    assert row["total_rev_change_with_health_b"] == pytest.approx(
        row["total_rev_change_b"] - row["health_spending_change_b"], abs=1e-9
    )
