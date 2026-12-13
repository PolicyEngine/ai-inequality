"""Check and summarize sensitivity runs of Medicaid's employer-coverage multiplier.

policyengine-us 2.201.4 prices a Medicaid enrollee who also reports employer
coverage (``has_esi``, outside long-term care and Medicare) at
``calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier`` (0.22)
times their cost group's per-enrollee amount. The parameter's own note calls
0.22 a calibrated modeling assumption, with 0.5 and 1.0 as sensitivity values.

Each run is ``python -m analysis.compute_shift_sweep --levels 10 --parameter
calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier=M``, so its
baseline and its 10% branch both carry M. A control at 0.22 must reproduce the
published sweep's 10% row in every numeric field, state rows included, before
the others count. The summary then checks two invariants:

- the multiplier moves only health lines and the totals that net them in:
  every line before health stays put;
- every line it moves is linear in it, since an enrollee with employer coverage
  costs M times their group amount and every line sums such costs. Ratios
  (Gini, shares, rates) are reported but not held to this.

Run ``python -m analysis.esi_sensitivity PUBLISHED.json CONTROL.json [RUN.json
...] [--out SUMMARY.json]``; it exits 1 if the control or an invariant fails.
With no RUN files it checks the control alone.
"""

from __future__ import annotations

import json
import math
import sys

PARAMETER = "calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier"
DEFAULT_MULTIPLIER = 0.22
SHIFT_PCT = 10
TOLERANCE = 1e-6
STATE = "CA"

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
RATIO_MARKERS = ("gini", "share", "rate", "max_abs")


def row_at(result: dict, shift_pct: int = SHIFT_PCT) -> dict:
    rows = [row for row in result["scenarios"] if row.get("shift_pct") == shift_pct]
    if len(rows) != 1:
        raise ValueError(f"expected one {shift_pct}% row, found {len(rows)}")
    return rows[0]


def multiplier_of(result: dict) -> float | None:
    """The multiplier a run's bundle records as an override, or None."""

    bundle = (result.get("metadata") or {}).get("policyengine_bundle") or {}
    return (bundle.get("parameter_overrides") or {}).get(PARAMETER)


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


def check_control(published: dict, control: dict) -> list[str]:
    """Problems with the 0.22 control; empty when it reproduces the published row."""

    problems = []
    recorded = multiplier_of(control)
    if recorded != DEFAULT_MULTIPLIER:
        problems.append(
            f"the control records {PARAMETER}={recorded!r}, not {DEFAULT_MULTIPLIER}"
        )
    if multiplier_of(published) is not None:
        problems.append("the published sweep records a parameter override")
    one_side, moved = moved_fields(row_at(published), row_at(control))
    problems += [f"{path} is on one side only" for path in one_side]
    problems += [
        f"{path}: published {x:.9g}, control {y:.9g}" for path, (x, y) in moved.items()
    ]
    return problems


def _is_ratio(path: str) -> bool:
    return any(marker in path.rsplit(".", 1)[-1] for marker in RATIO_MARKERS)


def summarize(published: dict, runs: list[dict]) -> dict:
    """Lines at each multiplier, what moved, and the invariant checks.

    ``runs`` holds the 0.22 control and the other runs; each must record its
    multiplier, and no two may share one.
    """

    by_multiplier = {}
    for run in runs:
        multiplier = multiplier_of(run)
        if multiplier is None:
            raise ValueError(f"a run records no {PARAMETER} override")
        if multiplier in by_multiplier:
            raise ValueError(f"two runs at {PARAMETER}={multiplier}")
        by_multiplier[multiplier] = row_at(run)
    if DEFAULT_MULTIPLIER not in by_multiplier:
        raise ValueError(f"no control run at {DEFAULT_MULTIPLIER}")
    multipliers = sorted(by_multiplier)
    rows = [by_multiplier[m] for m in multipliers]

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

    control = by_multiplier[DEFAULT_MULTIPLIER]
    moved = set()
    for row in rows:
        moved |= set(moved_fields(control, row)[1])
    problems = []

    before_health = sorted(
        path
        for path in moved
        if path.endswith("excluding_health_b")
        or path.endswith("excluding_health_tanf_change_b")
        or ("tax" in path.rsplit(".", 1)[-1] and "health" not in path)
    )
    problems += [f"{path} moved with the multiplier" for path in before_health]

    # The total counting health moves by exactly minus the health line.
    for m, row in zip(multipliers, rows):
        total = row["total_rev_change_b"] - control["total_rev_change_b"]
        health = row["health_change_b"] - control["health_change_b"]
        if abs(total + health) > TOLERANCE:
            problems.append(
                f"at {m}: the total moved {total:.9g} but health moved {health:.9g}"
            )

    worst = 0.0
    if len(multipliers) >= 3:
        flat = [dict(numeric_leaves(row)) for row in rows]
        for path in sorted(moved):
            if _is_ratio(path):
                continue
            values = [leaves[path] for leaves in flat]
            slope = (values[-1] - values[0]) / (multipliers[-1] - multipliers[0])
            for m, value in zip(multipliers, values):
                gap = abs(value - (values[0] + slope * (m - multipliers[0])))
                worst = max(worst, gap)
                if gap > 1e-3:
                    problems.append(f"{path} is not linear in the multiplier (off {gap:.3g} at {m})")

    return {
        "parameter": PARAMETER,
        "shift_pct": SHIFT_PCT,
        "multipliers": multipliers,
        "table": table,
        "published": {field: row_at(published)[field] for field, _ in NATIONAL_LINES},
        "fields_moved": sorted(moved),
        "linearity_worst_gap": worst,
        "problems": problems,
    }


def _print_summary(summary: dict) -> None:
    multipliers = summary["multipliers"]
    print(f"{'$ billion at a 10% shift':48s}" + "".join(f"{m:>9.2f}" for m in multipliers))
    for line in summary["table"]:
        print(f"{line['line']:48s}" + "".join(f"{v:>9.2f}" for v in line["values"]))
    national = sorted({p.split(".")[0] for p in summary["fields_moved"] if not p.startswith("state_deltas")})
    state = sorted({p.rsplit(".", 1)[-1] for p in summary["fields_moved"] if p.startswith("state_deltas")})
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
