"""Rank states by how exposed their own-source revenue is to the AI shock.

The scenario run already stores per-state deltas; what it does not store is the
2030 per-state baseline those deltas should be measured against. This script
runs one baseline simulation to get those levels, joins them to the deltas in
`ai_scenarios.json`, and writes a normalized exposure ranking. With
`--baseline-unit` it reads the levels from `run_scenario_unit`'s baseline file
instead, and needs no engine.

SCOPE, and it decides how the ranking may be read
-------------------------------------------------
`household_state_tax_before_refundable_credits` adds exactly two things at
policyengine-us 1.764.6: `state_income_tax_before_refundable_credits` and
`state_use_tax`. So this script measures the **state income tax** channel
(plus a small use-tax component), net of refundable state credits and the
programs in `household_state_benefits`. New York's and Maryland's figures
include New York City's income tax and refundable credits, Maryland's county
income taxes and Montgomery County's earned income credit. California's
include San Francisco's Working Families Tax Credit. policyengine-us 2.x moves
the city and county taxes and credits into local totals, which the state totals
leave out (``scope_note``).

`household_state_benefits` also lists three programs that policyengine-us
1.764.6 computes only in Los Angeles County. One is the Los Angeles Department
of Water and Power's EZ-SAVE program. The other two, the infant supplement and
the expectant parent payment, are foster care payments that its own parameters
credit to the California Department of Social Services. Build p carries no
electricity bills (`pre_subsidy_electricity_expense`) and no foster care
placements (`is_in_foster_care`), so all three pay nothing, and the scope note
leaves them out.

It is *not* state own-source revenue in the budgetary sense. This script
counts no general sales, property, corporate income or severance taxes, and
no fees. Nationally those are roughly half of state and local own-source
revenue, and they are the bases that no-income-tax states rely on.

A score near zero here reflects the **income-tax channel**, not budgetary
resilience. Texas and Florida collect through sales taxes, and this script
counts none of them, so it misses their exposure to an AI boom through those
taxes. Washington is the informative case among states without a broad
income tax. At policyengine-us 1.764.6, `wa_income_tax_before_refundable_credits`
adds its capital gains excise and, from 2028, its 9.9% tax on income above
$1 million, so the 2030 ranking picks up both.

Usage:
    python -m analysis.compute_state_exposure
    Give it the data options of the scenarios run it reads (--dataset PATH
    --allow-unmanaged for a local file); it refuses scenarios from another file.
"""

from __future__ import annotations

import json
import os
import warnings

from . import branch_arrays, health_tanf
from .ai_scenarios import TARGET_YEAR
from .compute_ai_scenarios import (
    SHOCK_REVISION,
    add_dataset_args,
    count_tanf_once,
    reports_local_lines,
)
from .fiscal import state_revenue_components
from .policyengine_runtime import managed_us_run

SCENARIOS_PATH = os.path.join(os.path.dirname(__file__), "outputs", "ai_scenarios.json")
OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "outputs", "state_exposure.json")
WEBSITE_OUTPUT_PATH = os.path.join(
    os.path.dirname(__file__), "..", "src", "data", "stateExposureData.json"
)
BASELINE_CACHE = os.path.join(
    os.path.expanduser("~"),
    ".policyengine-runs",
    "ai-inequality-state-baseline-2030.json",
)

#: Cells to rank. The wage-spread variants bracket the range the Budget Lab
#: spans, so a state's exposure is reported as a band rather than a point.
VARIANTS = ["compressive", "proportional", "expansive"]

#: States whose modelled "income tax" is a narrow instrument rather than a
#: broad tax, so the percentage isn't comparable with other states'. Verified
#: from the variable composition at policyengine-us 1.764.6:
#: `wa_income_tax_before_refundable_credits` adds exactly
#: `wa_capital_gains_tax` and `wa_millionaires_tax`. From 2028 the second
#: taxes income above $1 million, wages included.
#: Low-rate broad-base states (AZ, LA, MS) are NOT in this category: their
#: percentages are comparable, they simply tax at lower rates.
NARROW_INCOME_TAX_STATES = {"WA"}

SCOPE_NOTE = (
    "Net = state income and use tax − refundable state credits − state-paid "
    "benefits. Washington's tax base is narrow: we count its excise tax on "
    "capital gains and its tax on income above about $1 million per individual "
    "or couple, which is due to start in 2028. We count state supplements to SSI, child care subsidies and "
    "other programs, such as New Jersey's property tax relief, as state-paid. "
    "New York's and Maryland's figures include New York City's income tax and "
    "refundable credits, Maryland's county income taxes and Montgomery "
    "County's earned income credit. California's include San Francisco's "
    "Working Families Tax Credit. We leave out Medicaid, CHIP and TANF. "
    "We count no sales, property, corporate or "
    "severance taxes, so we measure no exposure through them."
)

#: The sentences of ``SCOPE_NOTE`` that a model with local lines makes untrue.
_LOCAL_IN_STATE = (
    "New York's and Maryland's figures include New York City's income tax and "
    "refundable credits, Maryland's county income taxes and Montgomery "
    "County's earned income credit. California's include San Francisco's "
    "Working Families Tax Credit. We leave out Medicaid, CHIP and TANF. "
)
_LOCAL_LEFT_OUT = (
    "We leave out city and county income taxes and credits, such as New York "
    "City's and those of Maryland's counties. We also leave out Medicaid, CHIP "
    "and TANF. "
)

#: Local taxes and credits that decide which note holds, and the state total
#: that holds each at policyengine-us 1.764.6.
LOCAL_IN_STATE_TOTALS = {
    "nyc_income_tax_before_refundable_credits": "household_state_tax_before_refundable_credits",
    "md_local_income_tax_before_refundable_credits": "household_state_tax_before_refundable_credits",
    "nyc_refundable_credits": "household_refundable_state_tax_credits",
    "md_montgomery_eitc": "household_refundable_state_tax_credits",
    "ca_sf_wftc": "household_refundable_state_tax_credits",
}


def scope_note(local_lines):
    """What the state figures count, on a model with or without local lines.

    ``local_lines`` is ``compute_ai_scenarios.reports_local_lines``.
    ``SCOPE_NOTE`` describes policyengine-us 1.764.6, which has none.
    """
    if not local_lines:
        return SCOPE_NOTE
    return SCOPE_NOTE.replace(_LOCAL_IN_STATE, _LOCAL_LEFT_OUT)


def _verify_scope_note(sim, year, local_lines):
    """Check on the running engine what the note says of cities and counties."""
    variables = sim.tax_benefit_system.variables
    for name, total in LOCAL_IN_STATE_TOTALS.items():
        held = name in variables and name in health_tanf.added_names(sim, total, year)
        if held == bool(local_lines):
            raise ValueError(
                f"{total} {'adds' if held else 'does not add'} {name} on this "
                "engine, so the scope note is wrong; revise scope_note."
            )


def _verify_narrow_tax_states(sim):
    """Re-check, on the running engine, that each narrow-tax state's income tax
    adds only the taxes named here; the constant was read at 1.764.6."""
    expected = {"WA": {"wa_capital_gains_tax", "wa_millionaires_tax"}}
    variables = sim.tax_benefit_system.variables
    for state in NARROW_INCOME_TAX_STATES:
        name = f"{state.lower()}_income_tax_before_refundable_credits"
        adds = set(getattr(variables.get(name), "adds", None) or ())
        if adds != expected[state]:
            raise ValueError(
                f"{name} adds {sorted(adds)} on this engine, not "
                f"{sorted(expected[state])}; revisit NARROW_INCOME_TAX_STATES."
            )


@branch_arrays.sharing_where_ported()
def baseline_state_levels(
    microsim_factory, fingerprint, year=TARGET_YEAR, verbose=True, cache_path=None
):
    """Per-state baseline own-source levels, cached so this runs once.

    ``microsim_factory`` and ``fingerprint`` come from ``managed_us_run``. The
    cache records the fingerprint's digest, the year and how branches held
    arrays, and is reused only by a run that matches on all three; a cache from
    another engine or data file is recomputed.
    """
    cache_path = BASELINE_CACHE if cache_path is None else cache_path
    digest = fingerprint["digest"]
    if cache_path and os.path.exists(cache_path):
        with open(cache_path) as handle:
            cached = json.load(handle)
        if (
            isinstance(cached, dict)
            and cached.get("fingerprint") == digest
            and cached.get("year") == year
            and cached.get("branch_arrays") == branch_arrays.metadata()
            and cached.get("shock_revision") == SHOCK_REVISION
        ):
            if verbose:
                print("baseline state levels ... (cached)", flush=True)
            return cached["per_state"]
        warnings.warn(
            f"{cache_path} was written by another runtime, data file, year, branch "
            "setting or revision; "
            "recomputing.",
            stacklevel=2,
        )

    if verbose:
        print("baseline state levels ... (running simulation)", flush=True)
    sim = microsim_factory()
    count_tanf_once(sim, year)
    _verify_narrow_tax_states(sim)
    _verify_scope_note(sim, year, reports_local_lines())
    per_state = state_revenue_components(sim, year=year)

    if cache_path:
        _ensure_parent_dir(cache_path)
        with open(cache_path, "w") as handle:
            json.dump(
                {
                    "fingerprint": digest,
                    "year": year,
                    "branch_arrays": branch_arrays.metadata(),
                    "shock_revision": SHOCK_REVISION,
                    "per_state": per_state,
                },
                handle,
                default=float,
            )
    return per_state


def _ensure_parent_dir(path):
    """Create the directory a file will be written to; a bare filename needs none."""
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)


def _baseline_net(state_totals):
    """Baseline modelled state net own-source revenue, $B."""
    return (
        state_totals.get("household_state_tax_before_refundable_credits", 0.0)
        - state_totals.get("household_refundable_state_tax_credits", 0.0)
        - state_totals.get("household_state_benefits", 0.0)
    ) / 1e9


def checked_baseline(path, scenarios, committed=True):
    """Match the baseline to the scenarios before using its denominators."""
    from . import join_scenario_units

    with open(path) as handle:
        unit = json.load(handle)
    join_scenario_units.check_baseline(unit, committed)
    meta = scenarios.get("metadata") or {}
    expected = {
        "dataset_sha256": unit["metadata"]["dataset_sha256"],
        "shock_revision": SHOCK_REVISION,
        "year": unit["year"],
    }
    for name, value in expected.items():
        if meta.get(name) != value:
            raise ValueError(f"scenarios metadata.{name} differs from baseline")
    if "state_groups" in meta:
        groups = meta["state_groups"] or {}
        for name, value in (("code_commit", unit["metadata"]["code_commit"]),
                            ("dataset_end_year", unit["dataset_end_year"])):
            if groups.get(name) != value:
                raise ValueError(f"scenarios state_groups.{name} differs from baseline")
        keys = [u.get("checkpoint_key") for u in groups.get("units", [])
                if u.get("key") == "baseline"]
        if keys != [unit["checkpoint_key"]]:
            raise ValueError("scenarios baseline checkpoint_key differs")
    return unit


@branch_arrays.sharing_where_ported()
def build(
    year=TARGET_YEAR,
    verbose=True,
    scenarios_path=None,
    output_path=None,
    website_output_path=None,
    cache_path=None,
    dataset=None,
    allow_unmanaged=False,
    baseline_unit=None,
    committed=True,
):
    with open(scenarios_path or SCENARIOS_PATH) as handle:
        scenarios = json.load(handle)

    # The deltas come from the scenarios file and the denominators from this
    # runtime's baseline; both must come from the same runtime and data file or
    # the percentages mix vintages.
    if baseline_unit is not None:
        if dataset is not None or allow_unmanaged or cache_path is not None:
            raise ValueError("--baseline-unit excludes --dataset, --allow-unmanaged and --cache")
        unit = checked_baseline(baseline_unit, scenarios, committed)
        fingerprint = unit["metadata"]["runtime_fingerprint"]
    else:
        microsim_factory, fingerprint = managed_us_run(
            dataset=dataset, allow_unmanaged=allow_unmanaged
        )
    scenario_fingerprint = (
        scenarios.get("metadata", {}).get("runtime_fingerprint") or {}
    ).get("digest")
    current_fingerprint = fingerprint["digest"]
    if scenario_fingerprint is None:
        raise ValueError(
            "The scenarios file doesn't record the runtime and data file behind "
            "it; rerun it."
        )
    if scenario_fingerprint != current_fingerprint:
        raise ValueError(
            f"The scenarios file was computed by runtime {scenario_fingerprint}, "
            f"this baseline by {current_fingerprint}. Match the engine and the "
            "data options, or rerun one of them."
        )

    if scenarios.get("year") != year:
        raise ValueError(
            f"The scenarios file is for {scenarios.get('year')} and this baseline for {year}."
        )

    rows_by_label = {r["scenario"]["label"]: r for r in scenarios["scenarios"]}
    if baseline_unit is not None:
        baseline = unit["other"]["states"]
        local = unit["other"]["local_lines"]
        arrays = unit["metadata"]["branch_arrays"]
    else:
        baseline = baseline_state_levels(
            microsim_factory, fingerprint, year=year, verbose=verbose, cache_path=cache_path
        )
        local = reports_local_lines()
        arrays = branch_arrays.metadata()

    states = {}
    for variant in VARIANTS:
        row = rows_by_label.get(f"Rapid / {variant}")
        if row is None:
            continue
        for code, delta in row["state_deltas"].items():
            if not isinstance(delta, dict):
                continue
            entry = states.setdefault(
                code,
                {
                    "state": code,
                    "baseline_net_revenue_b": _baseline_net(baseline.get(code, {})),
                    "_households": baseline.get(code, {}).get("household_weight", 0.0),
                    "deltas_b": {},
                    "exposure_pct": {},
                },
            )
            change = delta.get("state_net_change_b", 0.0)
            entry["deltas_b"][variant] = change
            base = entry["baseline_net_revenue_b"]
            entry["exposure_pct"][variant] = (
                None if base <= 0 else 100.0 * change / base
            )

    ranked = []
    for entry in states.values():
        pcts = [v for v in entry["exposure_pct"].values() if v is not None]
        entry["exposure_pct_proportional"] = entry["exposure_pct"].get("proportional")
        entry["exposure_pct_min"] = min(pcts) if pcts else None
        entry["exposure_pct_max"] = max(pcts) if pcts else None

        # Three buckets, because the percentage means different things in each.
        # A state with no modelled base is unmeasured, not unexposed. A state
        # whose modelled income tax reaches only capital gains and income above
        # $1 million has a narrow denominator, so its percentage is not
        # comparable to a broad-base state's — that is a fact about the
        # instrument, not about the rate.
        households = entry.pop("_households", 0.0)
        base = entry["baseline_net_revenue_b"]
        entry["modelled_base_per_household"] = (
            (base * 1e9 / households) if households > 0 else 0.0
        )
        if base <= 0:
            kind = "none"
        elif entry["state"] in NARROW_INCOME_TAX_STATES:
            kind = "narrow"
        else:
            kind = "broad"
        entry["modelled_base_kind"] = kind
        entry["comparable_percentage"] = kind == "broad"
        ranked.append(entry)

    # The state code breaks ties (every state without a modelled base ties on
    # the first two keys), so the order does not depend on the scenarios
    # file's key order, which older runs took from set iteration.
    ranked.sort(
        key=lambda e: (
            e["exposure_pct_proportional"] is None,
            -(e["exposure_pct_proportional"] or 0.0),
            e["state"],
        )
    )

    payload = {
        "year": year,
        "scope_note": scope_note(local),
        "metadata": {
            k: scenarios["metadata"].get(k)
            for k in (
                "run_date",
                "budget_lab_version",
                "policyengine_version",
                "country_model_version",
                "certified_data_build_id",
                "dataset_uri",
                "dataset_sha256",
            )
        }
        # The baseline's setting; its cache is reused only when it matches.
        | {"branch_arrays": arrays},
        "states": ranked,
    }

    _ensure_parent_dir(output_path or OUTPUT_PATH)
    with open(output_path or OUTPUT_PATH, "w") as handle:
        json.dump(payload, handle, indent=2, default=float)

    # Trimmed payload for the site: drop nothing, it is already small.
    if website_output_path != "none":
        _ensure_parent_dir(website_output_path or WEBSITE_OUTPUT_PATH)
        with open(website_output_path or WEBSITE_OUTPUT_PATH, "w") as handle:
            json.dump(payload, handle, indent=2, default=float)

    if verbose:
        _report(payload)
    return payload


def _report(payload):
    print(f"\nSTATE EXPOSURE TO THE AI CAPITAL SHOCK (Rapid, {payload['year']})")
    print(f"scope: {payload['scope_note']}\n")
    header = (
        f"{'state':6s} {'baseline $B':>12s} {'Δ prop $B':>10s} "
        f"{'% of base':>10s} {'range across λ':>18s}"
    )
    print(header)
    print("-" * len(header))
    shown = 0
    for e in payload["states"]:
        if not e["comparable_percentage"]:
            continue
        shown += 1
        if shown > 15:
            break
        print(
            f"{e['state']:6s} {e['baseline_net_revenue_b']:>12.1f} "
            f"{e['deltas_b'].get('proportional', 0.0):>10.2f} "
            f"{e['exposure_pct_proportional']:>9.2f}% "
            f"{e['exposure_pct_min']:>8.2f}% – {e['exposure_pct_max']:.2f}%"
        )

    narrow = [e for e in payload["states"] if e["modelled_base_kind"] == "narrow"]
    if narrow:
        print("\nNarrow modelled income tax — percentage NOT comparable:")
        for e in narrow:
            print(
                f"  {e['state']}: {e['deltas_b'].get('proportional', 0.0):+.2f}B, "
                f"which is {e['exposure_pct_proportional']:.1f}% of a "
                f"${e['baseline_net_revenue_b']:.1f}B modelled base — but that "
                f"base is the capital-gains and millionaires taxes alone, not "
                f"the state's budget. The dollar delta is the meaningful figure."
            )

    zero = [e["state"] for e in payload["states"] if e["modelled_base_kind"] == "none"]
    print(
        f"\nNo modelled base at all ({len(zero)}): {', '.join(sorted(zero))}"
        "\n  -> unmeasured through this channel, NOT low exposure: these states"
        "\n     fund themselves through sales and other taxes outside the model."
    )


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scenarios", default=SCENARIOS_PATH)
    parser.add_argument("--output", default=OUTPUT_PATH)
    parser.add_argument(
        "--website-output",
        default=WEBSITE_OUTPUT_PATH,
        help="Site payload path; 'none' skips it.",
    )
    parser.add_argument(
        "--cache",
        default=None,
        help="Baseline cache; 'none' disables it.",
    )
    parser.add_argument(
        "--baseline-unit",
        help="run_scenario_unit's baseline file: take the levels from it and simulate nothing.",
    )
    add_dataset_args(parser)
    args = parser.parse_args(argv)
    build(
        scenarios_path=args.scenarios,
        baseline_unit=args.baseline_unit,
        output_path=args.output,
        website_output_path=args.website_output,
        cache_path="" if args.cache == "none" else args.cache,
        dataset=args.dataset,
        allow_unmanaged=args.allow_unmanaged,
    )


if __name__ == "__main__":
    main()
