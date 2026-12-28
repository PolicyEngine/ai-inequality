"""Every generated file must be what its generator makes from the committed run.

The site payload, the state exposure deltas and the paper's values and tables
are regenerated from ``analysis/outputs/ai_scenarios.json`` by repo code. These
tests regenerate them (or recompute their deltas) and compare with the
committed copies, so a rerun cannot ship next to stale derived files. The two
Budget Lab workbooks are pinned to the git blobs of AI-Fiscal's own copies.
"""

import filecmp
import json
import math
import subprocess
from pathlib import Path

import pytest

from analysis.website_exports import ai_scenarios_website_payload

ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = ROOT / "analysis" / "outputs"

# AI-Fiscal's results/aggregates/ai_fiscal_publishable_2030_latest.xlsx
# at 7e6335fb (July, v1.0.0) and 2190fe15 (October, v1.0.1).
OCTOBER_WORKBOOK = "yale_publishable_2030_v101.xlsx"
WORKBOOK_BLOBS = {
    "yale_publishable_2030.xlsx": "3090e94d86cad2fe7f1bf8f9271248c7afef6981",
    OCTOBER_WORKBOOK: "b4cdf12c8f7b0fbc6064d59647521451f86f0e88",
}

SCENARIO_RUNS = (
    "ai_scenarios.json",
    "ai_scenarios_v1_0_0_inputs.json",
    "ai_scenarios_buildo.json",
    "ai_scenarios_buildp_published.json",
    "ai_scenarios_buildp_corrected.json",
)


@pytest.fixture(scope="module")
def run():
    return json.loads((OUTPUTS / "ai_scenarios.json").read_text())


def test_site_payload_is_the_run(run):
    committed = json.loads((ROOT / "src" / "data" / "aiScenariosData.json").read_text())
    regenerated = json.loads(json.dumps(ai_scenarios_website_payload(run), default=float))
    assert committed == regenerated


def test_state_exposure_deltas_are_the_runs(run):
    exposure = json.loads((ROOT / "src" / "data" / "stateExposureData.json").read_text())
    assert exposure["metadata"]["certified_data_build_id"] == (
        run["metadata"]["certified_data_build_id"]
    )
    rapid = {
        row["scenario"]["inequality"]: row["state_deltas"]
        for row in run["scenarios"]
        if row["scenario"]["name"] == "Rapid" and not row["scenario"]["hold_shares_fixed"]
    }
    assert set(rapid) == {"compressive", "proportional", "expansive"}
    codes = sorted(state["state"] for state in exposure["states"])
    for deltas in rapid.values():
        assert codes == sorted(deltas)
    for state in exposure["states"]:
        assert state["deltas_b"].keys() == rapid.keys()
        for variant, delta in state["deltas_b"].items():
            assert delta == pytest.approx(
                rapid[variant][state["state"]]["state_net_change_b"], abs=1e-12
            ), (state["state"], variant)


def test_washingtons_narrow_base_is_named():
    """Its two taxes cover gains and, above $1 million, wages: not capital alone."""
    states = json.loads((ROOT / "src" / "data" / "stateExposureData.json").read_text())["states"]
    kinds = {state["state"]: state["modelled_base_kind"] for state in states}
    assert set(kinds.values()) == {"none", "narrow", "broad"}
    assert [code for code, kind in kinds.items() if kind == "narrow"] == ["WA"]
    for state in states:
        assert state["comparable_percentage"] == (state["modelled_base_kind"] == "broad")


@pytest.mark.parametrize("name", SCENARIO_RUNS)
def test_state_fields_sum_to_the_national_field_of_the_same_name(name):
    """A state field under another tax's name would not add up to that tax."""
    doc = json.loads((OUTPUTS / name).read_text())
    rows = doc["scenarios"] + [r for group in doc["sensitivities"].values() for r in group]
    assert len(rows) == 20
    for row in rows:
        states = row["state_deltas"].values()
        assert len(states) == 51
        # These have no national field.
        fields = set(next(iter(states))) - {
            "state_net_change_b",
            "state_net_change_with_health_and_tanf_b",
            "household_weight",
        }
        assert "household_tax_change_b" in fields and fields <= row.keys()
        for field in fields:
            total = math.fsum(state[field] for state in states)
            assert total == pytest.approx(row[field], rel=0, abs=1e-9), (
                row["scenario"]["label"],
                field,
            )


@pytest.mark.parametrize("name", sorted(WORKBOOK_BLOBS))
def test_budget_lab_workbooks_are_their_committed_copies(name):
    path = OUTPUTS / name
    if name == OCTOBER_WORKBOOK and not path.exists():
        pytest.skip(f"Awaiting the AI-Fiscal v1.0.1 workbook at {path}")
    blob = subprocess.check_output(
        ["git", "hash-object", str(path)], cwd=ROOT, text=True
    ).strip()
    assert blob == WORKBOOK_BLOBS[name]

    # Read the same cells and anchors used by the bridge and the paper.
    from analysis import reconcile_budget_lab as bridge

    if name == OCTOBER_WORKBOOK:
        assert path == Path(bridge.THEIRS_PATH)
        cit_ratio, revenue_ratio, moderate, rapid = 0.0127663, 0.176381, 113.3, 200.8
    else:
        assert path == Path(bridge.JULY_WORKBOOK)
        cit_ratio, revenue_ratio, moderate, rapid = 0.013, 0.177, 105.2, 170.7
    # FY2030 GDP in the CBO supplement, billions of dollars.
    assert bridge.their_anchors(path) == pytest.approx(
        {"cit_b": 37391 * cit_ratio, "revenue_b": 37391 * revenue_ratio}, abs=1e-9
    )
    grid = bridge.load_theirs(path)
    assert len(grid) == 18
    assert round(grid.loc["ai_M_R_S0_V1", "total_with_macro_cit"], 1) == moderate
    assert round(grid.loc["ai_R_R_S0_V1", "total_with_macro_cit"], 1) == rapid


def test_paper_values_and_tables_regenerate_identically(tmp_path):
    pytest.importorskip("openpyxl")
    from analysis.emit_paper_values import main

    main(paper_dir=str(tmp_path))
    for name in ("values_generated.tex", "tables_generated.tex"):
        assert filecmp.cmp(tmp_path / name, ROOT / "paper" / name, shallow=False), name
