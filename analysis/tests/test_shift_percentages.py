"""Every whole shift level keeps its own percentage in names, rows and files."""

import inspect
import json

import pytest

from analysis import compute_decile_impacts, compute_shift_sweep, uk_shift_sweep
from analysis.constants import whole_percent


def test_every_percentage_keeps_its_number():
    # int(0.29 * 100) is 28.
    assert [whole_percent(level / 100) for level in range(101)] == list(range(101))
    for level in (0.125, 0.2901, 0.005):
        with pytest.raises(ValueError, match="whole percentage"):
            whole_percent(level)


@pytest.mark.parametrize("sweep", [compute_shift_sweep, uk_shift_sweep])
def test_the_sweeps_truncate_no_percentage(sweep):
    assert "int(pct * 100)" not in inspect.getsource(sweep)


def test_a_manifest_that_lists_a_shift_twice_is_refused(tmp_path):
    scenarios = [{"shift_pct": p, "filename": f"{p}.csv.gz"} for p in (0, 28, 28)]
    (tmp_path / "manifest.json").write_text(json.dumps({"scenarios": scenarios}))
    with pytest.raises(ValueError, match="lists a shift twice"):
        compute_decile_impacts.decile_impacts(tmp_path)
