"""Which data file a result used: before a run, in its checkpoint and in its output.

Runs on small made-up files, and on stand-ins except where a test asks for the
real engine.
"""

import hashlib
import json
import os
import sys
import types
from types import SimpleNamespace

import pytest

from analysis import compute_ai_scenarios as scenarios
from analysis import compute_state_exposure as exposure
from analysis import compute_transfer_detail as detail
from analysis import data_source, emit_paper_values
from analysis import policyengine_runtime as runtime
from analysis.website_exports import ai_scenarios_website_payload

SHA, OTHER_SHA = "a" * 64, "b" * 64
CERTIFIED = "populace-us-2024-buildp-sparse-rmloss100-cae8640-20260728T011454Z"
FOLDER = "microcosm-us-2024-3b3de63-5f8ee819d241"
LOCATION = f"/data/releases/microcosm-us-2024-national/{FOLDER}/microcosm_us_2024.h5"


def certified(**fields):
    return {
        "certified_data_build_id": CERTIFIED,
        "certified_data_artifact_sha256": SHA,
        **fields,
    }


def uncertified(**fields):
    return {"dataset_uri": LOCATION, "dataset_sha256": OTHER_SHA, **fields}


@pytest.fixture
def engine(monkeypatch):
    """Stand-ins for policyengine and policyengine-us that load any local file.

    ``loads`` lists the files simulated; set ``swap`` to load another one.
    """
    state = SimpleNamespace(loads=[], swap=None)

    def resolve(country, dataset=None, *, allow_unmanaged=False):
        assert country == "us"
        if dataset is not None and not allow_unmanaged:
            raise ValueError("outside the release bundle")
        return dataset or "hf://owner/repo/default.h5@v1"

    def simulate(dataset=None, allow_unmanaged=False, **kwargs):
        path = state.swap or resolve("us", dataset, allow_unmanaged=allow_unmanaged)
        state.loads.append(path)
        bundle = {"runtime_dataset_uri": path, "runtime_dataset_source": path}
        return SimpleNamespace(policyengine_bundle=bundle)

    manifest = types.ModuleType("policyengine.provenance.manifest")
    manifest.resolve_managed_dataset_reference = resolve
    provenance = types.ModuleType("policyengine.provenance")
    provenance.manifest = manifest
    provenance.__path__ = []
    us = types.ModuleType("policyengine.tax_benefit_models.us")
    us.managed_microsimulation = simulate
    models = types.ModuleType("policyengine.tax_benefit_models")
    models.us, models.__path__ = us, []
    package = types.ModuleType("policyengine")
    package.__path__ = []
    system = types.ModuleType("policyengine_us.system")
    system.system = SimpleNamespace(parameters=None)
    for module in (package, provenance, manifest, models, us, system):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setitem(
        sys.modules, "policyengine_us", types.ModuleType("policyengine_us")
    )
    monkeypatch.setattr(runtime, "apply_legacy_input_renames", lambda sim: {})
    return state


@pytest.fixture
def files(tmp_path):
    paths = []
    for name in ("one", "two"):
        path = tmp_path / f"{name}.h5"
        path.write_bytes(name.encode())
        paths.append(str(path))
    return paths


def options(path):
    return {"dataset": path, "allow_unmanaged": True}


# --- The fingerprint ---


def test_two_files_on_the_same_packages_give_different_fingerprints(engine, files):
    prints = [runtime.managed_us_run(**options(path))[1] for path in files]
    assert prints[0]["packages"] == prints[1]["packages"]
    assert prints[0]["digest"] != prints[1]["digest"]
    for path, fingerprint in zip(files, prints):
        with open(path, "rb") as source:
            digest = hashlib.sha256(source.read()).hexdigest()
        assert fingerprint["dataset_sha256"] == digest
        assert runtime.managed_us_run(**options(path))[1] == fingerprint
    assert engine.loads == []  # the files are read before any simulation


@pytest.mark.parametrize("missing", [None, "", "unknown", "a" * 63, "A" * 64])
def test_a_missing_sha256_fails(missing):
    with pytest.raises(ValueError, match="no sha256"):
        runtime.runtime_fingerprint(missing)


def test_a_run_with_its_own_factory_must_name_its_file():
    def run(**kwargs):
        return scenarios.run_ai_scenarios(checkpoint_path=None, **kwargs)

    factory = lambda: pytest.fail("a simulation started")  # noqa: E731
    with pytest.raises(ValueError, match="no sha256"):
        run(microsim_factory=factory)
    with pytest.raises(ValueError, match="picks its own data file"):
        run(microsim_factory=factory, dataset="file.h5", dataset_sha256=SHA)
    with pytest.raises(ValueError, match="of your own"):
        run(dataset_sha256=SHA)
    with pytest.raises(ValueError, match="of your own"):
        run(factory_settings={})


def test_a_factory_of_ones_own_resumes_only_units_with_its_settings(tmp_path, monkeypatch):
    # Resuming calls no factory, so the settings must be in what is compared.
    path = str(tmp_path / "units.jsonl")
    key = scenarios.baseline_checkpoint_key(2030, scenarios.CAPITAL_INCOME_VARS)

    def digest(settings):
        return runtime.runtime_fingerprint(SHA, factory_settings=settings)["digest"]

    unit = {"row": {}, "revenue": {}, "states": {}, "metadata": {}}
    scenarios.append_checkpoint(path, key, unit, digest({"multiplier": 0.5}))
    monkeypatch.setattr(scenarios, "_run_one", lambda scenario, *a, **kw: scenario)
    started = []

    def run(**kwargs):
        return scenarios.run_ai_scenarios(
            scenarios=scenarios.default_scenario_grid()[:1],
            realization_sweep=(),
            include_capital_scope_sensitivity=False,
            microsim_factory=lambda: started.append(True) or pytest.fail("a simulation started"),
            dataset_sha256=SHA,
            checkpoint_path=path,
            **kwargs,
        )

    with pytest.raises(ValueError, match="give factory_settings"):
        run()
    run(factory_settings={"multiplier": 0.5})
    assert started == []
    for other in ({}, {"multiplier": 1.0}):
        with pytest.raises(pytest.fail.Exception, match="a simulation started"):
            run(factory_settings=other)
    # A managed run's units keep the digest they had.
    assert "factory_settings" not in runtime.runtime_fingerprint(SHA)


def test_every_simulation_of_ones_own_must_match_what_the_run_says():
    def factory(settings=None, **bundle):
        sim = SimpleNamespace(policyengine_bundle=bundle)
        return scenarios._checked(lambda: sim, SHA, settings)

    factory(runtime_dataset_sha256=SHA)()
    with pytest.raises(ValueError, match="the simulation loaded a data file with sha256 bbb"):
        factory(runtime_dataset_sha256="b" * 64)()
    # A record that identifies no file doesn't show it is the one given.
    for bundle in ({"model_version": "1.764.6"}, {"certified_data_artifact_sha256": SHA}):
        with pytest.raises(ValueError, match="a data file with sha256 None"):
            factory(**bundle)()
    same = {"runtime_dataset_sha256": SHA}
    half = {"gov.x": 0.5}
    factory({"parameter_overrides": half}, parameter_overrides=half, **same)()
    for settings in (None, {}, {"parameter_overrides": {"gov.x": 1.0}}):
        with pytest.raises(ValueError, match="which factory_settings doesn't name"):
            factory(settings, parameter_overrides=half, **same)()
    # A run that says so and a simulation that doesn't is as wrong.
    with pytest.raises(ValueError, match="which factory_settings doesn't name"):
        factory({"parameter_overrides": half}, **same)()
    # A stand-in without a record has nothing to compare.
    scenarios._checked(object, SHA, None)()


def test_a_simulation_whose_file_is_gone_is_refused(tmp_path):
    # policyengine 5.0.1 keeps the file's path and no sha256 of it.
    path = tmp_path / "people.h5"
    path.write_bytes(b"households")
    sha256 = hashlib.sha256(b"households").hexdigest()
    sim = SimpleNamespace(
        policyengine_bundle={
            "runtime_dataset_source": str(path),
            "certified_data_artifact_sha256": SHA,
            "certified_data_build_id": CERTIFIED,
        }
    )
    scenarios._checked(lambda: sim, sha256, None)()
    path.unlink()
    for declared in (SHA, sha256):
        with pytest.raises(ValueError, match="a data file with sha256 None"):
            scenarios._checked(lambda: sim, declared, None)()


def test_the_run_checks_its_own_factorys_simulations():
    sim = SimpleNamespace(policyengine_bundle={"runtime_dataset_sha256": "b" * 64})
    with pytest.raises(ValueError, match="not the dataset_sha256 given"):
        scenarios.run_ai_scenarios(
            microsim_factory=lambda: sim, dataset_sha256=SHA, checkpoint_path=None
        )


def test_every_simulation_must_load_the_hashed_file(engine, files):
    factory, _ = runtime.managed_us_run(**options(files[0]))
    factory()
    assert engine.loads == [files[0]]
    engine.swap = files[1]
    with pytest.raises(RuntimeError, match="the simulation loaded a data file"):
        factory()
    engine.swap = "hf://owner/repo/file.h5"  # a record that names no local file
    with pytest.raises(RuntimeError, match="sha256 None"):
        factory()


def test_an_archived_run_without_a_sha256_keeps_its_digest(monkeypatch):
    """``compute_windfall_scenarios`` reproduces this run, saved at revision 3."""
    path = os.path.join(
        emit_paper_values.OUT, "ai_scenarios_buildp_corrected.json"
    )
    with open(path) as handle:
        archived = json.load(handle)["metadata"]["runtime_fingerprint"]
    versions = archived["packages"].__getitem__
    monkeypatch.setattr(runtime.importlib.metadata, "version", versions)
    monkeypatch.setattr(runtime, "RUNTIME_REVISION", 4)
    assert runtime.fingerprint_without_data() == archived
    # A later revision changes computed values, so its digest must differ.
    monkeypatch.setattr(runtime, "RUNTIME_REVISION", 5)
    assert runtime.fingerprint_without_data()["digest"] != archived["digest"]


# --- Checkpoints and caches ---


def test_a_checkpoint_from_one_file_is_refused_for_the_other(
    engine, files, tmp_path, monkeypatch
):
    monkeypatch.setattr(detail, "count_tanf_once", lambda sim, year: None)
    monkeypatch.setattr(detail, "benefit_programs", lambda sim, year: ["snap"])
    monkeypatch.setattr(detail, "health_programs", lambda sim, year: [])
    totals = {"household_benefits": 1.0, "snap": 1.0, "healthcare_benefit_value": 2.0}
    monkeypatch.setattr(detail, "program_totals", lambda *args: totals)
    monkeypatch.setattr(detail, "apply_ai_scenario", lambda sim, *a, **k: (sim, {}))
    output = tmp_path / "detail.json"

    def run(path):
        engine.loads.clear()
        return detail.main(
            [
                *("--dataset", path, "--allow-unmanaged"),
                *("--checkpoint", str(tmp_path / "checkpoint.jsonl")),
                *("--output", str(output)),
            ]
        )

    assert run(files[0]) == 0 and engine.loads == [files[0]] * 4
    assert run(files[0]) == 0 and engine.loads == []
    with pytest.warns(UserWarning, match="skipped 7 checkpoint unit"):
        assert run(files[1]) == 0
    assert engine.loads == [files[1]] * 4
    metadata = json.loads(output.read_text())["metadata"]
    assert metadata["dataset_uri"] == files[1]
    assert metadata["dataset_sha256"] == runtime.file_sha256(files[1])
    assert metadata["certified_data_build_id"] is None


def test_the_scenario_runner_refuses_the_other_files_units(
    engine, files, tmp_path, monkeypatch
):
    """The runner resumes a baseline from the file it runs, never from another."""
    path = str(tmp_path / "checkpoint.jsonl")
    key = scenarios.baseline_checkpoint_key(2030, scenarios.CAPITAL_INCOME_VARS)
    digest = runtime.managed_us_run(**options(files[0]))[1]["digest"]
    baseline = {"row": {}, "revenue": {}, "states": {}, "metadata": {}}
    scenarios.append_checkpoint(path, key, baseline, digest)

    class Started(Exception):
        pass

    def started(sim, year):
        raise Started

    monkeypatch.setattr(scenarios, "count_tanf_once", started)

    def run(path_run):
        return scenarios.run_ai_scenarios(
            scenarios=[],
            realization_sweep=(),
            include_capital_scope_sensitivity=False,
            checkpoint_path=path,
            **options(path_run),
        )

    assert run(files[0])["scenarios"] == [] and engine.loads == []
    with pytest.warns(UserWarning, match="skipped 1 checkpoint unit"):
        with pytest.raises(Started):
            run(files[1])
    assert engine.loads == [files[1]]


def test_state_exposure_refuses_the_other_files_scenarios(
    engine, files, tmp_path, monkeypatch
):
    monkeypatch.setattr(exposure, "_verify_narrow_tax_states", lambda sim: None)
    monkeypatch.setattr(exposure, "_verify_scope_note", lambda *args: None)
    monkeypatch.setattr(exposure, "count_tanf_once", lambda sim, year: None)
    monkeypatch.setattr(exposure, "state_revenue_components", lambda sim, year: {})
    fingerprint = runtime.managed_us_run(**options(files[0]))[1]
    source = tmp_path / "scenarios.json"
    metadata = {
        "runtime_fingerprint": fingerprint,
        "dataset_sha256": fingerprint["dataset_sha256"],
        "dataset_uri": files[0],
    }
    source.write_text(json.dumps({"metadata": metadata, "scenarios": []}))
    output = tmp_path / "states.json"

    def run(path):
        exposure.main(
            [
                *("--scenarios", str(source), "--output", str(output)),
                *("--website-output", "none", "--cache", str(tmp_path / "cache.json")),
                *("--dataset", path, "--allow-unmanaged"),
            ]
        )

    with pytest.raises(ValueError, match="Match the engine and the data options"):
        run(files[1])
    run(files[0])
    saved = json.loads(output.read_text())["metadata"]
    assert saved["dataset_sha256"] == fingerprint["dataset_sha256"]
    assert saved["dataset_uri"] == files[0]


def test_the_scenarios_command_passes_the_data_options(monkeypatch, tmp_path):
    seen = {}

    def fake_run(**kwargs):
        seen.update(kwargs)
        raise scenarios.UnitBudgetExhausted

    monkeypatch.setattr(scenarios, "run_ai_scenarios", fake_run)
    scenarios.main(["--dataset", "file.h5", "--allow-unmanaged"])
    assert (seen["dataset"], seen["allow_unmanaged"]) == ("file.h5", True)
    scenarios.main([])
    assert (seen["dataset"], seen["allow_unmanaged"]) == (None, False)


# --- What an output records ---


def test_an_output_claims_a_certified_build_only_for_its_own_file():
    """policyengine 5.0.1 names its release's build whatever file it loads."""
    bundle = {**certified(), "runtime_dataset_uri": LOCATION}
    sim = SimpleNamespace(policyengine_bundle=bundle)

    def record(sha256):
        fingerprint = runtime.runtime_fingerprint(sha256)
        return scenarios._metadata(sim, 2030, [], fingerprint)

    same, other = record(SHA), record(OTHER_SHA)
    assert same["dataset_sha256"] == same["certified_data_artifact_sha256"] == SHA
    assert data_source.data_build_id(same) == CERTIFIED
    assert other["dataset_sha256"] == OTHER_SHA
    assert other["certified_data_build_id"] is None
    assert other["certified_data_artifact_sha256"] is None
    assert data_source.data_build_id(other) == FOLDER


def test_the_name_and_sha256_of_a_saved_result():
    assert data_source.data_build_id(certified()) == CERTIFIED
    assert data_source.data_sha256(certified()) == SHA
    assert data_source.data_build_id(uncertified()) == FOLDER
    assert data_source.data_sha256(uncertified()) == OTHER_SHA
    bundle = {"runtime_dataset_uri": LOCATION, "runtime_dataset_sha256": OTHER_SHA}
    saved = {"certified_data_build_id": None, "policyengine_bundle": bundle}
    assert data_source.data_build_id(saved) == FOLDER
    assert data_source.data_sha256(saved) == OTHER_SHA
    for metadata in ({}, {"dataset_uri": "/data/file.h5"}):
        with pytest.raises(ValueError, match="names no data build"):
            data_source.data_build_id(metadata)
        with pytest.raises(ValueError, match="no sha256"):
            data_source.data_sha256(metadata)


def test_a_local_file_has_a_label_to_print():
    assert data_source.data_label(certified()) == CERTIFIED
    assert data_source.data_label(uncertified()) == FOLDER
    record = scenarios.data_record(
        {"runtime_dataset_uri": "/tmp/sample.h5"}, {"dataset_sha256": OTHER_SHA}
    )
    assert data_source.data_label(record) == f"a data file with sha256 {OTHER_SHA}"


def test_same_data():
    check = data_source.check_same_data
    build_id_only = {"certified_data_build_id": CERTIFIED}
    check(certified(), certified())
    check(certified(), build_id_only)
    check(certified(), {"dataset_sha256": SHA})
    check(uncertified(), uncertified(dataset_uri="elsewhere"))
    with pytest.raises(ValueError, match="different data files"):
        check(certified(), uncertified())
    with pytest.raises(ValueError, match="different data files"):
        check(certified(), {"certified_data_build_id": "another"})
    # Neither records its file, or one doesn't: never a match.
    for a, b in (({}, {}), (uncertified(), {}), (uncertified(), build_id_only)):
        with pytest.raises(ValueError, match="doesn't record its data file"):
            check(a, b)


@pytest.mark.parametrize(
    "build, commit, built",
    [
        (CERTIFIED, "cae8640", "28 July 2026"),
        (f"{FOLDER}-20261216T170247Z", "3b3de63", "16 December 2026"),
        (FOLDER, "3b3de63", None),
        ("populace-us-2024-spm-20260915", None, "15 September 2026"),
        ("microcosm-us-2024-named", None, None),
    ],
)
def test_the_paper_names_any_build(build, commit, built):
    location = f"/releases/microcosm-us-2024-national/{build}/file.h5"
    for metadata in (
        uncertified(dataset_uri=location),
        certified(certified_data_build_id=build),
    ):
        values = emit_paper_values.data_build_values(metadata)
        sha256 = data_source.data_sha256(metadata)
        assert values == {
            "DataBuild": build,
            "DataBuildShort": commit or sha256[:12],
            "DataBuildDate": built or "build date not recorded",
        }


def test_the_site_gets_the_location_of_an_uncertified_file():
    def exported(metadata):
        result = {"year": 2030, "baseline": {}, "metadata": metadata}
        return ai_scenarios_website_payload(result)["metadata"]

    site = exported(certified(dataset_uri="hf://default"))
    assert site["certifiedDataBuildId"] == CERTIFIED and "datasetUri" not in site
    site = exported(uncertified())
    assert site["certifiedDataBuildId"] is None and site["datasetUri"] == LOCATION


def test_the_real_engine_loads_and_records_the_hashed_file(monkeypatch, tmp_path):
    for name, module in list(sys.modules.items()):
        stub = getattr(module, "__file__", None) is None
        if name.split(".")[0].startswith("policyengine") and stub:
            monkeypatch.delitem(sys.modules, name)
    pytest.importorskip("policyengine.tax_benefit_models.us")
    pytest.importorskip("policyengine_us")
    from analysis.tests import made_up_file

    prints = []
    for wages in (30_000.0, 40_000.0):
        people = [(0, 6, 40, {"employment_income_before_lsr": wages})]
        path = made_up_file.write(tmp_path / f"{wages:.0f}.h5", people)
        factory, fingerprint = runtime.managed_us_run(**options(path))
        sim = factory()
        metadata = scenarios._metadata(sim, 2030, [], fingerprint)
        assert metadata["dataset_uri"] == path
        assert metadata["dataset_sha256"] == runtime.file_sha256(path)
        assert metadata["certified_data_build_id"] is None
        assert sim.calculate("employment_income", 2024).sum() == wages * 1e6
        prints.append(fingerprint)
    assert prints[0]["packages"] == prints[1]["packages"]
    assert prints[0]["digest"] != prints[1]["digest"]
