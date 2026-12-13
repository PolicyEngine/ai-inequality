"""Tests for parameter overrides in the managed US simulation and the sweep CLI.

Invariants:

- with overrides, the wrapper builds a tax-benefit system carrying them and
  passes it as ``tax_benefit_system``, never ``reform=``; it checks each value
  reads back from the simulation's own system and records them in the bundle;
- without overrides, nothing changes: no system on an engine that lists no
  excluded benefit, and no ``parameter_overrides`` key in the bundle;
- overrides compose with the Head Start exclusion where the engine lists it;
- the CLI turns ``--parameter PATH=VALUE`` into overrides, refuses malformed,
  repeated or non-finite ones, and passes them to the factory only when given.

The fakes run without policyengine installed; the engine test needs
policyengine-us and is skipped otherwise.
"""

import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest

from analysis import policyengine_runtime as runtime
# compute_shift_sweep imports policyengine-us at module level; this loads it
# behind stubs when the engine isn't installed, as test_health_tanf does.
from analysis.tests.test_health_tanf import sweep

ESI = "calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier"


class _Node:
    """A parameter leaf: callable at an instant, like policyengine-core's."""

    def __init__(self, value):
        self.value = value

    def __call__(self, instant):
        return self.value


def _tree(listed, esi=0.22):
    calibration = SimpleNamespace(
        gov=SimpleNamespace(
            hhs=SimpleNamespace(
                medicaid=SimpleNamespace(
                    secondary_payer=SimpleNamespace(esi_cost_multiplier=_Node(esi))
                )
            )
        )
    )
    household = SimpleNamespace(
        household_benefits=SimpleNamespace(
            values_list=[SimpleNamespace(value=list(listed))]
        )
    )
    root = SimpleNamespace(calibration=calibration, gov=SimpleNamespace(household=household))

    def get_child(path):
        node = root
        for part in path.split("."):
            node = getattr(node, part)
        return node

    root.get_child = get_child
    return root


class _FakeReform:
    def __init__(self, parameters):
        self.parameters = parameters

    def modify_parameters(self, modifier):
        self.parameters = modifier(self.parameters)

    @classmethod
    def from_dict(cls, values, country_id=None):
        assert country_id == "us"

        class FromDict(cls):
            def apply(self):
                for path, periods in values.items():
                    (value,) = periods.values()
                    node = self.parameters
                    *parents, leaf = path.split(".")
                    for part in parents:
                        node = getattr(node, part)
                    setattr(node, leaf, _Node(value))

        FromDict.values = values
        return FromDict


def _install(monkeypatch, *, listed=(), ignore_system=False):
    reforms = types.ModuleType("policyengine_core.reforms")
    reforms.Reform = _FakeReform
    monkeypatch.setitem(sys.modules, "policyengine_core.reforms", reforms)

    class CountryTaxBenefitSystem:
        def __init__(self, reform=None):
            parameters = _tree(listed)
            for each in reform if isinstance(reform, tuple) else (reform,) if reform else ():
                applied = each(parameters)
                applied.apply()
                parameters = applied.parameters
            self.parameters = parameters
            self.variables = {}

    us = types.ModuleType("policyengine_us")
    us.CountryTaxBenefitSystem = CountryTaxBenefitSystem
    us_system = types.ModuleType("policyengine_us.system")
    us_system.system = CountryTaxBenefitSystem()
    monkeypatch.setitem(sys.modules, "policyengine_us", us)
    monkeypatch.setitem(sys.modules, "policyengine_us.system", us_system)

    calls = []

    def managed_microsimulation(**kwargs):
        calls.append(kwargs)
        system = kwargs.get("tax_benefit_system")
        if system is None or ignore_system:
            system = us_system.system
        return SimpleNamespace(
            policyengine_bundle={"model_version": "fake"},
            baseline=None,
            tax_benefit_system=system,
        )

    managed = types.ModuleType("policyengine.tax_benefit_models.us")
    managed.managed_microsimulation = managed_microsimulation
    monkeypatch.setitem(sys.modules, "policyengine.tax_benefit_models.us", managed)
    return calls


@pytest.mark.parametrize("value", [0.0, 0.5, 1.0])
def test_overrides_reach_the_simulation_as_a_system(monkeypatch, value):
    calls = _install(monkeypatch)
    sim = runtime.managed_us_microsimulation(parameter_overrides={ESI: value})

    assert "reform" not in calls[0]
    system = calls[0]["tax_benefit_system"]
    assert runtime.parameter_value(system, ESI, "2026-01-01") == value
    assert sim.policyengine_bundle["parameter_overrides"] == {ESI: value}
    assert sim.policyengine_bundle["net_income_excluded_benefits"] == []


def test_no_overrides_changes_nothing(monkeypatch):
    calls = _install(monkeypatch)
    sim = runtime.managed_us_microsimulation()

    assert "tax_benefit_system" not in calls[0]
    assert "parameter_overrides" not in sim.policyengine_bundle
    assert runtime.managed_us_microsimulation(parameter_overrides={}).policyengine_bundle == (
        sim.policyengine_bundle
    )


def test_overrides_compose_with_the_head_start_exclusion(monkeypatch):
    calls = _install(monkeypatch, listed=("snap", "head_start"))
    sim = runtime.managed_us_microsimulation(parameter_overrides={ESI: 1.0})

    system = calls[0]["tax_benefit_system"]
    assert system.parameters.gov.household.household_benefits.values_list[0].value == ["snap"]
    assert runtime.parameter_value(system, ESI, "2026-01-01") == 1.0
    assert sim.policyengine_bundle["net_income_excluded_benefits"] == ["head_start"]
    assert sim.policyengine_bundle["parameter_overrides"] == {ESI: 1.0}


def test_an_override_that_does_not_read_back_fails(monkeypatch):
    _install(monkeypatch, ignore_system=True)
    with pytest.raises(RuntimeError, match="not the override 0.5"):
        runtime.managed_us_microsimulation(parameter_overrides={ESI: 0.5})


def test_the_cli_parses_overrides():
    args = sweep._parse_args(["--parameter", f"{ESI}=0.5", "--parameter", "a.b = 1"])
    assert args.parameter_overrides == {ESI: 0.5, "a.b": 1.0}
    assert sweep._parse_args([]).parameter_overrides == {}


@pytest.mark.parametrize(
    "argv",
    [
        ["--parameter", "no-equals"],
        ["--parameter", "=0.5"],
        ["--parameter", "a=x"],
        ["--parameter", "a=nan"],
        ["--parameter", "a=inf"],
        ["--parameter", "a=1", "--parameter", "a=2"],
    ],
)
def test_the_cli_refuses_bad_overrides(argv):
    with pytest.raises(SystemExit):
        sweep._parse_args(argv)


@pytest.mark.parametrize("argv, expected", [([], {}), (["--parameter", f"{ESI}=1"], {ESI: 1.0})])
def test_main_passes_overrides_only_when_given(monkeypatch, tmp_path, argv, expected):
    seen = {}

    def fake_sweep(**kwargs):
        seen.update(kwargs["microsim_factory"].keywords)
        return {"year": 2026, "metadata": {}, "scenarios": []}

    monkeypatch.setattr(sweep, "run_shift_sweep", fake_sweep)
    sweep.main(argv + ["--output", str(tmp_path / "out.json"), "--microdata-output-dir", ""])
    assert seen.get("parameter_overrides", {}) == expected
    assert ("parameter_overrides" in seen) == bool(expected)


def _real_engine(monkeypatch):
    """Set aside the stub modules earlier tests leave, and import the real engine."""

    for name, module in list(sys.modules.items()):
        if name.split(".")[0] in {"policyengine_us", "policyengine_core"} and (
            getattr(module, "__file__", None) is None
        ):
            monkeypatch.delitem(sys.modules, name)
    return pytest.importorskip("policyengine_us")


def test_engine_reads_back_a_bracket_override(monkeypatch):
    """A bracket path resolves the way Reform.from_dict resolves it."""

    policyengine_us = _real_engine(monkeypatch)
    path = "gov.states.ca.tax.income.rates.single[0].rate"
    system = policyengine_us.CountryTaxBenefitSystem(
        reform=runtime.parameter_override_reform({path: 0.02})
    )
    assert runtime.parameter_value(system, path, "2026-01-01") == 0.02


def test_engine_dataset_branch_prices_new_enrollees_at_the_override(monkeypatch):
    """Dataset mode, as the sweep runs. A 30-year-old with employer coverage
    enrolls in the baseline; the branch cuts a 60-year-old's earnings so they,
    also with employer coverage, enroll too; a 40-year-old without it enrolls
    throughout. On a system carrying the override, every Medicaid cost of
    someone with employer coverage, in the baseline and the branch (the new
    enrollee included), is override / default times its cost on the default
    system; the 40-year-old's doesn't move."""

    _real_engine(monkeypatch)
    from policyengine_us import CountryTaxBenefitSystem, Microsimulation
    from policyengine_us.system import system as default_system

    from analysis.labor_inputs import set_labor_income
    from analysis.tests.test_health_tanf import TAKE_UP, _people_dataset

    people = [
        (0, 6, 30, {"employment_income_before_lsr": 9_000.0, "has_esi": True, **TAKE_UP}),
        (1, 6, 60, {"employment_income_before_lsr": 200_000.0, "has_esi": True, **TAKE_UP}),
        (2, 6, 40, {"employment_income_before_lsr": 9_000.0, "has_esi": False, **TAKE_UP}),
    ]
    default = runtime.parameter_value(default_system, ESI, "2026-01-01")
    override = 0.5
    costs = {}
    for name, system in (
        ("default", None),
        ("override", CountryTaxBenefitSystem(
            reform=runtime.parameter_override_reform({ESI: override}))),
    ):
        kwargs = {} if system is None else {"tax_benefit_system": system}
        base = Microsimulation(dataset=_people_dataset(people), **kwargs)
        if system is not None:
            assert runtime.parameter_value(base.tax_benefit_system, ESI, "2026-01-01") == override
        branch = base.get_branch("lower_earnings")
        set_labor_income(base, branch, "employment_income", 2026, [9_000.0, 5_000.0, 9_000.0])
        assert np.asarray(base.calculate("medicaid_enrolled", 2026).values).tolist() == [True, False, True]
        assert np.asarray(branch.calculate("medicaid_enrolled", 2026).values).tolist() == [True, True, True]
        costs[name] = {
            sim_name: np.asarray(sim.calculate("medicaid_cost", 2026).values, dtype=float)
            for sim_name, sim in (("base", base), ("branch", branch))
        }
    ratio = override / default
    for sim_name, expected in (("base", [ratio, None, 1.0]), ("branch", [ratio, ratio, 1.0])):
        old, new = costs["default"][sim_name], costs["override"][sim_name]
        for i, factor in enumerate(expected):
            if factor is None:
                assert old[i] == new[i] == 0
            else:
                assert old[i] > 0
                # The engine stores costs as float32.
                assert new[i] == pytest.approx(old[i] * factor, rel=1e-6), (sim_name, i)


def test_engine_prices_employer_covered_enrollees_at_the_override(monkeypatch):
    """On a real engine, one California adult on a low wage. With employer
    coverage, medicaid_cost_if_enrolled scales by override / default; without
    it, the cost does not move; the default system still reads its default."""

    policyengine_us = _real_engine(monkeypatch)
    from policyengine_us.system import system as default_system

    default = runtime.parameter_value(default_system, ESI, "2026-01-01")
    override = 0.5
    system = policyengine_us.CountryTaxBenefitSystem(
        reform=runtime.parameter_override_reform({ESI: override})
    )
    assert runtime.parameter_value(system, ESI, "2026-01-01") == override

    def household(esi):
        return {
            "people": {"a": {"age": {2026: 30}, "employment_income": {2026: 12_000},
                             "has_esi": {2026: esi}}},
            "tax_units": {"t": {"members": ["a"]}},
            "spm_units": {"s": {"members": ["a"]}},
            "families": {"f": {"members": ["a"]}},
            "marital_units": {"m": {"members": ["a"]}},
            "households": {"h": {"members": ["a"], "state_code": {2026: "CA"}}},
        }

    for esi in (True, False):
        base = policyengine_us.Simulation(situation=household(esi)).calculate(
            "medicaid_cost_if_enrolled", 2026
        )[0]
        new = policyengine_us.Simulation(
            situation=household(esi), tax_benefit_system=system
        ).calculate("medicaid_cost_if_enrolled", 2026)[0]
        assert base > 0
        assert new == pytest.approx(base * (override / default if esi else 1.0), rel=1e-9)
    assert runtime.parameter_value(default_system, ESI, "2026-01-01") == default
