"""Run Windfall Trust and Partnership on AI's 2030 scenarios through PolicyEngine-US.

Each run goes through the same machinery as `compute_ai_scenarios`: a fresh
managed microsimulation, `apply_ai_scenario`, `extract_results`,
`revenue_components` and `state_revenue_components`. On top of that row, each
run records three household-level measures the stock runner discards:

  - mean change in household net income by baseline market-income decile
    (deciles as `compute_decile_impacts.baseline_deciles` defines them);
  - the weighted number of people with positive earnings, which shows that
    the labor shock moves earnings without taking anyone's job;
  - unemployment compensation, a stored input in policyengine-us 1.764.6 that
    no scenario changes.

Every run builds the site's income-shift sweep accounting (#53) beside the
study's: each branch prices Medicaid enrollees at the baseline's cost per
enrollee (`health_tanf.price_medicaid_at_baseline`), and the revenue
components carry health spending by payer and TANF counted once
(`health_tanf.household_frame`), so `net_fiscal_impact` gives the sweep's
`total_change_with_health_tanf` and its federal and state chart lines. Neither
changes a figure the study reports, since household net income, benefits and
the SPM leave health coverage out. Decile impacts are kept for household net
income and for `household_net_income_including_health_benefits`. Per-state rows
are the sweep's (`compute_shift_sweep._state_delta_rows`): each state's
`state_net_change_b` counts its TANF once and its share of health spending, as
the site's state line does.

Each unit names its `method` for the labor shock (`METHODS`). Under "study",
as `apply_ai_scenario` alone does and the committed study did, the shock sets
the built `employment_income` and `self_employment_income`, so formulas that
read their stored `*_before_lsr` inputs (the TANF earned-income lists, the
self-employment income SNAP counts, Massachusetts's child care assistance) see
unshocked earnings. Under "sweep", as the income-shift sweep does,
`labor_inputs.set_labor_income` sets the stored inputs to the same values,
which is right because no labor supply response is modelled. Windfall's cells
run under "sweep". Neither method shocks `sstb_self_employment_income`, which
`LABOR_INCOME_VARS` leaves out.

The run reruns the study's Slow / Moderate / Rapid proportional scenarios, and
Rapid without retirement income, under both methods, and refuses to start
unless the runtime fingerprint, and the dataset checksum Microcosm's release
manifest declares, match the committed `analysis/outputs/ai_scenarios.json`.
The check on the loaded data itself is `--merge`'s: it refuses to write unless
the baseline reproduces the committed baseline's 16 numeric summary measures
and the "study" reruns reproduce the committed output on `RERUN_CHECK_FIELDS`
(health-inclusive Gini differs by up to 2.0e-4 because Medicaid is priced per
enrollee).

Usage (from the repository root, with the pinned runtime's interpreter).
One stage per process, so no process holds more than one simulation:

    HF_HUB_OFFLINE=1 python -m analysis.compute_windfall_scenarios \
        --stage baseline --households ~/somewhere/baseline_households.npz
    python -m analysis.compute_windfall_scenarios --list-units
    HF_HUB_OFFLINE=1 python -m analysis.compute_windfall_scenarios \
        --stage unit --unit study:Rapid --households ~/somewhere/baseline_households.npz
    ...one `--stage unit` process per listed unit...
    python -m analysis.compute_windfall_scenarios --merge

The baseline stage saves the baseline's household arrays (record-level
microdata) to `--households`, which must sit outside this repository, and
records the file's checksum in the checkpoint; each unit stage refuses arrays
whose checksum differs. Every record carries a digest of the analysis code
that produced it (`CODE_FILES`): a unit stage refuses to add a row under code
that differs from the staged baseline's, and `--merge` refuses rows from more
than one version or from code whose digest differs from the current checkout. A killed stage resumes from the checkpoint. Nothing here
writes the site's data files.
"""

from __future__ import annotations

import argparse
import contextlib
import gc
import hashlib
import json
import math
import os
import tempfile

import numpy as np
from microdf import MicroSeries

from . import branch_arrays, health_tanf
from .ai_scenarios import (
    CAPITAL_INCOME_VARS,
    LABOR_INCOME_VARS,
    TARGET_YEAR,
    apply_ai_scenario,
)
from .compute_ai_scenarios import (
    _baseline_context,
    _branch_name,
    _fiscal_row,
    _metadata,
    _metrics_row,
    append_checkpoint,
    load_checkpoint,
)
from .compute_decile_impacts import baseline_deciles
from .fiscal import net_fiscal_impact, revenue_components, state_revenue_components
from .labor_inputs import set_labor_income
from .metrics import extract_results
from .policyengine_runtime import managed_us_microsimulation, runtime_fingerprint
from .windfall_scenarios import (
    CAPITAL_SCOPES,
    CBO_GROWTH_2026,
    CBO_GROWTH_2026_2030,
    STUDY_CAPITAL_SCOPE_RERUN,
    STUDY_SCENARIOS,
    WINDFALL_HORIZON_YEARS,
    WINDFALL_LATEST,
    WINDFALL_METHODOLOGY_URL,
    WINDFALL_RETRIEVED,
    WINDFALL_SCENARIOS,
    WINDFALL_URL,
    study_scenarios,
    windfall_cells,
)

HERE = os.path.dirname(__file__)
OUTPUT_PATH = os.path.join(HERE, "outputs", "windfall_scenarios.json")
STAGE_CHECKPOINT = os.path.join(HERE, "outputs", "windfall_scenarios_checkpoint.jsonl")

#: The analysis modules whose code decides a row's numbers.
CODE_FILES = (
    "ai_scenarios.py",
    "branch_arrays.py",
    "compute_ai_scenarios.py",
    "compute_decile_impacts.py",
    "compute_shift_sweep.py",
    "compute_windfall_scenarios.py",
    "constants.py",
    "fiscal.py",
    "health_tanf.py",
    "labor_inputs.py",
    "metrics.py",
    "policyengine_runtime.py",
    "windfall_scenarios.py",
)

#: Health coverage totals `extract_results` computes. Household net income
#: and the revenue totals leave health coverage out, so these are reported
#: beside them, in $B.
HEALTH_FIELDS = (
    "healthcare_benefit_value_total",
    "medicaid_cost_total",
    "chip_benefit_total",
    "aca_ptc_total",
)

#: The study's committed run. Its runtime fingerprint and dataset checksum are
#: what "the pinned runtime and data" means here; its proportional rows are
#: what the reruns must reproduce.
COMMITTED_RUN_PATH = os.path.join(HERE, "outputs", "ai_scenarios.json")

BASELINE_KEY = "baseline"

#: How a unit applies the labor shock.
METHODS = {
    "study": (
        "as the committed study: the shock sets the built employment_income and "
        "self_employment_income only"
    ),
    "sweep": (
        "as the income-shift sweep: the shock also sets their stored "
        "*_before_lsr inputs (labor_inputs.set_labor_income)"
    ),
}

#: Fields compared between the reruns and the committed run.
RERUN_CHECK_FIELDS = (
    "total_rev_change_b",
    "fed_income_tax_change_b",
    "payroll_change_b",
    "state_tax_change_b",
    "benefits_change_b",
    "spm_poverty_rate",
    "net_gini",
    "market_gini",
)

#: Absolute tolerance the rerun check accepts, in each field's own units
#: ($B for revenue/tax/benefit fields, rates for poverty and Gini). On the
#: pinned runtime and data, reproduction is exact to float noise.
RERUN_TOLERANCE = 1e-6


def code_digest(files=CODE_FILES):
    """SHA-256 over the analysis modules that produce a row."""
    digest = hashlib.sha256()
    for name in files:
        with open(os.path.join(HERE, name), "rb") as handle:
            digest.update(name.encode() + b"\0" + handle.read() + b"\0")
    return digest.hexdigest()


def committed_run(path=COMMITTED_RUN_PATH):
    with open(path) as handle:
        return json.load(handle)


def expected_runtime(committed):
    metadata = committed["metadata"]
    return {
        "runtime_digest": metadata["runtime_fingerprint"]["digest"],
        "data_sha256": metadata["certified_data_artifact_sha256"],
        "data_build_id": metadata["certified_data_build_id"],
    }


def check_runtime(metadata, expected):
    """Stop unless this process runs the committed run's runtime and data."""
    found = {
        "runtime_digest": metadata["runtime_fingerprint"]["digest"],
        "data_sha256": metadata["certified_data_artifact_sha256"],
        "data_build_id": metadata["certified_data_build_id"],
    }
    mismatched = {
        key: (found[key], expected[key])
        for key in expected
        if found[key] != expected[key]
    }
    if mismatched:
        raise SystemExit(
            "Runtime does not match the committed ai_scenarios.json "
            f"(found, expected): {mismatched}"
        )


def run_units():
    """Every unit in queue order: the study's reruns first, then Windfall."""
    study = {scenario.name: scenario for scenario in study_scenarios()}
    reruns = [(name, scenario, "all") for name, scenario in study.items()]
    reruns.append(
        (
            f"{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement",
            study[STUDY_CAPITAL_SCOPE_RERUN],
            "excl_retirement",
        )
    )
    units = []
    for method, suffix in (("study", ""), ("sweep", "-sweep")):
        units += [
            {
                "key": f"study:{name}{suffix}",
                "kind": "study",
                "method": method,
                "scenario": scenario,
                "capital_scope": scope,
            }
            for name, scenario, scope in reruns
        ]
    units += [
        {
            "key": f"windfall:{cell.key}",
            "kind": "windfall",
            "method": "sweep",
            "scenario": cell.ai_scenario(),
            "capital_scope": cell.capital_scope,
            "cell": cell,
        }
        for cell in windfall_cells()
    ]
    return units


def _labor_earners(sim, year):
    """Weighted count of people with positive wages or self-employment income."""
    employment = sim.calculate("employment_income", period=year)
    self_employment = sim.calculate("self_employment_income", period=year)
    positive = employment.clip(lower=0) + self_employment.clip(lower=0)
    return float((positive > 0).sum())


#: Household net income with health coverage counted at its value.
NET_WITH_HEALTH = "household_net_income_including_health_benefits"


def _decile_impacts(scenario_net, base_net, weights, deciles):
    """Change in household net income by baseline market-income decile."""
    # Subtract arrays, not series, so pandas index alignment cannot pair the
    # wrong households.
    change = MicroSeries(
        np.asarray(scenario_net, dtype=float) - np.asarray(base_net, dtype=float),
        weights=weights,
    )
    base = MicroSeries(np.asarray(base_net, dtype=float), weights=weights)
    by_decile_mean = change.groupby(deciles).mean()
    by_decile_change_total = change.groupby(deciles).sum()
    by_decile_base_total = base.groupby(deciles).sum()
    by_decile_base_mean = base.groupby(deciles).mean()
    impacts = []
    for decile in range(1, 11):
        base_total = float(by_decile_base_total[decile])
        impacts.append(
            {
                "decile": decile,
                "baseline_mean_net": float(by_decile_base_mean[decile]),
                "mean_change": float(by_decile_mean[decile]),
                "pct_change": (
                    float(by_decile_change_total[decile]) / base_total
                    if base_total > 0
                    else None
                ),
            }
        )
    return impacts


def baseline_households(sim, year):
    """Household-level baseline series the scenario runs compare against."""
    market = sim.calculate("household_market_income", period=year)
    deciles = baseline_deciles(np.asarray(market, dtype=float), market.weights)
    net = sim.calculate("household_net_income", period=year)
    return {
        "household_id": np.asarray(
            sim.calculate("household_id", period=year), dtype=np.int64
        ),
        "net": net,
        "net_with_health": np.asarray(
            sim.calculate(NET_WITH_HEALTH, period=year), dtype=float
        ),
        "decile": deciles,
        "labor_earners": _labor_earners(sim, year),
        "unemployment_compensation": float(
            sim.calculate(
                "unemployment_compensation", period=year, map_to="household"
            ).sum()
        ),
        "person_id": np.asarray(
            sim.calculate("person_id", period=year), dtype=np.int64
        ),
        "medicaid_denominator": health_tanf.medicaid_denominator(sim, year),
    }


def household_outcomes(branch, base, year):
    """Decile impacts, earner count and UI for a scenario branch."""
    household_id = np.asarray(
        branch.calculate("household_id", period=year), dtype=np.int64
    )
    if not np.array_equal(household_id, base["household_id"]):
        raise ValueError("Scenario households are not in the baseline's order.")

    net = branch.calculate("household_net_income", period=year)
    weights = np.asarray(net.weights, dtype=float)
    if not np.array_equal(weights, np.asarray(base["net"].weights, dtype=float)):
        raise ValueError("Scenario household weights differ from the baseline's.")
    deciles = _decile_impacts(net, base["net"], weights, base["decile"])
    deciles_with_health = _decile_impacts(
        branch.calculate(NET_WITH_HEALTH, period=year),
        base["net_with_health"],
        weights,
        base["decile"],
    )

    earners = _labor_earners(branch, year)
    ui = float(
        branch.calculate(
            "unemployment_compensation", period=year, map_to="household"
        ).sum()
    )
    return {
        "decile_impacts": deciles,
        "decile_impacts_including_health": deciles_with_health,
        "labor_earners": earners,
        "labor_earners_change": earners - base["labor_earners"],
        "unemployment_compensation_b": ui / 1e9,
        "unemployment_compensation_change_b": (ui - base["unemployment_compensation"])
        / 1e9,
    }


REPO_ROOT = os.path.dirname(os.path.abspath(HERE))


def _stream_sha256(handle):
    handle.seek(0)
    digest = hashlib.sha256()
    for block in iter(lambda: handle.read(1 << 20), b""):
        digest.update(block)
    handle.seek(0)
    return digest.hexdigest()


def file_sha256(path):
    with open(path, "rb") as handle:
        return _stream_sha256(handle)


def _inside_a_git_tree(real):
    """Whether ``real`` or any folder above it holds a ``.git`` entry.

    Asking the file system, rather than comparing path strings, also catches
    another checkout and a case-insensitive spelling of this one.
    """
    folder = os.path.dirname(real)
    while True:
        if os.path.exists(os.path.join(folder, ".git")):
            return True
        parent = os.path.dirname(folder)
        if parent == folder:
            return False
        folder = parent


def _outside_repo(path):
    """Refuse a path inside any git checkout: the arrays are record-level."""
    real = os.path.realpath(os.path.expanduser(path))
    if _inside_a_git_tree(real):
        raise SystemExit(
            f"{path} is inside a git checkout. The baseline household arrays "
            "are record-level microdata; keep them outside every git repository."
        )
    if not real.endswith(".npz"):
        raise SystemExit(f"{path}: the household arrays file must end in .npz")
    return real


def save_households(path, base):
    """Write the baseline household arrays a later unit process needs.

    Writes through a mode 0600 temporary file and atomically replaces the
    destination so record-level arrays are never created world-readable.
    Returns the file's SHA-256, which the baseline checkpoint record keeps.
    """
    path = _outside_repo(path)
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=".households-", suffix=".npz.tmp", dir=directory
    )
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w+b") as handle:
            np.savez(
                handle,
                household_id=np.asarray(base["household_id"], dtype=np.int64),
                net=np.asarray(base["net"], dtype=float),
                net_weights=np.asarray(base["net"].weights, dtype=float),
                net_with_health=np.asarray(base["net_with_health"], dtype=float),
                decile=np.asarray(base["decile"]),
                labor_earners=np.float64(base["labor_earners"]),
                unemployment_compensation=np.float64(base["unemployment_compensation"]),
                person_id=np.asarray(base["person_id"], dtype=np.int64),
                medicaid_denominator=np.asarray(
                    base["medicaid_denominator"], dtype=float
                ),
            )
            handle.flush()
            os.fsync(handle.fileno())
            digest = _stream_sha256(handle)
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    return digest


def load_households(path, expected_sha256):
    """Read the arrays `save_households` wrote, verifying checksum on one handle."""
    path = _outside_repo(path)
    with open(path, "rb") as handle:
        found = _stream_sha256(handle)
        if found != expected_sha256:
            raise SystemExit(
                f"{path} has checksum {found}; the baseline checkpoint recorded "
                f"{expected_sha256}. Rerun --stage baseline."
            )
        with np.load(handle, allow_pickle=False) as data:
            return {
                "household_id": data["household_id"].copy(),
                "net": MicroSeries(
                    data["net"].copy(), weights=data["net_weights"].copy()
                ),
                "net_with_health": data["net_with_health"].copy(),
                "decile": data["decile"].copy(),
                "labor_earners": float(data["labor_earners"]),
                "unemployment_compensation": float(data["unemployment_compensation"]),
                "person_id": data["person_id"].copy(),
                "medicaid_denominator": data["medicaid_denominator"].copy(),
            }


def _household_summary(base):
    return {
        "labor_earners": base["labor_earners"],
        "unemployment_compensation_b": base["unemployment_compensation"] / 1e9,
    }


def _health(metrics):
    return {field: metrics[field] / 1e9 for field in HEALTH_FIELDS}


def _baseline_payload(sim, year, capital_income_vars):
    metrics = extract_results(sim, "Baseline", year=year)
    row = {
        "scenario": {"name": "Baseline", "label": "Baseline"},
        "context": _baseline_context(sim, year, capital_income_vars),
    }
    row.update(_metrics_row(metrics))
    row["health_b"] = _health(metrics)
    metadata = _metadata(sim, year, capital_income_vars)
    metadata["branch_arrays"] = branch_arrays.metadata()
    frame = health_tanf.household_frame(sim, year)
    return {
        "row": row,
        "revenue": revenue_components(sim, year=year, health_frame=frame),
        "states": state_revenue_components(sim, year=year, health_frame=frame),
        "metadata": metadata,
    }


def _run_unit(unit, baseline, base_households, year, factory, expected, digest):
    scenario = unit["scenario"]
    capital_income_vars = CAPITAL_SCOPES[unit["capital_scope"]]
    sim = factory()
    check_runtime(_metadata(sim, year, capital_income_vars), expected)
    branch, diagnostics = apply_ai_scenario(
        sim,
        _branch_name(scenario),
        scenario,
        year=year,
        capital_income_vars=capital_income_vars,
    )
    stored_inputs = []
    if unit["method"] == "sweep":
        # Before the branch calculates anything that reads a stored input.
        for var in LABOR_INCOME_VARS:
            shocked = np.asarray(branch.calculate(var, period=year), dtype=float)
            stored = set_labor_income(sim, branch, var, year, shocked)
            if stored is not None:
                stored_inputs.append(stored)
    elif unit["method"] != "study":
        raise ValueError(f"Unknown method {unit['method']!r}")
    # As the site's shift sweep does, and before anything reads Medicaid
    # costs: each state's Medicaid spending then moves with enrollment rather
    # than being spread back over the branch's own enrollees.
    person_id = np.asarray(branch.calculate("person_id", period=year), dtype=np.int64)
    if not np.array_equal(person_id, base_households["person_id"]):
        raise ValueError("Scenario people are not in the baseline's order.")
    health_tanf.price_medicaid_at_baseline(
        branch, base_households["medicaid_denominator"], year
    )
    metrics = extract_results(branch, scenario.label, year=year)
    frame = health_tanf.household_frame(branch, year)
    revenue = revenue_components(branch, year=year, health_frame=frame)
    delta = net_fiscal_impact(revenue, baseline["revenue"])
    states = state_revenue_components(branch, year=year, health_frame=frame)
    del frame
    # Imported here: compute_shift_sweep loads policyengine_us, which listing
    # units and merging don't need.
    from .compute_shift_sweep import _state_delta_rows

    row = {
        "key": unit["key"],
        "kind": unit["kind"],
        "method": unit["method"],
        "labor_stored_inputs_set": stored_inputs,
        "scenario": scenario.to_dict(),
        "capital_scope": unit["capital_scope"],
        "capital_income_vars": list(capital_income_vars),
        "code_digest": digest,
        "branch_arrays": branch_arrays.metadata(),
        "diagnostics": diagnostics,
        "state_deltas": _state_delta_rows(states, baseline["states"]),
        "household": household_outcomes(branch, base_households, year),
    }
    if unit["kind"] == "windfall":
        row["windfall"] = unit["cell"].to_dict()
    row.update(_metrics_row(metrics))
    row["health_b"] = _health(metrics)
    row.update(_fiscal_row(delta))
    # Every component `net_fiscal_impact` computes, so the report can split
    # the total without the simulator.
    row["fiscal_delta_b"] = {key: value / 1e9 for key, value in delta.items()}
    del branch, sim
    gc.collect()
    return row


def _jsonable(value):
    return json.loads(json.dumps(value, default=float))


def inputs_match(row, unit):
    """Whether a stored row was run with the inputs the current code gives.

    Checkpoints are keyed by unit and runtime only, so without this a change
    to the mapping would leave rows run on the old inputs in place.
    """
    if row["scenario"] != _jsonable(unit["scenario"].to_dict()):
        return False
    if row.get("capital_income_vars") != list(CAPITAL_SCOPES[unit["capital_scope"]]):
        return False
    if row.get("method") != unit["method"]:
        return False
    if unit["kind"] == "windfall":
        return row.get("windfall") == _jsonable(unit["cell"].to_dict())
    return True


def load_stage_checkpoint(fingerprint, path=None):
    """The staged baseline record (or None) and the unit rows, keyed by unit."""
    records = load_checkpoint(path or STAGE_CHECKPOINT, fingerprint)
    baseline = records.pop(BASELINE_KEY, None)
    return baseline, records


def _print_row(row):
    rev_with_health = row["fiscal_delta_b"]["total_change_with_health_tanf"]
    print(
        f"    revenue {rev_with_health:+,.1f}B"
        f"  (study {row['total_rev_change_b']:+,.1f}B)"
        f"  payroll {row['payroll_change_b']:+,.1f}B"
        f"  poverty {row['spm_poverty_rate']:.2%}"
        f"  net Gini {row['net_gini']:.4f}",
        flush=True,
    )


def _expected_and_fingerprint():
    expected = expected_runtime(committed_run())
    fingerprint = runtime_fingerprint()["digest"]
    if fingerprint != expected["runtime_digest"]:
        raise SystemExit(
            f"Runtime fingerprint {fingerprint} does not match the committed "
            f"run's {expected['runtime_digest']}."
        )
    return expected, fingerprint


def run_stage(stage, households, unit_key=None, share_branch_arrays=True, **kwargs):
    """Run one stage in this process: the baseline, or exactly one unit."""
    sharing = (
        branch_arrays.shared_branch_arrays(freeze_sources=True)
        if share_branch_arrays
        else contextlib.nullcontext()
    )
    with sharing:
        if stage == "baseline":
            return _baseline_stage(households, **kwargs)
        return _unit_stage(unit_key, households, **kwargs)


def _baseline_stage(
    households,
    year=TARGET_YEAR,
    capital_income_vars=CAPITAL_INCOME_VARS,
    factory=managed_us_microsimulation,
):
    expected, fingerprint = _expected_and_fingerprint()
    digest = code_digest()
    _outside_repo(households)
    staged, _ = load_stage_checkpoint(fingerprint)
    if staged is not None:
        recorded = staged.get("household_arrays_sha256")
        if (
            staged.get("code_digest") == digest
            and recorded
            and os.path.exists(os.path.expanduser(households))
            and file_sha256(os.path.expanduser(households)) == recorded
        ):
            print("Baseline already in the checkpoint; nothing to do.", flush=True)
            return STAGE_CHECKPOINT
        raise SystemExit(
            f"{STAGE_CHECKPOINT} holds a baseline from other code, or whose "
            "household arrays are missing or changed. Move that checkpoint out "
            "of analysis/outputs and rerun."
        )

    sim = factory()
    baseline = _baseline_payload(sim, year, capital_income_vars)
    check_runtime(baseline["metadata"], expected)
    base_households = baseline_households(sim, year)
    record = dict(baseline)
    record["household"] = _household_summary(base_households)
    record["household_arrays_sha256"] = save_households(households, base_households)
    record["code_digest"] = digest
    append_checkpoint(STAGE_CHECKPOINT, BASELINE_KEY, record, fingerprint)
    print(
        f"Baseline: poverty {baseline['row']['spm_poverty_rate']:.2%}, "
        f"net Gini {baseline['row']['net_gini']:.4f}, "
        f"household arrays sha256 {record['household_arrays_sha256'][:12]}",
        flush=True,
    )
    return STAGE_CHECKPOINT


def _unit_stage(
    unit_key,
    households,
    year=TARGET_YEAR,
    factory=managed_us_microsimulation,
):
    expected, fingerprint = _expected_and_fingerprint()
    digest = code_digest()
    units = {unit["key"]: unit for unit in run_units()}
    if unit_key not in units:
        raise SystemExit(f"Unknown unit {unit_key!r}; see --list-units.")
    baseline, done = load_stage_checkpoint(fingerprint)
    if baseline is None or "household_arrays_sha256" not in baseline:
        raise SystemExit("No staged baseline; run --stage baseline first.")
    if baseline.get("code_digest") != digest:
        raise SystemExit(
            "The staged baseline came from other code. Move "
            f"{STAGE_CHECKPOINT} out of analysis/outputs and rerun the baseline."
        )
    if unit_key in done:
        if not (
            done[unit_key].get("code_digest") == digest
            and inputs_match(done[unit_key], units[unit_key])
        ):
            raise SystemExit(
                f"{unit_key} is in the checkpoint from other code or inputs. "
                f"Move {STAGE_CHECKPOINT} out of analysis/outputs and rerun."
            )
        print(f"{unit_key} already in the checkpoint; nothing to do.", flush=True)
        return STAGE_CHECKPOINT
    base_households = load_households(households, baseline["household_arrays_sha256"])
    print(f"  {unit_key} ...", flush=True)
    row = _run_unit(
        units[unit_key],
        baseline,
        base_households,
        year,
        factory,
        expected,
        digest,
    )
    append_checkpoint(STAGE_CHECKPOINT, unit_key, row, fingerprint)
    _print_row(row)
    return STAGE_CHECKPOINT


def _gap_summary(gaps):
    within = all(gap <= RERUN_TOLERANCE for gap in gaps.values())  # NaN fails
    largest = (
        math.nan
        if any(math.isnan(gap) for gap in gaps.values())
        else max(gaps.values())
    )
    return {"max_abs_gap": largest, "gaps": gaps, "within_tolerance": within}


def _committed_reference_rows(committed):
    """The committed rows each study rerun must reproduce, keyed by unit."""
    proportional = {
        row["scenario"]["name"]: row
        for row in committed["scenarios"]
        if row["scenario"]["inequality"] == "proportional"
        and not row["scenario"]["hold_shares_fixed"]
    }
    references = {f"study:{name}": proportional[name] for name in STUDY_SCENARIOS}
    excluding = {
        row["scenario"]["name"]: row
        for row in committed["sensitivities"]["capital_scope_excluding_retirement"]
    }
    references[f"study:{STUDY_CAPITAL_SCOPE_RERUN}-excl_retirement"] = excluding[
        STUDY_CAPITAL_SCOPE_RERUN
    ]
    return references


def rerun_check(rows_by_key, committed):
    """Largest gap between each rerun and the committed row it reproduces."""
    result = {}
    for key, reference in _committed_reference_rows(committed).items():
        rerun = rows_by_key[key]
        result[key] = _gap_summary(
            {
                field: abs(rerun[field] - reference[field])
                for field in RERUN_CHECK_FIELDS
            }
        )
    return result


def baseline_check(baseline_row, committed):
    """Gap between the staged baseline and the committed run's baseline."""
    reference = committed["baseline"]
    fields = [
        field
        for field, value in reference.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    return _gap_summary(
        {field: abs(baseline_row[field] - reference[field]) for field in fields}
    )


#: Largest gap merge accepts between the sweep's chart lines plus the taxes
#: outside them and its health-inclusive total, in $B ($500k).
#: policyengine-us builds each aggregate from float32 values, so the lines
#: miss the total by rounding: the site's sweep on the same runtime and data
#: recorded up to 1.1e-5 $B (`src/data/shiftSweepData.json`), and this run's
#: 45 rows stay within 9.2e-6 $B. Allowing 5e-4 $B (~45x that float32 rounding
#: ceiling) stays well below program-level omissions such as SNAP ($7M in the
#: smallest Few Winners cell).
CHART_IDENTITY_TOLERANCE_B = 5e-4

#: Exact stored labor inputs every "sweep" unit must set on the pinned
#: policyengine-us 1.764.6 runtime (`LABOR_INCOME_VARS`).
EXPECTED_SWEEP_STORED_INPUTS = (
    "employment_income_before_lsr",
    "self_employment_income_before_lsr",
)

#: Tolerance for agreement between the serialized `_chart_identity_residual`
#: and the residual recomputed from the serialized `fiscal_delta_b` lines, $B.
CHART_RESIDUAL_CONSISTENCY_B = 1e-6


def _recomputed_chart_residual(delta):
    """Recompute `total_change_with_health_tanf - (federal + state + other)`."""
    try:
        federal = (
            delta["fed_income_tax_before_refundable_credits_change"]
            - (
                delta["household_refundable_tax_credits_change"]
                - delta["state_refundable_credits_change"]
            )
            + delta["employee_social_security_tax_change"]
            + delta["employee_medicare_tax_change"]
            + delta["self_employment_tax_change"]
            + delta["employer_payroll_tax_change"]
            - (
                delta["household_benefits_change"]
                - delta["state_benefits_change"]
                - delta["tanf_change"]
            )
            - delta["federal_health_change"]
        )
        state = (
            delta["state_tax_before_refundable_credits_change"]
            - delta["state_refundable_credits_change"]
            - delta["state_benefits_change"]
            - delta["tanf_charge_change"]
            - delta["state_health_change"]
        )
        other = delta["taxes_outside_charts_change"]
        total = delta["total_change_with_health_tanf"]
    except (KeyError, TypeError):
        return math.nan
    try:
        return float(total - (federal + state + other))
    except TypeError:
        return math.nan


def chart_identity_problems(records, units):
    """Units whose chart lines miss the health-inclusive total, or an empty list.

    Recomputes the identity from the serialized `fiscal_delta_b` components
    rather than trusting `_chart_identity_residual` alone, and checks every
    unit individually so a NaN or missing field fails wherever it sits.
    """
    problems = []
    for unit in units:
        delta = records[unit["key"]].get("fiscal_delta_b")
        if not isinstance(delta, dict):
            problems.append(unit["key"])
            continue
        saved = delta.get("_chart_identity_residual", math.nan)
        recomputed = _recomputed_chart_residual(delta)
        if not (
            isinstance(saved, (int, float))
            and not isinstance(saved, bool)
            and abs(saved) <= CHART_IDENTITY_TOLERANCE_B
            and abs(recomputed) <= CHART_IDENTITY_TOLERANCE_B
            and abs(recomputed - saved) <= CHART_RESIDUAL_CONSISTENCY_B
        ):
            problems.append(unit["key"])
    return problems


def method_check(records, units):
    """Problems with how each row applied the labor shock, or an empty list.

    "study" rows set no stored input. "sweep" rows must all set both stored
    labor inputs expected on the pinned runtime (`EXPECTED_SWEEP_STORED_INPUTS`).
    """
    problems = []
    expected = set(EXPECTED_SWEEP_STORED_INPUTS)
    sweep_sets = set()
    for unit in units:
        stored = tuple(records[unit["key"]].get("labor_stored_inputs_set", ()))
        if unit["method"] == "study" and stored:
            problems.append(f"{unit['key']} set {stored}")
        if unit["method"] == "sweep":
            sweep_sets.add(stored)
            if set(stored) != expected or len(stored) != len(expected):
                problems.append(
                    f"{unit['key']} set {stored}; expected {EXPECTED_SWEEP_STORED_INPUTS}"
                )
    if len(sweep_sets) != 1:
        problems.append(f"sweep rows set {sorted(sweep_sets)}")
    return problems


def merge(output_path=OUTPUT_PATH, committed_path=COMMITTED_RUN_PATH):
    """Write the output from the stage checkpoint, after checking it."""
    committed = committed_run(committed_path)
    expected = expected_runtime(committed)
    baseline, records = load_stage_checkpoint(expected["runtime_digest"])

    if baseline is None:
        raise SystemExit("No baseline in the checkpoint.")
    check_runtime(baseline["metadata"], expected)
    units = run_units()
    missing = [u["key"] for u in units if u["key"] not in records]
    if missing:
        raise SystemExit(f"{len(missing)} unit(s) not run yet: {missing}")
    digests = {baseline.get("code_digest")} | {
        records[u["key"]].get("code_digest") for u in units
    }
    if len(digests) != 1 or None in digests:
        raise SystemExit(f"Rows come from more than one code version: {digests}")
    current_digest = code_digest()
    recorded_digest = next(iter(digests))
    if recorded_digest != current_digest:
        raise SystemExit(
            f"Checkpoint code digest {recorded_digest} differs from current code "
            f"{current_digest}. Move {STAGE_CHECKPOINT} out of analysis/outputs "
            "and rerun."
        )
    stale = [u["key"] for u in units if not inputs_match(records[u["key"]], u)]
    if stale:
        raise SystemExit(
            f"Rows run with inputs the current code no longer gives: {stale}"
        )

    checks = rerun_check(records, committed)
    checks["Baseline"] = baseline_check(baseline["row"], committed)
    if not all(check["within_tolerance"] for check in checks.values()):
        raise SystemExit(f"Reruns do not reproduce the committed run: {checks}")
    method_problems = method_check(records, units)
    if method_problems:
        raise SystemExit(f"Labor-shock method check failed: {method_problems}")
    missed = chart_identity_problems(records, units)
    if missed:
        raise SystemExit(
            "Federal + state + other taxes miss the health-inclusive total by more "
            f"than {CHART_IDENTITY_TOLERANCE_B} $B in: {missed}"
        )

    baseline_row = dict(baseline["row"])
    baseline_row["household"] = baseline["household"]
    rows = [records[unit["key"]] for unit in units]
    result = {
        "year": TARGET_YEAR,
        "metadata": {
            **baseline["metadata"],
            "description": (
                "Windfall Trust and Partnership on AI's three main 2030 "
                "scenarios, mapped onto the AI-inequality study's scenario "
                "inputs and run on the committed run's runtime and data."
            ),
            "windfall": {
                "url": WINDFALL_URL,
                "methodology_url": WINDFALL_METHODOLOGY_URL,
                "retrieved": WINDFALL_RETRIEVED,
                "latest": WINDFALL_LATEST,
                "scenarios": WINDFALL_SCENARIOS,
                "horizon_years": WINDFALL_HORIZON_YEARS,
                "cbo_growth_2026": CBO_GROWTH_2026,
                "cbo_growth_2026_2030": CBO_GROWTH_2026_2030,
                "capital_scopes": {k: list(v) for k, v in CAPITAL_SCOPES.items()},
            },
            "code_digest": digests.pop(),
            "methods": METHODS,
            "rerun_check": checks,
            "committed_run": os.path.relpath(committed_path, os.path.dirname(HERE)),
        },
        "baseline": baseline_row,
        "rows": rows,
    }
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(output_path, "w") as handle:
        json.dump(result, handle, indent=2, default=float)
        handle.write("\n")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--merge", action="store_true")
    parser.add_argument("--output", default=OUTPUT_PATH)
    parser.add_argument(
        "--stage",
        choices=("baseline", "unit"),
        help="Run one stage in this process (see the module docstring).",
    )
    parser.add_argument("--unit", help="With --stage unit: the unit key to run.")
    parser.add_argument(
        "--households",
        help="With --stage: the baseline household arrays (.npz, outside the repo).",
    )
    parser.add_argument(
        "--list-units", action="store_true", help="Print every unit key, in order."
    )
    args = parser.parse_args(argv)
    if args.list_units:
        for unit in run_units():
            print(unit["key"])
        return
    if args.stage:
        if not args.households:
            parser.error("--stage needs --households")
        if args.stage == "unit" and not args.unit:
            parser.error("--stage unit needs --unit")
        path = run_stage(args.stage, args.households, unit_key=args.unit)
        print(f"Stage {args.stage} done: {path}")
        return
    if args.merge:
        result = merge(args.output)
        print(f"Saved {len(result['rows'])} rows to {args.output}")
        for name, check in result["metadata"]["rerun_check"].items():
            print(f"  rerun {name}: max gap {check['max_abs_gap']:.2e}")
        return
    parser.error("give --stage, --merge or --list-units")


if __name__ == "__main__":
    main()
