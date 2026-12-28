"""Exercise the national checks without loading the engine."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analysis import accept_data_file as accept, acceptance_job as job
from analysis.tests.test_accept_data_file import _good


class Simulation:
    def __init__(self, weights, **values):
        self.weights = weights
        self.values = values

    def calculate(self, name, period):
        assert period == (2026 if "person_id" in self.values else 2024)
        result = pd.Series(self.values[name])
        result.weights = self.weights
        return result


def test_line_22_and_filing_threshold():
    sim = Simulation(
        [2, 3, 5, 7],
        files_return_for_aca_ptc=[False, True, True, True],
        adjusted_gross_income=[20e6, 10e6, 9_999_999, 11e6],
        income_tax_before_credits=np.array([30, 1, 2.5, 16_777_216], dtype=np.float32),
        income_tax_non_refundable_credits=np.array([0, 2, 2, 0.75], dtype=np.float32),
        net_investment_income_tax=[0, 0, 0, 100],
        income_tax_before_refundable_credits=[30, 0, 0.5, 16_777_315],
        snap=[5, 0, 0, 0],
        medicaid_enrolled=[False, True, True, False],
    )
    assert job._baseline(sim) == {
        "tax": 5 + 7 * 16_777_215, "returns": 10, "snap": 10, "enrolled": 8,
    }


def _split(tax=0, dependent=False, clone=1, ids=(7, 8, 9)):
    sim = Simulation(
        [3, 4, 5], person_id=list(ids), dependent_income_tax=[6, 7, tax],
        is_tax_unit_dependent=[True, True, dependent],
    )
    person = pd.DataFrame({
        "person_id": [9, 8, 7], "person_support_clone_index": [None, clone, 0],
    })
    return job._dependents(sim, person)


@pytest.mark.parametrize("ids", [(7, 7, 9), (7, 8, 10), (7, 8)])
def test_person_id_must_match_once(ids):
    with pytest.raises(ValueError, match="person_id"):
        _split(ids=ids)


@pytest.fixture
def national(monkeypatch):
    monkeypatch.setattr(job, "version", lambda package: "9.9.9")
    source = {"name": "made", "path": "made.h5", "sha256": "a" * 64}

    def build(**options):
        return job._national(source, {
            2024: [{"tax": 2e9, "returns": 5, "snap": 3e9, "enrolled": 4e6}] * 2,
            2026: [
                {"people": 12, "poor": 3, "medicaid": 4e9, **_split(**options)},
                {"people": 4, "poor": 2, "medicaid": 5e9, "missing": False, "largest": 31,
                 "survey": {"tax": 31, "people": 4}, "copies": {"tax": 0, "people": 0}},
            ],
            2030: [{"medicaid": 8e9}, {"medicaid": 9e9}],
        })

    return build


def test_national_file_runs_the_checks(national, tmp_path):
    output = tmp_path / "acceptance.json"
    output.touch(mode=0o644)
    job._write(national(), output)
    assert output.stat().st_mode & 0o077 == 0
    data = json.loads(output.read_text())
    assert data["baseline_2024"] == {
        "federal_income_tax_b": 4, "snap_b": 6, "medicaid_enrollment_m": 8,
    }
    assert data["returns_over_10m_2024"] == 10
    assert data["medicaid_spending_b"] == {"2026": 9, "2030": 17}
    assert data["spm_poverty_rate_2026"] == 5 / 16
    split = data["dependents_own_tax_2026"]
    assert split["survey"] == {"tax_b": 49e-9, "people_m": 7e-6}
    assert split["copies"] == {"tax_b": 28e-9, "people_m": 4e-6}
    assert split["total_b"] == pytest.approx(77e-9)
    assert split["largest_record_b"] == 31e-9
    inputs = _good()
    inputs["acceptance"] = data
    inputs["totals"]["sha256"] = "a" * 64
    inputs["manifest"]["artifacts"]["file"]["sha256"] = "a" * 64
    result = accept.evaluate(**inputs)
    assert {6, 7, 14, 15}.isdisjoint(result["not_run"])


@pytest.mark.parametrize("options", [{"tax": 1}, {"dependent": True}, {"clone": 0}])
def test_incomplete_split(national, options, capsys):
    data = national(**options)
    assert "dependents_own_tax_2026" not in data
    assert "Missing dependents_own_tax_2026" in capsys.readouterr().out
    assert {6, 7} <= set(accept.evaluate(acceptance=data)["not_run"])


def test_unlisted_field_stays_off_disk(tmp_path, national):
    output = tmp_path / "acceptance.json"
    data = national()
    data["baseline_2024"]["person"] = 5
    with pytest.raises(ValueError, match="baseline_2024"):
        job._write(data, output)
    assert not output.exists()


def test_engine_guards_and_digest(monkeypatch):
    calls = []
    monkeypatch.setattr(job.run_unit, "check_engine_list", lambda: calls.append("list"))

    def simulate(path, year, sha256):
        calls.append((path, year, sha256))
        return "sim"

    def guard(sim):
        calls.append(sim)
        raise RuntimeError("cross-state formula")

    monkeypatch.setattr(job.national_constants, "simulate", simulate)
    monkeypatch.setattr(job.run_unit, "refuse_cross_state_formulas", guard)
    with pytest.raises(RuntimeError, match="cross-state"):
        job._simulate("group.h5", "digest", 2030)
    assert calls == ["list", ("group.h5", 2030, "digest"), "sim"]


@pytest.fixture
def command(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out" / "acceptance.json"
    dataset = tmp_path / "made.h5"
    dataset.touch()

    def cut(path, folder, groups):
        assert Path(folder).parent == work
        files = [Path(folder) / f"group_{i:02d}.h5" for i in range(groups)]
        for file in files:
            file.touch()
        return {
            "source": {"name": "made", "path": path, "sha256": job.state_groups.sha256(path)},
            "groups": [{"file": str(file), "sha256": "b" * 64} for file in files],
        }

    monkeypatch.setattr(job.state_groups, "cut", cut)
    return ["--dataset", str(dataset), "--work-dir", str(work), "--output", str(output)]


def test_refuse_unsafe_paths(command):
    with pytest.raises(ValueError, match="work-dir"):
        job.main(command + ["--work-dir", os.path.dirname(command[-1])])
    with pytest.raises(SystemExit):
        job.main(command + ["--output", command[1], "--work-dir", str(Path(command[3]).parent.parent)])


def test_the_output_may_not_be_another_name_for_the_data(command, tmp_path):
    data = Path(command[1])
    data.write_text("households")
    alias = tmp_path / "other" / "acceptance.json"
    alias.parent.mkdir()
    os.link(data, alias)
    with pytest.raises(SystemExit):
        job.main(command + ["--output", str(alias)])
    assert data.read_text() == alias.read_text() == "households"


def test_an_output_folder_that_does_not_exist_yet(command, tmp_path):
    data = Path(command[1])
    data.write_text("households")
    with pytest.raises(SystemExit):
        job.main(command + ["--output", str(tmp_path / "new" / ".." / data.name),
                            "--work-dir", str(tmp_path.parent / f"{tmp_path.name}-work")])
    assert data.read_text() == "households" and not (tmp_path / "new").exists()


def test_the_cut_reads_the_file_that_the_path_names(command, tmp_path, monkeypatch):
    """A link in the folders is followed, and a file that is a link keeps its name."""
    release = tmp_path / "releases" / "september"
    (release / "files").mkdir(parents=True)
    (tmp_path / "blob").write_text("september")
    (release / "made.h5").symlink_to(tmp_path / "blob")
    (tmp_path / "current").symlink_to(release / "files")
    seen = []

    def cut(path, folder, groups):
        seen.append(path)
        raise ValueError("enough")

    monkeypatch.setattr(job.state_groups, "cut", cut)
    with pytest.raises(ValueError, match="enough"):
        job.main(command + ["--dataset", str(tmp_path / "current" / ".." / "made.h5")])
    assert seen == [str(release.resolve() / "made.h5")]
    # The system finds no file here, though one of that name is a folder up.
    with pytest.raises(FileNotFoundError):
        job.main(command + ["--dataset", str(tmp_path / "missing" / ".." / "made.h5")])
    assert len(seen) == 1


def test_a_file_that_the_checks_would_refuse_stays_off_disk(national, tmp_path):
    data = national()
    data["dependents_own_tax_2026"]["largest_record_b"] = 1
    with pytest.raises(ValueError, match="largest_record_b"):
        job._write(data, tmp_path / "acceptance.json")
    assert not list(tmp_path.iterdir())


def test_a_stopped_run_removes_its_household_files(command, tmp_path):
    """The command itself, with a made-up cut and a simulation that waits."""
    started = tmp_path / "started"
    waiting = tmp_path / "python"
    waiting.write_text(f"#!/bin/sh\necho $$ > {started}.part\nmv {started}.part {started}\nexec sleep 60\n")
    waiting.chmod(0o755)
    script = f"""
import runpy, sys
from pathlib import Path
from analysis import state_groups
def cut(path, folder, groups):
    (Path(folder) / "group_00.h5").write_text("households")
    return {{"source": {{}}, "groups": [{{"file": str(Path(folder) / "group_00.h5"), "sha256": "b"}}]}}
state_groups.cut = cut
sys.executable = {str(waiting)!r}
sys.argv = ["acceptance_job", *{command!r}]
runpy.run_module("analysis.acceptance_job", run_name="__main__")
"""
    run = subprocess.Popen([sys.executable, "-c", script], cwd=job.ROOT)
    try:
        for _ in range(600):
            if started.exists() or run.poll() is not None:
                break
            time.sleep(0.1)
        assert list(Path(command[3]).rglob("group_00.h5"))
        run.send_signal(signal.SIGTERM)
        assert run.wait(30) == 143
    finally:
        run.kill()
        run.wait()
    with pytest.raises(ProcessLookupError):
        os.kill(int(started.read_text()), 0)
    assert not list(Path(command[3]).iterdir())
    assert not Path(command[-1]).exists()


def test_source_changed(command, monkeypatch):
    def change(group, year):
        Path(command[1]).write_bytes(b"changed")

    monkeypatch.setattr(job, "_run", change)
    with pytest.raises(ValueError, match="dataset sha256"):
        job.main(command)
    assert not list(Path(command[3]).iterdir())


def test_failed_process_is_private(command, monkeypatch, capfd, tmp_path):
    fault = """
os.write(1, b'987654321')
os.write(2, b'987654321')
raise RuntimeError('987654321')
"""
    monkeypatch.setattr(job, "_WORKER", job._WORKER.replace("from analysis", fault + "from analysis"))
    calls = []
    run = job.subprocess.run

    def count(*args, **kwargs):
        calls.append(1)
        return run(*args, **kwargs)

    monkeypatch.setattr(job.subprocess, "run", count)
    with pytest.raises(RuntimeError, match="group_00 2024") as error:
        job.main(command)
    assert len(calls) == 2
    log = str(error.value) + "".join(capfd.readouterr())
    assert "987654321" not in log and "Traceback" not in log
    assert not list(Path(command[3]).iterdir())
    assert not Path(command[-1]).exists()
    assert all(b"987654321" not in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())


def test_child_reports_only_the_check(monkeypatch, capfd):
    fault = """
from analysis import run_unit
def fail():
    os.write(1, b'987654321')
    os.write(2, b'987654321')
    raise ValueError('987654321')
run_unit.check_engine_list = fail
"""
    monkeypatch.setattr(job, "_WORKER", job._WORKER.replace("_worker(pipe)", fault + "_worker(pipe)"))
    with pytest.raises(RuntimeError) as error:
        job._run({"file": "group_04.h5", "sha256": "a" * 64}, 2026)
    assert str(error.value) == "group_04 2026: cross-state formula list failed twice"
    assert "987654321" not in "".join(capfd.readouterr())


def test_no_population(command, monkeypatch):
    monkeypatch.setattr(job, "_run", lambda group, year: {"people": 0})
    with pytest.raises(ValueError, match="positive people"):
        job.main(command)


def test_zero_weight_and_channel_markers():
    sim = Simulation(
        [4, 2, 0], person_id=[1, 2, 3], dependent_income_tax=[7, 10, 0],
        is_tax_unit_dependent=[True, True, True],
    )
    person = pd.DataFrame({
        "person_id": [1, 2, 3], "person_support_channel": ["survey", "puf_tax_detail", None],
    })
    split = job._dependents(sim, person)
    assert not split["missing"]
    assert split["copies"] == {"tax": 20, "people": 2}
    assert split["largest"] == 28
    sim.values["dependent_income_tax"][-1] = 1
    assert job._dependents(sim, person)["missing"]


def test_adds_up_every_group_and_prints_nothing(command, monkeypatch, capfd):
    monkeypatch.setattr(job, "version", lambda package: "9.9.9" if package == "policyengine-us" else "1.1.1")
    half = {"tax": 4e9, "people": 1e6}
    sums = {
        2024: {"tax": 1e9, "returns": 1, "snap": 1e9, "enrolled": 1e6},
        2026: {"people": 2, "poor": 1, "medicaid": 1e9, "missing": False, "largest": 1e9,
               "survey": half, "copies": half},
        2030: {"medicaid": 1e9},
    }
    monkeypatch.setattr(job, "_run", lambda group, year: sums[year])
    assert job.main(command + ["--groups", "3"]) == 0
    data = json.loads(Path(command[-1]).read_text())
    assert data["model_version"] == "9.9.9"
    assert data["medicaid_spending_b"] == {"2026": 3, "2030": 3}
    assert capfd.readouterr() == ("", "")


def test_medicaid_year(monkeypatch):
    class Costs:
        def calculate(self, *args, **options):
            assert (args, options) == (("medicaid_cost",), {"period": 2030, "map_to": "household"})
            return pd.Series([3, 4])

    monkeypatch.setattr(job.run_unit, "check_engine_list", lambda: None)
    monkeypatch.setattr(job.national_constants, "simulate", lambda *args, **options: Costs())
    monkeypatch.setattr(job.run_unit, "refuse_cross_state_formulas", lambda sim: sim)
    assert job._simulate("group.h5", "digest", 2030) == {"medicaid": 7}
