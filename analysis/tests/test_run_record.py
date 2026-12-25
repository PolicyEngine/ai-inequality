"""What each run records about its date, labor income, code and data."""

import hashlib
import re
import subprocess

import pytest

from analysis import labor_inputs, run_record


def _git(root, *args):
    subprocess.run(
        ["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def checkout(tmp_path):
    analysis = tmp_path / "analysis"
    (analysis / "outputs").mkdir(parents=True)
    (analysis / "shift.py").write_text("x = 1\n")
    (analysis / "outputs" / "sweep.json").write_text("{}\n")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "start")
    return tmp_path


def test_the_commit_shows_uncommitted_code_but_not_new_outputs(checkout):
    commit = run_record.code_commit(str(checkout))
    assert re.fullmatch("[0-9a-f]{40}", commit)
    # A run writes outputs, so they don't count.
    (checkout / "analysis" / "outputs" / "sweep.json").write_text('{"year": 2026}\n')
    assert run_record.code_commit(str(checkout)) == commit
    new = checkout / "analysis" / "extra.py"
    new.write_text("y = 2\n")
    assert run_record.code_commit(str(checkout)) == commit + "-dirty"
    _git(checkout, "config", "status.showUntrackedFiles", "no")
    assert run_record.code_commit(str(checkout)) == commit + "-dirty"
    new.unlink()
    (checkout / "analysis" / "shift.py").write_text("x = 3\n")
    assert run_record.code_commit(str(checkout)) == commit + "-dirty"


def test_no_commit_outside_a_checkout(monkeypatch):
    monkeypatch.setattr(run_record, "_git", lambda root, *args: None)
    assert run_record.code_commit() is None


def test_the_data_hash_describes_the_file_that_ran(tmp_path):
    data = tmp_path / "data.h5"
    data.write_bytes(b"households")
    digest = hashlib.sha256(b"households").hexdigest()
    # policyengine's own hash of the file it loaded comes first.
    assert run_record.dataset_sha256({"runtime_dataset_sha256": "a" * 64}) == "a" * 64
    # policyengine 5.0.1 records the release's certified hash whatever file ran.
    bundle = {
        "runtime_dataset_source": str(data),
        "runtime_dataset_uri": "hf://policyengine/another.h5",
        "certified_data_artifact_sha256": "b" * 64,
    }
    assert run_record.dataset_sha256(bundle) == digest
    # A placeholder doesn't stand in the way of the file.
    assert run_record.dataset_sha256({**bundle, "runtime_dataset_sha256": "unknown"}) == digest
    del bundle["runtime_dataset_source"]
    assert run_record.dataset_sha256(bundle) is None
    assert run_record.dataset_sha256({}) is None


def test_a_later_simulation_must_run_on_the_baselines_data_and_model(tmp_path):
    bundle = {"runtime_dataset_sha256": "a" * 64, "model_version": "2.247.2"}
    source = run_record.run_source(bundle)
    run_record.require_same_source(source, dict(bundle))
    for change in (
        {"runtime_dataset_sha256": "b" * 64},
        {"model_version": "2.248.0"},
        {"parameter_overrides": {"gov.x": 1.0}},
    ):
        with pytest.raises(RuntimeError, match=next(iter(change))):
            run_record.require_same_source(source, {**bundle, **change})

    # An older policyengine keeps no sha256, so the file itself is read again.
    data = tmp_path / "data.h5"
    data.write_bytes(b"households")
    old = {"runtime_dataset_source": str(data)}
    source = run_record.run_source(old)
    run_record.require_same_source(source, old)
    data.write_bytes(b"other households")
    with pytest.raises(RuntimeError, match="dataset_sha256"):
        run_record.require_same_source(source, old)


@pytest.mark.parametrize(
    "bundle",
    [
        None,
        {},
        {"model_version": "2.247.2"},
        {"runtime_dataset_uri": "hf://policyengine/a.h5"},
        # Placeholders say no more than nothing does.
        *({"runtime_dataset_sha256": value} for value in ("unknown", " ", True, "a" * 63, "A" * 64)),
    ],
)
def test_a_simulation_on_unidentified_data_is_refused(bundle):
    # Two files without a sha256 would look the same.
    with pytest.raises(RuntimeError, match="nothing identifies the data file"):
        run_record.run_source(bundle)
    source = run_record.run_source({"runtime_dataset_sha256": "a" * 64})
    with pytest.raises(RuntimeError, match="nothing identifies the data file"):
        run_record.require_same_source(source, bundle)


def test_the_record_names_the_labor_income_the_shift_cuts():
    record = run_record.run_record({"runtime_dataset_sha256": "a" * 64})
    assert record["labor_income_vars"] == list(labor_inputs.LABOR_VARS)
    assert record["dataset_sha256"] == "a" * 64
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", record["run_date"])
    assert set(record) == {"run_date", "labor_income_vars", "code_commit", "dataset_sha256"}
