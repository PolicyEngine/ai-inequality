"""The two committed scenario runs use different inputs on the same runtime.

``analysis/outputs/ai_scenarios.json`` is the scenario grid on the Budget Lab's
revised (2026-10-09, AI-Fiscal v1.0.1) inputs.
``analysis/outputs/ai_scenarios_v1_0_0_inputs.json`` is the same grid on their
July inputs, with the same runtime, data and net-income accounting. The
Moderate and Rapid 2030 labor shares changed, as did the CBO growth factor
(1.0976 before, (1.022)(1.018)^4 after).

- the baseline is the same up to rounding in the last digits, which differs
  between cloud machines;
- every row of the current run carries exactly the scenario this module builds
  today, so the file cannot be a stale run under current labels;
- every row of the July run carries the July labor shares and growth factor;
- cells the labor-share revision does not touch (Slow, and every shares-fixed
  counterfactual) move only by what a 5e-6 change in the growth factor can
  move them.
"""

import json
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from analysis.ai_scenarios import (
    CAPITAL_INCOME_VARS,
    CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    INEQUALITY_VARIANTS,
    build_scenario,
    default_scenario_grid,
)
from analysis.compare_scenario_vintages import (
    JULY_CBO_GROWTH_FACTOR,
    JULY_TARGET_LABOR_SHARES,
    labor_share_moved,
    vintage_rows,
)
from analysis.compute_ai_scenarios import REALIZATION_SWEEP, SHOCK_REVISION
from analysis.reconcile_budget_lab import LABOR, VARIANT

OUTPUTS = Path(__file__).resolve().parents[1] / "outputs"

#: $B. The growth factor moved by about 5e-6 of itself, which moves g_Y by
#: about 5e-6. Revenue in the largest untouched cell (Rapid shares fixed) is
#: about $8,000B per unit of g_Y, so the expected move is about $0.04B.
#: A labor-share change moves the Moderate and Rapid cells by billions,
#: so 0.1 cannot hide one.
UNTOUCHED_TOL_B = 0.1


def _load(name):
    return json.loads((OUTPUTS / name).read_text())


def _july_run():
    return _load("ai_scenarios_v1_0_0_inputs.json")


@pytest.fixture(scope="module")
def after():
    return _load("ai_scenarios.json")


def _expected_current_scenarios():
    """What compute_ai_scenarios runs today, in the order it writes rows."""
    expected = default_scenario_grid()
    expected += [
        build_scenario("Rapid", inequality="proportional", realization_rate=rate)
        for rate in REALIZATION_SWEEP
    ]
    expected += [
        build_scenario(name, inequality="proportional")
        for name in ("Slow", "Moderate", "Rapid")
    ]
    return expected


def _scenario_rows(doc):
    rows = list(doc["scenarios"])
    for group in ("realization", "capital_scope_excluding_retirement"):
        rows += list(doc["sensitivities"][group])
    return rows


def test_same_runtime_data_and_accounting(after):
    before = _july_run()
    assert before["metadata"]["budget_lab_version"] == "v1.0.0"
    assert after["metadata"]["budget_lab_version"] == "v1.0.1"
    assert before["metadata"]["shock_revision"] == SHOCK_REVISION
    for key in (
        "shock_revision",
        "policyengine_version",
        "country_model_version",
        "certified_data_build_id",
        "certified_data_artifact_sha256",
        "net_income_excluded_benefits",
        "capital_income_vars",
    ):
        assert before["metadata"][key] == after["metadata"][key], key
    assert (
        before["metadata"]["runtime_fingerprint"]["digest"]
        == after["metadata"]["runtime_fingerprint"]["digest"]
    )


def _leaves(doc, path=""):
    """{path: value} for every number or string in nested JSON."""
    if not isinstance(doc, (dict, list)):
        return {path: doc}
    items = doc.items() if isinstance(doc, dict) else enumerate(doc)
    return {k: v for key, value in items for k, v in _leaves(value, f"{path}/{key}").items()}


def test_baseline_is_identical(after):
    """Equal up to the last digits, where separate cloud machines round differently."""
    ours, theirs = _leaves(_july_run()["baseline"]), _leaves(after["baseline"])
    assert ours.keys() == theirs.keys()
    for path, value in ours.items():
        if isinstance(value, float):
            assert value == pytest.approx(theirs[path], rel=1e-12, abs=0), path
        else:
            assert value == theirs[path], path


def test_rows_pair_one_to_one(after):
    pairs = vintage_rows(_july_run(), after)
    assert len(pairs) == 1 + len(_expected_current_scenarios())


def test_current_run_carries_the_scenarios_this_module_builds(after):
    rows = _scenario_rows(after)
    expected = _expected_current_scenarios()
    assert len(rows) == len(expected)
    for row, scenario in zip(rows, expected):
        # Exact: both sides are AIScenario.to_dict() from the same code, and
        # JSON round-trips a float's repr.
        assert row["scenario"] == scenario.to_dict(), row["scenario"]["label"]


def test_capital_scope_rows_used_the_narrower_capital_set(after):
    for row in after["sensitivities"]["capital_scope_excluding_retirement"]:
        assert row["diagnostics"]["capital_income_vars"] == list(
            CAPITAL_INCOME_VARS_EXCL_RETIREMENT
        )
    for row in after["scenarios"]:
        assert row["diagnostics"]["capital_income_vars"] == list(CAPITAL_INCOME_VARS)


def test_july_run_carries_the_july_inputs():
    rows = _scenario_rows(_july_run())
    expected = _expected_current_scenarios()
    assert len(rows) == len(expected)
    for row, scenario in zip(rows, expected):
        july = replace(
            scenario,
            target_labor_share=JULY_TARGET_LABOR_SHARES[scenario.name],
            cbo_growth_factor=JULY_CBO_GROWTH_FACTOR,
        )
        assert row["scenario"] == july.to_dict(), july.label


@pytest.mark.parametrize(
    "run_name,workbook,tolerance",
    [
        ("ai_scenarios.json", "yale_publishable_2030_v101.xlsx", 1e-12),
        # The July run keeps the rounded CBO growth factor, 1.0976. Their July
        # workbook uses (1.022)(1.018)^4, which moves growth by up to 5.6e-6.
        ("ai_scenarios_v1_0_0_inputs.json", "yale_publishable_2030.xlsx", 6e-6),
    ],
)
def test_run_inputs_are_the_budget_labs(run_name, workbook, tolerance):
    """Each case's growth rates and lambda against their workbook's cell_params."""
    cells = pd.read_excel(
        OUTPUTS / workbook, sheet_name="cell_params", engine="openpyxl"
    ).set_index(["variant", "share_mode", "labor_scenario"])
    rows = _load(run_name)["scenarios"]
    assert len(rows) == 12
    for row in rows:
        ours = row["scenario"]
        fixed = ours["hold_shares_fixed"]
        labor = "S0" if fixed else LABOR[ours["inequality"]]
        cell = cells.loc[(VARIANT[ours["name"]], "F" if fixed else "R", labor)]
        theirs = {
            "gdp_growth": cell["g_y"],
            "capital_growth": cell["g_k"],
            "labor_growth": cell["g_l"],
            # They leave lambda blank when all wages scale alike.
            "inequality_lambda": 1.0 if labor == "S0" else cell["lambda"],
        }
        assert labor != "S0" or pd.isna(cell["lambda"]), ours["label"]
        assert {field: ours[field] for field in theirs} == pytest.approx(
            theirs, rel=0, abs=tolerance
        ), ours["label"]


def test_only_the_reallocated_moderate_and_rapid_inputs_moved(after):
    for key, old, new in vintage_rows(_july_run(), after):
        if key == "baseline":
            continue
        s_old, s_new = old["scenario"], new["scenario"]
        for field in (
            "name",
            "label",
            "annual_gdp_growth",
            "inequality",
            "realization_rate",
            "hold_shares_fixed",
            "baseline_labor_share",
        ):
            assert s_old[field] == s_new[field], (key, field)
        if s_new["name"] == "Slow":
            assert s_old["target_labor_share"] == s_new["target_labor_share"], key
        else:
            assert s_old["target_labor_share"] != s_new["target_labor_share"], key


def test_cells_the_labor_share_revision_does_not_touch_barely_move(after):
    untouched = 0
    for key, old, new in vintage_rows(_july_run(), after):
        if key == "baseline" or labor_share_moved(new):
            continue
        untouched += 1
        assert abs(new["total_rev_change_b"] - old["total_rev_change_b"]) < (
            UNTOUCHED_TOL_B
        ), key
        assert abs(new["spm_poverty_rate"] - old["spm_poverty_rate"]) < 1e-4, key
    # Slow's three variants, its capital-scope row and the three shares-fixed
    # counterfactuals.
    assert untouched == 7


def test_the_revision_moves_every_reallocated_moderate_and_rapid_cell(after):
    moved = 0
    for key, old, new in vintage_rows(_july_run(), after):
        if key == "baseline" or not labor_share_moved(new):
            continue
        moved += 1
        assert abs(new["total_rev_change_b"] - old["total_rev_change_b"]) > 1.0, key
    # Moderate and Rapid in three variants, the five realization points and
    # two capital-scope rows.
    assert moved == 2 * len(INEQUALITY_VARIANTS) + len(REALIZATION_SWEEP) + 2
