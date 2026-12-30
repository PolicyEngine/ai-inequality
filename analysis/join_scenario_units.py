"""Join the units of ``run_scenario_unit`` into ``ai_scenarios.json``.

    python -m analysis.join_scenario_units OUT/ai_scenarios.json UNIT.json ...
    python -m analysis.join_scenario_units OUT/part.json UNIT.json ... \\
        --units "baseline,grid:Rapid / proportional"

``--transfer-output`` also writes ``compute_transfer_detail``'s file, from the
baseline and the three Rapid spreads. ``--intervals-output`` writes the sampling
intervals of the units that have one.

Without ``--units`` it needs the baseline and every scenario once. It refuses
units from different files, engines, commits, settings or constants, a unit that
lacks a part, and states that don't add up to the nation. It needs no engine.
"""

import argparse
import json
import math
import os

from . import compute_ai_scenarios as runner
from . import compute_transfer_detail as transfers
from . import scenario_list
from . import join_units, national_constants, run_scenario_unit, state_groups, upload
from .ai_scenarios import _crossover
from .run_record import DIRTY, without_location
from .run_unit import compare_interval


def check_states(sums, states, repays):
    """Refuse states that don't add up to the nation, as ``join_units`` does."""
    revenue = sums["revenue"]
    fields = dict(join_units.IN_STATES)
    required = upload.REPAID_CREDIT.keys() if repays else set()
    if revenue.keys() & upload.REPAID_CREDIT.keys() != required:
        raise ValueError("inconsistent repaid credit")
    for name in required & upload.STATE_COMPONENTS.keys():
        fields[name] = name
    for state in states.values():
        if ("repaid_advance_ptc_in_force" in state) != repays:
            raise ValueError("inconsistent state repaid credit")
    for name, field in {**fields, "households": "household_weight"}.items():
        count = name == "households"
        total = (sums["metrics"] if count else revenue)[name]
        if join_units.differs(sum(s[field] for s in states.values()), total, 0 if count else 1000):
            raise ValueError(f"states {field} gap against {name}")


def _same(saved, value):
    """Whether two settings agree, up to the last digits that machines round apart."""
    if saved is None or value is None:
        return saved is value
    return math.isclose(saved, value, rel_tol=join_units.RELATIVE_TOLERANCE)


def check_unit(unit, scenario, scope, committed, flags, repays):
    """Refuse a unit that lacks a part or that ran something else than was asked for.

    ``flags`` says whether the engine applies the federal immigration test, and
    ``repays`` whether it has the repaid advance credit: each adds fields.
    """
    constants, meta = unit["constants"], unit["metadata"]
    required = set(upload.AI_METADATA)
    if scenario:
        # The baseline records these for the run. A scenario's own record of TANF
        # is in ``other``.
        required -= {"health_programs", "tanf_counted_once"}
    if not required <= meta.keys() or not upload.AI_CONSTANTS.keys() <= constants.keys():
        raise ValueError("incomplete metadata or constants")
    national_constants.require_study(unit, "ai_scenarios")
    normalization = run_scenario_unit.normalization(constants, scenario)
    if unit["checkpoint_key"] != run_scenario_unit.checkpoint(unit["key"], scenario, scope):
        raise ValueError("checkpoint key differs")
    if meta["year"] != unit["year"] or any(not meta.get(k) for k in join_units.REQUIRED):
        raise ValueError("incomplete run record")
    if committed and meta["code_commit"].endswith(DIRTY):
        raise ValueError("uncommitted changes")
    fingerprint = meta["runtime_fingerprint"]
    if (fingerprint["dataset_sha256"] != meta["dataset_sha256"]
            or meta["policyengine_bundle"]["runtime_dataset_sha256"] != meta["dataset_sha256"]):
        raise ValueError("dataset sha256 differs")
    problems = national_constants.record_problems(constants, meta, unit["dataset_end_year"])
    problems += upload.missing(constants["metadata"], upload.RUN, "constants.metadata")
    for k in ("packages", "runtime_revision", "digest", "legacy_input_renames",
              "net_income_excluded_benefits"):
        problems += upload.missing(fingerprint.get(k), upload.FINGERPRINT[k], k)
    if scenario is None:
        problems += upload.missing(meta["tanf_counted_once"], upload.COUNTED, "tanf_counted_once")
    sums = dict(upload.AI_SUMS if scenario else upload.BASE_SUMS)
    if not flags:
        del sums["flags"]
    if scenario and runner.PASSTHROUGH_VAR not in scope:
        # A unit splits partnership income only when the scenario moves it.
        sums["shock"] = {k: v for k, v in sums["shock"].items() if k != "passthrough_parts"}
    other = upload.AI_OTHER if scenario else upload.BASE_OTHER
    for name, fields in (("sums", sums), ("other", other), ("groups", upload.UNIT["groups"])):
        upload.check(unit[name], fields)
        problems += upload.missing(unit[name], fields, name)
    problems += upload.missing(constants["totals"], upload.AI_TOTALS, "constants")
    settings = (unit["other"] or {}).get("settings")
    if scenario and settings:
        moved = {"labor_income_vars": runner.LABOR_INCOME_VARS, "capital_income_vars": scope}
        problems += [f"settings {k} differ" for k, names in moved.items()
                     if settings.get(k) != list(names)]
    if "interval" in unit:
        if scenario is None:
            raise ValueError("baseline cannot hold an interval")
        problems += upload.missing(unit["interval"], upload.AI_INTERVAL, "interval")
    for pair in constants["totals"]["spreads"].values():
        problems += upload.missing(pair, upload.AI_TOTALS["spreads"].each, "spread")
    if problems:
        raise ValueError("; ".join(problems))
    if sorted(s for g in unit["groups"] for s in g["states"]) != sorted(state_groups.STATES):
        raise ValueError("groups must cover each state once")
    sums, other = unit["sums"], unit["other"]
    if scenario:
        growth, lam = scenario.labor_growth, scenario.inequality_lambda
        expected = {
            "target_labor_growth": growth,
            "target_capital_growth": scenario.capital_growth,
            "effective_capital_growth": scenario.effective_capital_growth,
            "inequality_lambda": lam,
            "labor_crossover_income": _crossover(growth, lam, normalization),
        }
        for field, value in expected.items():
            if not _same(settings[field], value):
                raise ValueError(f"settings.{field} differs from requested scenario")
        run_scenario_unit.check_shock(sums["shock"], scenario, normalization)
    check_states(sums, other["states"], repays)
    problems = join_units.amount_problems(
        sums["revenue"], other["states"], sums["metrics"], other["distribution"]
    )
    if problems:
        raise ValueError("; ".join(problems))
    totals = sums["program_totals"]
    if scenario is None:
        required = set(transfers.AGGREGATES)
        for name in upload.PROGRAM_LISTS:
            required.update(unit["other"][name])
        if not required <= totals.keys():
            raise ValueError("program_totals lacks a program or aggregate")
    if any(value is None for value in totals.values()):
        raise ValueError("program_totals holds a null amount")
    for name in ("household_benefits", "household_refundable_tax_credits",
                 "snap", "ssi", "tanf", "wic", "household_net_income"):
        if name not in totals or join_units.differs(totals[name], sums["revenue"][name]):
            raise ValueError(f"program_totals.{name} differs from revenue")
    health = "household_net_income_including_health_benefits"
    if health not in totals or join_units.differs(
        totals[health], sums["metrics"]["net_income_including_health_benefits_total"]
    ):
        raise ValueError(f"program_totals.{health} differs from metrics")


def check_baseline(base, committed=True):
    """Check the baseline on its own and identify the engine's optional fields."""
    try:
        upload.check(base, upload.AI_UNIT)
        if base["key"] != "baseline":
            raise ValueError("expected baseline key")
        health = base["metadata"]["health_programs"]
        flags = health["federal_immigration_test"] != "state_only_accounting"
        repays = bool(upload.REPAID_CREDIT.keys() & base["sums"]["revenue"].keys())
        check_unit(base, None, run_scenario_unit.CAPITAL_INCOME_VARS, committed, flags, repays)
        return flags, repays
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise ValueError(f"baseline: {error}") from None


def shared(unit):
    """The parts of a unit that every unit of one run holds alike.

    One data file may sit at another path on each machine: its sha256 is compared.
    Each job may work out the national constants itself, so their date and number of
    groups may differ.
    """
    record = {k: unit[k] for k in join_units.SHARED}
    record["constants"] = {k: v for k, v in record["constants"].items() if k != "groups"}
    record["metadata"] = unit["metadata"]
    for part in (record, record["constants"]):
        meta = {k: v for k, v in part["metadata"].items() if k != "run_date"}
        part["metadata"] = without_location(meta, meta["dataset_sha256"])
    return record


def join(saved, units=None, committed=True):
    """The scenarios file. ``committed=False`` lets uncommitted code pass, for a test."""
    try:
        return _join(saved, units, committed)
    except (KeyError, TypeError) as error:
        raise ValueError("incomplete scenario unit") from error


def _join(saved, units, committed):
    """Check each unit and build the rows in the requested study's order."""
    units = runner.scenario_units() if units is None else units
    expected = run_scenario_unit.keys(units)
    for unit in saved:
        upload.check(unit, upload.AI_UNIT)
    by_key = {u["key"]: u for u in saved}
    if (len(by_key) != len(saved) or by_key.keys() != expected.keys()
            or len(expected) != len(units) + 1):
        raise ValueError(
            f"expected the baseline and each scenario once: {len(saved)} units, "
            f"missing {sorted(expected.keys() - by_key.keys())}, "
            # Counted, not named: a key from a file can hold any text.
            f"{len(by_key.keys() - expected.keys())} not asked for"
        )
    base = by_key["baseline"]
    meta = base["metadata"]
    flags, repays = check_baseline(base, committed)
    records = {}
    for key, (scenario, scope) in expected.items():
        try:
            if scenario:
                check_unit(by_key[key], scenario, scope, committed, flags, repays)
                problems = join_units.weight_problems(
                    by_key[key]["other"]["states"], base["other"]["states"]
                )
                if problems:
                    raise ValueError("; ".join(problems))
                totals = by_key[key]["sums"]["program_totals"]
                if totals.keys() != base["sums"]["program_totals"].keys():
                    raise ValueError("program_totals names differ from baseline")
        except ValueError as error:
            raise ValueError(f"{key}: {error}") from None
        records[key] = shared(by_key[key])
    common = set.intersection(*(set(record["metadata"]) for record in records.values()))
    for key, record in records.items():
        record["metadata"] = {k: record["metadata"][k] for k in common}
        differs = join_units._differences(records["baseline"], record)
        if differs:
            raise ValueError(f"baseline and {key} differ in {', '.join(differs[:5])}")

    # A whole run's metadata lacks these three. The commit goes to ``state_groups``.
    metadata = {k: v for k, v in meta.items() if k not in (
        "policyengine_core_version", "policyengine_us_version", "code_commit"
    )}
    metadata["state_groups"] = {
        "dataset_end_year": base["dataset_end_year"], "code_commit": meta["code_commit"],
        "national_totals": base["constants"]["totals"],
        "units": [
            {**{k: by_key[key][k] for k in upload.AI_KEYS},
             "run_date": by_key[key]["metadata"]["run_date"], "groups": len(by_key[key]["groups"])}
            for key in expected
        ],
    }
    baseline = runner.baseline_payload(base["sums"], {
        **base["other"], "metadata": metadata, "medicaid_denominator_by_state": None
    })

    def row_for(key, scenario, scope):
        unit = by_key[key]
        row = runner.scenario_row(scenario, unit["sums"], unit["other"],
                                  baseline["revenue"], baseline["states"])
        if "interval" in unit:
            try:
                check_interval(unit["interval"], baseline["row"], row)
            except ValueError as error:
                raise ValueError(f"{key} interval: {error}") from None
        return row

    return runner.scenario_file(
        base["year"], baseline["row"], baseline["metadata"], units, row_for,
        min(u["metadata"]["run_date"] for u in saved),
    )


def check_interval(interval, baseline, row):
    """Compare against the lines that include health and TANF."""
    national = "total_rev_change_with_health_b"
    state = "state_net_change_with_health_and_tanf_b"
    rate = baseline["spm_poverty_rate"]
    expected = {
        national: row[national],
        "poverty baseline_poverty_percent": 100 * rate,
        "poverty change_points": 100 * (row["spm_poverty_rate"] - rate),
        **{f"{code} {state}": s[state] for code, s in row["state_deltas"].items()},
    }
    measured = {
        national: interval["revenue"][national],
        **{f"poverty {k}": interval["poverty"][k]
           for k in ("baseline_poverty_percent", "change_points")},
        **{f"{code} {state}": s[state] for code, s in interval["states"].items()},
    }
    compare_interval(expected, measured)


def interval_file(saved, joined):
    """Keep summaries separate from the scenario rows."""
    by_key = {u["key"]: u["interval"] for u in saved if "interval" in u}
    if not by_key:
        raise ValueError("no unit holds an interval")
    order = joined["metadata"]["state_groups"]["units"]
    return {
        "year": joined["year"], "metadata": joined["metadata"],
        "intervals": [{"key": u["key"], **by_key[u["key"]]} for u in order if u["key"] in by_key],
    }


def transfer_file(saved, joined):
    """Use the four checked units in the transfer report's order."""
    units = {u["key"]: u for u in saved}
    base = units["baseline"]
    meta, other = base["metadata"], base["other"]
    rapid = {}
    for variant in transfers.VARIANTS:
        key = f"grid:Rapid / {variant}"
        if key not in units:
            raise ValueError(f"transfer detail needs {key}")
        rapid[variant] = units[key]
    result = transfers.transfer_payload(
        base["year"], min(u["metadata"]["run_date"] for u in [base, *rapid.values()]),
        meta["policyengine_bundle"], meta["runtime_fingerprint"], meta["branch_arrays"],
        other["benefit_programs"], other["health_programs"], base["sums"]["program_totals"],
        {variant: u["sums"]["program_totals"] for variant, u in rapid.items()},
    )
    result["metadata"]["state_groups"] = joined["metadata"]["state_groups"]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output")
    parser.add_argument("files", nargs="+")
    parser.add_argument("--units")
    parser.add_argument("--scenarios", metavar="FILE.json")
    parser.add_argument("--transfer-output")
    parser.add_argument("--intervals-output")
    args = parser.parse_args(argv)
    if args.scenarios is not None:
        if args.transfer_output is not None:
            parser.error("--transfer-output cannot use --scenarios")
        if any(os.path.basename(p) == "ai_scenarios.json"
               for p in (args.output, args.intervals_output) if p):
            parser.error("ai_scenarios.json requires the published scenarios")
        units = scenario_list.load(args.scenarios)
    else:
        units = runner.scenario_units()
    count = len(units)
    if args.units is not None:
        wanted = args.units.split(",")
        units = [item for item in units if item[0] in wanted]
        if sorted(wanted) != sorted(run_scenario_unit.keys(units)):
            parser.error("include baseline and known keys once each")
        if len(units) != count and os.path.basename(args.output) == "ai_scenarios.json":
            parser.error("ai_scenarios.json requires every unit")
    saved = []
    for path in args.files:
        with open(path) as source:
            saved.append(json.load(source))
        upload.check(saved[-1], upload.AI_UNIT, path)
    joined = join(saved, units)
    outputs = [(joined, args.output, upload.AI_SCENARIOS)]
    if args.intervals_output:
        outputs.append((interval_file(saved, joined), args.intervals_output, upload.AI_INTERVALS))
    if args.transfer_output:
        outputs.append((transfer_file(saved, joined), args.transfer_output, upload.AI_TRANSFERS))
    for value, path, fields in outputs:
        upload.check(value, fields, path)
    for value, path, fields in outputs:
        upload.write(value, path, fields)
        print(f"Saved to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
