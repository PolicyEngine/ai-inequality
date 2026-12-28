"""Compare the data checks with the income shift on made-up households."""

import json
import time

import pytest

pytest.importorskip("policyengine_us.tools.calculate_chunked")

from analysis import acceptance_job, national_constants, run_unit, state_groups
from analysis.tests import made_up_states


def test_groups_match_each_other_and_level_zero(tmp_path):
    made = made_up_states.tables(110, seed=1)
    person = made["person"]
    # Half the households carry one kind of marker, and half the other.
    home = person.person_household_id
    person["person_support_clone_index"] = (home % 2).where(home % 4 > 1)
    person["person_support_channel"] = home.map(lambda h: {0: "survey", 1: "puf_tax_detail"}.get(h % 4))
    person.loc[person.age < 16, "taxable_interest_income"] = 20_000
    path = made_up_states.write(tmp_path / "made.h5", made)
    work = tmp_path / "work"
    output = tmp_path / "out" / "acceptance.json"

    def run(groups):
        start = time.monotonic()
        assert acceptance_job.main([
            "--dataset", path, "--groups", str(groups),
            "--work-dir", str(work), "--output", str(output),
        ]) == 0
        print(f"{groups} groups, all years: {time.monotonic() - start:.2f}s")
        assert not list(work.iterdir())
        result = json.loads(output.read_text())
        assert result["dataset_sha256"] == state_groups.sha256(path)
        assert result["dependents_own_tax_2026"]["total_b"] > 0
        assert result["metadata"].pop("run_date")
        return result

    whole = run(1)
    grouped = run(2)
    plan = state_groups.cut(path, work, 1)
    constants = national_constants.first_pass(plan, dataset_end_year=2026)
    unit = run_unit.run_unit(plan, constants, [0], work, run=run_unit.run_group)
    sums = unit["levels"][0]["results"]
    gaps = []

    def compare(left, right):
        if isinstance(left, dict):
            assert left.keys() == right.keys()
            for key in left:
                compare(left[key], right[key])
        elif isinstance(left, float):
            gaps.append(abs(left - right) / abs(right) if right else abs(left))
            assert left == pytest.approx(right, rel=national_constants.RELATIVE_TOLERANCE, abs=0)
        else:
            assert left == right

    compare(grouped, whole)
    print(f"Largest relative gap between runs: {max(gaps):.3g}")
    gaps.clear()
    compare(grouped["spm_poverty_rate_2026"], sums["people_in_poverty"] / sums["people"])
    compare(grouped["medicaid_spending_b"]["2026"], sums["medicaid_cost_total"] / 1e9)
    print(f"Relative gaps against level zero: {gaps}")
