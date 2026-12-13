"""Check and summarize sensitivity runs of Medicaid's employer-coverage multiplier.

policyengine-us 2.201.4 prices a Medicaid enrollee who also reports employer
coverage (``has_esi``, outside long-term care and Medicare) at
``calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier`` (0.22)
times their cost group's per-enrollee amount. The parameter's own note calls
0.22 a calibrated modeling assumption, with 0.5 and 1.0 as sensitivity values.

Run each value to its own file, with no microdata, so the runs don't overwrite
each other::

    python -m analysis.compute_shift_sweep --levels 10 --microdata-output-dir '' \\
        --parameter calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier=M \\
        --output analysis/outputs/esi_sensitivity/sweep_10pct_esi_M.json

(add ``--dataset`` and ``--allow-unmanaged`` for an explicit local dataset).
Each run's baseline and 10% branch both carry M. Then::

    python -m analysis.esi_sensitivity PUBLISHED.json CONTROL.json [RUN.json ...] [--out SUMMARY.json]

The control, at 0.22, must reproduce the published sweep's 10% row in every
numeric field, state rows included, before the others count. Across the runs:

- each run overrides the multiplier and nothing else;
- every run has the same numeric fields, all finite;
- only the fields in ``MOVES_WITH_PRICE`` (health dollars and the totals that
  net them in, national and by state, plus the federal match flags, which
  count Medicaid and CHIP costs), ``RATIOS_WITH_HEALTH`` and the identity
  residuals may move; any other field that moves fails the check;
- every dollar field that moves is linear in the multiplier, since an
  enrollee with employer coverage costs M times their group amount and every
  such field sums those costs;
- the totals move by exactly minus the health lines: all governments' total
  by minus health spending, each state's net by minus its health spending.

It exits 1 if the control or any check fails; with no RUN files it checks the
control alone.
"""

from __future__ import annotations

import json
import math
import sys

PARAMETER = "calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier"
DEFAULT_MULTIPLIER = 0.22
SHIFT_PCT = 10
TOLERANCE = 1e-6
LINEARITY_TOLERANCE = 1e-3
RESIDUAL_LIMIT = 1e-3
STATE = "CA"

#: Dollar fields (by leaf name) that price Medicaid and CHIP enrollment, or
#: net it in: these may move with the multiplier, linearly.
MOVES_WITH_PRICE = frozenset(
    {
        "health_change_b",
        "federal_health_change_b",
        "state_health_change_b",
        "health_value_change_b",
        "excluded_health_programs_change_b",
        "state_only_coverage_change_b",
        "healthier_oregon_overlap_change_b",
        "unfunded_federal_coverage_change_b",
        "unfunded_state_coverage_change_b",
        "total_rev_change_b",
        "revenue_change_b",
        "state_net_change_b",
    }
)
#: Federal shares the model books for people its immigration tests bar
#: (Medicaid, CHIP and the Medicare Savings Programs), which also move.
MOVES_WITH_PRICE_PREFIXES = ("federal_match_flags.",)
#: Ratios that count health benefits: they may move, not linearly.
RATIOS_WITH_HEALTH = frozenset({"net_gini_including_health_benefits"})
#: Accounting residuals: they may move, but must stay near zero.
RESIDUALS = frozenset({"identity_residual_b", "chart_identity_residual_b"})

NATIONAL_LINES = (
    ("total_rev_change_b", "All governments, counting health"),
    ("total_rev_change_excluding_health_b", "All governments, before health"),
    ("health_change_b", "Health coverage spending"),
    ("federal_health_change_b", "Federal health coverage spending"),
    ("state_health_change_b", "State health coverage spending"),
)
STATE_LINES = (
    ("state_net_change_b", f"{STATE} net, counting health"),
    ("state_health_change_b", f"{STATE} state health coverage spending"),
    ("federal_health_change_b", f"Federal health coverage spending in {STATE}"),
)


def row_at(result: dict, shift_pct: int = SHIFT_PCT) -> dict:
    rows = [row for row in result["scenarios"] if row.get("shift_pct") == shift_pct]
    if len(rows) != 1:
        raise ValueError(f"expected one {shift_pct}% row, found {len(rows)}")
    return rows[0]


def overrides_of(result: dict) -> dict:
    bundle = (result.get("metadata") or {}).get("policyengine_bundle") or {}
    return dict(bundle.get("parameter_overrides") or {})


def multiplier_of(result: dict) -> float | None:
    """The multiplier a run's bundle records as an override, or None."""

    return overrides_of(result).get(PARAMETER)


def numeric_leaves(obj, prefix: str = ""):
    """``(dotted path, float)`` for every number in ``obj``, booleans excluded."""

    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        yield prefix, float(obj)
    elif isinstance(obj, dict):
        for key, value in obj.items():
            yield from numeric_leaves(value, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from numeric_leaves(value, f"{prefix}[{index}]")


def moved_fields(a: dict, b: dict, tolerance: float = TOLERANCE):
    """Fields on one side only, and ``{path: (a, b)}`` for fields that differ."""

    left, right = dict(numeric_leaves(a)), dict(numeric_leaves(b))
    one_side = sorted(set(left) ^ set(right))
    moved = {}
    for path in sorted(set(left) & set(right)):
        x, y = left[path], right[path]
        if not (math.isfinite(x) and math.isfinite(y)) or abs(x - y) > tolerance:
            moved[path] = (x, y)
    return one_side, moved


def _leaf(path: str) -> str:
    return path.rsplit(".", 1)[-1]


def may_move(path: str) -> str | None:
    """How a field may move with the multiplier: "linear", "ratio",
    "residual", or None where it may not move at all."""

    if _leaf(path) in MOVES_WITH_PRICE or path.startswith(MOVES_WITH_PRICE_PREFIXES):
        return "linear"
    if _leaf(path) in RATIOS_WITH_HEALTH:
        return "ratio"
    if _leaf(path) in RESIDUALS:
        return "residual"
    return None


def nonfinite(result: dict) -> list[str]:
    return [path for path, value in numeric_leaves(row_at(result)) if not math.isfinite(value)]


def check_control(published: dict, control: dict) -> list[str]:
    """Problems with the 0.22 control; empty when it reproduces the published row."""

    problems = []
    if overrides_of(control) != {PARAMETER: DEFAULT_MULTIPLIER}:
        problems.append(
            f"the control overrides {overrides_of(control)!r}, not only "
            f"{PARAMETER}={DEFAULT_MULTIPLIER}"
        )
    if overrides_of(published):
        problems.append("the published sweep records a parameter override")
    problems += [f"{path} is not finite" for path in nonfinite(control)]
    one_side, moved = moved_fields(row_at(published), row_at(control))
    problems += [f"{path} is on one side only" for path in one_side]
    problems += [
        f"{path}: published {x:.9g}, control {y:.9g}" for path, (x, y) in moved.items()
    ]
    return problems


def summarize(published: dict, runs: list[dict]) -> dict:
    """Lines at each multiplier, what moved, and the checks.

    ``runs`` holds the 0.22 control and the other runs; each must override the
    multiplier and nothing else, and no two may share a value.
    """

    by_multiplier = {}
    nonfinite_runs = set()
    problems = []
    for run in runs:
        overrides = overrides_of(run)
        multiplier = overrides.get(PARAMETER)
        if multiplier is None:
            raise ValueError(f"a run records no {PARAMETER} override")
        if overrides != {PARAMETER: multiplier}:
            problems.append(f"the run at {multiplier} also overrides {sorted(set(overrides) - {PARAMETER})}")
        if multiplier in by_multiplier:
            raise ValueError(f"two runs at {PARAMETER}={multiplier}")
        by_multiplier[multiplier] = row_at(run)
        bad = nonfinite(run)
        if bad:
            nonfinite_runs.add(multiplier)
        problems += [f"at {multiplier}: {path} is not finite" for path in bad]
    if DEFAULT_MULTIPLIER not in by_multiplier:
        raise ValueError(f"no control run at {DEFAULT_MULTIPLIER}")
    multipliers = sorted(by_multiplier)
    rows = [by_multiplier[m] for m in multipliers]
    control = by_multiplier[DEFAULT_MULTIPLIER]

    table = [
        {"field": field, "line": line, "values": [row[field] for row in rows]}
        for field, line in NATIONAL_LINES
    ] + [
        {
            "field": f"state_deltas.{STATE}.{field}",
            "line": line,
            "values": [row["state_deltas"][STATE][field] for row in rows],
        }
        for field, line in STATE_LINES
    ]

    moved = set()
    for m, row in zip(multipliers, rows):
        one_side, changed = moved_fields(control, row)
        problems += [f"at {m}: {path} is on one side only" for path in one_side]
        moved |= set(changed)
    problems += [f"{path} moved with the multiplier" for path in sorted(moved) if may_move(path) is None]

    flat = [dict(numeric_leaves(row)) for row in rows]
    for path in sorted(moved):
        if may_move(path) == "residual":
            worst = max(abs(leaves[path]) for leaves in flat if path in leaves)
            if worst > RESIDUAL_LIMIT:
                problems.append(f"{path} reaches {worst:.3g}, over {RESIDUAL_LIMIT:g}")

    # The totals net the health lines in exactly, nationally and by state.
    for m, row in zip(multipliers, rows):
        if m in nonfinite_runs or DEFAULT_MULTIPLIER in nonfinite_runs:
            continue  # already failed; the arithmetic below would compare NaN
        pairs = [("total_rev_change_b", "health_change_b", "all governments")]
        pairs += [
            (f"state_deltas.{state}.state_net_change_b",
             f"state_deltas.{state}.state_health_change_b", state)
            for state in sorted(row.get("state_deltas", {}))
        ]
        here, there = dict(numeric_leaves(control)), dict(numeric_leaves(row))
        for total, health, name in pairs:
            if not all(k in here and k in there for k in (total, health)):
                continue
            d_total, d_health = there[total] - here[total], there[health] - here[health]
            if abs(d_total + d_health) > TOLERANCE:
                problems.append(
                    f"at {m}: the total for {name} moved {d_total:.9g} but health "
                    f"spending moved {d_health:.9g}"
                )
        split = row["federal_health_change_b"] + row["state_health_change_b"] - row["health_change_b"]
        if abs(split) > TOLERANCE:
            problems.append(f"at {m}: federal plus state health differs from the total by {split:.3g}")

    worst_gap = 0.0
    if len(multipliers) >= 3:
        for path in sorted(moved):
            if may_move(path) != "linear" or not all(path in leaves for leaves in flat):
                continue
            values = [leaves[path] for leaves in flat]
            if not all(math.isfinite(v) for v in values):
                continue
            slope = (values[-1] - values[0]) / (multipliers[-1] - multipliers[0])
            for m, value in zip(multipliers, values):
                gap = abs(value - (values[0] + slope * (m - multipliers[0])))
                worst_gap = max(worst_gap, gap)
                if gap > LINEARITY_TOLERANCE:
                    problems.append(f"{path} is not linear in the multiplier (off {gap:.3g} at {m})")

    return {
        "parameter": PARAMETER,
        "shift_pct": SHIFT_PCT,
        "multipliers": multipliers,
        "table": table,
        "published": {field: row_at(published)[field] for field, _ in NATIONAL_LINES},
        "fields_moved": sorted(moved),
        "linearity_worst_gap": worst_gap,
        "problems": problems,
    }


def _print_summary(summary: dict) -> None:
    multipliers = summary["multipliers"]
    print(f"{'$ billion at a 10% shift':48s}" + "".join(f"{m:>9.2f}" for m in multipliers))
    for line in summary["table"]:
        print(f"{line['line']:48s}" + "".join(f"{v:>9.2f}" for v in line["values"]))
    national = sorted({p for p in summary["fields_moved"] if not p.startswith("state_deltas")})
    state = sorted({_leaf(p) for p in summary["fields_moved"] if p.startswith("state_deltas")})
    print("Moved, national:", ", ".join(national) or "none")
    print("Moved, state rows:", ", ".join(state) or "none")
    print(f"Largest departure from a straight line: {summary['linearity_worst_gap']:.3g}")


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = None
    if "--out" in args:
        index = args.index("--out")
        out = args[index + 1]
        del args[index : index + 2]
    if len(args) < 2:
        print(__doc__)
        return 2
    published_path, control_path, *run_paths = args
    published, control = (json.load(open(path)) for path in (published_path, control_path))
    runs = [json.load(open(path)) for path in run_paths]

    problems = check_control(published, control)
    if problems:
        print(f"CONTROL FAIL ({len(problems)}):")
        for problem in problems[:30]:
            print(f"  {problem}")
        return 1
    count = sum(1 for _ in numeric_leaves(row_at(published)))
    print(f"CONTROL OK: all {count} numeric fields of the 10% row match the published sweep")
    if not runs:
        return 0

    summary = summarize(published, [control, *runs])
    _print_summary(summary)
    if out:
        with open(out, "w") as f:
            json.dump(summary, f, indent=2)
            f.write("\n")
    if summary["problems"]:
        print(f"PROBLEMS ({len(summary['problems'])}):")
        for problem in summary["problems"][:30]:
            print(f"  {problem}")
        return 1
    print("SUMMARY OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
