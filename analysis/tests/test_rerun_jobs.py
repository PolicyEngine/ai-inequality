"""The rerun's list of jobs, and what a public run may show."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from analysis import (
    acceptance_job, compute_ai_scenarios, esi_sensitivity, national_constants, run_scenario_unit,
    run_unit, shift_alternatives,
)
from analysis.accept_data_file import SEPTEMBER_SHA256

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / ".github" / "rerun"
_spec = importlib.util.spec_from_file_location("rerun_jobs", FOLDER / "rerun.py")
jobs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jobs)


def _units(study):
    """Each unit of a study: (levels or key, multiplier, whether it has an interval)."""
    for units in jobs.JOBS.values():
        for name, (_, *options) in units:
            if name == study:
                value = options[1]
                parameter = options[options.index("--parameter") + 1] if "--parameter" in options else None
                if parameter:
                    path, parameter = parameter.split("=")
                    assert path == esi_sensitivity.PARAMETER
                    parameter = float(parameter)
                yield value, parameter, "--intervals" in options


def test_the_shift_has_two_full_grids_and_three_checks():
    units = list(_units("shift"))
    for multiplier in (None, 1.0):
        grid = [u for u in units if u[1] == multiplier and not (u[0] == "0,10" and not u[2])]
        levels = sorted(int(level) for value, _, _ in grid for level in value.split(","))
        assert levels == list(range(0, 101, 10))
        assert [value for value, _, interval in grid if interval] == ["0,10"]
    checks = [u for u in units if u[0] == "0,10" and not u[2]]
    assert sorted(m for _, m, _ in checks) == [0.22, 0.5, 1.0]


def test_the_scenarios_cover_the_published_list():
    units = list(_units("scenarios"))
    published = [key for key, *_ in compute_ai_scenarios.scenario_units()]
    assert sorted(key for key, m, _ in units if m is None) == sorted(["baseline", *published])
    assert sorted(key for key, m, _ in units if m == 1.0) == sorted(
        ["baseline", *(f"grid:Rapid / {case}" for case in ("compressive", "proportional", "expansive"))])
    assert [(key, m) for key, m, interval in units if interval] == [("grid:Rapid / proportional", None)]


def test_the_alternatives_and_their_ordinary_unit():
    units = [options for job in jobs.JOBS.values() for kind, (_, *options) in job if kind == "alternatives"]
    ordinary = ["--levels", "0,10"]
    assert units.count(ordinary) == 1
    named = {options[3]: options[4:] for options in units if options != ordinary}
    assert len(units) == 7 and named.keys() == set(shift_alternatives.NAMES)
    for name, options in named.items():
        assert options == (["--base-unit", jobs.FIRST] if name in shift_alternatives.PAYROLL else [])
    (job,) = [job for job in jobs.JOBS.values() if ("alternatives", ("analysis.run_unit", *ordinary)) in job]
    assert job[0][1][1:] == tuple(ordinary)
    assert {unit[1][4] for unit in job[1:]} == set(shift_alternatives.PAYROLL)


def test_the_gains_run_at_both_multipliers():
    units = [options for job in jobs.JOBS.values() for kind, (_, *options) in job if kind == "gains"]
    ordinary = ["--levels", "0,10", "--alternative", shift_alternatives.SPREAD]
    assert units == [ordinary, [*ordinary, "--parameter", f"{esi_sensitivity.PARAMETER}=1.0"]]
    assert [name for name in jobs.JOBS if name.startswith("gains")] == jobs.SETS["gains"]


def test_a_job_runs_one_study_and_every_set_names_jobs():
    for name, units in jobs.JOBS.items():
        assert 1 <= len(units) <= 3, name
        assert len({study for study, _ in units}) == 1, name
    assert sorted(jobs.SETS["studies"] + jobs.SETS["acceptance"]) == sorted(jobs.JOBS)
    kinds = [jobs.JOBS[name][0][0] for name in jobs.SETS["probe"]]
    assert sorted(kinds) == ["acceptance", "alternatives", "gains", "scenarios", "shift"]
    options = (ROOT / ".github" / "workflows" / "rerun.yml").read_text().split("options: [")[1].split("]")[0]
    assert options.split(", ") == list(jobs.SETS)


def test_the_workflow_uploads_the_sealed_file_only():
    text = (ROOT / ".github" / "workflows" / "rerun.yml").read_text()
    assert text.count("upload-artifact") == 1
    assert [line.split(": ")[1] for line in text.splitlines() if line.strip().startswith("path:")] == [
        "${{ runner.temp }}/sealed.cms"]
    assert 'seal "$JOB" "$RUNNER_TEMP/out" "$RUNNER_TEMP/sealed.cms"' in text
    assert text.index("rerun.py fetch") < text.index("rerun.py run") < text.index("rerun.py seal")
    for public in ("pull_request", "actions/cache", "GITHUB_STEP_SUMMARY"):
        assert public not in text


@pytest.mark.parametrize("job", jobs.JOBS)
def test_the_scripts_take_every_job(job, tmp_path, monkeypatch):
    """Each command gets past its script's own options, up to the first file that isn't there."""
    modules = {f"analysis.{m.__name__.split('.')[-1]}": m
               for m in (acceptance_job, national_constants, run_scenario_unit, run_unit)}
    commands = []

    def pretend(label, command, log):
        commands.append(command)
        for made in (log, Path(command[command.index("--output") + 1])):
            made.parent.mkdir(exist_ok=True)
            made.touch()
        return True

    monkeypatch.setattr(jobs, "quietly", pretend)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "made_up.h5").write_text("")
    assert jobs.run(job, tmp_path / "data", tmp_path / "out", tmp_path / "work")
    assert len(commands) == (job != "acceptance") + len(jobs.JOBS[job])
    made = [command[command.index("--output") + 1] for command in commands]
    assert sorted(made) == sorted(str(tmp_path / "out" / name) for name in jobs.results(job)
                                  if name.endswith(".json"))
    for command in commands:
        if "--base-unit" in command:
            assert command[command.index("--base-unit") + 1] == made[1]
    assert all((tmp_path / "out" / name).is_file() for name in jobs.results(job))
    shutil.rmtree(tmp_path / "out")
    (tmp_path / "data" / "made_up.h5").unlink()
    for _, _, module, *options in commands:
        if "--alternative" in options:
            with pytest.raises(SystemExit, match="constants and dataset_end_year failed"):
                modules[module].main(options)
            continue
        with pytest.raises(FileNotFoundError, match=r"constants\.json|made_up\.h5"):
            modules[module].main(options)


@pytest.fixture
def stand_in(tmp_path):
    """A Python that records its command, printing an amount.

    It fails on a command that holds the text in ``fail``, or once it has written
    its result, that in ``fail_late``.
    """
    (tmp_path / "fail").write_text("--unit baseline")
    (tmp_path / "fail_late").write_text("nothing")
    script = tmp_path / "python"
    script.write_text(f"""#!{sys.executable}
import os, pathlib, sys
print("amount 12345.67")
if any(name.startswith("GITHUB_") for name in os.environ):
    print("amount 12345.67", file=open(os.environ["GITHUB_STEP_SUMMARY"], "a"))
print("amount 98765.43", file=sys.stderr)
out = pathlib.Path(sys.argv[sys.argv.index("--output") + 1])
fails = [(pathlib.Path(__file__).parent / name).read_text() in " ".join(sys.argv)
         for name in ("fail", "fail_late")]
if fails[0]:
    sys.exit(3)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(" ".join(sys.argv[1:]))
sys.exit(4 if fails[1] else 0)
""")
    script.chmod(0o755)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "made_up.h5").write_text("")
    return str(script)


def test_the_public_log_shows_no_output(tmp_path, stand_in, capfd, monkeypatch):
    out, summary = tmp_path / "out", tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert not jobs.run("scenarios-baseline-rapid", tmp_path / "data", out, tmp_path / "work", stand_in)
    shown = "".join(capfd.readouterr())
    assert "unit 1 of 2: exit 3" in shown and "unit 2 of 2: exit 0" in shown
    assert "12345" not in shown and "98765" not in shown
    assert not summary.exists()
    log = (out / "log.txt").read_text()
    assert log.count("12345.67") == log.count("98765.43") == 3
    (unit,) = (out / "units").iterdir()
    command = unit.read_text()
    assert "--unit grid:Rapid / proportional --intervals" in command
    assert f"--constants {out / 'constants.json'}" in command
    assert "--study ai_scenarios" in (out / "constants.json").read_text()
    assert not (out / "complete").exists()


@pytest.mark.parametrize("when, fails, made", [
    # The payroll alternatives read the first unit. A late failure leaves its file.
    ("fail", "--levels 0,10", []), ("fail_late", "--levels 0,10", [1]),
    ("fail", "savings_to_capital", [1, 3]), ("fail_late", "savings_to_wages", [1, 2, 3]),
    ("fail", "nothing", [1, 2, 3]),
])
def test_only_a_whole_job_is_marked_complete(tmp_path, stand_in, capfd, when, fails, made):
    job, out = "alternatives-savings", tmp_path / "out"
    (tmp_path / when).write_text(fails)
    whole = jobs.run(job, tmp_path / "data", out, tmp_path / "work", stand_in)
    assert whole == (out / "complete").exists() == (fails == "nothing")
    units = [out / "units" / f"{job}-{i}.json" for i in (1, 2, 3)]
    assert [i for i, path in enumerate(units, 1) if path.exists()] == made
    assert capfd.readouterr().out.count("not run, because unit 1 failed") == 2 * ("0,10" in fails)
    for path in units[1:]:
        assert not path.exists() or f"--base-unit {units[0]}" in path.read_text()


def test_targets_beside_the_data_mean_a_scaled_copy(tmp_path, stand_in, capfd):
    (tmp_path / "data" / jobs.TARGETS).write_text("{}")
    out, copy = tmp_path / "out", tmp_path / "work" / "scaled" / "made_up.h5"
    assert jobs.run("alternatives-savings", tmp_path / "data", out, tmp_path / "work", stand_in)
    assert "scaled copy of the data file: exit 0" in capfd.readouterr().out
    assert f"--dataset {tmp_path / 'data' / 'made_up.h5'} --targets" in copy.read_text()
    for path in (out / "constants.json", *(out / "units").iterdir()):
        assert f"--dataset {copy} " in path.read_text()
    (tmp_path / "fail").write_text("scale_self_employment")
    assert not jobs.run("shift-100", tmp_path / "data", tmp_path / "failed", tmp_path / "work", stand_in)
    assert not (tmp_path / "failed" / "constants.json").exists()


def test_a_command_that_makes_nothing_fails_its_job(tmp_path, stand_in, monkeypatch, capfd):
    monkeypatch.setattr(jobs, "quietly", lambda label, command, log: log.touch() or True)
    assert not jobs.run("acceptance", tmp_path / "data", tmp_path / "out", tmp_path / "work", stand_in)
    assert capfd.readouterr().out == "not made: units/acceptance-1.json\n"
    assert not (tmp_path / "out" / "complete").exists()


def _certificate(folder):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                    "-subj", "/CN=test", "-keyout", folder / "key.pem", "-out", folder / "cert.pem"],
                   check=True, capture_output=True)
    return folder / "key.pem", folder / "cert.pem"


def test_a_sealed_folder_opens_only_with_its_key(tmp_path):
    for name in ("ours", "theirs", "out", "opened"):
        (tmp_path / name).mkdir()
    (key, certificate), (other, _) = _certificate(tmp_path / "ours"), _certificate(tmp_path / "theirs")
    job = "scenarios-baseline-rapid"
    made = ["complete", "constants.json", "log.txt", f"units/{job}-1.json", f"units/{job}-2.json"]
    (tmp_path / "out" / "units").mkdir()
    for name in (*made, "group_00.npz", "units/group_00.npz"):
        (tmp_path / "out" / name).write_text("amount 12345.67")
    sealed = tmp_path / "sealed.cms"
    jobs.seal(job, tmp_path / "out", sealed, certificate)
    assert b"12345" not in sealed.read_bytes() and b"log.txt" not in sealed.read_bytes()

    def opened(with_key):
        return subprocess.run(["openssl", "cms", "-decrypt", "-inform", "DER", "-binary",
                               "-in", sealed, "-inkey", with_key], capture_output=True)

    assert b"12345" not in opened(other).stdout
    subprocess.run(["tar", "-xf", "-", "-C", tmp_path / "opened"], input=opened(key).stdout, check=True)
    # Nothing that isn't on the list of results goes in.
    opened_files = [path for path in (tmp_path / "opened").rglob("*") if path.is_file()]
    assert sorted(str(path.relative_to(tmp_path / "opened")) for path in opened_files) == made
    assert (tmp_path / "opened" / "log.txt").read_text() == "amount 12345.67"


def test_a_failed_seal_leaves_no_file(tmp_path, monkeypatch):
    (tmp_path / "out").mkdir()
    _, certificate = _certificate(tmp_path)
    # tar stops halfway, while openssl seals what little it gets.
    (tmp_path / "bin").mkdir()
    tar = tmp_path / "bin" / "tar"
    tar.write_text("#!/bin/sh\necho part\nexit 2\n")
    tar.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    with pytest.raises(SystemExit, match="tar failed"):
        jobs.seal("shift-100", tmp_path / "out", tmp_path / "sealed.cms", certificate)
    assert not (tmp_path / "sealed.cms").exists()


def test_the_repository_holds_the_certificate_and_no_key():
    assert "BEGIN CERTIFICATE" in (FOLDER / "public.pem").read_text()
    for path in FOLDER.rglob("*"):
        assert path.is_dir() or b"PRIVATE KEY" not in path.read_bytes()


def test_the_data_files():
    data = json.loads((FOLDER / "data.json").read_text())
    assert data["september"]["sha256"] == SEPTEMBER_SHA256
    for name, entry in data.items():
        assert entry["path"].startswith("releases/microcosm-us-2024-national/")
        assert ("targets" in entry) == name.endswith("-self-employment")
        if "targets" in entry:
            assert {**data[name.removesuffix("-self-employment")], "targets": entry["targets"]} == entry
            assert Path(entry["targets"]["path"]).parent == Path(entry["path"]).parent
    with pytest.raises(SystemExit, match="no file named"):
        jobs.fetch("unknown", ROOT)


def test_an_ordinary_file_leaves_no_targets_behind(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "_download", lambda name, release, file, target: target.write_text(name))
    for name in ("september-self-employment", "september"):
        (tmp_path / jobs.json.loads((FOLDER / "data.json").read_text())[name]["path"]).parent.mkdir(
            parents=True, exist_ok=True)
        jobs.fetch(name, tmp_path)
        assert (tmp_path / jobs.TARGETS).is_file() == name.endswith("-self-employment")


def test_a_changed_data_file_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs.urllib.request, "urlretrieve",
                        lambda url, target: Path(target).write_text("another file"))
    with pytest.raises(SystemExit, match="isn't the one"):
        jobs.fetch("september", tmp_path)
    assert not list(tmp_path.rglob("*.h5"))
