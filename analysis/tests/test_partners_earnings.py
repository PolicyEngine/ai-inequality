"""Check the optional treatment of partners' self-employment earnings."""

import json
from itertools import islice

import numpy as np
import pytest

from analysis import ai_scenarios as ai
from analysis import (
    compare_runs,
    finish_rerun,
    join_scenario_units,
    national_constants,
    state_groups,
    upload,
)
from analysis import run_scenario_unit as unit
from analysis.tests import made_up_states, test_finish_rerun

FLAG = "move_partners_earnings"
EARNINGS = "partnership_self_employment_net_earnings"
YEAR = 2030


def test_baseline_refuses_option(capsys, tmp_path):
    with pytest.raises(SystemExit):
        unit.main(
            [
                "--dataset",
                "made.h5",
                "--work-dir",
                "work",
                "--constants",
                "constants.json",
                "--unit",
                "baseline",
                "--output",
                "out.json",
                "--move-partners-earnings",
            ]
        )
    assert "baseline cannot take --move-partners-earnings" in capsys.readouterr().err
    constants = {"study": "ai_scenarios", "year": YEAR}
    with pytest.raises(ValueError, match="baseline cannot"):
        unit.run_unit({}, constants, "baseline", tmp_path, move_partners_earnings=True)


def test_join_and_publication(tmp_path):
    base, first, second = islice(test_finish_rerun.scenario_units(), 3)
    units = finish_rerun.GRID[:2]
    saved = [base, first, second]

    def join():
        return join_scenario_units.join(saved, units)

    assert FLAG not in join()["metadata"]
    base["metadata"] = dict(base["metadata"], move_partners_earnings=True)
    with pytest.raises(ValueError, match=FLAG):
        join()
    del base["metadata"][FLAG]
    for item, spec in zip((first, second), units):
        item["metadata"] = dict(item["metadata"], move_partners_earnings=True)
        item["checkpoint_key"] = unit.checkpoint(*spec, move_partners_earnings=True)
        if item is first:
            with pytest.raises(ValueError, match=FLAG):
                join()
    joined = join()
    upload.check(joined, upload.AI_SCENARIOS)
    assert joined["metadata"][FLAG] is True
    with pytest.raises(ValueError, match="move-partners-earnings"):
        compare_runs.run_identity(joined)
    (tmp_path / "unit.json").write_text(json.dumps(first))
    with pytest.raises(finish_rerun.Refusal, match="metadata engine"):
        finish_rerun.inventory(tmp_path, "scenarios")
    first["checkpoint_key"] = unit.checkpoint(*units[0])
    with pytest.raises(ValueError, match="checkpoint key"):
        join()
    second["metadata"][FLAG] = False
    first["metadata"][FLAG] = False
    with pytest.raises(ValueError, match=FLAG):
        join()


def test_missing_earnings_column(tmp_path):
    pytest.importorskip("tables")
    pytest.importorskip("policyengine_us")
    path = made_up_states.write(tmp_path / "made.h5", made_up_states.tables(110))
    sim = national_constants.simulate(path, YEAR)
    with pytest.raises(ValueError, match=EARNINGS):
        ai.shock_sums(
            sim,
            "test",
            ai.build_scenario("Rapid"),
            YEAR,
            ai.CAPITAL_INCOME_VARS,
            None,
            move_partners_earnings=True,
        )


@pytest.mark.parametrize("groups", [1, 2])
def test_partner_inputs_and_tax(tmp_path, groups):
    pytest.importorskip("tables")
    pytest.importorskip("policyengine_us")
    tables = made_up_states.tables(110, seed=1)
    people = tables["person"]
    people[EARNINGS] = 0.0
    rows = people.index[:8]
    people.loc[rows, "partnership_income"] = [4e4, 4e4, 4e4, 0, 0, -2e4, -2e4, 0]
    people.loc[rows, EARNINGS] = [2e4, 2e4, -2e4, 2e4, -2e4, 2e4, -2e4, 0]
    people.loc[rows, "employment_income_before_lsr"] = 0.0
    people.loc[1, "employment_income_before_lsr"] = 1e6
    for name in (
        "self_employment_income_before_lsr",
        "sstb_self_employment_income_before_lsr",
    ):
        people.loc[rows, name] = 0.0
    path = made_up_states.write(tmp_path / "made.h5", tables, year=YEAR)
    plan = state_groups.cut(path, tmp_path / "groups", groups)
    seen = set()
    for group in plan["groups"]:
        sim = national_constants.simulate(group["file"], YEAR)
        indices = np.asarray(sim.calculate("person_id", YEAR), dtype=int) - 1
        seen.update(indices)
        original = people.loc[indices, EARNINGS].to_numpy()
        positive = people.loc[indices, "partnership_income"].to_numpy() > 0
        for kind in ("proportional", "compressive", "expansive"):
            scenario = ai.build_scenario("Rapid", inequality=kind)
            args = scenario, YEAR, ai.CAPITAL_INCOME_VARS, None
            held, before, settings = ai.shock_sums(sim, kind, *args)
            moved, after, changed = ai.shock_sums(
                sim, kind + "_moved", *args, move_partners_earnings=True
            )
            expected = original * np.where(positive, 1 + scenario.labor_growth, 1)
            assert np.array_equal(held.calculate(EARNINGS, YEAR), original)
            assert np.allclose(moved.calculate(EARNINGS, YEAR), expected, rtol=1e-6)
            assert before == after
            assert set(changed["related_inputs_set"]) == set(
                settings["related_inputs_set"]
            ) | {EARNINGS}
            for name in (
                *ai.LABOR_INCOME_VARS,
                *ai.CAPITAL_INCOME_VARS,
                *settings["labor_stored_inputs_set"],
                *settings["related_inputs_set"],
            ):
                assert np.array_equal(
                    held.calculate(name, YEAR), moved.calculate(name, YEAR)
                ), name
            delta = np.asarray(
                moved.calculate("self_employment_tax", YEAR)
            ) - np.asarray(held.calculate("self_employment_tax", YEAR))
            # Wages exhaust the Social Security base for the second partner.
            for index, rate in enumerate((0.124 + 0.029, 0.029)):
                change = 2e4 * scenario.labor_growth * 0.9235 * rate
                assert np.allclose(delta[indices == index], change, atol=0.001)
    assert seen == set(people.index)
