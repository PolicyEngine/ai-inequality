"""Tests for baseline income distribution breakdown payloads."""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from analysis import income_distribution_breakdown as breakdown
from analysis.constants import CAPITAL_INCOME_VARS
from analysis.income_distribution_breakdown import build_income_distribution_payload


class _FakeSim:
    def __init__(self, n):
        self.n = n

    def calculate(self, variable, period=None):
        values = {
            "household_benefits": np.full(self.n, 10.0),
            "household_refundable_tax_credits": np.full(self.n, 2.0),
            "household_tax_before_refundable_credits": np.full(self.n, 5.0),
        }
        return values[variable]


class _ManagedFakeSim(_FakeSim):
    def __init__(self, n, bundle):
        super().__init__(n)
        self.policyengine_bundle = bundle


def test_income_distribution_payload_splits_top_groups_and_net_components(tmp_path):
    n = 1000
    frame = pd.DataFrame({
        "household_weight": np.ones(n),
        "household_market_income": np.arange(1, n + 1, dtype=float),
        "household_net_income": np.arange(8, n + 8, dtype=float),
        "employment_income": np.full(n, 20.0),
        "self_employment_income": np.full(n, 5.0),
        "long_term_capital_gains": np.full(n, 3.0),
        "short_term_capital_gains": np.full(n, 2.0),
        "taxable_interest_income": np.full(n, 1.0),
        "qualified_dividend_income": np.full(n, 1.0),
        "non_qualified_dividend_income": np.full(n, 1.0),
        "rental_income": np.full(n, 1.0),
    })
    path = tmp_path / "baseline.csv.gz"
    frame.to_csv(path, index=False, compression="gzip")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        """{
          "created_at": "2026-04-15T00:00:00+00:00",
          "year": 2026,
          "dataset_name": "test_dataset",
          "policyengine_package": "policyengine",
          "policyengine_version": "test-policyengine",
          "policyengine_us_version": "test-policyengine-us",
          "policyengine_core_version": "test-policyengine-core",
          "analysis_fields": [
            "household_weight",
            "household_market_income",
            "household_net_income",
            "employment_income",
            "self_employment_income",
            "long_term_capital_gains",
            "short_term_capital_gains",
            "taxable_interest_income",
            "qualified_dividend_income",
            "non_qualified_dividend_income",
            "rental_income"
          ],
          "scenarios": [
            {
              "label": "Baseline",
              "shift_pct": 0,
              "filename": "baseline.csv.gz"
            }
          ]
        }"""
    )

    payload = build_income_distribution_payload(
        baseline_microdata_path=path,
        microdata_manifest_path=manifest_path,
        microsim_factory=lambda: _FakeSim(n),
    )

    assert payload["source"]["dataset_name"] == "test_dataset"
    assert payload["source"]["policyengine_version"] == "test-policyengine"
    assert payload["source"]["policyengine_us_version"] == "test-policyengine-us"
    labels = [group["label"] for group in payload["market"]["groups"]]
    assert labels[-3:] == ["P90-99", "P99-99.9", "Top 0.1%"]
    assert set(payload["market"]["groups"][0]["components_b"]) == {
        "labor",
        "capital",
        "otherMarket",
    }
    assert set(payload["net"]["groups"][0]["components_b"]) == {
        "market",
        "benefits",
        "refundableCredits",
        "taxes",
    }
    assert payload["net"]["groups"][0]["components_b"]["taxes"] < 0
    assert len(payload["capitalBenchmarks"]["local"]) == 3
    assert (
        payload["capitalBenchmarks"]["local"][0]["shares"]["top10"]["label"]
        == "Top 10%"
    )
    assert payload["capitalBenchmarks"]["external"][0]["source"].startswith(
        "IRS Statistics of Income"
    )


def test_income_distribution_payload_rejects_runtime_bundle_mismatch(tmp_path):
    n = 2
    frame = pd.DataFrame({
        "household_weight": np.ones(n),
        "household_market_income": np.arange(1, n + 1, dtype=float),
        "household_net_income": np.arange(8, n + 8, dtype=float),
        "employment_income": np.full(n, 20.0),
        "self_employment_income": np.full(n, 5.0),
        "long_term_capital_gains": np.full(n, 3.0),
        "short_term_capital_gains": np.full(n, 2.0),
        "taxable_interest_income": np.full(n, 1.0),
        "qualified_dividend_income": np.full(n, 1.0),
        "non_qualified_dividend_income": np.full(n, 1.0),
        "rental_income": np.full(n, 1.0),
    })
    path = tmp_path / "baseline.csv.gz"
    frame.to_csv(path, index=False, compression="gzip")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        """{
          "created_at": "2026-04-16T00:00:00+00:00",
          "year": 2026,
          "dataset_name": "enhanced_cps_2024",
          "analysis_fields": [
            "household_weight",
            "household_market_income",
            "household_net_income",
            "employment_income",
            "self_employment_income",
            "long_term_capital_gains",
            "short_term_capital_gains",
            "taxable_interest_income",
            "qualified_dividend_income",
            "non_qualified_dividend_income",
            "rental_income"
          ],
          "policyengine_bundle": {
            "policyengine_version": "3.4.4",
            "model_version": "1.636.2",
            "data_version": "1.73.0",
            "runtime_dataset": "enhanced_cps_2024",
            "runtime_dataset_uri": "hf://policyengine/policyengine-us-data/enhanced_cps_2024.h5@1.73.0"
          },
          "scenarios": [
            {
              "label": "Baseline",
              "shift_pct": 0,
              "filename": "baseline.csv.gz"
            }
          ]
        }"""
    )

    def factory(dataset=None):
        return _ManagedFakeSim(
            n,
            {
                "policyengine_version": "3.4.5",
                "model_version": "1.636.2",
                "data_version": "1.73.0",
                "runtime_dataset": dataset or "enhanced_cps_2024",
                "runtime_dataset_uri": "hf://policyengine/policyengine-us-data/enhanced_cps_2024.h5@1.74.0",
            },
        )

    try:
        build_income_distribution_payload(
            baseline_microdata_path=path,
            microdata_manifest_path=manifest_path,
            microsim_factory=factory,
        )
    except ValueError as error:
        assert "does not match the microdata manifest" in str(error)
    else:
        raise AssertionError("Expected runtime bundle mismatch to fail")


def test_income_distribution_payload_on_an_explicit_dataset(tmp_path, monkeypatch):
    # A sweep on a local file outside policyengine's release bundle: the
    # simulation loads the same file, and the payload counts service-business
    # income as labor income.
    n = 4
    columns = [
        "household_weight",
        "household_market_income",
        "household_net_income",
        "employment_income",
        "self_employment_income",
        "sstb_self_employment_income",
        *CAPITAL_INCOME_VARS,
    ]
    frame = pd.DataFrame({column: np.full(n, 1.0) for column in columns})
    frame["household_market_income"] = 100.0
    frame["sstb_self_employment_income"] = 30.0
    frame.to_csv(tmp_path / "baseline.csv.gz", index=False, compression="gzip")
    bundle = {"runtime_dataset": "data", "runtime_dataset_sha256": "a" * 64}
    manifest = {
        "year": 2026,
        "dataset_name": "data",
        "analysis_fields": columns,
        "policyengine_bundle": bundle,
        "scenarios": [{"label": "Baseline", "shift_pct": 0, "filename": "baseline.csv.gz"}],
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    made = []

    def factory(sha="a" * 64, **options):
        made.append(options)
        return _ManagedFakeSim(n, {**bundle, "runtime_dataset_sha256": sha})

    def build(microsim_factory):
        return build_income_distribution_payload(
            baseline_microdata_path=tmp_path / "baseline.csv.gz",
            microdata_manifest_path=tmp_path / "manifest.json",
            microsim_factory=microsim_factory,
            dataset="data.h5",
            allow_unmanaged=True,
        )

    payload = build(factory)
    assert made == [{"dataset": "data.h5", "allow_unmanaged": True}]
    labor = sum(group["components_b"]["labor"] for group in payload["market"]["groups"][:12])
    assert labor == pytest.approx(n * (1 + 1 + 30) / 1e9)
    # Another file under the same name doesn't pass.
    with pytest.raises(ValueError, match="dataset sha256"):
        build(lambda **options: factory(sha="b" * 64, **options))
    # Nor does a simulation that can't show which file it loaded.
    with pytest.raises(ValueError, match="dataset sha256: expected a+, got none recorded"):
        build(lambda **options: factory(sha=None, **options))
    with pytest.raises(ValueError, match="dataset name: expected data, got none recorded"):
        build(lambda **options: _ManagedFakeSim(n, {}))
    # An older policyengine names the local file, which is read instead.
    data = tmp_path / "data.h5"
    data.write_bytes(b"households")
    named = {"runtime_dataset": "data", "runtime_dataset_source": str(data)}
    manifest["policyengine_bundle"] = {
        **bundle, "runtime_dataset_sha256": hashlib.sha256(b"households").hexdigest()
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    assert build(lambda **options: _ManagedFakeSim(n, named)) == payload
    manifest["policyengine_bundle"] = bundle

    # The command passes both options on.
    seen = {}
    monkeypatch.setattr(
        breakdown, "build_income_distribution_payload", lambda **options: seen.update(options) or {}
    )
    monkeypatch.setattr(breakdown, "OUTPUT_PATH", str(tmp_path / "out.json"))
    breakdown.main(["--dataset", "data.h5", "--allow-unmanaged"])
    assert seen == {"dataset": "data.h5", "allow_unmanaged": True}


def test_a_listed_service_income_column_must_be_in_the_file():
    column = "sstb_self_employment_income"
    baseline = pd.DataFrame({name: [1.0] for name in breakdown.REQUIRED_BASELINE_COLUMNS})
    entry = {"filename": "baseline.csv.gz"}
    listed = {"analysis_fields": [*breakdown.REQUIRED_BASELINE_COLUMNS, column]}
    with pytest.raises(ValueError, match=f"missing required columns: {column}"):
        breakdown._validate_baseline_microdata(baseline, "baseline.csv.gz", listed, entry)
    breakdown._validate_baseline_microdata(
        baseline.assign(**{column: 0.0}), "baseline.csv.gz", listed, entry
    )
    # An export from before the column doesn't list it.
    older = {"analysis_fields": breakdown.REQUIRED_BASELINE_COLUMNS}
    breakdown._validate_baseline_microdata(baseline, "baseline.csv.gz", older, entry)
