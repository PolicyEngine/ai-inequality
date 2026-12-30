"""Check the two shifts from their records alone."""

import json

import pytest

from analysis import shift_sampling as sampling, upload
from analysis.esi_sensitivity import PARAMETER
from analysis.run_record import DIRTY
from analysis.tests.test_state_groups import _complete


def pair():
    def run(path, multiplier):
        record = {
            "run_date": "2027-01-01" if multiplier is None else "2027-01-02",
            "code_commit": "a" * 40,
            "dataset_sha256": "c" * 64,
            "policyengine_version": "6.31.4",
            "policyengine_us_version": "2.247.2",
            "policyengine_core_version": "3.49.44",
        }
        if multiplier is not None:
            record["policyengine_bundle"] = {"parameter_overrides": {PARAMETER: multiplier}}
        interval = {
            **_complete(upload.INTERVAL),
            "shift_pct": 10, "draws": 4000, "seed": 42, "clusters": 100, "covers": "sampling",
        }
        interval["revenue"].update(total_rev_change_b=multiplier or 2, interval_95_b=[-1, 3])
        interval["states_with_payroll"]["CA"].update(
            state_net_change_with_payroll_b=4, interval_95_b=[3, 5]
        )
        return path, {"year": 2026, "metadata": record, "intervals": [interval]}

    return [run("full.json", None), run("default.json", 1.0)]


def test_both_orders_write_the_same_file(tmp_path):
    inputs = pair()
    paths = []
    for name, data in inputs:
        path = tmp_path / name
        upload.write(data, path, upload.INTERVALS)
        paths.append(str(path))
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    sampling.main([str(first), *paths])
    sampling.main([str(second), *reversed(paths)])
    assert first.read_bytes() == second.read_bytes()
    found = json.loads(first.read_text())
    meta = inputs[0][1]["metadata"].copy()
    meta.pop("run_date")
    assert found["metadata"] == {
        **meta, "year": 2026, "draws": 4000, "seed": 42, "clusters": 100, "covers": "sampling",
        "run_dates": {"0.22": "2027-01-01", "1.00": "2027-01-02"},
    }
    assert found["shift_pct"] == 10
    assert found["multipliers"] == {
        key: {
            "nation": {"change_b": value, "interval_95_b": [-1, 3]},
            "states": {
                **dict.fromkeys(upload.STATES, {"change_b": 1, "interval_95_b": [1, 1]}),
                "CA": {"change_b": 4, "interval_95_b": [3, 5]},
            },
        }
        for key, value in [("0.22", 2), ("1.00", 1)]
    }
    inputs[0][1]["metadata"]["policyengine_bundle"] = {"parameter_overrides": {PARAMETER: 0.22}}
    assert sampling.combine(inputs) == found


@pytest.mark.parametrize("count", [0, 1, 3])
def test_two_files(count):
    with pytest.raises(ValueError, match="two interval files"):
        sampling.combine((pair() * 2)[:count])


@pytest.mark.parametrize("value", [0.22, 0.23, 1.001, None])
def test_wrong_or_duplicate_multiplier(value):
    inputs = pair()
    inputs[1][1]["metadata"]["policyengine_bundle"]["parameter_overrides"][PARAMETER] = value
    with pytest.raises(ValueError, match="default.json.*multiplier"):
        sampling.combine(inputs)


def test_another_override():
    inputs = pair()
    inputs[1][1]["metadata"]["policyengine_bundle"]["parameter_overrides"]["other.setting"] = 1
    with pytest.raises(ValueError, match="default.json.*parameter_overrides"):
        sampling.combine(inputs)


@pytest.mark.parametrize("count", [0, 2])
def test_interval_count(count):
    inputs = pair()
    inputs[1][1]["intervals"] *= count
    with pytest.raises(ValueError, match="default.json.*one interval"):
        sampling.combine(inputs)


def test_wrong_shift():
    inputs = pair()
    inputs[1][1]["intervals"][0]["shift_pct"] = 20
    with pytest.raises(ValueError, match="default.json.*shift_pct"):
        sampling.combine(inputs)


@pytest.mark.parametrize("name,value", [
    ("year", 2027), ("dataset_sha256", "b" * 64), ("code_commit", "d" * 40),
    ("policyengine_version", "1"), ("policyengine_us_version", "2"),
    ("policyengine_core_version", "3"), ("seed", 1), ("draws", 10),
    ("clusters", 2), ("covers", "other"),
])
def test_different_records(name, value):
    inputs = pair()
    data = inputs[1][1]
    for section in (data, data["metadata"], data["intervals"][0]):
        if name in section:
            section[name] = value
    with pytest.raises(ValueError, match=f"default.json.*{name}"):
        sampling.combine(inputs)


@pytest.mark.parametrize("field,value", [
    ("interval_95_b", [1]), ("interval_95_b", [None, 1]),
    ("state_net_change_with_payroll_b", None),
])
def test_incomplete_state_line(field, value):
    inputs = pair()
    inputs[1][1]["intervals"][0]["states_with_payroll"]["CA"][field] = value
    with pytest.raises(ValueError, match=f"default.json.*CA.*{field}"):
        sampling.combine(inputs)


def test_dirty_code():
    inputs = pair()
    for _, data in inputs:
        data["metadata"]["code_commit"] += DIRTY
    with pytest.raises(ValueError, match="full.json.*uncommitted"):
        sampling.combine(inputs)
    sampling.combine(inputs, committed=False)


@pytest.mark.parametrize("index", [0, 1])
def test_check_before_using_either_record(index):
    inputs = pair()
    inputs[0][1]["year"] = None
    inputs[index][1]["private"] = "secret"
    with pytest.raises(ValueError, match="doesn't list") as error:
        sampling.combine(inputs)
    assert "private" not in str(error.value) and "secret" not in str(error.value)


@pytest.mark.parametrize("section,field", [
    ("file", "year"), ("metadata", "code_commit"), ("metadata", "run_date"), ("interval", "draws"),
    ("interval", "revenue"), ("interval", "states_with_payroll"), ("states", "CA"),
])
def test_a_missing_field(section, field):
    inputs = pair()
    data = inputs[1][1]
    interval = data["intervals"][0]
    sections = {"file": data, "metadata": data["metadata"], "interval": interval,
                "states": interval["states_with_payroll"]}
    del sections[section][field]
    with pytest.raises(ValueError, match=f"default.json.*{field} is missing"):
        sampling.combine(inputs)


def test_an_unreadable_file_is_named(tmp_path):
    path = tmp_path / "cut.json"
    path.write_text('{"year": 20')
    with pytest.raises(ValueError, match="cut.json: invalid JSON"):
        sampling.main([str(tmp_path / "out.json"), str(path), str(path)])


def test_a_field_off_the_list_is_not_written(tmp_path, monkeypatch):
    paths = []
    for name, data in pair():
        upload.write(data, tmp_path / name, upload.INTERVALS)
        paths.append(str(tmp_path / name))
    combine = sampling.combine
    monkeypatch.setattr(sampling, "combine", lambda inputs: {**combine(inputs), "extra": 1})
    with pytest.raises(ValueError, match="doesn't list"):
        sampling.main([str(tmp_path / "out.json"), *paths])
    assert not (tmp_path / "out.json").exists()
