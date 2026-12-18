"""Check a rerun of the US income-shift sweep and split its change from an earlier run.

From the repository root:

    python -m analysis.compare_shift_sweeps NEW.json
        [--old OLD.json | --old-ref REF] [--expect-commit SHA] [--state CA]

``check_sweep`` tests a sweep that counts health coverage and TANF against the
identities that ``analysis/fiscal.py`` and ``analysis/compute_shift_sweep.py``
build into it, and returns every breach it finds. ``decompose`` splits each
shift's change in the total from an earlier run that counted neither into
three parts that add up to the change:

* ``same_definition``: the rerun's total on the earlier definition
  (``total_rev_change_published_definition_b``) less the earlier run's total.
  It holds everything else that differs between the runs: code, engine and
  data.
* ``tanf_counted_once``: ``tanf_in_state_benefits_change_b``, the copy of
  each state TANF program that ``household_state_benefits`` also lists, at the
  full amount for every eligible family. The earlier definition subtracts it
  on top of ``tanf``.
* ``health``: minus ``health_change_b``, what governments spend on health
  coverage.

``decompose_state`` splits one state's chart total the same way, with the TANF
charged to its state beyond that copy (``tanf_state_charge_change_b``) in place
of the copy. ``distribution_changes`` and ``decile_changes`` set the rerun's
Gini coefficients, top income shares, SPM poverty rate and decile impacts beside
the earlier run's.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_DATA = "src/data/shiftSweepData.json"

SHIFT_GRID = list(range(0, 101, 10))

#: Row fields a sweep carries once it counts health coverage and TANF.
ROW_FIELDS = (
    "revenue_change_b",
    "total_rev_change_b",
    "total_rev_change_excluding_health_b",
    "total_rev_change_published_definition_b",
    "health_change_b",
    "federal_health_change_b",
    "state_health_change_b",
    "health_value_change_b",
    "state_only_coverage_change_b",
    "healthier_oregon_overlap_change_b",
    "unfunded_federal_coverage_change_b",
    "unfunded_state_coverage_change_b",
    "excluded_health_programs_change_b",
    "tanf_change_b",
    "tanf_state_charge_change_b",
    "tanf_in_state_benefits_change_b",
    "taxes_outside_charts_change_b",
    "chart_identity_residual_b",
)

#: Fields each state's row carries.
STATE_FIELDS = (
    "state_tax_before_refundable_credits_change_b",
    "state_refundable_credits_change_b",
    "state_benefits_change_b",
    "state_net_change_b",
    "state_net_excluding_health_tanf_change_b",
    "state_health_change_b",
    "federal_health_change_b",
    "health_change_b",
    "state_only_coverage_change_b",
    "healthier_oregon_overlap_change_b",
    "unfunded_federal_coverage_change_b",
    "unfunded_state_coverage_change_b",
    "excluded_health_programs_change_b",
    "tanf_change_b",
    "tanf_state_charge_change_b",
    "tanf_in_state_benefits_change_b",
)

#: National row fields that add up the same field across the states' rows.
STATE_SUMS = (
    "state_tax_before_refundable_credits_change_b",
    "state_refundable_credits_change_b",
    "state_benefits_change_b",
    "tanf_change_b",
    "tanf_state_charge_change_b",
    "tanf_in_state_benefits_change_b",
    "state_health_change_b",
    "federal_health_change_b",
    "health_change_b",
    "state_only_coverage_change_b",
    "healthier_oregon_overlap_change_b",
    "unfunded_federal_coverage_change_b",
    "unfunded_state_coverage_change_b",
    "excluded_health_programs_change_b",
)

#: State fields the national row must equal the sum of where it has them:
#: from policyengine-us 2.x, the premium tax credit in force and the assigned
#: credit's value beyond it.
OPTIONAL_STATE_SUMS = (
    "premium_tax_credit_change_b",
    "ptc_value_not_in_force_change_b",
)

#: Largest chart identity residual check_sweep accepts, in $B. policyengine-us
#: adds float32 values, so the identity holds to about a millionth of the
#: aggregates (analysis/tests/test_health_tanf.py's _float32_slack): tens of
#: millions of dollars on the full dataset. A band that left out a program
#: would miss by billions.
CHART_RESIDUAL_LIMIT_B = 0.1

#: Tolerance for the identities the sweep builds in float64, in $B ($1,000).
EXACT_B = 1e-6


def _close(a, b, tol=EXACT_B):
    return abs(a - b) <= tol


def _check_state(label, code, d):
    missing = [field for field in STATE_FIELDS if d.get(field) is None]
    if missing:
        return [f"{label} {code}: no {', '.join(missing)}"]
    problems = []
    excluding = (
        d["state_tax_before_refundable_credits_change_b"]
        - d["state_refundable_credits_change_b"]
        - d["state_benefits_change_b"]
    )
    if not _close(d["state_net_excluding_health_tanf_change_b"], excluding):
        problems.append(
            f"{label} {code}: state_net_excluding_health_tanf_change_b "
            f"{d['state_net_excluding_health_tanf_change_b']:.6f} differs from tax less "
            f"credits and benefits, {excluding:.6f}"
        )
    net = excluding - d["tanf_state_charge_change_b"] - d["state_health_change_b"]
    if not _close(d["state_net_change_b"], net):
        problems.append(
            f"{label} {code}: state_net_change_b {d['state_net_change_b']:.6f} differs "
            f"from its parts, {net:.6f}"
        )
    charge = d["tanf_change_b"] - d["tanf_in_state_benefits_change_b"]
    if not _close(d["tanf_state_charge_change_b"], charge):
        problems.append(
            f"{label} {code}: tanf_state_charge_change_b "
            f"{d['tanf_state_charge_change_b']:.6f} differs from TANF less the TANF "
            f"copy in state benefits, {charge:.6f}"
        )
    health = d["federal_health_change_b"] + d["state_health_change_b"]
    if not _close(d["health_change_b"], health):
        problems.append(
            f"{label} {code}: health_change_b {d['health_change_b']:.6f} differs from "
            f"federal plus state health spending, {health:.6f}"
        )
    return problems


def _check_row(row):
    label = f"{row.get('shift_pct')}%"
    missing = [field for field in ROW_FIELDS if row.get(field) is None]
    if missing:
        return [f"{label}: no {', '.join(missing)}"]
    problems = []
    if row["shift_pct"] == 0:
        nonzero = [field for field in ROW_FIELDS if not _close(row[field], 0.0)]
        if nonzero:
            problems.append(f"0%: nonzero {', '.join(nonzero)}")
        return problems
    identities = (
        ("revenue_change_b", row["total_rev_change_b"], "total_rev_change_b"),
        (
            "total_rev_change_b",
            row["total_rev_change_excluding_health_b"] - row["health_change_b"],
            "the total without health less health spending",
        ),
        (
            "total_rev_change_excluding_health_b",
            row["total_rev_change_published_definition_b"]
            + row["tanf_in_state_benefits_change_b"],
            "the earlier definition's total plus the TANF copy in state benefits",
        ),
        (
            "health_change_b",
            row["federal_health_change_b"] + row["state_health_change_b"],
            "federal plus state health spending",
        ),
        (
            "tanf_state_charge_change_b",
            row["tanf_change_b"] - row["tanf_in_state_benefits_change_b"],
            "TANF less the TANF copy in state benefits",
        ),
    )
    for field, expected, description in identities:
        if not _close(row[field], expected):
            problems.append(
                f"{label}: {field} {row[field]:.6f} differs from {description}, "
                f"{expected:.6f}"
            )
    # policyengine-us adds healthcare_benefit_value in float32, so this one
    # holds to float32 rounding of the aggregates, as the chart identity does.
    # The assigned premium tax credit's value beyond the credit in force
    # (health_tanf.household_frame) leaves it too; zero before policyengine-us 2.x.
    priced = (
        row["health_value_change_b"]
        - row["healthier_oregon_overlap_change_b"]
        - row["excluded_health_programs_change_b"]
        - row["unfunded_federal_coverage_change_b"]
        - row["unfunded_state_coverage_change_b"]
        - row.get("ptc_value_not_in_force_change_b", 0.0)
    )
    if abs(row["health_change_b"] - priced) >= CHART_RESIDUAL_LIMIT_B:
        problems.append(
            f"{label}: health_change_b {row['health_change_b']:.6f} differs from "
            "healthcare_benefit_value less the Healthier Oregon overlap, the excluded "
            "programs, the unfunded coverage and the premium tax credit's value "
            f"beyond the credit in force, {priced:.6f}"
        )
    residual = row["chart_identity_residual_b"]
    if abs(residual) >= CHART_RESIDUAL_LIMIT_B:
        problems.append(
            f"{label}: chart identity residual {residual:+.4f}B reaches the "
            f"{CHART_RESIDUAL_LIMIT_B}B limit"
        )
    states = row.get("state_deltas") or {}
    if not states:
        return problems + [f"{label}: no state rows"]
    for code, d in states.items():
        problems.extend(_check_state(label, code, d))
    optional = tuple(field for field in OPTIONAL_STATE_SUMS if field in row)
    for field in STATE_SUMS + optional:
        value = row.get(field)
        if value is None:
            problems.append(f"{label}: no {field}")
            continue
        summed = sum(d.get(field) or 0.0 for d in states.values())
        if not _close(value, summed):
            problems.append(
                f"{label}: {field} {value:.6f} differs from the states' "
                f"{field} added up, {summed:.6f}"
            )
    return problems


#: Largest gap between a branch's Medicaid relative cost index and the
#: baseline's that check_sweep accepts: the branch reads it from its root.
INDEX_DRIFT_LIMIT = 1e-9
#: The first policyengine-us whose branches read Medicaid's relative cost
#: index from their root; a run on it or later must declare that it does.
INDEX_FROM_ROOT_MODEL = (2, 180, 1)


def _model_version(metadata):
    """The run's policyengine-us version as (major, minor, patch), or None."""
    text = metadata.get("policyengine_us_version") or (
        metadata.get("policyengine_bundle") or {}
    ).get("model_version")
    parts = re.findall(r"\d+", str(text or ""))[:3]
    return tuple(int(part) for part in parts) if len(parts) == 3 else None


def _check_index_drift(row, required):
    """A row's ``medicaid_relative_index_max_abs_diff`` problems.

    ``required`` where the run's model prices Medicaid from its root's
    relative cost index (``metadata.health_tanf_programs
    .medicaid_priced_from_root_index``): then every row, the baseline's
    included, must carry it. Wherever it appears it must be a finite number
    (not a boolean or null) in [0, INDEX_DRIFT_LIMIT].
    """
    label = f"{row.get('shift_pct')}%"
    field = "medicaid_relative_index_max_abs_diff"
    if field not in row:
        return [f"{label}: no {field}"] if required else []
    drift = row[field]
    if drift is None:
        return [f"{label}: {field} is null"]
    if isinstance(drift, bool) or not isinstance(drift, (int, float)) or not math.isfinite(drift):
        return [f"{label}: {field} {drift!r} isn't a finite number"]
    if not 0.0 <= drift <= INDEX_DRIFT_LIMIT:
        return [
            f"{label}: the branch's Medicaid relative cost index differs from the "
            f"baseline's by {drift:.3g}, outside [0, {INDEX_DRIFT_LIMIT:g}]"
        ]
    return []


def check_sweep(payload, expect_commit=None):
    """Every identity ``payload`` breaks, as messages; an empty list if none."""
    problems = []
    rows = payload.get("scenarios") or []
    shifts = [row.get("shift_pct") for row in rows]
    if shifts != SHIFT_GRID:
        problems.append(f"shift grid {shifts}, expected {SHIFT_GRID}")
    metadata = payload.get("metadata") or {}
    priced_from_root = (metadata.get("health_tanf_programs") or {}).get(
        "medicaid_priced_from_root_index"
    )
    model = _model_version(metadata)
    from_root_model = model is not None and model >= INDEX_FROM_ROOT_MODEL
    if from_root_model and priced_from_root is not True:
        problems.append(
            "metadata.health_tanf_programs.medicaid_priced_from_root_index is "
            f"{priced_from_root!r} for policyengine-us {'.'.join(map(str, model))}, "
            "whose branches read Medicaid's index from their root"
        )
    for row in rows:
        problems.extend(_check_row(row))
        problems.extend(
            _check_index_drift(row, required=priced_from_root is True or from_root_model)
        )
    bundle = metadata.get("policyengine_bundle") or {}
    if "net_income_excluded_benefits" not in bundle:
        problems.append(
            "metadata.policyengine_bundle records no net_income_excluded_benefits"
        )
    if not (metadata.get("baseline_facts") or {}).get("decile_impacts"):
        problems.append("metadata.baseline_facts carries no decile_impacts")
    if not metadata.get("health_tanf_programs"):
        problems.append("metadata carries no health_tanf_programs")
    if expect_commit is not None:
        commit = str(metadata.get("code_commit") or "")
        if not (commit and commit.startswith(expect_commit)):
            problems.append(
                f"metadata.code_commit {commit or 'missing'} doesn't match {expect_commit}"
            )
    return problems


def earlier_total(row):
    """A row's total on the definition the site used before it counted health and TANF."""
    value = row.get("total_rev_change_published_definition_b")
    return row["revenue_change_b"] if value is None else value


def earlier_state_total(d):
    """A state's chart total on the definition the site used before it counted health and TANF."""
    value = d.get("state_net_excluding_health_tanf_change_b")
    if value is not None:
        return value
    return (
        d["state_tax_before_refundable_credits_change_b"]
        - d["state_refundable_credits_change_b"]
        - d["state_benefits_change_b"]
    )


def _with_unexplained(part, earlier, parts):
    part["unexplained"] = part["total"] - (earlier + sum(part[name] for name in parts))
    return part


def decompose(new, old):
    """Each shift's change in the total from ``old`` to ``new``, in $B, by part."""
    old_rows = {row["shift_pct"]: row for row in old["scenarios"]}
    out = []
    for row in new["scenarios"]:
        earlier = earlier_total(old_rows[row["shift_pct"]])
        part = {
            "shift_pct": row["shift_pct"],
            "earlier_total": earlier,
            "same_definition": row["total_rev_change_published_definition_b"] - earlier,
            "tanf_counted_once": row["tanf_in_state_benefits_change_b"],
            "health": -row["health_change_b"],
            "total": row["total_rev_change_b"],
        }
        out.append(
            _with_unexplained(
                part, earlier, ("same_definition", "tanf_counted_once", "health")
            )
        )
    return out


def decompose_state(new, old, code):
    """Each shift's change in ``code``'s chart total from ``old`` to ``new``, in $B, by part."""
    old_rows = {row["shift_pct"]: row for row in old["scenarios"]}
    out = []
    for row in new["scenarios"]:
        d = (row.get("state_deltas") or {}).get(code)
        before = (old_rows[row["shift_pct"]].get("state_deltas") or {}).get(code)
        if d is None or before is None:
            continue
        earlier = earlier_state_total(before)
        part = {
            "shift_pct": row["shift_pct"],
            "earlier_total": earlier,
            "same_definition": d["state_net_excluding_health_tanf_change_b"] - earlier,
            "tanf": -d["tanf_state_charge_change_b"],
            "health": -d["state_health_change_b"],
            "total": d["state_net_change_b"],
        }
        out.append(
            _with_unexplained(part, earlier, ("same_definition", "tanf", "health"))
        )
    return out


def chart_totals(row):
    """The federal chart, the state charts, the taxes outside them and local transfers, in $B.

    The state charts add up each state's ``state_net_change_b``; the federal
    chart is what the total leaves after them, the taxes outside the charts,
    the local refundable credits and benefits outside them too (which lower
    the total; zero in rows from before policyengine-us 2.x) and the chart
    identity residual. ``src/utils/sweepRevenue.test.js`` checks the federal
    chart's bands against the same total.
    """
    states = sum(
        d["state_net_change_b"] for d in (row.get("state_deltas") or {}).values()
    )
    outside = row["taxes_outside_charts_change_b"]
    local = row.get("local_transfers_change_b", 0.0)
    federal = (
        row["total_rev_change_b"]
        - states
        - outside
        + local
        - row["chart_identity_residual_b"]
    )
    return {"federal": federal, "states": states, "outside": outside, "local_transfers": local}


#: Metadata entries that hold results or nested records rather than run facts.
_NOT_RUN_FACTS = ("policyengine_bundle", "baseline_facts", "health_tanf_programs")


def metadata_differences(new, old):
    """Run facts whose value differs between ``old`` and ``new``, as (key, old, new).

    Covers the top-level metadata and the ``policyengine_bundle`` record.
    """
    old_meta, new_meta = old.get("metadata") or {}, new.get("metadata") or {}
    scopes = (
        ("metadata", old_meta, new_meta),
        (
            "policyengine_bundle",
            old_meta.get("policyengine_bundle") or {},
            new_meta.get("policyengine_bundle") or {},
        ),
    )
    out = []
    for scope, a, b in scopes:
        for key in sorted(set(a) | set(b)):
            if scope == "metadata" and key in _NOT_RUN_FACTS:
                continue
            if a.get(key) != b.get(key):
                out.append((f"{scope}.{key}", a.get(key), b.get(key)))
    return out


#: Distribution measures on each sweep row, and how report() prints them.
DISTRIBUTION_FIELDS = (
    ("net_gini", "Net Gini", "gini"),
    ("market_gini", "Market Gini", "gini"),
    ("net_top_10_share", "Net top 10%", "share"),
    ("net_top_1_share", "Net top 1%", "share"),
    ("spm_poverty_rate", "SPM poverty", "share"),
)


def distribution_changes(new, old):
    """Each shift's distribution measures in both runs, where both carry them."""
    old_rows = {row["shift_pct"]: row for row in old["scenarios"]}
    out = []
    for row in new["scenarios"]:
        before = old_rows.get(row["shift_pct"]) or {}
        for field, _, _ in DISTRIBUTION_FIELDS:
            if row.get(field) is None or before.get(field) is None:
                continue
            out.append(
                {
                    "shift_pct": row["shift_pct"],
                    "field": field,
                    "earlier": before[field],
                    "rerun": row[field],
                    "change": row[field] - before[field],
                }
            )
    return out


def _deciles_at(payload, shift_pct):
    impacts = ((payload.get("metadata") or {}).get("baseline_facts") or {}).get(
        "decile_impacts"
    ) or {}
    for scenario in impacts.get("scenarios") or []:
        if scenario.get("shift_pct") == shift_pct:
            return {d["decile"]: d for d in scenario.get("deciles") or []}
    return {}


def decile_changes(new, old, shift_pct=10):
    """Each decile's change in mean net income at ``shift_pct`` in both runs.

    ``pct_change`` is in percent, as ``analysis/compute_decile_impacts.py``
    writes it; the baseline means show how far decile membership moved.
    """
    earlier, rerun = _deciles_at(old, shift_pct), _deciles_at(new, shift_pct)
    return [
        {
            "decile": decile,
            "earlier_pct_change": earlier[decile]["pct_change"],
            "rerun_pct_change": rerun[decile]["pct_change"],
            "earlier_baseline_mean_net": earlier[decile]["baseline_mean_net"],
            "rerun_baseline_mean_net": rerun[decile]["baseline_mean_net"],
        }
        for decile in sorted(set(earlier) & set(rerun))
    ]


def _b(value):
    return f"{value:+,.1f}"


def _number(value, spec, suffix=""):
    """``value`` in ``spec``, or "n/a" where compute_decile_impacts wrote none."""
    return "n/a" if value is None else f"{value:{spec}}{suffix}"


def _measure(value, change, kind):
    if kind == "gini":
        return f"{value:.4f} ({change:+.4f})"
    return f"{100 * value:.2f}% ({100 * change:+.2f} pt)"


def _short(value, width=70):
    text = json.dumps(value) if not isinstance(value, str) else value
    return text if len(text) <= width else text[: width - 1] + "…"


def report(new, old, state="CA"):
    """Markdown tables for a pull request: the rerun, its change from ``old``, and one state."""
    lines = [
        (
            "Rerun by shift ($B, 2026). The health and TANF columns flip the sign "
            "of the spending change, as the charts do."
        ),
        "",
    ]
    lines.append(
        "| Shift | Total | Federal chart | State charts | Taxes outside the charts "
        "| Local credits and benefits | Federal health | State health | TANF "
        "| Without health | Earlier definition |"
    )
    lines.append("|" + "---:|" * 11)
    for row in new["scenarios"]:
        charts = chart_totals(row)
        lines.append(
            f"| {row['shift_pct']}% | {_b(row['total_rev_change_b'])} "
            f"| {_b(charts['federal'])} | {_b(charts['states'])} | {_b(charts['outside'])} "
            f"| {_b(-charts['local_transfers'])} "
            f"| {_b(-row['federal_health_change_b'])} | {_b(-row['state_health_change_b'])} "
            f"| {_b(-row['tanf_change_b'])} | {_b(row['total_rev_change_excluding_health_b'])} "
            f"| {_b(row['total_rev_change_published_definition_b'])} |"
        )
    trough = min(new["scenarios"], key=lambda row: row["total_rev_change_b"])
    lines += [
        "",
        f"Lowest total: {_b(trough['total_rev_change_b'])}B at a {trough['shift_pct']}% shift.",
        "",
        "Change from the earlier run ($B):",
        "",
        (
            "| Shift | Earlier run | Same definition | TANF counted once "
            "| Health coverage | Rerun |"
        ),
        "|" + "---:|" * 6,
    ]
    for part in decompose(new, old):
        lines.append(
            f"| {part['shift_pct']}% | {_b(part['earlier_total'])} "
            f"| {_b(part['same_definition'])} | {_b(part['tanf_counted_once'])} "
            f"| {_b(part['health'])} | {_b(part['total'])} |"
        )
    if state:
        lines += [
            "",
            f"{state} chart ($B):",
            "",
            "| Shift | Earlier run | Same definition | TANF | Health coverage | Rerun |",
            "|" + "---:|" * 6,
        ]
        for part in decompose_state(new, old, state):
            lines.append(
                f"| {part['shift_pct']}% | {_b(part['earlier_total'])} "
                f"| {_b(part['same_definition'])} | {_b(part['tanf'])} "
                f"| {_b(part['health'])} | {_b(part['total'])} |"
            )
    changes = distribution_changes(new, old)
    if changes:
        kinds = {field: (label, kind) for field, label, kind in DISTRIBUTION_FIELDS}
        fields = [
            field
            for field, _, _ in DISTRIBUTION_FIELDS
            if any(c["field"] == field for c in changes)
        ]
        lines += [
            "",
            "Distribution measures: the rerun, and its change from the earlier run:",
            "",
            "| Shift | " + " | ".join(kinds[field][0] for field in fields) + " |",
            "|" + "---:|" * (len(fields) + 1),
        ]
        by_shift = {}
        for c in changes:
            by_shift.setdefault(c["shift_pct"], {})[c["field"]] = c
        for shift, row in by_shift.items():
            cells = [
                _measure(row[f]["rerun"], row[f]["change"], kinds[f][1])
                if f in row
                else ""
                for f in fields
            ]
            lines.append(f"| {shift}% | " + " | ".join(cells) + " |")
    deciles = decile_changes(new, old, 10)
    if deciles:
        lines += [
            "",
            (
                "Decile impacts at a 10% shift: change in mean net income (%), and "
                "each decile's baseline mean net income:"
            ),
            "",
            "| Decile | Earlier run | Rerun | Earlier baseline | Rerun baseline |",
            "|" + "---:|" * 5,
        ]
        for d in deciles:
            lines.append(
                f"| {d['decile']} | {_number(d['earlier_pct_change'], '+.2f', '%')} "
                f"| {_number(d['rerun_pct_change'], '+.2f', '%')} "
                f"| {_number(d['earlier_baseline_mean_net'], ',.0f')} "
                f"| {_number(d['rerun_baseline_mean_net'], ',.0f')} |"
            )
        # ai-inequality#53 gave baseline_deciles its tie and edge rules and made
        # the sweep record health_tanf_programs, so an earlier run without that
        # key sorted the old way.
        if "health_tanf_programs" not in old.get("metadata", {}):
            lines += [
                "",
                (
                    "The earlier run's code left the order of ties in baseline market "
                    "income to NumPy's default sort. `baseline_deciles` now breaks "
                    "those ties by row order. It also puts a household whose "
                    "cumulative weight lands exactly on a decile edge in the lower "
                    "decile, where the earlier code put it in the upper one. An edge "
                    "that falls inside a tie, such as the households with no market "
                    "income, can split it differently from the earlier run."
                ),
            ]
    differences = metadata_differences(new, old)
    if differences:
        lines += ["", "Run metadata that differs (earlier → rerun):", ""]
        lines += [f"- `{key}`: {_short(a)} → {_short(b)}" for key, a, b in differences]
    return "\n".join(lines)


def _load_old(path, ref):
    if path:
        with open(path) as f:
            return json.load(f)
    text = subprocess.run(
        ["git", "show", f"{ref}:{SITE_DATA}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("new", help="the rerun's sweep JSON")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--old", help="an earlier sweep JSON")
    source.add_argument(
        "--old-ref",
        default="origin/main",
        help=f"git ref whose {SITE_DATA} holds the earlier run (default origin/main)",
    )
    parser.add_argument(
        "--expect-commit", help="the analysis commit the rerun should record"
    )
    parser.add_argument("--state", default="CA", help="state to split (default CA)")
    args = parser.parse_args(argv)
    with open(args.new) as f:
        new = json.load(f)
    old = _load_old(args.old, args.old_ref)
    problems = check_sweep(new, expect_commit=args.expect_commit)
    residuals = [
        abs(row.get("chart_identity_residual_b") or 0.0) for row in new["scenarios"]
    ]
    print(f"Largest chart identity residual: {max(residuals):.4f}B")
    if problems:
        print(f"{len(problems)} problems:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Every identity holds.\n")
    print(report(new, old, args.state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
