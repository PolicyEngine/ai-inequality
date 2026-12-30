"""``ingest_rerun`` takes one complete rerun and refuses anything else.

The artifacts here are small and made up: every case has the scenario inputs
this code builds, two states and round amounts. No test runs a model.
"""

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from analysis import ingest_rerun as ingest
from analysis import reconcile_budget_lab as bridge
from analysis.ai_scenarios import (
    CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    build_scenario,
    default_scenario_grid,
)

ROOT = Path(__file__).resolve().parents[2]
SENSITIVITIES = ("sep_sensitivity.json", "data_sensitivity.json")
BEFORE_FIXES = Path(ingest.BEFORE_FIXES).name
SCENARIOS, MEDICARE = ("123", "c" * 40), ("456", "d" * 40)
RUN = ingest.RUN_URL + SCENARIOS[0]
OCTOBER = "r2-october/ai_scenarios.json"
JULY = "r2-july/ai_scenarios_v1_0_0_inputs.json"


def test_the_revision_is_the_one_the_published_run_recorded():
    # The runner's own has moved on, and this script takes that run alone.
    with open(ingest.os.path.join(ingest.ROOT, "analysis/outputs/ai_scenarios.json")) as file:
        assert json.load(file)["metadata"]["shock_revision"] == ingest.SHOCK_REVISION


def _row(scenario):
    return {
        "scenario": scenario.to_dict(),
        "state_deltas": {
            code: {"state_net_change_b": 1.5, "federal_tax_change_b": 2.0}
            for code in ("CA", "NY")
        },
        "spm_poverty_rate": 0.13,
        "total_rev_change_b": 100.0,
        "fed_income_tax_change_b": 80.0,
        "refundable_credits_change_b": 0.0,
        "state_refundable_credits_change_b": 0.0,
        "payroll_change_b": 10.0,
        "benefits_change_b": -2.0,
        "identity_residual_b": 2e-5,
        **dict.fromkeys(ingest.PAYROLL_LINES.values(), 2.0),
    }


def _metadata(version="v1.0.1"):
    return {
        "budget_lab_version": version,
        "shock_revision": ingest.SHOCK_REVISION,
        "country_model_version": ingest.PACKAGES["policyengine-us"],
        "certified_data_build_id": ingest.JULY_BUILD,
        "certified_data_artifact_sha256": ingest.JULY_SHA256,
        "corporate_tax_scope_note": "an old note",
        "runtime_fingerprint": {"packages": dict(ingest.PACKAGES)},
    }


def _run(labels=ingest.GRID, version="v1.0.1"):
    def row(scenario):
        if version == "v1.0.0":
            scenario = replace(
                scenario,
                target_labor_share=ingest.JULY_TARGET_LABOR_SHARES[scenario.name],
                cbo_growth_factor=ingest.JULY_CBO_GROWTH_FACTOR,
            )
        return _row(scenario)

    grid = {s.label: s for s in default_scenario_grid()}
    full = labels is ingest.GRID
    realized = [
        row(build_scenario("Rapid", inequality="proportional", realization_rate=rate))
        for rate in ingest.REALIZATION_SWEEP
    ]
    scope = [
        {
            **row(build_scenario(name, inequality="proportional")),
            "diagnostics": {
                "capital_income_vars": list(CAPITAL_INCOME_VARS_EXCL_RETIREMENT)
            },
        }
        for name in ("Slow", "Moderate", "Rapid")
    ]
    return {
        "year": 2030,
        "metadata": _metadata(version),
        "baseline": {
            "spm_poverty_rate": 0.12,
            "context": {"positive_capital_income_t": 5.0, "positive_labor_income_t": 16.0},
        },
        "scenarios": [row(grid[label]) for label in labels],
        "sensitivities": {
            "realization": realized,
            "capital_scope_excluding_retirement": scope,
        }
        if full
        else {},
    }


def _edit_record(variant):
    if variant == "sep":
        return {"sep": {"factor": 0.5, "total_b": 2.4}}
    if variant in ingest.SCALED:
        return {
            "scaled": {
                name: {"before_b": 2.0, "factor": 0.5, "after_b": ingest.SCALED_TO_B[name]}
                for name in ingest.SCALED[variant][1]
            }
        }
    return {"variant": variant}


@pytest.fixture
def artifacts(tmp_path):
    folder = tmp_path / "artifacts"

    def put(job, name, doc):
        path = folder / job / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc))
        (path.parent / "fix_sha256").write_text(ingest.FIX_PATCH_SHA256 + "\n")
        (path.parent / "code.diff").write_text("index 1234567..89abcde 100644\n+fix\n")

    put("r2-october", "ai_scenarios.json", _run())
    states = {
        "scope_note": "an old note",
        "metadata": {},
        "states": [
            {
                "state": code,
                "deltas_b": dict.fromkeys(ingest.VARIANTS, 1.5),
                "modelled_base_kind": kind,
            }
            for code, kind in (("NY", "broad"), ("CA", "capital_only"))
        ],
    }
    put("r2-october", "state_exposure.json", states)
    put("r2-july", "ai_scenarios_v1_0_0_inputs.json", _run(version="v1.0.0"))
    transfers = {
        "metadata": {**_metadata(), "benefit_programs_sum_residual_b": 0.0},
        "scenarios": {
            v: {"deltas_b": {"household_benefits": -2.0}} for v in ingest.VARIANTS
        },
    }
    put("r2-transfers", "transfer_detail.json", transfers)
    for variant in ingest.DATA_TESTS:
        december = variant == "dec16" or variant in ingest.SCALED
        run = _run(ingest.GRID if variant in ("dec16", "sep") else ingest.FIVE_CASES)
        run["sensitivity"] = {
            "data": _edit_record(variant),
            "source_sha256": (
                ingest.DECEMBER_SHA256 if december else ingest.JULY_SHA256
            ),
            "analysis_commit": ingest.ANALYSIS_COMMIT,
            "run": RUN,
            "run_date": "2026-12-22T00:00:00Z",
        }
        put(f"r2-{variant}", "ai_scenarios.json", run)
        put(f"r2-{variant}", "data.json", _edit_record(variant))
    old = json.loads((ROOT / "analysis/outputs/data_sensitivity.json").read_text())
    once = _run()
    once["baseline"]["context"] = {
        "positive_capital_income_t": 5.0 / 1.0347,
        "positive_labor_income_t": 16.0 / 1.0347,
    }
    once["sensitivity"] = {
        "data": {"variant": "july-per-capita"},
        "source_sha256": ingest.JULY_SHA256,
        "analysis_commit": ingest.ANALYSIS_COMMIT,
        "run": ingest.RUN_URL + MEDICARE[0],
    }
    put("pop-july-per-capita", "ai_scenarios.json", once)
    noise = {
        **dict.fromkeys(old["sampling"], 7.0),
        "change_points": 1.0,
        "run": RUN,
        "analysis_commit": ingest.ANALYSIS_COMMIT,
    }
    del noise["scenario"]
    put("r2-noise", "noise.json", noise)
    levels = {**dict.fromkeys(ingest.PAYROLL_LINES, 50.0), "additional_medicare_tax": 20.0}
    put("pop-medicare", "baseline.json", levels)
    for case in ("shares_fixed", *ingest.VARIANTS):
        totals = {**dict.fromkeys(ingest.PAYROLL_LINES, 52.0), "additional_medicare_tax": 23.0}
        put("pop-medicare", f"{case}.json", totals)
    return folder


@pytest.fixture
def root(tmp_path):
    """An output folder that holds only the files whose facts carry over."""
    outputs = tmp_path / "root" / "analysis" / "outputs"
    outputs.mkdir(parents=True)
    (tmp_path / "root" / "src" / "data").mkdir(parents=True)
    for name in (*SENSITIVITIES, BEFORE_FIXES):
        shutil.copy(ROOT / "analysis" / "outputs" / name, outputs)
    return tmp_path / "root"


def _ingest(artifacts, root, *extra):
    runs = ["--scenarios", *SCENARIOS, "--medicare", *MEDICARE]
    return ingest.main([str(artifacts), *runs, "--root", str(root), *extra])


def _files(root):
    return {p.name: p.read_text() for p in root.rglob("*.json")}


def test_a_complete_rerun_is_written(artifacts, root):
    before = json.loads(_files(root)["data_sensitivity.json"])
    assert _ingest(artifacts, root) == 0
    files = {name: json.loads(text) for name, text in _files(root).items()}
    assert len(files) == 11

    for name, doc in files.items():
        if name in (BEFORE_FIXES, "fix_sizes.json"):
            continue
        if name == "aiScenariosData.json":  # built from ai_scenarios.json
            assert doc["metadata"]["corporateTaxScopeNote"] == (
                ingest.CORPORATE_TAX_SCOPE_NOTE
            )
            continue
        code = doc if name in SENSITIVITIES else doc["metadata"]
        run_id, commit = MEDICARE if "medicare" in name else SCENARIOS
        assert code["analysis_commit"] == ingest.ANALYSIS_COMMIT
        assert code["fix_patch_sha256"] == ingest.FIX_PATCH_SHA256
        assert (code["cloud_commit"], code["run"]) == (commit, ingest.RUN_URL + run_id)
    assert files["stateExposureData.json"] == files["state_exposure.json"]
    kinds = [state["modelled_base_kind"] for state in files["state_exposure.json"]["states"]]
    assert kinds == ["broad", "narrow"]

    data, later = files["data_sensitivity.json"], before["later_build"]
    for fact in ("rental_and_royalty_2024_net_b", "self_employment_2024", "build"):
        assert data["later_build"][fact] == later[fact]
    assert data["later_build"]["run"] == RUN
    changes = [r["total_rev_change_b"] for r in data["later_build"]["scenarios"]]
    assert changes == [100.0] * 12
    assert data["sampling"]["interval_95_points"] == 7.0
    totals = data["later_build"]["budget_lab_accounting_rapid_expansive_b"]
    theirs = bridge.their_side(bridge.load_theirs(bridge.THEIRS_PATH).loc["ai_R_R_S3_V1"])
    assert totals["period"] == bridge.FULL_YEAR
    assert totals["theirs"] == theirs["full_year"]["total"]
    three = data["later_build"]["budget_lab_accounting_rapid_b"]
    assert len(three) == 3 and three["expansive"] == totals["dec16"]
    for test in data["later_build"]["scaled_to_july"].values():
        if isinstance(test, dict):
            by_case = test["budget_lab_accounting_rapid_b"]
            assert by_case.keys() == three.keys()
            assert by_case["expansive"] == test["budget_lab_accounting_rapid_expansive_b"]

    sizes = files["fix_sizes.json"]["fixes"]
    assert sizes["population_growth"]["income_excess_pct"] == pytest.approx(3.47)
    assert sizes["population_growth"]["after"]["run"] == ingest.RUN_URL + MEDICARE[0]
    rapid = sizes["population_growth"]["budget_lab_accounting_rapid_b"]
    assert rapid["period"] == bridge.FULL_YEAR
    assert rapid["theirs"]["expansive"] == theirs["full_year"]["total"]
    for side in ("before", "after"):
        assert rapid[side]["expansive"] == totals["july"]
        assert rapid[side].keys() == rapid["theirs"].keys() and len(rapid[side]) == 3
    assert sizes["code_errors"]["largest_moves"]["revenue_b"] > 0

    amounts = bridge.load_additional_medicare(
        files["ai_scenarios.json"],
        root / "analysis" / "outputs" / "additional_medicare_tax.json",
    )
    assert amounts == {f"Rapid / {case}": 3.0 for case in bridge.CASES}


def test_state_taxes_get_the_national_fields_name(artifacts, root):
    assert _ingest(artifacts, root) == 0
    for name in ("ai_scenarios.json", "ai_scenarios_v1_0_0_inputs.json"):
        doc = json.loads(_files(root)[name])
        tests = [row for rows in doc["sensitivities"].values() for row in rows]
        assert len(tests) == len(ingest.REALIZATION_SWEEP) + 3
        for row in doc["scenarios"] + tests:
            for state in row["state_deltas"].values():
                assert state == {"state_net_change_b": 1.5, "household_tax_change_b": 2.0}


def _set_rapid_taxes(folder, job, base):
    """Give the job's Rapid cases their own taxes; return each case's parts by hand."""
    path = folder / job / "ai_scenarios.json"
    doc = json.loads(path.read_text())
    parts = {}
    for spread, case in enumerate(ingest.VARIANTS):
        row = ingest.rapid(doc, case)
        tax, credits, state_credits = base + 10.0 * spread, base / 4 + spread, base / 16
        payroll = [base / 8 + line + spread for line in range(5)]
        row.update(
            fed_income_tax_change_b=tax,
            refundable_credits_change_b=credits,
            state_refundable_credits_change_b=state_credits,
            payroll_change_b=sum(payroll),
            **dict(zip(ingest.PAYROLL_LINES.values(), payroll, strict=True)),
        )
        parts[case] = {"iit_net": tax - (credits - state_credits), "payroll": sum(payroll)}
    path.write_text(json.dumps(doc))
    return parts


def test_each_runs_parts_and_totals_come_from_its_own_taxes(artifacts, root):
    jobs = ("r2-dec16", "r2-rent", "r2-gains", "r2-rent-gains", "pop-july-per-capita")
    by_hand = {
        job: _set_rapid_taxes(artifacts, job, 160.0 + 16 * i) for i, job in enumerate(jobs)
    }
    assert _ingest(artifacts, root) == 0
    files = {name: json.loads(text) for name, text in _files(root).items()}
    later = files["data_sensitivity.json"]["later_build"]
    cut = later["scaled_to_july"]
    once = files["fix_sizes.json"]["fixes"]["population_growth"]
    name = "budget_lab_accounting_rapid"
    written = {
        "r2-dec16": (later[f"{name}_parts_b"], later[f"{name}_b"]),
        "r2-rent": (cut["rent"][f"{name}_parts_b"], cut["rent"][f"{name}_b"]),
        "r2-gains": (cut["gains"][f"{name}_parts_b"], cut["gains"][f"{name}_b"]),
        "r2-rent-gains": (
            cut["rent_and_gains"][f"{name}_parts_b"],
            cut["rent_and_gains"][f"{name}_b"],
        ),
        "pop-july-per-capita": (once[f"{name}_parts_b"]["after"], once[f"{name}_b"]["after"]),
    }
    grid = bridge.load_theirs(bridge.THEIRS_PATH)
    for job, (parts, totals) in written.items():
        assert parts.keys() == totals.keys() == set(ingest.VARIANTS)
        for case, expected in by_hand[job].items():
            cit = grid.loc[f"ai_R_R_{bridge.LABOR[case]}_V1", "macro_cit_delta"]
            assert parts[case] == pytest.approx({**expected, "cit": cit}), (job, case)
            total = expected["iit_net"] + expected["payroll"] + cit
            assert totals[case] == pytest.approx(total), (job, case)


def test_check_writes_nothing(artifacts, root):
    before = _files(root)
    assert _ingest(artifacts, root, "--check") == 0
    assert _files(root) == before


def _change(path, *keys, value):
    def apply(folder):
        doc = json.loads((folder / path).read_text())
        target = doc
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value
        (folder / path).write_text(json.dumps(doc))

    return apply


def _write(path, text):
    return lambda folder: (folder / path).write_text(text)


def _truncate(path):
    def apply(folder):
        text = (folder / path).read_text()
        (folder / path).write_text(text[: len(text) // 2])

    return apply


def _drop_case(folder):
    doc = json.loads((folder / "r2-wide/ai_scenarios.json").read_text())
    doc["scenarios"].pop()
    (folder / "r2-wide/ai_scenarios.json").write_text(json.dumps(doc))


def _swap_edit(folder):
    rent = _edit_record("rent")
    _change("r2-gains/ai_scenarios.json", "sensitivity", "data", value=rent)(folder)
    _write("r2-gains/data.json", json.dumps(rent))(folder)


def _add_unpatched_job(folder):
    shutil.copytree(folder / "r2-july", folder / "pop-dec16-per-capita")
    (folder / "pop-dec16-per-capita" / "fix_sha256").write_text("b" * 64)


def _wrong_target(folder):
    rent = _edit_record("rent")
    rent["scaled"]["rental_income"]["after_b"] = 150.0
    _change("r2-rent/ai_scenarios.json", "sensitivity", "data", value=rent)(folder)
    _write("r2-rent/data.json", json.dumps(rent))(folder)


def _drop_interval(folder):
    doc = json.loads((folder / NOISE).read_text())
    del doc["interval_95_points"]
    (folder / NOISE).write_text(json.dumps(doc))


def _another_patch_everywhere(folder):
    for path in folder.glob("*/fix_sha256"):
        path.write_text("b" * 64)


NOISE = "r2-noise/noise.json"
FAULTS = {
    "population growth still counted twice": (
        _change(
            "pop-july-per-capita/ai_scenarios.json",
            *("baseline", "context", "positive_labor_income_t"),
            value=16.0,
        ),
        "not by the population growth",
    ),
    "missing case": (_drop_case, "r2-wide: scenarios are"),
    "missing job": (lambda f: shutil.rmtree(f / "r2-rent"), "no folder for r2-rent"),
    "missing file": (lambda f: (f / NOISE).unlink(), "r2-noise/noise.json"),
    "truncated file": (_truncate(OCTOBER), "r2-october/ai_scenarios.json"),
    "not a number": (
        _change(OCTOBER, "scenarios", 0, "total_rev_change_b", value=float("nan")),
        "holds NaN",
    ),
    "another patch": (_write("r2-sep/fix_sha256", "b" * 64), "different patches"),
    "another patch in a job we don't write": (_add_unpatched_job, "different patches"),
    "another patch in every job": (_another_patch_everywhere, "the jobs applied patch bbb"),
    "a data test in the main run's place": (
        lambda f: shutil.copy(f / "r2-sep/ai_scenarios.json", f / OCTOBER),
        "r2-october: holds a sensitivity test",
    ),
    "an edited baseline in the main run's place": (
        _write("r2-october/data.json", "{}"),
        "r2-october: holds a sensitivity test",
    ),
    "a missing sampling figure": (_drop_interval, "no interval_95_points"),
    "another scaling target": (_wrong_target, "r2-rent: data.json describes another edit"),
    "realized shares of another scenario": (
        _change(OCTOBER, "sensitivities", "realization", 1, "scenario", "name", value="Slow"),
        "realization rows have other inputs",
    ),
    "retirement income left in": (
        _change(
            OCTOBER,
            *("sensitivities", "capital_scope_excluding_retirement", 2),
            *("diagnostics", "capital_income_vars"),
            value=["taxable_pension_income"],
        ),
        "Rapid still counts retirement income",
    ),
    "no patch hash": (_write("r2-sep/fix_sha256", ""), "bad fix_sha256"),
    "another code base": (
        _write("r2-july/code.diff", "index 7654321..89abcde 100644\n+fix\n"),
        "different code",
    ),
    "another commit": (_change(NOISE, "analysis_commit", value="0" * 40), "commit is"),
    "another shock": (_change(JULY, "metadata", "shock_revision", value=1), "revision is 1"),
    "another model": (
        _change(OCTOBER, "metadata", "country_model_version", value="2.0.0"),
        "country_model_version is '2.0.0'",
    ),
    "another package": (
        _change(
            "r2-transfers/transfer_detail.json",
            *("metadata", "runtime_fingerprint", "packages", "policyengine-core"),
            value="3.30.4",
        ),
        "r2-transfers: ran",
    ),
    "other data": (
        _change("r2-dec16/ai_scenarios.json", "sensitivity", "source_sha256", value="0"),
        "r2-dec16: source_sha256",
    ),
    "other inputs": (
        _change(OCTOBER, "scenarios", 3, "scenario", "target_labor_share", value=0.5),
        "Slow / expansive has other inputs",
    ),
    "another edit": (_swap_edit, "r2-gains: data.json describes another edit"),
    "broken sum": (
        _change(OCTOBER, "sensitivities", "realization", 1, "identity_residual_b", value=0.002),
        "off by $0.002B",
    ),
    "medicare from another run": (
        _change("pop-medicare/expansive.json", "self_employment_tax", value=53.0),
        "expansive self_employment_tax",
    ),
}


@pytest.mark.parametrize("fault,message", FAULTS.values(), ids=FAULTS)
def test_a_fault_is_refused_and_nothing_is_written(artifacts, root, capsys, fault, message):
    before = _files(root)
    fault(artifacts)
    assert _ingest(artifacts, root) == 1
    error = capsys.readouterr().err
    assert error.startswith("Refused: ") and message in error
    assert _files(root) == before


def test_an_abbreviated_commit_is_refused(artifacts, root, capsys):
    runs = ["--scenarios", "123", "9ef54bc", "--medicare", *MEDICARE]
    assert ingest.main([str(artifacts), *runs, "--root", str(root)]) == 1
    assert "full commit" in capsys.readouterr().err


@pytest.mark.parametrize(
    "path",
    [
        "analysis/outputs/ai_scenarios.json",
        "analysis/outputs/sep_sensitivity.json",
        "analysis/outputs/data_sensitivity.json",
        "src/data/aiScenariosData.json",
        "src/data/stateExposureData.json",
    ],
)
def test_dump_keeps_a_files_layout(path):
    text = (ROOT / path).read_text()
    assert ingest.dump(json.loads(text), text) == text
