"""Build result files from a rerun's complete sets of state-group units.

The scenario files need openpyxl (``analysis/requirements.txt``), which reads the
Budget Lab's workbook. It isn't among the packages that a simulation installs.
"""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from . import compare_runs as runs, compute_ai_scenarios, compute_state_exposure
from . import conclusion_rules as rules, esi_sensitivity as esi, join_scenario_units as ai
from . import join_units, reconcile_budget_lab, revenue_lines, shift_sampling, upload
from .run_record import DIRTY
from .website_exports import ai_scenarios_website_payload

STUDIES = {"income_shift": "shift", "ai_scenarios": "scenarios"}
GRID = compute_ai_scenarios.scenario_units()
RAPID = [item for item in GRID if item[0] in {f"grid:Rapid / {s}" for s in rules.SPREADS}]
INTERVAL = "grid:Rapid / proportional"
MEDICARE = "analysis/outputs/additional_medicare_tax.json"
EXPOSURE = "src/data/stateExposureData.json"
SITE_SCENARIOS = "src/data/aiScenariosData.json"
PRICES = (esi.DEFAULT_MULTIPLIER, 0.50, 1.00)


class Refusal(ValueError):
    """A diagnostic safe to print."""


@contextmanager
def checking(where, check, units=None):
    """Report a failure without its amounts. The joins name units by their keys: ``units`` finds the paths."""
    try:
        yield
    except Refusal:
        raise
    except Exception as error:
        # Checks can quote amounts. Retain only field names from known schemas.
        words = set(re.findall(r"[a-z_]+", str(error)))
        if "Medicaid relative cost index" in str(error):
            words.add("medicaid_relative_index_max_abs_diff")
        if "checkpoint key" in str(error):
            words.add("checkpoint_key")
        fields = words & (upload.ROW.keys() | upload.LEVEL.keys() | upload.COMPONENTS.keys()
                          | upload.AI_UNIT.keys() | upload.RUN.keys() | upload.AI_METADATA.keys()
                          | upload.AI_INTERVAL.keys() | upload.AI_INTERVAL["poverty"].keys()
                          | upload.AI_SUMS.keys() | upload.AI_OTHER.keys())
        detail = ", ".join(sorted(fields))
        named = [str(path) for path, unit in (units or {}).items() if re.match(
            rf"(baseline and )?{re.escape(unit['key'])}(:| interval:| and | differ)", str(error))]
        where = ", ".join(named) or where
        raise Refusal(f"{where}: {check} failed" + (f" ({detail})" if detail else "")) from None


def shift_group(path, unit, price):
    levels = [row["shift_pct"] for row in unit["levels"]]
    if not levels or any(p not in esi.SHIFT_GRID for p in levels):
        raise Refusal(f"{path}: invalid levels.shift_pct")
    if sorted(levels) == [0, 10] and "interval" not in unit and price in PRICES:
        return f"ten {price:.2f}", levels
    if price not in (None, 1.0):
        raise Refusal(f"{path}: parameter_overrides require an independent 0 and 10 unit")
    if 0 in levels or 10 in levels or "interval" in unit:
        if sorted(levels) != [0, 10] or "interval" not in unit:
            raise Refusal(f"{path}: levels 0 and 10 must share one interval")
    return ("ordinary" if price is None else "full"), levels


def inventory(folder, study):
    expected = {
        "shift": {"ordinary": esi.SHIFT_GRID, "full": esi.SHIFT_GRID,
                  **{f"ten {p:.2f}": [0, 10] for p in PRICES}},
        "scenarios": {"ordinary": ["baseline", *(k for k, *_ in GRID)],
                      "full": ["baseline", *(k for k, *_ in RAPID)]},
    }
    groups = defaultdict(lambda: defaultdict(dict))
    records, settings = {}, {}
    slots = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() and path.is_dir():
            raise Refusal(f"{path}: a link to a folder, which this script doesn't follow")
        if path.is_dir():
            continue
        with checking(path, "unit JSON"):
            unit = json.loads(path.read_bytes())
        if not isinstance(unit, dict):
            raise Refusal(f"{path}: expected a unit with a study")
        if "alternative" in unit:
            raise Refusal(f"{path}: an alternative belongs to analysis.shift_drivers or analysis.large_gains_check")
        with checking(path, "study"):
            owner = STUDIES[unit["study"]]
        if study and owner != study:
            raise Refusal(f"{path}: study {owner} excluded by --study")
        if "constants" not in unit:
            raise Refusal(f"{path}: expected a unit, not national constants")
        try:
            upload.check(unit, upload.UNIT if owner == "shift" else upload.AI_UNIT, str(path))
        except ValueError as error:
            raise Refusal(f"unit schema: {error}") from None
        with checking(path, "metadata engine, dataset_sha256 and code_commit"):
            meta = unit["metadata"]
            engine, digest = runs.run_identity(unit)
            bundle = meta["policyengine_bundle"]
            if engine != meta["policyengine_us_version"] or engine != bundle["model_version"]:
                raise Refusal(f"{path}: engine differs from policyengine_us_version")
            record = engine, digest, meta["code_commit"]
            previous = records.setdefault(owner, record)
            for field, before, now in zip(("engine", "dataset_sha256", "code_commit"), previous, record):
                if before != now:
                    raise Refusal(f"{path}: {owner} {field} differs")
            if meta["code_commit"].endswith(DIRTY):
                raise Refusal(f"{path}: code_commit has uncommitted changes")
            # The joins compare each set on its own. The sets must share these too.
            alike = join_units._shared if owner == "shift" else ai.shared
            shared = {k: v for k, v in alike(unit).items()
                      if k in ("constants", "dataset_end_year")}
            shared["capital_income_vars"] = meta.get("capital_income_vars")
            # A run's own multiplier is in these two, and in the fingerprint's digest.
            for name in ("policyengine_bundle", "runtime_fingerprint"):
                shared[name] = {k: v for k, v in (alike(unit)["metadata"].get(name) or {}).items()
                                if k not in ("parameter_overrides", "digest")}
            differs = join_units._differences(settings.setdefault(owner, shared), shared)
            if differs:
                raise Refusal(f"{path}: {owner} {', '.join(differs[:5])} differs")
        overrides = esi.overrides_of(unit)
        price = overrides.get(esi.PARAMETER)
        if overrides and (price is None or set(overrides) != {esi.PARAMETER}):
            raise Refusal(f"{path}: unexpected parameter_overrides")
        if owner == "shift":
            with checking(path, "levels.shift_pct"):
                group, keys = shift_group(path, unit, price)
        else:
            fingerprint = meta.get("runtime_fingerprint") or {}
            if fingerprint.get("parameter_overrides", {}) != overrides:
                raise Refusal(f"{path}: runtime_fingerprint parameter_overrides differ")
            if price not in (None, 1.0):
                raise Refusal(f"{path}: unexpected scenario parameter_overrides")
            group = "ordinary" if price is None else "full"
            keys = [unit.get("key")]
            if ("interval" in unit) != (price is None and keys == [INTERVAL]):
                raise Refusal(f"{path}: wrong interval for scenario key")
        for key in keys:
            slot = owner, group, key
            if key not in expected[owner][group]:
                raise Refusal(f"{path}: unexpected {owner} {group} key")
            if slot in slots:
                raise Refusal(f"{path}: duplicate {owner} {group} key {key} in {slots[slot]}")
            slots[slot] = path
        groups[owner][group][path] = unit
    if not groups and not study:
        raise Refusal(f"{folder}: no study units")
    missing = [f"{owner} {group} {key}" for owner in ([study] if study else groups)
               for group, keys in expected[owner].items() for key in keys
               if (owner, group, key) not in slots]
    if missing:
        raise Refusal(f"{folder}: missing units: " + ", ".join(missing))
    return groups, records


def writer(root, report, ordinary):
    def write(name, value, schema=None, sources=ordinary):
        report[name] = sources
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with checking(name, "output schema"):
            if schema:
                upload.check(value, schema)
            text = value if isinstance(value, str) else json.dumps(
                value, indent=2, sort_keys=True, allow_nan=False
            )
            path.write_text(text)
        return path
    return write


def shifts(root, groups, report):
    sweeps = {}
    for group, units in groups.items():
        with checking(", ".join(map(str, units)), "join_units levels, constants and interval"):
            levels = [0, 10] if group.startswith("ten") else esi.SHIFT_GRID
            problems = join_units.problems_in(units, levels)
            if problems:
                raise ValueError(problems)
            sweeps[group] = join_units.sweep_file(units)

    ordinary, full = groups["ordinary"], groups["full"]
    write = writer(root, report, ordinary)

    sweep = write(runs.SWEEP, sweeps["ordinary"], upload.SWEEP).read_bytes()
    published = json.loads(sweep)
    with checking(runs.SWEEP, "revenue_lines scenarios"):
        write(runs.REVENUE_LINES, revenue_lines.render(sweep))
    write(runs.PAYROLL, join_units.payroll_file(ordinary), upload.PAYROLL)
    charts = join_units.charts_file(ordinary)
    with checking(runs.CHARTS, "source engine and dataset_sha256"):
        runs.check_record(runs.CHARTS, charts, published, new=True)
    write(runs.CHARTS, charts, upload.CHARTS, [p for p, u in ordinary.items() if "income_charts" in u])
    write(rules.MULTIPLIER_RUNS[0], sweeps["full"], upload.SWEEP, full)
    ten = []
    for price in PRICES:
        group = f"ten {price:.2f}"
        ten.append(sweeps[group])
        write(f"analysis/outputs/esi_sensitivity/sweep_10pct_esi_{price:.2f}.json",
              ten[-1], upload.SWEEP, groups[group])
    with checking(runs.ESI_SUMMARY, "check_control scenarios"):
        problems = esi.check_control(published, ten[0])
        if problems:
            raise ValueError(problems)
    with checking(runs.ESI_SUMMARY, "summarize scenarios"):
        summary = esi.summarize(published, ten)
        if summary["problems"]:
            raise ValueError(summary["problems"])
    with checking(rules.MULTIPLIER_RUNS[0], "check_full_sweep scenarios"):
        problems = esi.check_full_sweep(published, sweeps["full"], ten[-1])
        if problems:
            raise ValueError(problems)
    summary["sweep_sha256"] = hashlib.sha256(sweep).hexdigest()
    write(runs.ESI_SUMMARY, summary, sources=[p for k in groups if k != "full" for p in groups[k]])
    intervals = [(key, join_units.interval_file(groups[key])) for key in ("ordinary", "full")]
    with checking(rules.SAMPLING, "shift_sampling interval"):
        write(rules.SAMPLING, shift_sampling.combine(intervals), shift_sampling.FIELDS,
              [p for p, u in (ordinary | full).items() if "interval" in u])


def scenarios(root, groups, report):
    ordinary, full = groups["ordinary"], groups["full"]
    saved = list(ordinary.values())
    baseline = next(p for p, u in ordinary.items() if u["key"] == "baseline")
    with checking(runs.SCENARIOS, "join_scenario_units metadata, constants, sums and interval", ordinary):
        joined = ai.join(saved)
    with checking(rules.SCENARIOS_MULTIPLIER, "join_scenario_units metadata, constants and sums", full):
        raised = ai.join(list(full.values()), RAPID)

    write = writer(root, report, ordinary)

    path = write(runs.SCENARIOS, joined, upload.AI_SCENARIOS)
    with checking(SITE_SCENARIOS, "ai_scenarios_website_payload"):
        write(SITE_SCENARIOS, json.dumps(ai_scenarios_website_payload(joined), indent=2, allow_nan=False))
    write(rules.SCENARIOS_MULTIPLIER, raised, upload.AI_SCENARIOS, full)
    intervals = ai.interval_file(saved, joined)
    write(rules.SCENARIO_INTERVALS, intervals, upload.AI_INTERVALS)
    write(runs.TRANSFER, ai.transfer_file(saved, joined), upload.AI_TRANSFERS)
    meta = joined["metadata"]
    field = "additional_medicare_tax_change_b"
    rows = {row["scenario"]["label"]: row for row in joined["scenarios"]}
    with checking(MEDICARE, field):
        changes = {f"Rapid / {case}": rows[f"Rapid / {case}"][field]
                   for case in reconcile_budget_lab.CASES}
        record = {k: meta[k] for k in (*reconcile_budget_lab.RUN_FIELDS, "dataset_sha256")}
        write(MEDICARE, {"metadata": record, field: changes})
        reconcile_budget_lab.load_additional_medicare(joined, root / MEDICARE)
    interval, = intervals["intervals"]
    sampling = {k: interval[k] for k in shift_sampling.SAMPLING}
    sampling.update(interval["poverty"], scenario="Rapid / proportional",
                    analysis_commit=meta["state_groups"]["code_commit"])
    write(rules.SCENARIO_SAMPLING, {"metadata": meta, "sampling": sampling})
    with checking(baseline, "compute_state_exposure states"):
        compute_state_exposure.build(scenarios_path=path, baseline_unit=baseline,
                                     output_path=root / EXPOSURE, website_output_path="none",
                                     verbose=False)
    report[EXPOSURE] = ordinary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("units", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--study", choices=runs.STUDIES)
    args = parser.parse_args(argv)
    out = args.out
    report = {}
    try:
        with checking(out, "output directory"):
            if out.exists() and (not out.is_dir() or any(out.iterdir())):
                raise Refusal(f"{out}: expected a new or empty output directory")
            groups, records = inventory(args.units, args.study)
            out.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=out.parent) as folder:
                root = Path(folder)
                for study, build in (("shift", shifts), ("scenarios", scenarios)):
                    if study in groups:
                        with checking(study, "unit fields"):
                            build(root, groups[study], report)
                root.replace(out)
    except Refusal as error:
        parser.exit(1, f"{error}\n")
    for study, (engine, digest, commit) in records.items():
        print(f"{study}: engine {engine}, dataset_sha256 {digest}, code_commit {commit}")
    for name, paths in report.items():
        print(f"{name} from", *paths)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
