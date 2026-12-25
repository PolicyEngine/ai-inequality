"""Tests for baseline income distribution breakdown payloads."""

import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from analysis import income_distribution_breakdown as breakdown
from analysis.constants import CAPITAL_INCOME_VARS
from analysis.income_distribution_breakdown import build_income_distribution_payload
from analysis.microdata_export import write_microdata_manifest
from analysis.run_record import dataset_sha256


class _FakeSim:
    """A simulation of the households in ``frame``, the export it should match."""

    def __init__(self, frame):
        self.n = len(frame)
        self.frame = frame

    def calculate(self, variable, period=None):
        if variable in self.frame:
            return self.frame[variable].to_numpy()
        values = {
            "household_benefits": np.full(self.n, 10.0),
            "household_refundable_tax_credits": np.full(self.n, 2.0),
            "household_tax_before_refundable_credits": np.full(self.n, 5.0),
        }
        return values[variable]


class _ManagedFakeSim(_FakeSim):
    def __init__(self, frame, bundle):
        super().__init__(frame)
        self.policyengine_bundle = bundle


def test_income_distribution_payload_splits_top_groups_and_net_components(tmp_path, monkeypatch):
    monkeypatch.setattr(breakdown, "_package_version", lambda name: f"test-{name}")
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

    sim = _FakeSim(frame)
    sim.dataset = SimpleNamespace(name="test_dataset")
    payload = build_income_distribution_payload(
        baseline_microdata_path=path,
        microdata_manifest_path=manifest_path,
        microsim_factory=lambda: sim,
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
            frame,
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
        return _ManagedFakeSim(frame, {**bundle, "runtime_dataset_sha256": sha})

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
    with pytest.raises(ValueError, match="dataset_sha256: expected"):
        build(lambda **options: factory(sha="b" * 64, **options))
    # Nor does a simulation that can't show which file it loaded.
    with pytest.raises(ValueError, match="dataset_sha256: expected 'a+', got None"):
        build(lambda **options: factory(sha=None, **options))
    with pytest.raises(ValueError, match="dataset_name: expected 'data', got None"):
        build(lambda **options: _ManagedFakeSim(frame, {}))
    # An older policyengine names the local file, which is read instead.
    data = tmp_path / "data.h5"
    data.write_bytes(b"households")
    named = {"runtime_dataset": "data", "runtime_dataset_source": str(data)}
    manifest["policyengine_bundle"] = {
        **bundle, "runtime_dataset_sha256": hashlib.sha256(b"households").hexdigest()
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    again = build(lambda **options: _ManagedFakeSim(frame, named))
    assert again["market"] == payload["market"]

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


@pytest.fixture
def exported(tmp_path):
    """An export the sweep's own writer records, and a build of the payload from it."""
    source = tmp_path / "data.h5"
    source.write_bytes(b"households")
    # policyengine 5.0.1 names the file and keeps no sha256 of it.
    bundle = {
        "policyengine_version": "5.0.1",
        "model_version": "1.764.6",
        "runtime_dataset": "data",
        "runtime_dataset_uri": "hf://policyengine/data.h5",
        "runtime_dataset_source": str(source),
        "net_income_excluded_benefits": ["head_start"],
        "runtime_packages": {"policyengine-core": "3.30.3"},
    }
    columns = [*breakdown.REQUIRED_BASELINE_COLUMNS, "sstb_self_employment_income"]
    frame = pd.DataFrame({column: np.arange(1.0, 5.0) for column in columns})
    frame.to_csv(tmp_path / "baseline.csv.gz", index=False, compression="gzip")
    write_microdata_manifest(
        tmp_path,
        {
            "dataset_name": "data",
            "dataset_uri": bundle["runtime_dataset_uri"],
            "dataset_sha256": dataset_sha256(bundle),
            "policyengine_bundle": bundle,
        },
        [{"label": "Baseline", "shift_pct": 0, "filename": "baseline.csv.gz"}],
    )

    def build(bundle=bundle, frame=frame):
        return build_income_distribution_payload(
            baseline_microdata_path=tmp_path / "baseline.csv.gz",
            microdata_manifest_path=tmp_path / "manifest.json",
            microsim_factory=lambda **options: _ManagedFakeSim(frame, bundle),
        )

    return SimpleNamespace(source=source, bundle=bundle, frame=frame, build=build, folder=tmp_path)


def test_the_export_and_the_simulation_must_share_a_data_file(exported):
    exported.build()
    # The same file in another place is the same data.
    moved = exported.folder / "moved.h5"
    moved.write_bytes(exported.source.read_bytes())
    exported.build({**exported.bundle, "runtime_dataset_source": str(moved)})
    # Another file under the same name isn't.
    exported.source.write_bytes(b"other households")
    with pytest.raises(ValueError, match="dataset_sha256: expected"):
        exported.build()


@pytest.mark.parametrize(
    "change, name",
    [
        ({"net_income_excluded_benefits": []}, "net_income_excluded_benefits"),
        ({"runtime_packages": None}, "runtime_packages"),
        ({"runtime_packages": {"policyengine-core": "3.30.4"}}, "runtime_packages"),
        ({"parameter_overrides": {"gov.x": 1.0}}, "parameter_overrides"),
        ({"model_version": "1.764.7"}, "model_version"),
    ],
)
def test_the_export_and_the_simulation_must_share_every_setting(exported, change, name):
    with pytest.raises(ValueError, match=f"policyengine_bundle.{name}: expected"):
        exported.build({**exported.bundle, **change})


def test_an_older_manifests_own_fields_are_compared(exported, monkeypatch):
    path = exported.folder / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest.update(policyengine_bundle=None, dataset_sha256=None)
    manifest.update(policyengine_us_version="1.764.6", policyengine_core_version="3.30.3")
    path.write_text(json.dumps(manifest))
    installed = {"policyengine-us": "1.764.6", "policyengine-core": "3.30.3"}
    monkeypatch.setattr(breakdown, "_package_version", installed.get)
    exported.build()
    installed["policyengine-core"] = "3.30.4"
    with pytest.raises(ValueError, match="policyengine_core_version: expected '3.30.3', got '3.30.4'"):
        exported.build()


@pytest.mark.parametrize(
    "column", ["household_weight", "household_market_income", "household_net_income"]
)
def test_the_simulation_must_give_each_household_the_exports_amounts(exported, column):
    # Whatever the records say, the payload adds the two row by row.
    other = exported.frame.copy()
    other[column] += [0.0, 0.0, 2.0, 0.0]
    with pytest.raises(ValueError, match=f"{column} differs from the export's for 1 of 4"):
        exported.build(frame=other)
    other[column] = np.nan
    with pytest.raises(ValueError, match=f"{column} differs from the export's for 4 of 4"):
        exported.build(frame=other)
    with pytest.raises(ValueError, match="holds 4 households, the simulation 3"):
        exported.build(frame=exported.frame[:3])


def test_rounding_on_another_processor_is_no_difference():
    baseline = pd.DataFrame(
        {
            "household_weight": [1000.0, 1000.0],
            "household_market_income": [40e6, 50e3],
            "household_net_income": [900.0, 40e3],
        }
    )
    now = baseline + np.array([[1e-4, 4.0, 4.0], [0.0, 0.004, 0.004]])
    breakdown._validate_same_households(baseline, _FakeSim(now))
    now["household_net_income"] = [900.0, 40e3 + 2]
    with pytest.raises(ValueError, match="household_net_income differs"):
        breakdown._validate_same_households(baseline, _FakeSim(now))


@pytest.mark.parametrize("digest_in_record", [True, False])
def test_an_explicit_local_file_may_move(tmp_path, digest_in_record):
    # policyengine writes such a file's path as its address too.
    def bundle(folder, content=b"households"):
        path = tmp_path / folder / "people.h5"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
        record = {
            "model_version": "2.247.2",
            "runtime_dataset": "people",
            "runtime_dataset_uri": str(path),
            "runtime_dataset_source": str(path),
        }
        if digest_in_record:  # policyengine 6 hashes the file itself
            record["runtime_dataset_sha256"] = dataset_sha256(record)
        return record

    here = bundle("here")
    manifest = {
        "dataset_name": "people",
        "dataset_uri": here["runtime_dataset_uri"],
        "dataset_sha256": dataset_sha256(here),
        "policyengine_bundle": here,
    }

    def validate(record, manifest=manifest):
        breakdown._validate_runtime_bundle(manifest, SimpleNamespace(policyengine_bundle=record))

    validate(here)
    validate(bundle("there"))
    with pytest.raises(ValueError, match="dataset_sha256: expected"):
        validate(bundle("other", b"other households"))
    with pytest.raises(ValueError, match="dataset_uri: expected"):
        validate({**bundle("there"), "runtime_dataset_uri": "hf://policyengine/people.h5"})
    # An older export that kept no digest can't say that a moved file is the same.
    old = {k: v for k, v in here.items() if k != "runtime_dataset_sha256"}
    unhashed = {**manifest, "dataset_sha256": None, "policyengine_bundle": old}
    validate(here, unhashed)
    with pytest.raises(ValueError, match="dataset_uri: expected"):
        validate(bundle("there"), unhashed)
