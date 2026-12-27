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
numeric field, state rows included, and pass the checks below that apply to
one run, before the others count. Across the runs:

- each run overrides the multiplier, to a finite value, and nothing else;
- each run records the published sweep's year, data, model versions and
  health programs (``IDENTITY`` and the bundle, overrides aside), and a
  baseline row that matches the published baseline, apart from the
  health-inclusive Gini, and passes the index check below;
- every run has the published row's numeric fields, as numbers, no entries
  the published row lacks, and the same fields as the control, all finite;
- every run's row passes the sweep's own accounting checks
  (``compare_shift_sweeps._check_row``: the revenue alias, the health lines'
  parts, each state's parts, and the states adding up to the nation) and its
  Medicaid relative-index check (``_check_index_drift``, within 1e-9);
- each run other than the control moves health spending, so its override
  took effect, and keeps its ratios in [0, 1];
- only the fields in ``MOVES_WITH_PRICE`` (Medicaid and CHIP spending, its
  value to households, and the totals that net it in, national and by state),
  ``RATIOS_WITH_HEALTH`` and the identity residuals may move. Any other field
  that moves fails the check, the separately priced coverage lines and the
  federal match flags included;
- every dollar field that may move is linear in the multiplier, to within
  $1,000, whether or not it moved past $1,000, since an enrollee with
  employer coverage costs M times their group amount and every such field
  sums those costs;
- the totals move by minus the health lines, to within $1,000: all
  governments' total by minus health spending, each state's net by minus its
  health spending;
- the identity residuals stay within $1 million in every row.

It exits 1 if the control or any check fails; with no RUN files it checks the
control alone.

To validate the full sweep at 1.0 against the published sweep and the
independent 10% run at 1.0::

    python -m analysis.esi_sensitivity --check-full-sweep PUBLISHED.json FULL.json TEN_PCT.json
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys

from analysis.compare_shift_sweeps import SHIFT_GRID, _check_index_drift
from analysis.compare_shift_sweeps import _check_row as _accounting_check
from analysis.run_record import without_location

PARAMETER = "calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier"
DEFAULT_MULTIPLIER = 0.22
SHIFT_PCT = 10
#: $1,000, in $ billion: for fields that must not move, the totals netting
#: health in, and departures from a straight line.
TOLERANCE = 1e-6
#: $1 million, in $ billion: how far the identity residuals may stray from zero.
RESIDUAL_LIMIT = 1e-3
STATE = "CA"

#: Dollar fields (by leaf name) that the Medicaid price reaches: Medicaid and
#: CHIP spending, its federal and state split, its value to households, and the
#: totals that net it in.
#: These may move with the multiplier, linearly. The coverage lines priced
#: apart from it (state-only coverage, the Healthier Oregon overlap, the
#: excluded programs, unfunded coverage) and the federal match flags may not.
MOVES_WITH_PRICE = frozenset(
    {
        "health_change_b",
        "federal_health_change_b",
        "state_health_change_b",
        "federal_health_split_change_b",
        "state_health_split_change_b",
        "health_value_change_b",
        "total_rev_change_b",
        "revenue_change_b",
        "state_net_change_b",
    }
)
#: Ratios that count health benefits: they may move, not linearly.
RATIOS_WITH_HEALTH = frozenset({"net_gini_including_health_benefits"})
#: Accounting residuals: they may move, but must stay near zero.
RESIDUALS = frozenset({"identity_residual_b", "chart_identity_residual_b"})
#: Metadata every run shares with the published sweep: its year, data, model
#: versions and health programs. ``code_commit`` may differ.
IDENTITY = (
    "year",
    "dataset_name",
    "dataset_uri",
    "data_package",
    "data_version",
    "country_model_package",
    "country_model_version",
    "policyengine_package",
    "policyengine_version",
    "policyengine_us_version",
    "health_tanf_programs",
)

#: Metadata that newer sweeps record: the run must repeat it where the
#: published sweep holds it. Older files name their data file's
#: sha256 only in ``policyengine_bundle``, which ``provenance`` compares too.
RECORDED = ("dataset_sha256", "labor_income_vars")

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

    if "." in path and not path.startswith("state_deltas."):
        return None  # nested national fields, such as the federal match flags
    if _leaf(path) in MOVES_WITH_PRICE:
        return "linear"
    if _leaf(path) in RATIOS_WITH_HEALTH:
        return "ratio"
    if _leaf(path) in RESIDUALS:
        return "residual"
    return None


def accounting_problems(row: dict) -> list[str]:
    """The sweep's own checks on a row: its accounting and its index drift."""

    return _accounting_check(row) + _check_index_drift(row, required=True)


def malformed(reference: dict, row: dict) -> list[str]:
    """Fields that are numbers in ``reference`` but missing or not numbers in ``row``."""

    have = dict(numeric_leaves(row))
    return [path for path, _ in numeric_leaves(reference) if path not in have]


def nonfinite(result: dict, shift_pct: int = SHIFT_PCT) -> list[str]:
    row = row_at(result, shift_pct)
    return [path for path, value in numeric_leaves(row) if not math.isfinite(value)]


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def unexpected(reference: dict, row, prefix: str = "") -> list[str]:
    """Entries in ``row`` that ``reference`` lacks, other than numbers (which
    ``moved_fields`` reports as on one side only)."""

    if not isinstance(row, dict):
        return []
    found = []
    for key, value in row.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if key not in reference:
            if not _is_number(value):
                found.append(path)
        elif isinstance(reference[key], dict):
            found += unexpected(reference[key], value, path)
    return found


def _records(*results: dict) -> list[tuple[dict, dict]]:
    """Each result's metadata and its policyengine record, less any override.

    Results on one data file may name it at another path, so the path goes where
    all of them hold the same sha256.
    """
    records, digests = [], set()
    for result in results:
        metadata = result.get("metadata") or {}
        bundle = dict(metadata.get("policyengine_bundle") or {})
        bundle.pop("parameter_overrides", None)
        records.append((metadata, bundle))
        digests.add(bundle.get("runtime_dataset_sha256") or metadata.get("dataset_sha256"))
    digest = digests.pop() if len(digests) == 1 else None
    return [tuple(without_location(part, digest) for part in record) for record in records]


def provenance(published: dict, run: dict) -> list[str]:
    """Where a run's year, data, model or baseline differ from the published sweep's."""

    found = []
    if run.get("year") != published.get("year"):
        found.append(f"year {run.get('year')!r}, not the published {published.get('year')!r}")
    (ours, our_bundle), (theirs, their_bundle) = _records(published, run)
    found += [
        f"metadata.{key} differs from the published sweep's"
        for key in IDENTITY
        if theirs.get(key) != ours.get(key)
    ]
    found += [
        f"metadata.{key} differs from the published sweep's"
        for key in RECORDED
        if key in ours and theirs.get(key) != ours[key]
    ]
    if their_bundle != our_bundle:
        found.append("metadata.policyengine_bundle differs from the published sweep's, overrides aside")
    try:
        reference, base = row_at(published, 0), row_at(run, 0)
    except ValueError as error:
        return found + [f"baseline: {error}"]
    found += [
        f"baseline {path} is not finite" for path, value in numeric_leaves(base) if not math.isfinite(value)
    ]
    one_side, moved = moved_fields(reference, base)
    found += [f"baseline {path} is on one side only" for path in one_side]
    found += [
        f"baseline {path}: published {x:.9g}, run {y:.9g}"
        for path, (x, y) in moved.items()
        if _leaf(path) not in RATIOS_WITH_HEALTH
    ]
    found += [f"baseline {path} is not in the published baseline" for path in unexpected(reference, base)]
    found += [f"baseline {problem}" for problem in _check_index_drift(base, required=True)]
    return found


def bounds(row: dict) -> list[str]:
    """Ratios that count health benefits, outside [0, 1]."""

    return [
        f"{path} is {value:.6g}, outside [0, 1]"
        for path, value in numeric_leaves(row)
        if _leaf(path) in RATIOS_WITH_HEALTH and math.isfinite(value) and not 0.0 <= value <= 1.0
    ]


def residuals(row: dict) -> list[str]:
    """Identity residuals beyond ``RESIDUAL_LIMIT``."""

    return [
        f"{path} reaches {value:.3g}, over {RESIDUAL_LIMIT:g}"
        for path, value in numeric_leaves(row)
        if _leaf(path) in RESIDUALS and not abs(value) <= RESIDUAL_LIMIT
    ]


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
    problems += provenance(published, control)
    bad = nonfinite(control)
    problems += [f"{path} is not finite" for path in bad]
    reference, row = row_at(published), row_at(control)
    one_side, moved = moved_fields(reference, row)
    problems += [f"{path} is on one side only" for path in one_side]
    problems += [
        f"{path}: published {x:.9g}, control {y:.9g}" for path, (x, y) in moved.items()
    ]
    extra = unexpected(reference, row)
    problems += [f"{path} is not in the published row" for path in extra]
    gaps = malformed(reference, row)
    if not (bad or one_side or extra or gaps):
        # Each field can sit within $1,000 of the published row while the
        # row's own accounting breaks.
        problems += accounting_problems(row) + residuals(row) + bounds(row)
    return problems


def _lookup(row: dict, path: str):
    node = row
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def split_problems(before: dict, after: dict) -> list[str]:
    """Each payer's health split must move by what its health total moves.

    The split and the total differ by the matching flags and lines priced apart
    from the multiplier, so a change in the multiplier moves both alike. Rows
    from before the split was reported have nothing to check.
    """

    old, new = dict(numeric_leaves(before)), dict(numeric_leaves(after))
    problems = []
    for path in sorted(old.keys() & new.keys()):
        total = path.replace("_health_split_change_b", "_health_change_b")
        if total == path:
            continue
        if total not in old or total not in new:
            problems.append(f"{path} has no {total} beside it")
            continue
        split, whole = new[path] - old[path], new[total] - old[total]
        if not abs(split - whole) <= TOLERANCE:
            problems.append(f"{path} moved {split:.9g} but {total} moved {whole:.9g}")
    return problems


def check_full_sweep(published: dict, full_run: dict, ten_pct_run: dict) -> list[str]:
    """Check all shifts against the published sweep and 10% against the separate 1.0 run."""

    problems = []
    for name, run in (("published", published), ("full", full_run), ("10%", ten_pct_run)):
        rows = _lookup(run, "scenarios")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            return [f"{name} run: expected a list of scenario rows"]
    for name, run in (("published", published), ("full", full_run), ("10%", ten_pct_run)):
        if not isinstance(_lookup(run, "metadata.policyengine_bundle"), dict):
            return [f"{name} run: missing or malformed metadata.policyengine_bundle"]
    if overrides_of(published):
        problems.append("the published sweep records a parameter override")
    ten_pct_levels = [row.get("shift_pct") for row in ten_pct_run["scenarios"]]
    if ten_pct_levels != [0, SHIFT_PCT]:
        # The full sweep itself, or a copy of it, is no independent check.
        problems.append(
            f"the independent run must hold only the 0% and {SHIFT_PCT}% rows, not {ten_pct_levels}"
        )
    if len(full_run["scenarios"]) != len(SHIFT_GRID):
        problems.append(f"expected {len(SHIFT_GRID)} shifts, found {len(full_run['scenarios'])}")
    for name, run in (("full sweep", full_run), ("independent 10% run", ten_pct_run)):
        overrides = _lookup(run, "metadata.policyengine_bundle.parameter_overrides")
        if overrides != {PARAMETER: 1.0} or not _is_number(overrides[PARAMETER]):
            problems.append(f"the {name} must override only {PARAMETER}=1.0")
    problems += provenance(published, full_run)
    problems += [f"independent run: {p}" for p in provenance(published, ten_pct_run)]
    problems += [
        f"metadata.{key} differs between the full sweep and the independent run"
        for key in RECORDED
        if full_run["metadata"].get(key) != ten_pct_run["metadata"].get(key)
    ]

    for pct in SHIFT_GRID:
        try:
            reference, row = row_at(published, pct), row_at(full_run, pct)
        except ValueError as error:
            problems.append(str(error))
            continue
        gaps = set(malformed(reference, row))
        extra = unexpected(reference, row)
        bad = nonfinite(full_run, pct)
        one_side, moved = moved_fields(reference, row)
        problems += [f"{pct}%: {path} is missing or not a number" for path in sorted(gaps)]
        problems += [
            f"{pct}%: {path} is not in the published row"
            for path in sorted(set(extra + one_side) - gaps)
        ]
        problems += [f"{pct}%: {path} is not finite" for path in bad]
        problems += [
            f"{pct}%: {path}: published {x:.15g}, full sweep {y:.15g}"
            for path, (x, y) in moved.items()
            if may_move(path) is None
        ]
        if not (gaps or extra or bad or one_side):
            if pct and abs(row["health_change_b"] - reference["health_change_b"]) <= TOLERANCE:
                problems.append(
                    f"{pct}%: health spending matches the published sweep's, so the "
                    "override may not have taken effect"
                )
            # Accounting requires a complete numeric row, including every state.
            problems += accounting_problems(row)
            problems += [
                f"{pct}%: {problem}"
                for problem in residuals(row) + bounds(row) + split_problems(reference, row)
            ]

        if pct == SHIFT_PCT:
            try:
                ten = row_at(ten_pct_run)
            except ValueError as error:
                problems.append(f"independent run: {error}")
                continue
            one_side, moved = moved_fields(ten, row)
            problems += [f"10%: {path} is on one side only" for path in one_side]
            problems += [
                f"10%: unexpected {path} in independent run" for path in unexpected(reference, ten)
            ]
            problems += [
                f"10%: {path}: independent run {x:.15g}, full sweep {y:.15g}"
                for path, (x, y) in moved.items()
            ]
    return problems


def summarize(published: dict, runs: list[dict]) -> dict:
    """Lines at each multiplier, what moved, and the checks.

    ``runs`` holds the 0.22 control and the other runs; each must override the
    multiplier, to a finite value, and nothing else, and no two may share a
    value.
    """

    by_multiplier = {}
    sound = set()  # multipliers whose rows are complete and finite
    problems = []
    for run in runs:
        overrides = overrides_of(run)
        multiplier = overrides.get(PARAMETER)
        if multiplier is None:
            raise ValueError(f"a run records no {PARAMETER} override")
        if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)) or not math.isfinite(multiplier):
            raise ValueError(f"a run records {PARAMETER}={multiplier!r}, not a finite number")
        multiplier = float(multiplier)
        if overrides != {PARAMETER: multiplier}:
            problems.append(
                f"the run at {multiplier} also overrides {sorted(set(overrides) - {PARAMETER})}"
            )
        if multiplier in by_multiplier:
            raise ValueError(f"two runs at {PARAMETER}={multiplier}")
        row = row_at(run)
        by_multiplier[multiplier] = row
        origin = provenance(published, run)
        problems += [f"at {multiplier}: {problem}" for problem in origin]
        bad = nonfinite(run)
        problems += [f"at {multiplier}: {path} is not finite" for path in bad]
        gaps = malformed(row_at(published), row)
        problems += [f"at {multiplier}: {path} is missing or not a number" for path in gaps]
        extra = unexpected(row_at(published), row)
        problems += [f"at {multiplier}: {path} is not in the published row" for path in extra]
        if gaps or extra:
            continue  # the accounting arithmetic needs every field as a number
        checks = accounting_problems(row) + residuals(row) + bounds(row)
        problems += [f"at {multiplier}: {problem}" for problem in checks]
        if not (origin or bad or checks):
            sound.add(multiplier)
    if DEFAULT_MULTIPLIER not in by_multiplier:
        raise ValueError(f"no control run at {DEFAULT_MULTIPLIER}")
    multipliers = sorted(by_multiplier)
    rows = [by_multiplier[m] for m in multipliers]
    control = by_multiplier[DEFAULT_MULTIPLIER]

    moved = set()
    for m, row in zip(multipliers, rows):
        one_side, changed = moved_fields(control, row)
        if one_side:
            sound.discard(m)
        problems += [f"at {m}: {path} is on one side only" for path in one_side]
        moved |= set(changed)
    problems += [f"{path} moved with the multiplier" for path in sorted(moved) if may_move(path) is None]

    table = [
        {"field": field, "line": line, "values": [_lookup(row, field) for row in rows]}
        for field, line in NATIONAL_LINES
    ] + [
        {
            "field": f"state_deltas.{STATE}.{field}",
            "line": line,
            "values": [_lookup(row, f"state_deltas.{STATE}.{field}") for row in rows],
        }
        for field, line in STATE_LINES
    ]

    flat = [dict(numeric_leaves(row)) for row in rows]
    here = flat[multipliers.index(DEFAULT_MULTIPLIER)]

    # A run whose override took effect moves health spending.
    for m, there in zip(multipliers, flat):
        if m == DEFAULT_MULTIPLIER or m not in sound or DEFAULT_MULTIPLIER not in sound:
            continue
        if abs(there["health_change_b"] - here["health_change_b"]) <= TOLERANCE:
            problems.append(
                f"at {m}: health spending matches the control's, so the override "
                "may not have taken effect"
            )

    # The totals net the health lines in exactly, nationally and by state.
    for m, row, there in zip(multipliers, rows, flat):
        if m not in sound or DEFAULT_MULTIPLIER not in sound:
            continue  # already failed; the arithmetic below would mislead
        problems += [f"at {m}: {problem}" for problem in split_problems(control, row)]
        pairs = [("total_rev_change_b", "health_change_b", "all governments")]
        pairs += [
            (f"state_deltas.{state}.state_net_change_b",
             f"state_deltas.{state}.state_health_change_b", state)
            for state in sorted(row.get("state_deltas", {}))
        ]
        for total, health, name in pairs:
            d_total, d_health = there[total] - here[total], there[health] - here[health]
            if abs(d_total + d_health) > TOLERANCE:
                problems.append(
                    f"at {m}: the total for {name} moved {d_total:.9g} but health "
                    f"spending moved {d_health:.9g}"
                )

    worst_gap = 0.0
    if len(multipliers) >= 3 and sound >= set(multipliers):
        # Every field that may move, not only those past the $1,000 movement
        # threshold: a line can bend by more than $1,000 while each run stays
        # within $1,000 of the control.
        shared = set.intersection(*(set(leaves) for leaves in flat))
        for path in sorted(shared):
            if may_move(path) != "linear":
                continue
            values = [leaves[path] for leaves in flat]
            slope = (values[-1] - values[0]) / (multipliers[-1] - multipliers[0])
            for m, value in zip(multipliers, values):
                gap = abs(value - (values[0] + slope * (m - multipliers[0])))
                worst_gap = max(worst_gap, gap)
                if gap > TOLERANCE:
                    problems.append(f"{path} is not linear in the multiplier (off {gap:.3g} at {m})")

    return {
        "parameter": PARAMETER,
        "shift_pct": SHIFT_PCT,
        "multipliers": multipliers,
        "table": table,
        "published": {field: row_at(published).get(field) for field, _ in NATIONAL_LINES},
        "fields_moved": sorted(moved),
        "linearity_worst_gap": worst_gap,
        "problems": problems,
    }


def _cell(value) -> str:
    return f"{value:>9.2f}" if isinstance(value, (int, float)) else f"{'-':>9s}"


def _print_summary(summary: dict) -> None:
    multipliers = summary["multipliers"]
    print(f"{'$ billion at a 10% shift':48s}" + "".join(f"{m:>9.2f}" for m in multipliers))
    for line in summary["table"]:
        print(f"{line['line']:48s}" + "".join(_cell(v) for v in line["values"]))
    national = sorted({p for p in summary["fields_moved"] if not p.startswith("state_deltas")})
    state = sorted({_leaf(p) for p in summary["fields_moved"] if p.startswith("state_deltas")})
    print("Moved, national:", ", ".join(national) or "none")
    print("Moved, state rows:", ", ".join(state) or "none")
    print(f"Largest departure from a straight line: {summary['linearity_worst_gap']:.3g}")


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--check-full-sweep" in args:
        args.remove("--check-full-sweep")
        if len(args) != 3:
            print(__doc__)
            return 2
        if len({os.path.realpath(path) for path in args}) != 3:
            print("FULL SWEEP FAIL: the published, full and independent runs must be three files")
            return 1
        inputs = []
        for path in args:
            with open(path) as source:
                inputs.append(json.load(source))
        problems = check_full_sweep(*inputs)
        if problems:
            print(f"FULL SWEEP FAIL ({len(problems)}):")
            for problem in problems[:30]:
                print(f"  {problem}")
            return 1
        print(f"FULL SWEEP OK: all {len(SHIFT_GRID)} shifts at 1.0 checked, 10% matches the independent run")
        return 0
    out = None
    if "--out" in args:
        index = args.index("--out")
        out = args[index + 1]
        del args[index : index + 2]
    if len(args) < 2:
        print(__doc__)
        return 2
    published_path, control_path, *run_paths = args
    with open(published_path, "rb") as source:
        sweep = source.read()
    published = json.loads(sweep)
    with open(control_path) as source:
        control = json.load(source)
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

    try:
        summary = summarize(published, [control, *runs])
        summary["sweep_sha256"] = hashlib.sha256(sweep).hexdigest()
    except ValueError as error:
        print(f"SUMMARY FAIL: {error}")
        return 1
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
