"""Join shift-sweep files that separate jobs ran into one sweep.

Each job runs ``compute_shift_sweep`` at 0% and some of the other shifts. From
the repository root::

    python -m analysis.join_sweep OUT.json SHARD.json SHARD.json ...
        [--levels 0,10,20]

It writes OUT.json only if the files hold one run:

- each records its run date and the engine, data file, code commit and labor
  income variables it used, from committed code, and all but the date are the
  same in every file;
- the 0% rows and baseline facts of every two files match, number by number;
- each shift's decile impacts hold the baseline's ten deciles, finite and
  measured against its baseline means;
- together they hold every shift in the grid once, or in ``--levels``, and each
  shifted row holds the same finite numbers for the same states.

Separate machines round the last digits differently, so two numbers match when
they differ by at most $1,000 or one part in a million, whichever allows more.
A number that isn't a dollar total must match to one part in a million.
Every job measures its shifts against its own 0% row, so a gap there reaches
the results.

The joined file keeps the first file's 0% row and metadata and the earliest run
date, joins the decile impacts where every file has them, and lists each job's
shifts and date in ``metadata.joined_from``. ``compare_shift_sweeps`` then
checks its accounting. Exits 1 and writes nothing if a check fails.
"""

from __future__ import annotations

import argparse
import copy
import itertools
import json
import math
import sys

from .compare_shift_sweeps import SHIFT_GRID
from .run_record import DIRTY, is_sha256, without_location

RELATIVE_TOLERANCE = 1e-6
#: $1,000, in the units of a field's suffix: $ billion and $ trillion.
DOLLAR_TOLERANCE = {"_b": 1e-6, "_t": 1e-9}
#: Costs in $ billion without the suffix (compute_shift_sweep._match_flags).
MATCH_FLAGS = "federal_match_flags."
#: Tells rounding from a gap where a number that isn't money should be zero.
NEAR_ZERO = 1e-9

#: What each file must record about its run.
REQUIRED = (
    "run_date",
    "policyengine_us_version",
    "policyengine_version",
    "dataset_sha256",
    "code_commit",
    "labor_income_vars",
    "baseline_facts",
)
#: Metadata that differs between jobs of one run, or that ``baseline_problems``
#: compares number by number.
OWN = ("run_date", "baseline_facts")


def leaves(value, path=""):
    """``(dotted path, value)`` for everything in ``value`` that holds no further parts."""
    if isinstance(value, dict) and value:
        for key, part in value.items():
            yield from leaves(part, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list) and value:
        for index, part in enumerate(value):
            yield from leaves(part, f"{path}[{index}]")
    else:
        yield path, value


def record_differences(ours, theirs):
    """Entries that differ at all between two files' metadata, apart from ``OWN``.

    One data file may sit at another path on each machine: its sha256 is compared.
    """
    left, right = (
        dict(
            leaves(
                without_location(
                    {k: v for k, v in metadata.items() if k not in OWN},
                    metadata.get("dataset_sha256"),
                )
            )
        )
        for metadata in (ours, theirs)
    )
    return [
        f"metadata.{path} differs: {left.get(path)!r} and {right.get(path)!r}"
        for path in sorted(left.keys() | right.keys())
        if path not in left or path not in right or left[path] != right[path]
    ]


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def tolerance(path, x, y):
    """How far apart the two numbers at ``path`` may sit."""
    allowed = NEAR_ZERO
    if path.startswith(MATCH_FLAGS):
        allowed = DOLLAR_TOLERANCE["_b"]
    for suffix, dollars in DOLLAR_TOLERANCE.items():
        if path.endswith(suffix):
            allowed = dollars
    return max(allowed, RELATIVE_TOLERANCE * max(abs(x), abs(y)))


def differences(ours, theirs):
    """Where two parts of a sweep file disagree, as messages."""
    left, right = dict(leaves(ours)), dict(leaves(theirs))
    found = [f"{path} is in one file only" for path in sorted(left.keys() ^ right.keys())]
    for path in sorted(left.keys() & right.keys()):
        x, y = left[path], right[path]
        if _is_number(x) and _is_number(y):
            if not (math.isfinite(x) and math.isfinite(y)):
                found.append(f"{path} isn't finite: {x!r} and {y!r}")
            elif abs(x - y) > tolerance(path, x, y):
                found.append(f"{path}: {x!r} and {y!r}")
        elif type(x) is not type(y) or x != y:
            found.append(f"{path}: {x!r} and {y!r}")
    return found


def _shifts(sweep):
    return [row.get("shift_pct") for row in sweep["scenarios"]]


def _facts(sweep):
    """The baseline facts, less the decile rows that belong to a job's own shifts."""
    facts = copy.deepcopy(sweep["metadata"].get("baseline_facts") or {})
    if facts.get("decile_impacts"):
        impacts = facts["decile_impacts"]
        impacts["scenarios"] = [row for row in impacts["scenarios"] if row["shift_pct"] == 0]
    return facts


def record_problems(sweep):
    """What a file's own record lacks, and shifts it repeats."""
    metadata = sweep["metadata"]
    found = [f"metadata.{key} is missing" for key in REQUIRED if not metadata.get(key)]
    digest = metadata.get("dataset_sha256")
    if digest and not is_sha256(digest):
        found.append(f"metadata.dataset_sha256 is {digest!r}, not a sha256")
    if str(metadata.get("code_commit") or "").endswith(DIRTY):
        found.append("metadata.code_commit says the code had uncommitted changes")
    shifts = _shifts(sweep)
    if shifts.count(0) != 1:
        found.append(f"expected one 0% row, found {shifts.count(0)}")
    impacts = (metadata.get("baseline_facts") or {}).get("decile_impacts")
    if impacts:
        if sorted(row["shift_pct"] for row in impacts["scenarios"]) != sorted(shifts):
            found.append("the decile impacts cover other shifts than the rows")
        found += decile_problems(impacts)
    return found


def _decile_numbers(baseline, decile, shift):
    """What a decile's entry must hold for its weight and baseline mean, and its change."""
    before, after = baseline["mean_net"], decile["mean_net"]
    return {
        "decile": baseline["decile"],
        "weight": baseline["weight"],
        "baseline_mean_net": before,
        "delta_mean_net": after - before,
        "pct_change": (after / before - 1) * 100 if before > 0 else None,
        "mean_net": before if shift == 0 else after,
    }


def decile_problems(impacts):
    """Decile entries that don't follow from the file's own baseline deciles."""
    baseline = impacts["baseline_mean_net_by_decile"]
    if [row.get("decile") for row in baseline] != list(range(1, 11)):
        return ["the baseline deciles aren't 1 to 10"]
    found = []
    for row in impacts["scenarios"]:
        label = f"{row['shift_pct']}% deciles"
        if [d.get("decile") for d in row["deciles"]] != list(range(1, 11)):
            found.append(f"{label}: not deciles 1 to 10")
            continue
        for ours, decile in zip(baseline, row["deciles"]):
            name = f"{label}: decile {decile['decile']}"
            numbers = (ours.get("mean_net"), ours.get("weight"), decile.get("mean_net"))
            if not all(_is_number(value) and math.isfinite(value) for value in numbers):
                found.append(f"{name} lacks a finite mean or weight")
                continue
            expected = _decile_numbers(ours, decile, row["shift_pct"])
            found += [f"{name}: {p}" for p in differences(expected, decile)]
    return found


def pair_problems(first, other):
    """Where one file's run or 0% row differs from another's."""
    found = record_differences(first["metadata"], other["metadata"])
    if first.get("year") != other.get("year"):
        found.append(f"year differs: {first.get('year')!r} and {other.get('year')!r}")
    zero = [next(row for row in s["scenarios"] if row["shift_pct"] == 0) for s in (first, other)]
    found += [f"0% row: {problem}" for problem in differences(*zero)]
    found += [f"baseline facts: {p}" for p in differences(_facts(first), _facts(other))]
    return found


def row_problems(rows):
    """Shifted rows that hold other fields or states than the first, or a value that isn't finite."""
    found = []
    expected = None
    for row in rows:
        numbers = {path: value for path, value in leaves(row) if _is_number(value)}
        label = f"{row['shift_pct']}% row"
        found += [f"{label}: {p} isn't finite" for p, v in numbers.items() if not math.isfinite(v)]
        expected = numbers.keys() if expected is None else expected
        odd = sorted(expected ^ numbers.keys())
        if odd:
            found.append(f"{label}: not the same numbers as the first shifted row: {odd[:5]}")
    return found


def join(sweeps, levels=SHIFT_GRID):
    """``(joined sweep, [])``, or ``(None, problems)`` where the files don't hold one run.

    ``sweeps`` maps a name for each file to its contents.
    """
    if not sweeps:
        return None, ["no files to join"]
    problems = [f"{name}: {p}" for name, s in sweeps.items() for p in record_problems(s)]
    if problems:
        return None, problems
    # Every pair: two files can each sit within the tolerance of a third and
    # still lie further apart than it allows.
    problems = [
        f"{one} and {other}: {p}"
        for (one, s), (other, t) in itertools.combinations(sweeps.items(), 2)
        for p in pair_problems(s, t)
    ]
    first = next(iter(sweeps.values()))
    shifted = [row for s in sweeps.values() for row in s["scenarios"] if row["shift_pct"] != 0]
    held = sorted([0] + [row["shift_pct"] for row in shifted])
    if held != sorted(levels):
        problems.append(f"the files hold shifts {held}, not {sorted(levels)}")
    problems += row_problems(shifted)
    if problems:
        return None, problems

    joined = copy.deepcopy(first)
    joined["scenarios"] = [row for row in joined["scenarios"] if row["shift_pct"] == 0]
    joined["scenarios"] += sorted(shifted, key=lambda row: row["shift_pct"])
    metadata = joined["metadata"]
    dates = [s["metadata"]["run_date"] for s in sweeps.values()]
    metadata["run_date"] = min(dates)
    impacts = (metadata.get("baseline_facts") or {}).get("decile_impacts")
    if impacts:
        rows = [row for row in impacts["scenarios"] if row["shift_pct"] == 0]
        for s in sweeps.values():
            own = s["metadata"]["baseline_facts"]["decile_impacts"]["scenarios"]
            rows += [row for row in own if row["shift_pct"] != 0]
        impacts["scenarios"] = sorted(rows, key=lambda row: row["shift_pct"])
    metadata["joined_from"] = [
        {"shift_pcts": sorted(_shifts(s)), "run_date": date}
        for s, date in zip(sweeps.values(), dates)
    ]
    return joined, []


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output")
    parser.add_argument("shards", nargs="+")
    parser.add_argument(
        "--levels", help="comma-separated shifts the files must hold (default 0 to 100 by 10)"
    )
    args = parser.parse_args(argv)
    if len(set(args.shards)) != len(args.shards):
        parser.error("a file is listed twice")
    sweeps = {}
    for path in args.shards:
        with open(path) as source:
            sweeps[path] = json.load(source)
    levels = [int(level) for level in args.levels.split(",")] if args.levels else SHIFT_GRID
    joined, problems = join(sweeps, levels)
    if problems:
        print(f"NOT JOINED ({len(problems)} problems):")
        for problem in problems[:40]:
            print(f"  {problem}")
        return 1
    with open(args.output, "w") as out:
        json.dump(joined, out, indent=2)
    print(f"Joined {len(sweeps)} files into {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
