"""Payroll taxes by state across the shift: weighted totals, changes and the run's record."""

import json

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


def test_changes_refuse_different_states():
    with pytest.raises(ValueError, match="states differ"):
        payroll.changes({"CA": {}}, {"NY": {}})
