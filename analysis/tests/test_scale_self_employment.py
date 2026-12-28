"""Check the copy with self-employment income scaled to the IRS total."""

import hashlib
import json
import time

import numpy as np
import pandas as pd
import pytest

from analysis import accept_data_file as data
from analysis import scale_self_employment as scaling

pytest.importorskip("tables")

MAIN, SSTB = (f"{name}_before_lsr" for name in data.SELF_EMPLOYMENT)
TARGETS = {"targets": [{"name": data.TARGETS["self-employment income"] + "@2024", "target": 150.0}]}


@pytest.fixture
def source(tmp_path):
    def write(name="made.h5", year=2024, stored={"data_columns": True, "index": False}, **columns):
        household = pd.DataFrame({"household_id": [1, 2], "household_weight": [2.0, 0.5]})
        person = pd.DataFrame({
            "person_id": [1, 2, 3], "person_household_id": [2, 1, 1],
            MAIN: np.array([100, 40, -10], dtype="float32"), SSTB: [0.0, 95.0, 0.0],
            "self_employment_income_last_year": [7.0, 7.0, 7.0], "employment_income_before_lsr": [1.0, 2.0, 3.0],
            **columns,
        })
        person = person[[c for c in person if person[c].notna().any()]]
        path = tmp_path / name
        with pd.HDFStore(path, "w") as store:
            for table, frame in (("household", household), ("person", person)):
                store.put(table, frame, format="table", **stored)
            store.put("_time_period", pd.Series([year]), format="table", track_times=False)
        return path
    return write


def test_the_copy_holds_the_target_and_nothing_else_moves(source, tmp_path, monkeypatch):
    path, output = source(), tmp_path / "copies" / "made.h5"
    before = path.read_bytes()
    monkeypatch.setattr(scaling, "CHUNK", 2)
    scaling.scale(path, TARGETS, output)
    assert path.read_bytes() == before
    # The weighted total is 0.5 * 100 + 2 * (40 - 10 + 95) = 300, twice the target.
    old, new = pd.read_hdf(path, "person"), pd.read_hdf(output, "person")
    assert new[MAIN].tolist() == [50, 20, -5] and new[SSTB].tolist() == [0, 47.5, 0]
    pd.testing.assert_frame_equal(new.drop(columns=[MAIN, SSTB]), old.drop(columns=[MAIN, SSTB]))
    assert (new.dtypes == old.dtypes).all()
    pd.testing.assert_frame_equal(pd.read_hdf(path, "household"), pd.read_hdf(output, "household"))
    totals = data.read_file(output)["self_employment_net_b"]
    assert sum(totals.values()) == pytest.approx(150e-9)
    assert [p.name for p in output.parent.iterdir()] == ["made.h5"]


def test_the_same_file_gives_the_same_bytes_at_another_time(source, tmp_path):
    path, digests = source(stored={"data_columns": True, "index": True}), set()
    for name in ("a.h5", "b.h5"):
        scaling.scale(path, TARGETS, tmp_path / name)
        digests.add(hashlib.sha256((tmp_path / name).read_bytes()).hexdigest())
        time.sleep(1.1)
    assert len(digests) == 1


@pytest.mark.parametrize("fault, message", [
    ("target", "no target"), ("year", "year"), ("column", "one column for each"),
    ("both", "one column for each"), ("name", "one column for each"), ("sum", "one column for each"), ("blocks", "columns of its own"), ("loss", "no positive total"),
    ("exists", "exists"), ("weight", "no positive total"),
])
def test_refusals(source, tmp_path, capsys, fault, message):
    columns = {"column": {SSTB: np.nan}, "both": {data.SELF_EMPLOYMENT[0]: 987654.0},
               "name": {SSTB: np.nan, f"{data.SELF_EMPLOYMENT[1]}_before_response": 0.0},
               "sum": {"total_self_employment_income": 987654.0}, "blocks": {"stored": {}}, "loss": {MAIN: -987654.0},
               "weight": {"person_household_id": [2, 1, 3]}}.get(fault, {})
    path = source(year=2023 if fault == "year" else 2024, **columns)
    output, targets = tmp_path / "copy.h5", tmp_path / "targets.json"
    targets.write_text(json.dumps({"targets": []} if fault == "target" else TARGETS))
    if fault == "exists":
        output.write_text("kept")
    with pytest.raises(SystemExit):
        scaling.main(["--dataset", str(path), "--targets", str(targets), "--output", str(output)])
    printed = "".join(capsys.readouterr())
    assert message in printed and "987654" not in printed
    assert output.read_text() == "kept" if fault == "exists" else not output.exists()
    assert {p.name for p in tmp_path.iterdir()} <= {"made.h5", "targets.json", "copy.h5"}


def test_a_failed_copy_leaves_nothing(source, tmp_path, monkeypatch):
    totals = iter([300.0, 151.0])
    monkeypatch.setattr(scaling, "_total", lambda *args: next(totals))
    with pytest.raises(ValueError, match="isn't the target"):
        scaling.scale(source(), TARGETS, tmp_path / "copy.h5")
    assert [p.name for p in tmp_path.iterdir()] == ["made.h5"]
