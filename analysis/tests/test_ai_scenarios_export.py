"""Tests for the AI scenario website export shape."""

import pytest

from analysis.website_exports import (
    AI_SCENARIO_DESCRIPTION,
    ai_scenarios_website_payload,
)


def _scenario_row(label="Rapid / proportional", **overrides):
    row = {
        "scenario": {
            "name": "Rapid",
            "label": label,
            "inequality": "proportional",
            "hold_shares_fixed": False,
            "realization_rate": 1.0,
            "gdp_growth": 0.0717,
            "capital_growth": 0.1728,
            "labor_growth": -0.0094,
            "inequality_lambda": 1.0,
        },
        "diagnostics": {"labor_crossover_income": None},
        "total_rev_change_b": 205.7,
        "fed_income_tax_change_b": 180.2,
        "payroll_change_b": -16.1,
        "fed_capital_gains_tax_change_b": 40.0,
        "benefits_change_b": 3.2,
        "refundable_credits_change_b": -1.1,
        "state_tax_change_b": 22.4,
        "snap_change_b": 1.0,
        "eitc_change_b": -0.4,
        "market_income_change_b": 764.0,
        "net_income_change_b": 558.3,
        "spm_poverty_rate": 0.1258,
        "net_gini": 0.4644,
        "market_gini": 0.5200,
        "net_top_1_share": 0.1400,
        "net_top_10_share": 0.3100,
        "net_bottom_20_share": 0.0400,
        "decile_shares": [0.01 * i for i in range(1, 11)],
    }
    row.update(overrides)
    return row


def _result(**overrides):
    result = {
        "year": 2030,
        "metadata": {
            "corporate_tax_scope_note": "no corporate tax",
            "policyengine_version": "4.22.3",
            "country_model_package": "policyengine-us",
            "country_model_version": "1.764.6",
            "data_package": "populace-data",
            "data_version": "0.1.0",
            "dataset_name": "populace_us_2024",
            "certified_data_build_id": "build-id",
            "capital_income_vars": ["long_term_capital_gains"],
        },
        "baseline": {
            "spm_poverty_rate": 0.1250,
            "net_gini": 0.4570,
            "market_gini": 0.5150,
            "net_top_1_share": 0.1350,
            "decile_shares": [0.01 * i for i in range(1, 11)],
            "context": {"modelled_labor_share": 0.7507},
        },
        "scenarios": [_scenario_row()],
        "sensitivities": {"realization": [_scenario_row("Rapid / realization 50%")]},
    }
    result.update(overrides)
    return result


class TestAIScenarioPayload:
    def test_carries_year_and_description(self):
        payload = ai_scenarios_website_payload(_result())
        assert payload["year"] == 2030
        assert payload["metadata"]["year"] == 2030
        assert payload["metadata"]["description"] == AI_SCENARIO_DESCRIPTION

    def test_carries_provenance_so_charts_can_cite_the_build(self):
        metadata = ai_scenarios_website_payload(_result())["metadata"]
        assert metadata["countryModelVersion"] == "1.764.6"
        assert metadata["dataPackage"] == "populace-data"
        assert metadata["datasetName"] == "populace_us_2024"
        assert metadata["certifiedDataBuildId"] == "build-id"

    def test_scope_note_survives_into_the_payload(self):
        metadata = ai_scenarios_website_payload(_result())["metadata"]
        assert metadata["corporateTaxScopeNote"] == "no corporate tax"

    def test_scenario_fields_are_camel_cased(self):
        scenario = ai_scenarios_website_payload(_result())["scenarios"][0]
        assert scenario["revenueChange"] == pytest.approx(205.7)
        assert scenario["payrollChange"] == pytest.approx(-16.1)
        assert scenario["capitalGrowth"] == pytest.approx(0.1728)
        assert scenario["label"] == "Rapid / proportional"

    def test_poverty_and_gini_changes_are_computed_against_baseline(self):
        scenario = ai_scenarios_website_payload(_result())["scenarios"][0]
        assert scenario["povertyRateChange"] == pytest.approx(0.1258 - 0.1250)
        assert scenario["netGiniChange"] == pytest.approx(0.4644 - 0.4570)

    def test_baseline_block_carries_levels_and_context(self):
        baseline = ai_scenarios_website_payload(_result())["baseline"]
        assert baseline["povertyRate"] == pytest.approx(0.1250)
        assert baseline["context"]["modelled_labor_share"] == pytest.approx(0.7507)

    def test_sensitivities_are_serialized_with_the_same_shape(self):
        payload = ai_scenarios_website_payload(_result())
        realization = payload["sensitivities"]["realization"]
        assert len(realization) == 1
        assert realization[0]["label"] == "Rapid / realization 50%"
        assert "povertyRateChange" in realization[0]

    def test_missing_sensitivities_key_is_tolerated(self):
        payload = ai_scenarios_website_payload(_result(sensitivities=None))
        assert payload["sensitivities"] == {}

    def test_none_valued_fields_are_dropped(self):
        """A null crossover is the proportional case, not missing data."""
        scenario = ai_scenarios_website_payload(_result())["scenarios"][0]
        assert "laborCrossoverIncome" not in scenario

    def test_crossover_is_carried_when_present(self):
        row = _scenario_row()
        row["diagnostics"]["labor_crossover_income"] = 61_500.0
        payload = ai_scenarios_website_payload(_result(scenarios=[row]))
        assert payload["scenarios"][0]["laborCrossoverIncome"] == pytest.approx(
            61_500.0
        )

    def test_empty_scenario_list_produces_an_empty_payload_not_an_error(self):
        payload = ai_scenarios_website_payload(_result(scenarios=[]))
        assert payload["scenarios"] == []
        assert payload["baseline"]["povertyRate"] == pytest.approx(0.1250)


class TestCheckpointRoundTrip:
    """A run this long must not be all-or-nothing."""

    def test_append_then_load_round_trips(self, tmp_path):
        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        path = str(tmp_path / "checkpoint.jsonl")
        append_checkpoint(path, "grid:Rapid / proportional", {"revenue": 205.7})
        append_checkpoint(path, "realization:0.5", {"revenue": 110.0})

        loaded = load_checkpoint(path)
        assert loaded["grid:Rapid / proportional"] == {"revenue": 205.7}
        assert loaded["realization:0.5"] == {"revenue": 110.0}

    def test_missing_file_loads_as_empty(self, tmp_path):
        from analysis.compute_ai_scenarios import load_checkpoint

        assert load_checkpoint(str(tmp_path / "absent.jsonl")) == {}

    def test_none_path_is_a_no_op(self, tmp_path):
        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        append_checkpoint(None, "key", {"a": 1})
        assert load_checkpoint(None) == {}

    def test_torn_final_line_is_discarded_not_fatal(self, tmp_path):
        """A process killed mid-write leaves a partial line; resume anyway."""
        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        path = tmp_path / "checkpoint.jsonl"
        append_checkpoint(str(path), "grid:Slow / proportional", {"revenue": 5.9})
        with open(path, "a") as handle:
            handle.write('{"key": "grid:Moderate / propor')

        loaded = load_checkpoint(str(path))
        assert loaded == {"grid:Slow / proportional": {"revenue": 5.9}}

    def test_later_record_wins_for_a_repeated_key(self, tmp_path):
        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        path = str(tmp_path / "checkpoint.jsonl")
        append_checkpoint(path, "grid:Rapid / proportional", {"revenue": 1.0})
        append_checkpoint(path, "grid:Rapid / proportional", {"revenue": 2.0})
        assert load_checkpoint(path)["grid:Rapid / proportional"] == {"revenue": 2.0}

    def test_append_repairs_complete_line_missing_trailing_newline(self, tmp_path):
        """A complete JSON record missing '\\n' must survive a later append."""
        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        path = tmp_path / "checkpoint.jsonl"
        path.write_text(
            '{"key": "unit1", "payload": {"revenue": 1.0}, "fingerprint": "fp"}'
        )
        assert load_checkpoint(str(path), "fp") == {"unit1": {"revenue": 1.0}}

        append_checkpoint(str(path), "unit2", {"revenue": 2.0}, "fp")
        assert load_checkpoint(str(path), "fp") == {
            "unit1": {"revenue": 1.0},
            "unit2": {"revenue": 2.0},
        }

    def test_append_repairs_torn_partial_record_before_appending(self, tmp_path):
        """A torn trailing record must not swallow the next appended unit."""
        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        path = tmp_path / "checkpoint.jsonl"
        append_checkpoint(str(path), "unit1", {"revenue": 1.0}, "fp")
        with open(path, "ab") as handle:
            handle.write(b'{"key": "unit_torn", "payload": {"rev')

        assert load_checkpoint(str(path), "fp") == {"unit1": {"revenue": 1.0}}

        append_checkpoint(str(path), "unit2", {"revenue": 2.0}, "fp")
        assert load_checkpoint(str(path), "fp") == {
            "unit1": {"revenue": 1.0},
            "unit2": {"revenue": 2.0},
        }

    def test_append_and_load_survive_torn_utf8_tail(self, tmp_path):
        """A crash mid-UTF-8 character must not break load or the next append."""
        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        path = tmp_path / "checkpoint.jsonl"
        append_checkpoint(str(path), "unit1", {"revenue": 1.0}, "fp")
        with open(path, "ab") as handle:
            handle.write(b'{"key": "torn", "payload": "\xe2\x80')

        assert load_checkpoint(str(path), "fp") == {"unit1": {"revenue": 1.0}}
        append_checkpoint(str(path), "unit2", {"revenue": 2.0}, "fp")
        assert load_checkpoint(str(path), "fp") == {
            "unit1": {"revenue": 1.0},
            "unit2": {"revenue": 2.0},
        }

    def test_concurrent_appends_retain_every_unit(self, tmp_path):
        """Concurrent checkpoint writers must serialize without overwriting."""
        import concurrent.futures

        from analysis.compute_ai_scenarios import append_checkpoint, load_checkpoint

        path = str(tmp_path / "checkpoint.jsonl")
        total = 24

        def _write(i):
            append_checkpoint(path, f"unit:{i}", {"value": i, "pad": "x" * 200}, "fp")

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(_write, range(total)))

        loaded = load_checkpoint(path, "fp")
        assert len(loaded) == total
        for i in range(total):
            assert loaded[f"unit:{i}"]["value"] == i

    def test_failed_write_does_not_overwrite_concurrent_writer_on_close(
        self, tmp_path, monkeypatch
    ):
        """A one-time write error must not flush stale bytes over a later writer."""
        import errno
        import threading

        import analysis.compute_ai_scenarios as mod

        path = str(tmp_path / "checkpoint.jsonl")
        mod.append_checkpoint(path, "unit0", {"value": 0}, "fp")

        second_done = threading.Event()
        real_write_all = mod._write_all
        failed_once = {"done": False}

        def _fail_first_write(handle, data):
            if not failed_once["done"]:
                failed_once["done"] = True
                # Simulate a partial write followed by ENOSPC while a second
                # writer is already waiting on the same checkpoint file.
                handle.write(data[:10])
                t.start()
                raise OSError(errno.ENOSPC, "No space left on device")
            return real_write_all(handle, data)

        monkeypatch.setattr(mod, "_write_all", _fail_first_write)

        def _second_writer():
            mod.append_checkpoint(path, "unit2", {"value": 2}, "fp")
            second_done.set()

        t = threading.Thread(target=_second_writer)
        with pytest.raises(OSError) as exc_info:
            mod.append_checkpoint(path, "unit1", {"value": 1}, "fp")
        assert exc_info.value.errno == errno.ENOSPC
        t.join(timeout=5)
        assert second_done.is_set()

        loaded = mod.load_checkpoint(path, "fp")
        assert loaded == {"unit0": {"value": 0}, "unit2": {"value": 2}}

    def test_no_fcntl_fallback_does_not_truncate_concurrent_append_on_fsync_error(
        self, tmp_path, monkeypatch
    ):
        """Without fcntl locking, a failed fsync must not truncate another writer's row."""
        import errno

        import analysis.compute_ai_scenarios as mod

        path = str(tmp_path / "checkpoint.jsonl")
        mod.append_checkpoint(path, "unit0", {"value": 0}, "fp")

        monkeypatch.setattr(mod, "fcntl", None)
        real_write_all = mod._write_all
        injected = {"done": False}

        def _write_then_concurrent(handle, data):
            real_write_all(handle, data)
            if not injected["done"]:
                injected["done"] = True
                # Another writer completes before fsync fails.
                with open(path, "ab") as other:
                    other.write(
                        b'{"key": "unit_b", "payload": {"value": 99}, "fingerprint": "fp"}\n'
                    )

        def _fail_fsync(fd):
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(mod, "_write_all", _write_then_concurrent)
        monkeypatch.setattr(mod.os, "fsync", _fail_fsync)

        with pytest.raises(OSError):
            mod.append_checkpoint(path, "unit_a", {"value": 1}, "fp")

        loaded = mod.load_checkpoint(path, "fp")
        assert loaded["unit0"] == {"value": 0}
        assert loaded["unit_b"] == {"value": 99}

    def test_explicit_unlock_releases_lock_even_if_fd_duplicated(
        self, tmp_path, monkeypatch
    ):
        """Explicit LOCK_UN prevents an inherited/duplicated fd from holding LOCK_EX."""
        import fcntl
        import os

        import analysis.compute_ai_scenarios as mod

        path = str(tmp_path / "checkpoint.jsonl")
        dup_fds = []
        real_fsync = mod.os.fsync

        def _dup_during_fsync(fd):
            dup_fds.append(os.dup(fd))
            return real_fsync(fd)

        monkeypatch.setattr(mod.os, "fsync", _dup_during_fsync)
        try:
            mod.append_checkpoint(path, "unit0", {"value": 0}, "fp")
            assert len(dup_fds) == 1
            with open(path, "r+b") as fresh:
                fcntl.flock(fresh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fresh.fileno(), fcntl.LOCK_UN)
        finally:
            for fd in dup_fds:
                os.close(fd)
