"""Set every published figure beside a rerun's, and list each changed sign or rank.

From the repository root:

    python -m analysis.compare_runs
        --shift live=git:origin/main --shift paper=git:REF
        --shift bridge=DIR --shift new=DIR
        --scenarios published=git:origin/main --scenarios bridge=DIR --scenarios new=DIR
        [--partial paper] [--retired retired.json] [--out table.csv] [--json changes.json]

Each study takes its columns in order, from the published run to the new one. A
column is a folder, or a git revision, that holds the run's files at the paths
they have in this repository (``SOURCES``). The usual three:

* published: the run behind the page or the paper.
* bridge: the earlier data file on the new model. Published to bridge shows what
  the model changed, and for the scenarios what the code changed too.
* new: the new data file on the same model. Bridge to new shows what the data
  changed.

The live page's sweep takes an extra column between published and bridge.

The table has one row for each published figure and one column for each run. A
figure that a later column lacks is an error, never a blank. If a figure is gone
on purpose, name it in ``--retired``, a JSON object of name pattern to reason.
``--partial`` names a middle column that needn't hold every file.

The figures come from every number in the result files, plus the ones the pages
and papers derive from them: changes in each distribution measure, cents lost
for each dollar moved, each state's change with the payroll taxes it levies, and
the comparison with the Budget Lab. ``SKIPPED`` lists the fields left out, which
check the arithmetic and aren't published. The papers' own value files print
amounts, often without a sign, so sign changes show in the result files' rows.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import io
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]

#: Amounts closer to zero than this count as zero: $1,000 in $ billion, and a
#: ten-thousandth of a point in a share. Separate machines round this far apart.
ZERO = 1e-6

SWEEP = "src/data/shiftSweepData.json"
PAYROLL = "analysis/outputs/state_payroll_by_state.json"
SCENARIOS = "analysis/outputs/ai_scenarios.json"
#: The payroll taxes a state levies itself, New York's MCTMT included.
STATE_PAYROLL = (
    "employee_state_payroll_tax_change_b",
    "employer_state_payroll_tax_change_b",
    "employer_local_payroll_tax_change_b",
)
#: Fields that check a run and that no page or paper prints.
SKIPPED = re.compile(
    r"residual|max_abs_diff|growth_error|federal_match_flags|tanf_counted_once|"
    r"methodology|^metadata$|^source$|^year$|provenance|labor_stored_inputs_set|"
    r"^variables$|_vars$"
)
#: Values that name a version. A number inside one isn't a figure.
NAMES_A_VERSION = re.compile(r"[Vv]ersion|_commit$|_sha$|DataBuild")
SPREADS = {"compressive", "proportional", "expansive"}


class Member(NamedTuple):
    """One of a group that can be ranked: a state, decile, shift or scenario."""

    kind: str
    name: str


# ----------------------------------------------------------------------- places


class Place:
    """Where a run's files are: a folder laid out like this repository, or ``git:REF``."""

    def __init__(self, where, root=ROOT):
        self.where, self.root = str(where), Path(root)
        self.ref = self.where[4:] if self.where.startswith("git:") else None
        if self.ref is not None:
            if self._git("rev-parse", "--verify", "--quiet", f"{self.ref}^{{commit}}") is None:
                raise ValueError(f"no such revision: {self.ref}")
        elif not Path(self.where).is_dir():
            raise ValueError(f"no such folder: {self.where}")

    def _git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.root, capture_output=True)
        return done.stdout if done.returncode == 0 else None

    def text(self, path):
        """The file's text, or None if this place doesn't hold it."""
        if self.ref is not None:
            found = self._git("show", f"{self.ref}:{path}")
            return None if found is None else found.decode("utf-8")
        file = Path(self.where) / path
        return file.read_text(encoding="utf-8") if file.is_file() else None

    def read_optional(self, path):
        found = self.text(path)
        return None if found is None else json.loads(found)

    def read(self, path):
        found = self.read_optional(path)
        if found is None:
            raise FileNotFoundError(f"{self.where} has no {path}")
        return found

    def stamp(self, path):
        """One line naming the engine, data, date and code behind a result file."""
        found = self.read_optional(path)
        if found is None:
            return f"{path}: not in {self.where}"
        meta = found.get("metadata") or {}
        bundle = meta.get("policyengine_bundle") or {}
        data = meta.get("certified_data_build_id") or bundle.get("certified_data_build_id")
        sha = bundle.get("runtime_dataset_sha256") or meta.get("certified_data_artifact_sha256")
        code = meta.get("code_commit") or meta.get("analysis_commit")
        return (
            f"{path}: policyengine-us {meta.get('country_model_version', 'not recorded')}, "
            f"data {data or 'build not recorded'} (sha256 {(sha or 'not recorded')[:12]}), "
            f"run {meta.get('run_date', 'date not recorded')}, "
            f"code {(code or 'not recorded')[:7]}"
        )


def run_identity(document):
    """(engine version, data sha256) of a result file. A missing one is refused."""
    meta = document.get("metadata") or {}
    bundle = meta.get("policyengine_bundle") or {}
    found = (
        meta.get("country_model_version"),
        bundle.get("runtime_dataset_sha256") or meta.get("certified_data_artifact_sha256"),
    )
    if None in found:
        raise ValueError(f"a result file doesn't name its engine and data sha256: {found}")
    return found


def check_same(found, expected, what):
    """The rounding of separate machines passes; another run's file doesn't."""
    if not math.isclose(found, expected, rel_tol=1e-6, abs_tol=1e-6):
        raise ValueError(f"{what} is {found}, and the run has {expected}: not one run")


# ---------------------------------------------------------------------- figures


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _member_of(item):
    """What a list's item is, from the field that names it."""
    if "shift_pct" in item:
        return Member("shift", f"{item['shift_pct']:g}%")
    if isinstance(item.get("scenario"), dict):
        return Member("scenario", item["scenario"]["label"])
    for kind, key in (("state", "state"), ("decile", "decile"), ("field", "field"),
                      ("group", "label"), ("group", "key")):
        if key in item:
            return Member(kind, str(item[key]))
    return None


def _members(node):
    """A dict's keys as members when they are states or wage spreads."""
    if node and all(re.fullmatch(r"[A-Z]{2}", str(key)) for key in node):
        return {key: Member("state", key) for key in node}
    if node and set(node) <= SPREADS:
        return {key: Member("wage spread", key) for key in node}
    return {key: key for key in node}


def flatten(node, path=()):
    """Yield (path, number or text) for each published value under ``node``."""
    if isinstance(node, dict):
        names = _members(node)
        for key, value in node.items():
            if not SKIPPED.search(str(key)):
                yield from flatten(value, (*path, names[key]))
    elif isinstance(node, list):
        for index, item in enumerate(node, 1):
            member = _member_of(item) if isinstance(item, dict) else None
            yield from flatten(item, (*path, member or Member("position", str(index))))
    elif _is_number(node):
        yield path, float(node)


def _changes_from(base, row, path):
    """Changes in the levels both rows hold, such as the Ginis and the poverty rate."""
    for key, value in row.items():
        if _is_number(value) and _is_number(base.get(key)) and not (
            key.endswith("_change_b") or key == "shift_pct" or SKIPPED.search(key)
        ):
            yield (*path, f"{key}, change from baseline"), float(value - base[key])


def own_payroll_taxes(payroll, row):
    """Each state's change in the payroll taxes it levies, at one shift.

    The payroll file names no run, so its national total must equal the sweep's.
    """
    (states,) = [r["states"] for r in payroll["scenarios"] if r["shift_pct"] == row["shift_pct"]]
    employee = "employee_state_payroll_tax_change_b"
    check_same(
        sum(state[employee] for state in states.values()), row[employee],
        f"{PAYROLL}'s employee tax at {row['shift_pct']:g}%",
    )
    return {code: sum(state[key] for key in STATE_PAYROLL) for code, state in states.items()}


def sweep_figures(sweep, place):
    facts = sweep["metadata"]["baseline_facts"]
    yield from flatten(facts, ("baseline_facts",))
    rows = {row["shift_pct"]: row for row in sweep["scenarios"]}
    # Income taken equals income given, so this field holds rounding only.
    yield from flatten(
        [{k: v for k, v in row.items() if k != "market_income_change_b"} for row in rows.values()]
    )
    payroll = place.read_optional(PAYROLL)
    for p, row in rows.items():
        if p == 0:
            continue
        path = (_member_of(row),)
        yield from _changes_from(rows[0], row, path)
        moved = p / 100 * 1000 * facts["positive_labor_income_t"]
        yield (*path, "cents lost for each dollar moved"), -100 * row["total_rev_change_b"] / moved
        rise = {m: row[f"{m}_gini"] - rows[0][f"{m}_gini"] for m in ("market", "net")}
        yield (*path, "market Gini's rise less net Gini's"), rise["market"] - rise["net"]
        if p - 10 in rows:
            yield (
                (*path, "total_rev_change_b, change from the shift before"),
                row["total_rev_change_b"] - rows[p - 10]["total_rev_change_b"],
            )
        own = payroll and own_payroll_taxes(payroll, row)
        for code, state in row["state_deltas"].items() if own else ():
            yield (
                (*path, "state change with its own payroll taxes", Member("state", code)),
                state["state_net_change_b"] + own[code],
            )


def scenario_figures(run, place):
    base = run["baseline"]
    yield from flatten(base, ("baseline",))
    yield from flatten(run["scenarios"])
    for row in run["scenarios"]:
        yield from _changes_from(base, row, (_member_of(row),))
    for name, rows in (run.get("sensitivities") or {}).items():
        yield from flatten(rows, (name,))
        for row in rows:
            yield from _changes_from(base, row, (name, _member_of(row)))
    yield from budget_lab_figures(run)


def budget_lab_figures(run):
    """Our side, and how far it exceeds the Budget Lab's, on its accounting."""
    from . import reconcile_budget_lab as bridge

    grids = {"v1.0.0": bridge.JULY_WORKBOOK, "v1.0.1": bridge.THEIRS_PATH}
    version = run["metadata"].get("budget_lab_version")
    if version not in grids:
        raise ValueError(f"no Budget Lab results for {version}")
    theirs = bridge.load_theirs(grids[version])
    for name in bridge.VARIANT:
        for case in bridge.CASES:
            sides = bridge.compare(run, theirs, name, case)
            ours, them = sides["ours"], sides["full_year"]
            path = ("against the Budget Lab", Member("scenario", f"{name} / {case}"))
            for item in ("iit_net", "payroll", "microsim_total", "total"):
                yield (*path, f"ours, {item}"), ours[item]
                yield (*path, f"ours less theirs, {item}"), bridge.gap(ours, them, item)
            for item in ("microsim_total", "total"):
                yield (*path, f"ours over theirs less one, {item}"), (
                    bridge.ratio(ours, them, item) - 1
                )
    if version == "v1.0.1":
        ours = bridge.tax_on_added_capital(run, theirs)["ours"]
        yield ("against the Budget Lab", "our tax on added capital income"), ours["tax"]
        yield ("against the Budget Lab", "our added capital income"), float(ours["income"])


def parse_value(name, text):
    """Split one printed value into (suffix, number or text) parts."""
    if NAMES_A_VERSION.search(name):
        return [("", text)]
    plain = text.replace("−", "-").replace("{,}", ",")
    number = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?")

    def value(token):
        ok = number.fullmatch(token) and any(c.isdigit() for c in token)
        return float(token.replace(",", "")) if ok else None

    named = re.fullmatch(r"([A-Z]{2}) (\S+)", plain)
    if named and value(named[2]) is not None:
        return [(" who", named[1]), ("", value(named[2]))]
    tokens = plain.split("/")
    values = [value(token) for token in tokens]
    if None in values:
        return [("", text)]
    return [(f" {i}" if len(tokens) > 1 else "", v) for i, v in enumerate(values, 1)]


def tex_figures(text, place):
    for name, value in re.findall(r"^\\newcommand\{\\(\w+)\}\{(.*)\}\s*$", text, re.M):
        for suffix, part in parse_value(name, value):
            yield (name + suffix,), part


def yaml_figures(text, place):
    """The paper's values file: ``v:`` and then one quoted value on each line."""
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    if not lines or lines[0] != "v:":
        raise ValueError("the values file must start with v:")
    for line in lines[1:]:
        found = re.fullmatch(r"  (\w+): (?:\"(.*)\"|'(.*)'|(\S+))", line)
        if not found:
            raise ValueError(f"can't read the values file's line: {line}")
        name = found[1]
        for suffix, part in parse_value(name, next(g for g in found.groups()[1:] if g is not None)):
            yield (name + suffix,), part


def _json(figures):
    return lambda text, place: figures(json.loads(text), place)


def _all(doc, place):
    return flatten(doc)


def _summary(doc, place):
    for row in doc["table"]:
        for multiplier, value in zip(doc["multipliers"], row["values"], strict=True):
            yield (Member("field", row["field"]), Member("multiplier", f"{multiplier:.2f}")), value


def _sampling(doc, place):
    """The sampling interval. The file's other parts test other data files."""
    keys = ("baseline_poverty_percent", "change_points", "standard_error_points")
    found = doc["sampling"]
    yield from (((key,), float(found[key])) for key in keys)
    for name, value in zip(("low", "high"), found["interval_95_points"], strict=True):
        yield (f"interval_95_points {name}",), float(value)


#: (study, file, reader). Together they cover the pages, the memo and both papers.
#: src/data/aiScenariosData.json isn't here: it copies ai_scenarios.json, and
#: test_generated_files_in_sync holds the copy to it.
SOURCES = (
    ("shift", SWEEP, _json(sweep_figures)),
    ("shift", "src/data/revenueLines.json", _json(_all)),
    ("shift", PAYROLL, _json(_all)),
    ("shift", "analysis/outputs/esi_sensitivity/summary.json", _json(_summary)),
    ("shift", "analysis/outputs/esi_sensitivity/sweep_full_esi_1.00.json", _json(sweep_figures)),
    ("shift", "income-shift-paper/_values.yml", yaml_figures),
    ("shift", "src/data/incomeDistributionData.json", _json(_all)),
    ("scenarios", SCENARIOS, _json(scenario_figures)),
    ("scenarios", "src/data/stateExposureData.json", _json(_all)),
    ("scenarios", "analysis/outputs/transfer_detail.json", _json(_all)),
    ("scenarios", "analysis/outputs/additional_medicare_tax.json", _json(_all)),
    ("scenarios", "analysis/outputs/data_sensitivity.json", _json(_sampling)),
    ("scenarios", "paper/values_generated.tex", tex_figures),
)
STUDIES = ("shift", "scenarios")


def show(path):
    return " / ".join(part.name if isinstance(part, Member) else str(part) for part in path)


def read_figures(place, study):
    """({(file, path): value}, files this place lacks)."""
    figures, absent = {}, []
    for owner, file, reader in SOURCES:
        if owner != study:
            continue
        text = place.text(file)
        if text is None:
            absent.append(file)
            continue
        for path, value in reader(text, place):
            if (file, path) in figures:
                raise ValueError(f"{place.where}: {file} gives {show(path)} twice")
            figures[file, path] = value
    return figures, absent


# ------------------------------------------------------------------- comparison


def sign(value):
    return 0 if abs(value) < ZERO else (1 if value > 0 else -1)


def _ranks(values):
    """Rank from the top. Values that agree to ``ZERO`` share a rank."""
    rounded = {name: round(value, 6) for name, value in values.items()}
    return {
        name: 1 + sum(other > value for other in rounded.values())
        for name, value in rounded.items()
    }


def _steps(names, values):
    """The adjacent columns between which a value changes. A gap is skipped."""
    held = [(name, value) for name, value in zip(names, values, strict=True) if value is not None]
    return [f"{a} to {b}" for (a, x), (b, y) in zip(held, held[1:]) if x != y]


def _groups(key):
    """Each group the figure can be ranked in: the same figure for other members."""
    file, path = key
    for i, part in enumerate(path):
        if isinstance(part, Member) and part.kind != "field":
            yield (file, (*path[:i], f"each {part.kind}", *path[i + 1:])), part.name
    # Parts of one national total, such as the taxes in one shift's row.
    if len(path) == 2 and isinstance(path[0], Member) and str(path[1]).endswith("_change_b"):
        yield (file, (path[0], "each revenue and spending line")), str(path[1])


def _worst_first(changes):
    """Changes that last to the new run first, and national figures before states'."""
    return sorted(
        changes,
        key=lambda c: (not c["lasts"], "state_deltas" in c["figure"], c["file"], c["figure"]),
    )


def compare(columns, *, partial=(), retired=None):
    """Compare one study's runs. ``columns`` is [(name, figures, absent files), ...].

    Returns the table's rows, the changed signs, ranks and texts, and the errors.
    """
    retired = retired or {}
    names = [name for name, _, _ in columns]
    if len(names) < 2 or len(set(names)) != len(names):
        raise ValueError("name at least two columns, each once")
    figures = [found for _, found, _ in columns]
    if set(partial) - set(names[1:-1]):
        raise ValueError("only a middle column can be partial")
    errors, dropped, used = [], [], set()
    published = list(dict.fromkeys(key for found in figures[:-1] for key in found))
    rows = []
    for key in published:
        full = f"{key[0]}: {show(key[1])}"
        values = [found.get(key) for found in figures]
        reason = next((p for p in retired if fnmatch.fnmatchcase(full, p)), None)
        first = next(i for i, value in enumerate(values) if value is not None)
        lacking = [
            names[i] for i in range(first + 1, len(names))
            if values[i] is None and names[i] not in partial
        ]
        if reason is not None:
            used.add(reason)
            dropped.append({"figure": full, "reason": retired[reason]})
        elif lacking:
            errors.append(f"{full}: in {names[first]}, missing from {', '.join(lacking)}")
        kinds = {type(value) for value in values if value is not None}
        if len(kinds) > 1:
            errors.append(f"{full}: a number in one run and text in another")
            continue
        rows.append((key, values))
    errors += [f"retired pattern matches no figure: {p}" for p in retired if p not in used]

    signs, texts, groups = [], [], {}
    for key, values in rows:
        held = [value for value in values if value is not None]
        if isinstance(held[0], str):
            if len(set(held)) > 1:
                texts.append({"file": key[0], "figure": show(key[1]),
                              "values": dict(zip(names, values)), "steps": _steps(names, values),
                              "lasts": held[0] != held[-1]})
            continue
        found = [None if value is None else sign(value) for value in values]
        steps = _steps(names, found)
        if steps:
            signs.append({"file": key[0], "figure": show(key[1]),
                          "values": dict(zip(names, values)), "steps": steps,
                          "lasts": sign(held[0]) != sign(held[-1])})
        for group, member in _groups(key):
            groups.setdefault(group, {})[member] = values

    ranks = []
    for (file, path), members in groups.items():
        # Rank only members that every column with this group holds.
        present = [i for i in range(len(names)) if any(v[i] is not None for v in members.values())]
        common = {m: v for m, v in members.items() if all(v[i] is not None for i in present)}
        if len(present) < 2 or len(common) < 2:
            continue
        by_column = {i: _ranks({m: v[i] for m, v in common.items()}) for i in present}
        moved = {
            m: [by_column[i][m] if i in by_column else None for i in range(len(names))]
            for m in common
            if len({by_column[i][m] for i in present}) > 1
        }
        if not moved:
            continue

        def ends(rank):
            """The members at one end in each column, ties included."""
            return {
                names[i]: sorted(m for m, r in by_column[i].items() if r == rank(by_column[i].values()))
                for i in present
            }

        steps = [
            f"{names[a]} to {names[b]}" for a, b in zip(present, present[1:])
            if by_column[a] != by_column[b]
        ]
        ranks.append({
            "file": file, "figure": show(path), "steps": steps,
            "lasts": by_column[present[0]] != by_column[present[-1]],
            "highest": ends(min), "lowest": ends(max),
            "moved": {m: dict(zip(names, r)) for m, r in sorted(moved.items())},
        })
    return {
        "columns": names, "rows": rows, "errors": errors, "retired": dropped,
        "signs": _worst_first(signs), "ranks": _worst_first(ranks), "texts": _worst_first(texts),
        "added": [f"{k[0]}: {show(k[1])}" for k in figures[-1] if k not in set(published)],
        "absent": {name: absent for name, _, absent in columns if absent},
    }


#: The two figures whose direction the memo's opening gives for all twelve scenarios.
DIRECTIONS = (
    "total_rev_change_with_health_b",
    "total_rev_change_b",
    "spm_poverty_rate, change from baseline",
)


def changed_directions(found):
    """Scenarios whose revenue or poverty changes direction, for the general rule."""
    return [
        c for c in found["signs"]
        if c["file"] == SCENARIOS and c["figure"].endswith(DIRECTIONS)
        and re.match(r"(Slow|Moderate|Rapid) / [\w ]+ / ", c["figure"])
        and c["figure"].count(" / ") == 2
    ]


def write_table(found, handle):
    names = found["columns"]
    steps = [f"{a} to {b}" for a, b in zip(names, names[1:])]
    flags = {
        kind: {(c["file"], c["figure"]) for c in found[kind]} for kind in ("signs", "texts")
    }
    writer = csv.writer(handle, lineterminator="\n")
    writer.writerow(["file", "figure", *names, *steps, f"{names[0]} to {names[-1]}", "changed"])
    for (file, path), values in found["rows"]:
        def less(a, b):
            return "" if not (_is_number(a) and _is_number(b)) else b - a

        name = (file, show(path))
        writer.writerow([
            *name,
            *("MISSING" if value is None else value for value in values),
            *(less(a, b) for a, b in zip(values, values[1:])),
            less(values[0], values[-1]),
            "sign" if name in flags["signs"] else "text" if name in flags["texts"] else "",
        ])


def _amount(value):
    if value is None:
        return "none"
    return value if isinstance(value, str) else f"{value:+,.6g}"


def report(study, found, limit=60):
    """What changed, in lines. ``limit`` caps each list; the JSON output holds all."""
    lines = [f"== {study}: {' | '.join(found['columns'])}",
             f"{len(found['rows'])} published figures, {len(found['added'])} new ones"]
    for name, absent in found["absent"].items():
        lines.append(f"{name} has no {', '.join(absent)}")

    def section(title, items, line):
        lines.append(f"\n{title}: {len(items)}")
        lines.extend(line(item) for item in items[:limit])
        if len(items) > limit:
            lines.append(f"  and {len(items) - limit} more")

    def values(change):
        return ", ".join(f"{name} {_amount(v)}" for name, v in change["values"].items())

    def change_line(c):
        back = "" if c["lasts"] else " (and back)"
        return f"  {c['file']}: {c['figure']}: {values(c)}; {', '.join(c['steps'])}{back}"

    def rank_line(c):
        ends = [
            f"{end}: " + ", then ".join("/".join(m) for m in c[end].values())
            for end in ("highest", "lowest") if len({tuple(m) for m in c[end].values()}) > 1
        ]
        return (
            f"  {c['file']}: {c['figure']}: {len(c['moved'])} moved"
            + (f"; {'; '.join(ends)}" if ends else "") + f"; {', '.join(c['steps'])}"
        )

    section("ERRORS", found["errors"], lambda e: f"  {e}")
    section("Retired on purpose", found["retired"], lambda r: f"  {r['figure']}: {r['reason']}")
    if study == "scenarios":
        section("Scenarios that change direction in revenue or poverty",
                changed_directions(found), change_line)
    section("Changed signs", found["signs"], change_line)
    first = [c for c in found["ranks"] if any(
        len({tuple(m) for m in c[end].values()}) > 1 for end in ("highest", "lowest"))]
    section("Ranks with a new highest or lowest", first, rank_line)
    rest = [c for c in found["ranks"] if c not in first]
    section("Other changed ranks", rest, rank_line)
    section("Changed texts", found["texts"], change_line)
    return "\n".join(lines)


def _column(text):
    name, separator, where = text.partition("=")
    if not (name and separator and where):
        raise argparse.ArgumentTypeError(f"write NAME=PLACE, not {text}")
    return name, where


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for study in STUDIES:
        parser.add_argument(f"--{study}", action="append", type=_column, default=[])
    parser.add_argument("--partial", action="append", default=[])
    parser.add_argument("--retired")
    parser.add_argument("--out", help="CSV with one row for each published figure")
    parser.add_argument("--json", help="every changed sign, rank and text")
    args = parser.parse_args(argv)
    if not any(getattr(args, study) for study in STUDIES):
        parser.error("name a study's columns")
    retired = json.loads(Path(args.retired).read_text(encoding="utf-8")) if args.retired else {}
    table, changes, failed = io.StringIO(), {}, False
    for study in STUDIES:
        given = getattr(args, study)
        if not given:
            continue
        places = [(name, Place(where)) for name, where in given]
        columns = [(name, *read_figures(place, study)) for name, place in places]
        files = tuple(f"{file}: " for owner, file, _ in SOURCES if owner == study)
        found = compare(
            columns, partial=[name for name in args.partial if name in dict(given)],
            retired={p: reason for p, reason in retired.items() if p.startswith(files)},
        )
        main_file = SWEEP if study == "shift" else SCENARIOS
        stamps = {name: place.stamp(main_file) for name, place in places}
        for name, stamp in stamps.items():
            print(f"{name}: {stamp}")
        print(report(study, found) + "\n")
        write_table(found, table)
        changes[study] = {"stamps": stamps, **{k: v for k, v in found.items() if k != "rows"}}
        failed = failed or bool(found["errors"])
    if args.out:
        Path(args.out).write_text(table.getvalue(), encoding="utf-8")
    if args.json:
        Path(args.json).write_text(json.dumps(changes, indent=2) + "\n", encoding="utf-8")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
