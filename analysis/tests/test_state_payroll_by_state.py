"""Payroll taxes by state across the shift: weighted totals, changes and the run's record."""

import collections
import json
import types

import numpy as np
import pytest

from analysis.tests.test_health_tanf import _import_sweep

_import_sweep()  # loads the sweep with or without policyengine-us installed
from analysis import state_payroll_by_state as payroll  # noqa: E402


class _Sim:
    """Three households, two in California; each tax is ``rate`` times a base."""

    policyengine_bundle = {"model_version": "2.247.2", "runtime_dataset_sha256": "a" * 64}

    def __init__(self, scale=1.0):
        self.scale = scale

    def calculate(self, variable, period=None, map_to=None):
        if variable == "state_code_str":
            return np.array(["CA", "NY", "CA"])
        if variable == "household_weight":
            return np.array([1e6, 2e6, 3e6])
        rate = 1 + PAYROLL_ORDER.index(variable)
        return self.scale * rate * np.array([100.0, 200.0, 300.0])


PAYROLL_ORDER = [
    "employee_state_payroll_tax",
    "employer_state_payroll_tax",
    "employer_local_payroll_tax",
    "employer_federal_unemployment_tax",
    "additional_medicare_tax",
]


def test_totals_weight_each_household_in_its_state():
    totals = payroll.totals_by_state(_Sim())
    assert list(payroll.VARIABLES) == PAYROLL_ORDER
    assert totals["CA"]["employee_state_payroll_tax"] == pytest.approx(100e6 + 900e6)
    assert totals["NY"]["additional_medicare_tax"] == pytest.approx(5 * 400e6)

    class Broken(_Sim):
        def calculate(self, variable, **options):
            values = super().calculate(variable, **options)
            return values * np.nan if variable == "additional_medicare_tax" else values

    with pytest.raises(ValueError, match="additional_medicare_tax has non-finite"):
        payroll.totals_by_state(Broken())


def test_a_run_reports_changes_and_its_record(monkeypatch, tmp_path):
    monkeypatch.setattr(payroll, "_apply_shift", lambda sim, name, pct: (_Sim(1 - pct), 0.0))
    options = []
    monkeypatch.setattr(
        payroll, "managed_us_microsimulation", lambda **kwargs: options.append(kwargs) or _Sim()
    )
    out = tmp_path / "payroll.json"
    payroll.main(
        ["--dataset", "d.h5", "--allow-unmanaged", "--levels", "0,10,30", "--output", str(out)]
    )
    result = json.loads(out.read_text())
    assert options == [{"dataset": "d.h5", "allow_unmanaged": True}] * 3
    assert [row["shift_pct"] for row in result["scenarios"]] == [0, 10, 30]
    zero, tenth, _ = result["scenarios"]
    assert set(zero["national"].values()) == {0.0}
    key = "employee_state_payroll_tax_change_b"
    assert tenth["states"]["CA"][key] == pytest.approx(-0.1)
    assert tenth["national"][key] == pytest.approx(-0.1 - 0.04)
    assert result["baseline_b"]["CA"]["employee_state_payroll_tax"] == pytest.approx(1.0)
    metadata = result["metadata"]
    assert metadata["dataset_sha256"] == "a" * 64
    assert metadata["policyengine_bundle"]["model_version"] == "2.247.2"
    assert "sstb_self_employment_income" in metadata["labor_income_vars"]
    assert {"run_date", "code_commit"} <= metadata.keys()


def test_a_run_refuses_a_data_file_replaced_midway(monkeypatch):
    monkeypatch.setattr(payroll, "_apply_shift", lambda sim, name, pct: (_Sim(1 - pct), 0.0))
    sims = [_Sim(), _Sim(), _Sim()]
    sims[2].policyengine_bundle = {**_Sim.policyengine_bundle, "runtime_dataset_sha256": "b" * 64}
    with pytest.raises(RuntimeError, match="runtime_dataset_sha256"):
        payroll.run(iter(sims).__next__, levels=(0.1, 0.3), verbose=False)


def test_a_run_refuses_data_that_nothing_identifies(monkeypatch):
    monkeypatch.setattr(payroll, "_apply_shift", lambda sim, name, pct: (_Sim(1 - pct), 0.0))
    monkeypatch.setattr(payroll, "totals_by_state", lambda sim: pytest.fail("calculated first"))
    sim = _Sim()
    sim.policyengine_bundle = {"model_version": "2.247.2"}
    with pytest.raises(RuntimeError, match="nothing identifies the data file"):
        payroll.run(lambda: sim, levels=(0.1,), verbose=False)


def test_changes_refuse_different_states():
    with pytest.raises(ValueError, match="states differ"):
        payroll.changes({"CA": {}}, {"NY": {}})


def _swapped(count):
    """Simulations whose last one loaded another data file."""
    sims = [_Sim() for _ in range(count)]
    sims[-1].policyengine_bundle = {**_Sim.policyengine_bundle, "runtime_dataset_sha256": "b" * 64}
    return iter(sims).__next__


def _stub(monkeypatch, module, names, health):
    """Skip the module's calculations, so a run only loads and compares simulations."""
    for name in names:
        monkeypatch.setattr(module, name, lambda *args, **kwargs: collections.defaultdict(float))
    for name in health:
        monkeypatch.setattr(module.health_tanf, name, lambda *args, **kwargs: None)


def test_the_sweep_refuses_a_data_file_replaced_midway(monkeypatch):
    sweep = _import_sweep()
    _stub(
        monkeypatch,
        sweep,
        ("_extract_results", "revenue_components", "state_revenue_components", "_zero_fiscal_row"),
        ("household_frame", "medicaid_denominator", "model_applies_federal_test", "relative_index_drift"),
    )
    monkeypatch.setattr(sweep, "_metadata", lambda sim: {})
    with pytest.raises(RuntimeError, match="runtime_dataset_sha256"):
        sweep._shift_sweep([0.0, 0.1], _swapped(2), False, None, False)


@pytest.mark.parametrize("levels, within", [([0.1], []), ([], [0.1])])
def test_the_california_run_refuses_a_data_file_replaced_midway(monkeypatch, levels, within):
    from analysis import california_shift

    _stub(
        monkeypatch,
        california_shift,
        ("revenue_components", "state_revenue_components", "_household_frame", "_baseline_concentration"),
        ("medicaid_denominator", "programs_metadata"),
    )
    with pytest.raises(RuntimeError, match="runtime_dataset_sha256"):
        california_shift.run(levels, _swapped(2), False, within)


def test_a_baseline_only_sweep_refuses_a_model_without_service_income():
    sweep = _import_sweep()
    sim = _Sim()
    sim.tax_benefit_system = types.SimpleNamespace(
        variables={"employment_income": 1, "self_employment_income": 1}
    )
    with pytest.raises(ValueError, match="defines no sstb_self_employment_income"):
        sweep._shift_sweep([0.0], lambda: sim, False, None, False)
