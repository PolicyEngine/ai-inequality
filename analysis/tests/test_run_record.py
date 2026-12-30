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


def test_a_digest_stands_for_a_local_path_and_nothing_else():
    digest = "a" * 64

    def record(path, uri=None, **changes):
        bundle = {"runtime_dataset_source": path, "runtime_dataset_uri": uri or path, **changes}
        return {"dataset_uri": uri or path, "policyengine_bundle": bundle}

    def same(ours, theirs, digest=digest):
        return run_record.without_location(ours, digest) == run_record.without_location(
            theirs, digest
        )

    here, there = record("/a/people.h5"), record("/b/people.h5")
    assert same(here, there)
    assert same(record("file:///a/people.h5"), there)
    # Without a digest, the path is all there is.
    for missing in (None, "", "unknown"):
        assert not same(here, there, missing)
        assert same(here, record("/a/people.h5"), missing)
    # So may a local file's name, which policyengine takes from the file.
    named = {**record("/a/people.h5", runtime_dataset="people"), "dataset_name": "people"}
    renamed = {**record("/b/data.h5", runtime_dataset="data"), "dataset_name": "data"}
    assert same(named, renamed)
    assert not same(named, renamed, None)
    # A release's name counts.
    uri = "hf://policyengine/people.h5@1"
    assert not same(
        {**record("/a/x.h5", uri), "dataset_name": "people"},
        {**record("/a/x.h5", uri), "dataset_name": "data"},
    )
    assert not same(
        record("/a/x.h5", uri, runtime_dataset="people"),
        record("/a/x.h5", uri, runtime_dataset="data"),
    )
    # A release's address and every other setting still count.
    release = "hf://policyengine/people.h5@1"
    assert same(record("/a/people.h5", release), record("/b/people.h5", release))
    assert not same(here, record("/a/people.h5", release))
    assert not same(record("/a/x.h5", release), record("/a/x.h5", release + ".1"))
    assert not same(here, record("/b/people.h5", model_version="2"))
    # The record itself stays as it was.
    assert here == record("/a/people.h5")
