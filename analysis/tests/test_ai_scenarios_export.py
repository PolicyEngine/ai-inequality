"""Tests for the AI scenario website export shape."""

import json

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

    def test_survey_inputs_are_carried_so_the_site_cannot_restate_them(self):
        row = _scenario_row()
        row["scenario"].update(annual_gdp_growth=0.033, target_labor_share=0.52)
        scenario = ai_scenarios_website_payload(_result(scenarios=[row]))["scenarios"][0]
        assert scenario["annualGdpGrowth"] == pytest.approx(0.033)
        assert scenario["targetLaborShare"] == pytest.approx(0.52)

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


class TestCheckpointKeysCarryScenarioInputs:
    """A resumed unit must have been computed from the inputs being asked for.

    The Budget Lab's 2026-10-09 revision changed the Moderate and Rapid labor
    shares but no scenario label. A store keyed by label alone would have
    handed the July cells back to a rerun on the revised inputs.
    """

    def test_same_label_different_inputs_get_different_keys(self):
        from analysis.ai_scenarios import CAPITAL_INCOME_VARS, build_scenario
        from analysis.compute_ai_scenarios import scenario_checkpoint_key

        revised = build_scenario("Rapid")
        july = build_scenario("Rapid", target_labor_share=0.513)
        assert revised.label == july.label
        assert scenario_checkpoint_key(
            "grid:Rapid / proportional", revised, CAPITAL_INCOME_VARS
        ) != scenario_checkpoint_key(
            "grid:Rapid / proportional", july, CAPITAL_INCOME_VARS
        )

    def test_key_is_deterministic(self):
        from analysis.ai_scenarios import CAPITAL_INCOME_VARS, build_scenario
        from analysis.compute_ai_scenarios import scenario_checkpoint_key

        first = scenario_checkpoint_key(
            "grid:x", build_scenario("Moderate"), CAPITAL_INCOME_VARS
        )
        second = scenario_checkpoint_key(
            "grid:x", build_scenario("Moderate"), tuple(CAPITAL_INCOME_VARS)
        )
        assert first == second
        assert first.startswith("grid:x@")

    def test_capital_scope_is_part_of_the_key(self):
        from analysis.ai_scenarios import (
            CAPITAL_INCOME_VARS,
            CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
            build_scenario,
        )
        from analysis.compute_ai_scenarios import scenario_checkpoint_key

        scenario = build_scenario("Slow")
        assert scenario_checkpoint_key(
            "u", scenario, CAPITAL_INCOME_VARS
        ) != scenario_checkpoint_key("u", scenario, CAPITAL_INCOME_VARS_EXCL_RETIREMENT)

    def test_a_label_only_match_is_recomputed_and_an_exact_match_is_reused(self):
        from analysis.ai_scenarios import CAPITAL_INCOME_VARS, build_scenario
        from analysis.compute_ai_scenarios import _run_one, scenario_checkpoint_key

        class Recomputed(Exception):
            pass

        def factory():
            raise Recomputed

        revised = build_scenario("Rapid")
        july = build_scenario("Rapid", target_labor_share=0.513)
        stale = {
            "grid:Rapid / proportional": {"revenue": "July, keyed by label"},
            scenario_checkpoint_key(
                "grid:Rapid / proportional", july, CAPITAL_INCOME_VARS
            ): {"revenue": "July, keyed by July inputs"},
        }
        args = (revised, {}, {}, factory, 2030, CAPITAL_INCOME_VARS, False)
        with pytest.raises(Recomputed):
            _run_one(
                *args,
                checkpoint=stale,
                checkpoint_key="grid:Rapid / proportional",
            )

        fresh = {
            scenario_checkpoint_key(
                "grid:Rapid / proportional", revised, CAPITAL_INCOME_VARS
            ): {"revenue": "revised"}
        }
        assert _run_one(
            *args, checkpoint=fresh, checkpoint_key="grid:Rapid / proportional"
        ) == {"revenue": "revised"}


class TestUnitBudget:
    """One simulation per process: the run stops before exceeding its budget."""

    def test_budget_counts_and_then_refuses(self):
        from analysis.compute_ai_scenarios import UnitBudget, UnitBudgetExhausted

        budget = UnitBudget(2)
        budget.spend()
        budget.spend()
        with pytest.raises(UnitBudgetExhausted):
            budget.spend()
        assert budget.spent == 2

    def test_no_limit_never_refuses(self):
        from analysis.compute_ai_scenarios import UnitBudget

        budget = UnitBudget(None)
        for _ in range(100):
            budget.spend()
        assert budget.spent == 100

    def test_resumed_units_do_not_spend_the_budget(self):
        from analysis.ai_scenarios import CAPITAL_INCOME_VARS, build_scenario
        from analysis.compute_ai_scenarios import (
            UnitBudget,
            UnitBudgetExhausted,
            _run_one,
            scenario_checkpoint_key,
        )

        def factory():
            raise AssertionError("a simulation started")

        scenario = build_scenario("Moderate")
        key = scenario_checkpoint_key("grid:x", scenario, CAPITAL_INCOME_VARS)
        budget = UnitBudget(0)
        args = (scenario, {}, {}, factory, 2030, CAPITAL_INCOME_VARS, False)
        assert _run_one(
            *args,
            checkpoint={key: {"ok": 1}},
            checkpoint_key="grid:x",
            unit_budget=budget,
        ) == {"ok": 1}
        # A unit not in the checkpoint is refused before any simulation starts.
        with pytest.raises(UnitBudgetExhausted):
            _run_one(*args, checkpoint={}, checkpoint_key="grid:x", unit_budget=budget)

    def test_main_exits_with_the_relaunch_status(self, monkeypatch, tmp_path):
        from analysis import compute_ai_scenarios as runner

        def exhausted(**kwargs):
            assert kwargs["max_new_units"] == 1
            raise runner.UnitBudgetExhausted

        monkeypatch.setattr(runner, "run_ai_scenarios", exhausted)
        status = runner.main(
            [
                "--max-new-units",
                "1",
                "--checkpoint",
                str(tmp_path / "c.jsonl"),
                "--output",
                str(tmp_path / "out.json"),
                "--no-website",
            ]
        )
        assert status == runner.EXIT_MORE_UNITS
        assert not (tmp_path / "out.json").exists()


class TestCheckpointKeysCoverTheShockSettings:
    def test_changing_the_shock_implementation_invalidates_a_unit(self, monkeypatch):
        from analysis import compute_ai_scenarios as runner

        args = ("u", runner.build_scenario("Rapid"), runner.CAPITAL_INCOME_VARS)
        key = runner.scenario_checkpoint_key(*args)
        monkeypatch.setattr(runner, "SHOCK_REVISION", runner.SHOCK_REVISION + 1)
        assert runner.scenario_checkpoint_key(*args) != key

    def test_year_is_part_of_the_key(self):
        from analysis.ai_scenarios import CAPITAL_INCOME_VARS, build_scenario
        from analysis.compute_ai_scenarios import scenario_checkpoint_key

        scenario = build_scenario("Rapid")
        assert scenario_checkpoint_key(
            "u", scenario, CAPITAL_INCOME_VARS, 2030
        ) != scenario_checkpoint_key("u", scenario, CAPITAL_INCOME_VARS, 2031)

    def test_baseline_key_depends_on_year_and_capital_set(self):
        from analysis.ai_scenarios import (
            CAPITAL_INCOME_VARS,
            CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
        )
        from analysis.compute_ai_scenarios import BASELINE_KEY, baseline_checkpoint_key

        key = baseline_checkpoint_key(2030, CAPITAL_INCOME_VARS)
        assert key.startswith(f"{BASELINE_KEY}@")
        assert key != BASELINE_KEY
        assert key != baseline_checkpoint_key(2031, CAPITAL_INCOME_VARS)
        assert key != baseline_checkpoint_key(2030, CAPITAL_INCOME_VARS_EXCL_RETIREMENT)

    @pytest.mark.parametrize(
        "limit, checkpoint", [("0", "c.jsonl"), ("-1", "c.jsonl"), ("1", "none")]
    )
    def test_unit_limit_requires_positive_budget_and_checkpoint(
        self, limit, checkpoint, monkeypatch
    ):
        from analysis import compute_ai_scenarios as runner

        monkeypatch.setattr(runner, "run_ai_scenarios", lambda **kwargs: pytest.fail())
        with pytest.raises(SystemExit) as raised:
            runner.main(["--max-new-units", limit, "--checkpoint", checkpoint])
        assert raised.value.code == 2


@pytest.mark.parametrize(
    "version, shares, factor",
    [
        ("v1.0.0", {"Slow": 0.550, "Moderate": 0.538, "Rapid": 0.513}, 1.0976),
        ("v1.0.1", {"Slow": 0.550, "Moderate": 0.540, "Rapid": 0.520}, 1.022 * 1.018**4),
    ],
)
def test_all_units_follow_the_selected_inputs(monkeypatch, version, shares, factor):
    from analysis import compute_ai_scenarios as runner

    baseline = {"row": {}, "revenue": {}, "states": {}, "metadata": {}}
    key = runner.baseline_checkpoint_key(2030, runner.CAPITAL_INCOME_VARS)
    monkeypatch.setattr(runner, "load_checkpoint", lambda *args: {key: baseline})
    monkeypatch.setattr(runner, "_run_one", lambda scenario, *a, **kw: scenario)
    result = runner.run_ai_scenarios(
        input_version=version,
        microsim_factory=lambda: pytest.fail("a simulation started"),
        dataset_sha256="a" * 64,
        factory_settings={},
    )
    assert result["metadata"]["budget_lab_version"] == version
    assert result["metadata"]["shock_revision"] == runner.SHOCK_REVISION
    assert result["metadata"]["output_revision"] == runner.OUTPUT_REVISION
    grid = result["scenarios"]
    realization = result["sensitivities"]["realization"]
    scope = result["sensitivities"]["capital_scope_excluding_retirement"]
    assert (len(grid), len(realization), len(scope)) == (12, 5, 3)
    for scenario in grid + realization + scope:
        assert scenario.target_labor_share == shares[scenario.name]
        assert scenario.cbo_growth_factor == factor


def test_july_comparison_uses_separate_files_and_leaves_site_alone(monkeypatch, tmp_path):
    from analysis import compute_ai_scenarios as runner

    def fake_run(**kwargs):
        assert kwargs["input_version"] == "v1.0.0"
        assert kwargs["checkpoint_path"] == runner.JULY_CHECKPOINT_PATH
        assert kwargs["checkpoint_path"] != runner.CHECKPOINT_PATH
        return _result()

    monkeypatch.setattr(runner, "run_ai_scenarios", fake_run)
    monkeypatch.setattr(runner, "JULY_OUTPUT_PATH", str(tmp_path / "july.json"))
    monkeypatch.setattr(runner, "OUTPUT_PATH", str(tmp_path / "current.json"))
    monkeypatch.setattr(runner, "WEBSITE_OUTPUT_PATH", str(tmp_path / "site.json"))
    assert runner.main(["--inputs", "v1.0.0"]) == 0
    assert list(tmp_path.iterdir()) == [tmp_path / "july.json"]


def test_transfer_detail_resumes_one_simulation_at_a_time(monkeypatch, tmp_path):
    from analysis import compute_transfer_detail as detail

    runs = []

    def fake_sim():
        runs.append(1)
        return object()

    def fake_shock(sim, name, scenario, **kwargs):
        assert scenario.target_labor_share == 0.520
        return sim, {}

    totals = dict.fromkeys(["snap", "chip", *detail.AGGREGATES], 1.0)
    fingerprint = {"digest": "x", "dataset_sha256": "a" * 64}
    monkeypatch.setattr(detail, "managed_us_run", lambda **kwargs: (fake_sim, fingerprint))
    monkeypatch.setattr(detail, "apply_ai_scenario", fake_shock)
    monkeypatch.setattr(detail, "policyengine_bundle", lambda sim: {})
    monkeypatch.setattr(detail, "benefit_programs", lambda sim, year: ["snap"])
    monkeypatch.setattr(detail, "health_programs", lambda sim, year: ["chip"])
    monkeypatch.setattr(detail, "program_totals", lambda *args: totals)
    output = tmp_path / "detail.json"
    args = [
        "--checkpoint", str(tmp_path / "checkpoint.jsonl"),
        "--output", str(output),
        "--max-new-units", "1",
    ]
    for count in range(1, 4):
        assert detail.main(args) == detail.EXIT_MORE_UNITS
        assert len(runs) == count
        assert not output.exists()
    assert detail.main(args) == 0
    assert len(runs) == 4
    assert output.exists()


def test_transfer_detail_saves_no_unit_without_every_amount(monkeypatch, tmp_path):
    from analysis import compute_transfer_detail as detail

    failing, amounts, runs = set(), {}, []

    def total(sim, variable, year):
        if variable in failing:
            raise RecursionError("too deep")
        return amounts.get(variable, 1.0)

    def fake_sim():
        runs.append(1)
        return object()

    fingerprint = {"digest": "x", "dataset_sha256": "a" * 64}
    monkeypatch.setattr(detail, "managed_us_run", lambda **kwargs: (fake_sim, fingerprint))
    monkeypatch.setattr(detail, "apply_ai_scenario", lambda sim, *args, **kwargs: (sim, {}))
    monkeypatch.setattr(detail, "count_tanf_once", lambda *args: None)
    monkeypatch.setattr(detail, "policyengine_bundle", lambda sim: {})
    monkeypatch.setattr(detail, "benefit_programs", lambda sim, year: ["snap", "wic"])
    monkeypatch.setattr(detail, "health_programs", lambda sim, year: ["chip"])
    monkeypatch.setattr(detail.health_tanf, "ptc_in_credit_lines", lambda sim, year: True)
    monkeypatch.setattr(detail.fiscal, "repays_advance_ptc", lambda sim, year: True)
    monkeypatch.setattr(detail, "_sum", total)
    store, output = tmp_path / "checkpoint.jsonl", tmp_path / "detail.json"

    def run():
        return detail.run(verbose=False, output_path=str(output), checkpoint_path=str(store))

    premium, repaid = detail.health_tanf.PTC_IN_FORCE, detail.fiscal.REPAID_ADVANCE_PTC
    failing.update(("snap", "wic", premium, repaid))
    named = f"no total for snap: RecursionError.*; wic: Rec.*; {premium}: Rec.*; {repaid}: Rec"
    with pytest.raises(RuntimeError, match=named):
        run()
    failing.clear()
    amounts["wic"] = float("nan")
    with pytest.raises(RuntimeError, match="no total for wic: nan"):
        run()
    assert not store.exists() and not output.exists()
    amounts.clear()
    runs.clear()
    run()
    assert len(runs) == 4
    # A unit an earlier run saved with a hole runs again; the others don't.
    lines = [json.loads(line) for line in store.read_text().splitlines()]
    credits = "household_refundable_tax_credits"
    assert lines[0]["payload"][credits] == -1.0  # 1 less the premium and the repaid credit.
    runs.clear()
    run()
    assert not runs
    for index in (0, len(lines) - 1):
        whole = lines[index]["payload"]
        assert {premium, repaid, f"{credits}_model"} < whole.keys()
        for name in whole:
            without = {key: value for key, value in whole.items() if key != name}
            for holed in ({}, None, without, {**whole, name: None}, {**whole, name: float("inf")}):
                saved = [dict(line) for line in lines]
                saved[index]["payload"] = holed
                store.write_text("".join(json.dumps(line) + "\n" for line in saved))
                runs.clear()
                found = run()
                assert len(runs) == 1, (index, name, holed)
                last = found["scenarios"][detail.VARIANTS[-1]]["totals"]
                assert found["baseline_totals"] == last == whole


@pytest.mark.parametrize("version", ["v1.0.0", "v1.0.1"])
def test_site_compares_rapid_on_the_matching_federal_basis(monkeypatch, version):
    import pandas as pd
    from analysis import reconcile_budget_lab as bridge

    expected = bridge.THEIRS_PATH if version == "v1.0.1" else bridge.JULY_WORKBOOK

    def grid(path):
        assert path == expected
        return pd.DataFrame(
            {
                "macro_cit_delta": [15.0, 35.0],
                "revenues_income_tax": [50.0, 40.0],
                "outlays_tax_credits": [5.0, 4.0],
                "revenues_payroll_tax": [6.0, 3.0],
                "full_year_pretax_income": [200.0, 100.0],
                "full_year_aftertax_income": [140.0, 55.0],
            },
            index=["ai_R_F_S0_V1", "ai_R_R_S0_V1"],
        )

    monkeypatch.setattr(bridge, "load_theirs", grid)
    fixed, forecast = _scenario_row(), _scenario_row()
    fixed["scenario"].update(hold_shares_fixed=True, inequality="none")
    for row, tax in ((fixed, 180), (forecast, 80)):
        row.update(
            fed_income_tax_change_b=tax,
            payroll_change_b=10,
            refundable_credits_change_b=8,
            state_refundable_credits_change_b=3,
        )
    result = _result(scenarios=[fixed, forecast], metadata={"budget_lab_version": version})
    metadata = ai_scenarios_website_payload(result)["metadata"]
    assert metadata["budgetLabVersion"] == version
    assert metadata["rapidFederalKeptPct"] == 60  # (80 + 5 + 35) / (180 + 5 + 15)
    assert metadata["rapidFederalTax"] == {
        "oursFullYear": 85.0,  # 80 + 10 - (8 - 3)
        "budgetLabFullYear": 49.0,  # 100 - 55 + 3 / 0.75
        "budgetLabPublishedFiscalYear": 39.0,  # 40 - 4 + 3
    }


def test_general_income_tax_counts_dependents_once():
    from analysis import emit_paper_values as paper

    older = _scenario_row(fed_income_tax_change_b=80)
    current = dict(older, dependent_income_tax_change_b=-3)
    rows = [older, current]
    payload = ai_scenarios_website_payload(_result(scenarios=rows))
    assert [row["incomeTaxChange"] for row in payload["scenarios"]] == [80, 77]
    assert [paper.scenario_federal_income_tax(row) for row in rows] == [80, 77]
    assert current["fed_income_tax_change_b"] == 80
