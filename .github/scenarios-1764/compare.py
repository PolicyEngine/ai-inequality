"""Split the change since the saved Rapid scenarios into its two steps, and check where each reaches.

usage: python compare.py SAVED.json BASELINE.jsonl TOTALS.jsonl PARTS.jsonl ALL.jsonl READERS.json OUT.json

SAVED is analysis/outputs/ai_scenarios.json. The next four are checkpoints from shard.py's variants,
and READERS is readers.py's output.

1. The baseline and the ``totals`` variant give back every number the saved run holds, to 1e-6. So
   the rest of the code changes nothing on this model and file, and the next two steps hold the
   whole change.
2. ``parts`` less ``totals`` moves nothing in a state whose taxes and benefits don't read a stored
   part, and leaves market income and payroll taxes alone.
3. ``all`` less ``parts`` leaves market income and payroll taxes alone too: tips and overtime sit
   inside wages, and deferrals are taxed as wages.
4. No file holds a long list, so they hold national and state totals and no survey records.

Writes OUT.json and prints a table. Exits 1 if a check fails.
"""
import json
import math
import sys

RELATIVE, ABSOLUTE = 1e-6, 1e-9
#: What two jobs may differ by through rounding, in billions: $1,000.
ROUNDING_B = 1e-6
LONGEST_LIST = 60
#: Washington's paid leave premium leaves tips out of its wage base, so employers there
#: owe slightly less when tips rise with wages: under $1 million a year.
WASHINGTON_B = 1e-3
VARIANTS = ("totals", "parts", "all")
#: Neither step may move these.
FIXED = (
    "market_income_change_b",
    "payroll_change_b",
    "employer_payroll_change_b",
    "self_employment_tax_change_b",
    "additional_medicare_tax_change_b",
    "dependent_income_tax_change_b",
)
#: What each variant sets besides the income totals.
PART_NAMES = {
    "long_term_capital_gains_before_response",
    "partnership_income",
    "s_corp_income",
    "taxable_public_pension_income",
    "taxable_private_pension_income",
    "passive_partnership_s_corp_income",
}
SHOWN = (
    ("total_rev_change_b", "Revenue change, $B"),
    ("fed_income_tax_change_b", "Federal income tax, $B"),
    ("state_tax_change_b", "State income and use tax, $B"),
    ("refundable_credits_change_b", "Refundable credits, $B"),
    ("benefits_change_b", "Benefits, $B"),
    ("net_income_change_b", "Net income, $B"),
    ("net_gini", "Net income Gini"),
)


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def differences(new, old, path):
    """Each place where ``new`` lacks or changes something in ``old``. ``new`` may hold more keys."""
    if isinstance(old, dict) and isinstance(new, dict):
        for key, value in old.items():
            if key in new:
                yield from differences(new[key], value, f"{path}.{key}")
            else:
                yield f"{path}.{key} is missing"
    elif isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for i, (a, b) in enumerate(zip(new, old)):
            yield from differences(a, b, f"{path}[{i}]")
    elif number(old) and number(new):
        if not abs(new - old) <= max(RELATIVE * abs(old), ABSOLUTE):
            yield f"{path}: {new!r}, saved {old!r}"
    elif new != old:
        yield f"{path}: {new!r}, saved {old!r}"


def long_lists(value, path):
    if isinstance(value, dict):
        if len(value) > 1000:
            yield f"{path} holds {len(value)} keys"
        for key, item in value.items():
            yield from long_lists(item, f"{path}.{key}")
    elif isinstance(value, list):
        if len(value) > LONGEST_LIST:
            yield f"{path} holds a list of {len(value)}"
        for item in value:
            yield from long_lists(item, path)


def units(path):
    """``({unit: payload}, {fingerprints})`` from a checkpoint, a unit named without its digest."""
    found, fingerprints = {}, set()
    with open(path) as handle:
        for line in filter(str.strip, handle):
            record = json.loads(line)
            name = record["key"].rsplit("@", 1)[0]
            if name in found:
                raise SystemExit(f"{path} holds {name} twice")
            found[name] = record["payload"]
            fingerprints.add(record.get("fingerprint"))
    return found, fingerprints


def compare(saved, baseline, variants, readers, fingerprints):
    failures = []
    if len(fingerprints) != 1 or None in fingerprints:
        failures.append(f"the jobs ran on different packages or data: {sorted(map(str, fingerprints))}")
    metadata = baseline["metadata"]
    for field, expected in (
        ("dataset_sha256", saved["metadata"]["certified_data_artifact_sha256"]),
        ("country_model_version", saved["metadata"]["country_model_version"]),
        ("policyengine_version", saved["metadata"]["policyengine_version"]),
    ):
        if metadata[field] != expected:
            failures.append(f"{field} is {metadata[field]!r}; the saved run has {expected!r}")
    failures += differences(baseline["row"], saved["baseline"], "baseline")
    failures += long_lists([baseline, variants], "units")

    rows = {
        f"grid:{row['scenario']['label']}": row
        for row in saved["scenarios"]
        if row["scenario"]["name"] == "Rapid"
    }
    for variant in VARIANTS:
        if set(variants[variant]) - {"baseline"} != set(rows):
            failures.append(f"{variant} holds {sorted(variants[variant])}, not {sorted(rows)}")
            return failures, {}

    affected, cases = set(readers["parts"]["states"]), {}
    for name, old in rows.items():
        totals, parts, everything = (variants[v][name] for v in VARIANTS)
        failures += differences(totals, old, f"totals {name}")
        for variant, row in zip(VARIANTS, (totals, parts, everything)):
            did = set(row["diagnostics"]["related_inputs_set"])
            wrong = {
                "totals": bool(did),
                "parts": not did or not did <= PART_NAMES,
                "all": not did > set(parts["diagnostics"]["related_inputs_set"]),
            }[variant]
            if wrong:
                failures.append(f"{variant} {name} set {sorted(did)}")
        for step, (after, before) in {
            "parts": (parts, totals),
            "labor items": (everything, parts),
        }.items():
            for field in FIXED:
                gap = after[field] - before[field]
                allowed = max(ROUNDING_B, RELATIVE * abs(before[field]))
                if (step, field) == ("labor items", "employer_payroll_change_b"):
                    allowed = WASHINGTON_B
                if not abs(gap) <= allowed:
                    failures.append(f"{step} {name}: {field} moved by {gap:+.6f}")

        moved = {}
        for code, before in totals["state_deltas"].items():
            after = parts["state_deltas"][code]
            for field, value in before.items():
                gap = after[field] - value
                if abs(gap) <= max(ROUNDING_B, RELATIVE * abs(value)):
                    continue
                if field == "state_tax_change_b":
                    moved[code] = gap
                if code not in affected:
                    failures.append(
                        f"parts {name}: {code} {field} moved by {gap:+.6f}, and nothing there "
                        "reads a stored part"
                    )
        cases[name.removeprefix("grid:")] = {
            "state_tax_moved_by_parts_b": moved,
            "state_tax_moved_by_labor_items_b": {
                code: gap
                for code, before in parts["state_deltas"].items()
                if abs(
                    gap := everything["state_deltas"][code]["state_tax_change_b"]
                    - before["state_tax_change_b"]
                )
                > ROUNDING_B
            },
            "fields": {
                field: {
                    "saved": old[field],
                    "parts": parts[field] - totals[field],
                    "labor_items": everything[field] - parts[field],
                    "new": everything[field],
                }
                for field, _ in SHOWN
            },
        }
        if not all(math.isfinite(v) for f in cases[name.removeprefix("grid:")]["fields"].values() for v in f.values()):
            failures.append(f"{name} holds an amount that isn't finite")
    return failures, cases


def table(cases):
    for case, found in cases.items():
        print(f"\n{case}")
        print(f"{'':32s} {'saved run':>12s} {'parts':>12s} {'labor items':>12s} {'new':>12s}")
        for field, label in SHOWN:
            row = found["fields"][field]
            digits = 3 if field.endswith("_b") else 6
            print(
                f"{label:32s} {row['saved']:>12.{digits}f} {row['parts']:>+12.{digits}f} "
                f"{row['labor_items']:>+12.{digits}f} {row['new']:>12.{digits}f}"
            )
        for step in ("parts", "labor_items"):
            states = found[f"state_tax_moved_by_{step}_b"]
            ranked = sorted(states.items(), key=lambda item: -abs(item[1]))
            print(f"  state tax moved by {step.replace('_', ' ')}, $B:",
                  ", ".join(f"{code} {gap:+.4f}" for code, gap in ranked[:12]) or "none")


def main(argv):
    saved_path, baseline_path, *variant_paths, readers_path, out = argv
    with open(saved_path) as handle:
        saved = json.load(handle)
    with open(readers_path) as handle:
        readers = json.load(handle)
    base, fingerprints = units(baseline_path)
    variants = {}
    for variant, path in zip(VARIANTS, variant_paths, strict=True):
        variants[variant], more = units(path)
        fingerprints |= more
    failures, cases = compare(saved, base["baseline"], variants, readers, fingerprints)
    metadata = base["baseline"]["metadata"]
    with open(out, "w") as handle:
        json.dump(
            {
                "source": {
                    key: metadata.get(key)
                    for key in (
                        "country_model_version",
                        "policyengine_version",
                        "certified_data_build_id",
                        "dataset_sha256",
                        "runtime_fingerprint",
                    )
                },
                "saved_run_date": saved["metadata"]["run_date"],
                "units": "billions of dollars where a name ends in _b; changes from the 2030 baseline",
                "checks_failed": failures,
                "states_that_read_a_stored_part": readers["parts"]["states"],
                "cases": cases,
            },
            handle,
            indent=2,
        )
    table(cases)
    print()
    for message in failures[:200]:
        print("FAIL", message)
    print(f"{len(failures)} failures" if failures else "CHECK PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
