"""The two committed scenario runs use different inputs on the same runtime.

``analysis/outputs/ai_scenarios.json`` is the scenario grid on the Budget Lab's
revised (2026-10-09, AI-Fiscal v1.0.1) inputs.
``analysis/outputs/ai_scenarios_v1_0_0_inputs.json`` is the same grid on their
July inputs, with the same runtime, data and net-income accounting. The
Moderate and Rapid 2030 labor shares changed, as did the CBO growth factor
(1.0976 before, (1.022)(1.018)^4 after).

- the baseline is the same up to rounding in the last digits, which differs
  between cloud machines;
- every row of each run carries the scenario its label names, on that run's
  labor shares and growth factor, so neither file can hold another run's rows;
- cells the labor-share revision does not touch (Slow, and every shares-fixed
  counterfactual) move only by what a 5e-6 change in the growth factor can
  move them.

The expected inputs are written out below, not read from ``ai_scenarios.py``:
these files are finished runs, and a change to the code that makes the next one
doesn't make them wrong.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from analysis.compare_scenario_vintages import labor_share_moved, vintage_rows
from analysis.reconcile_budget_lab import LABOR, VARIANT

OUTPUTS = Path(__file__).resolve().parents[1] / "outputs"

#: $B. The growth factor moved by about 5e-6 of itself, which moves g_Y by
#: about 5e-6. Revenue in the largest untouched cell (Rapid shares fixed) is
#: about $8,000B per unit of g_Y, so the expected move is about $0.04B.
#: A labor-share change moves the Moderate and Rapid cells by billions,
#: so 0.1 cannot hide one.
UNTOUCHED_TOL_B = 0.1

#: Real GDP growth a year in each scenario.
SPEEDS = {"Slow": 0.02, "Moderate": 0.026, "Rapid": 0.033}
SPREADS = ("compressive", "proportional", "expansive")
#: The shares of the new capital income that households realize.
REALIZATION = (0.0, 0.25, 0.5, 0.75, 1.0)
BASELINE_LABOR_SHARE = 0.555
#: Each run's 2030 labor shares and CBO's five-year growth factor.
INPUTS = {
    "ai_scenarios.json": (
        {"Slow": 0.55, "Moderate": 0.54, "Rapid": 0.52},
        1.022 * 1.018**4,
    ),
    "ai_scenarios_v1_0_0_inputs.json": (
        {"Slow": 0.55, "Moderate": 0.538, "Rapid": 0.513},
        1.0976,
    ),
}
RETIREMENT_INCOME = ["taxable_pension_income", "taxable_ira_distributions"]
CAPITAL_INCOME = [
    "long_term_capital_gains",
    "short_term_capital_gains",
    "taxable_interest_income",
    "qualified_dividend_income",
    "non_qualified_dividend_income",
    "rental_income",
    "partnership_s_corp_income",
    *RETIREMENT_INCOME,
]


def _load(name):
    return json.loads((OUTPUTS / name).read_text())


def _july_run():
    return _load("ai_scenarios_v1_0_0_inputs.json")


@pytest.fixture(scope="module")
def after():
    return _load("ai_scenarios.json")


def _scenario(run_name, name, spread, realized=1.0):
    """A scenario's saved record, worked out from the run's inputs.

    ``spread`` is "none" where labor and capital keep their shares of income.
    """
    fixed = spread == "none"
    shares, cbo_growth = INPUTS[run_name]
    output = (1 + SPEEDS[name]) ** 5 / cbo_growth
    labor = capital = output - 1
    if not fixed:
        labor = output * shares[name] / BASELINE_LABOR_SHARE - 1
        capital = output * (1 - shares[name]) / (1 - BASELINE_LABOR_SHARE) - 1
    label = f"{name} / {'shares fixed' if fixed else spread}"
    if realized != 1:
        label += f" / realization {realized:.0%}"
    return {
        "name": name,
        "label": label,
        "annual_gdp_growth": SPEEDS[name],
        "target_labor_share": shares[name],
        "baseline_labor_share": BASELINE_LABOR_SHARE,
        "inequality": spread,
        "realization_rate": realized,
        "hold_shares_fixed": fixed,
        "gdp_growth": output - 1,
        "capital_growth": capital,
        "effective_capital_growth": capital * realized,
        "labor_growth": labor,
        "inequality_lambda": {"compressive": 2 - output, "expansive": output}.get(spread, 1.0),
    }


def _expected_scenarios(run_name):
    """Every scenario in a run, in the order of its rows."""
    expected = [
        _scenario(run_name, name, spread) for name in SPEEDS for spread in ("none", *SPREADS)
    ]
    expected += [
        _scenario(run_name, "Rapid", "proportional", realized=rate) for rate in REALIZATION
    ]
    return expected + [_scenario(run_name, name, "proportional") for name in SPEEDS]


def _scenario_rows(doc):
    rows = list(doc["scenarios"])
    for group in ("realization", "capital_scope_excluding_retirement"):
        rows += list(doc["sensitivities"][group])
    return rows


def test_same_runtime_data_and_accounting(after):
    before = _july_run()
    assert before["metadata"]["budget_lab_version"] == "v1.0.0"
    assert after["metadata"]["budget_lab_version"] == "v1.0.1"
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
    # Revision 2 of the shock is the first that moves specified-service income.
    assert after["metadata"]["shock_revision"] >= 2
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
    assert len(pairs) == 1 + len(_expected_scenarios("ai_scenarios.json"))


@pytest.mark.parametrize("run_name", INPUTS)
def test_each_run_carries_the_scenarios_its_inputs_give(run_name):
    rows = _scenario_rows(_load(run_name))
    expected = _expected_scenarios(run_name)
    assert len(rows) == len(expected)
    for row, scenario in zip(rows, expected):
        close = {
            key: pytest.approx(value, rel=0, abs=1e-14) if isinstance(value, float) else value
            for key, value in scenario.items()
        }
        assert row["scenario"] == close, scenario["label"]


def test_capital_scope_rows_used_the_narrower_capital_set(after):
    narrower = [var for var in CAPITAL_INCOME if var not in RETIREMENT_INCOME]
    for row in after["sensitivities"]["capital_scope_excluding_retirement"]:
        assert row["diagnostics"]["capital_income_vars"] == narrower
    assert after["metadata"]["capital_income_vars"] == CAPITAL_INCOME
    for row in after["scenarios"]:
        assert row["diagnostics"]["capital_income_vars"] == CAPITAL_INCOME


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
    assert moved == 2 * len(SPREADS) + len(REALIZATION) + 2
