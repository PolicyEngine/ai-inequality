"""Check a health run against the published one, and its new fields against each other.

usage: python check.py PUBLISHED.json NEW.json             a whole output
       python check.py PUBLISHED.json --checkpoint C.jsonl the units a checkpoint holds so far

1. Every field the published file holds is in the new one with the same value: numbers to 1e-6
   relative, or 1e-9 in the field's own unit ($1 for a field in billions) for amounts so small that
   floating-point rounding is all they hold; everything else exactly. Metadata that names the run
   rather than its results (the date, the commit, the link) is left out.
2. The new fields add up: with health = without it less health spending, federal + state = total,
   states = nation, and TANF once in each state's line. In the baseline, the premium tax credit is
   less than the federal part that holds it. A scenario's changes in the two can have opposite signs,
   so no rule here ties them: the report prints both for each unit, for a reader to look at.
3. Nothing in the file is a long list, so it holds national and state totals and no survey records.
"""
import json
import math
import sys

RELATIVE, ABSOLUTE = 1e-6, 1e-9
#: $1,000 in billions, for sums over 51 states or more.
ADDS_UP = 1e-6
SAME_METADATA = (
    "year",
    "budget_lab_version",
    "shock_revision",
    "capital_income_vars",
    "labor_income_vars",
    "country_model_package",
    "country_model_version",
    "policyengine_version",
    "dataset_name",
    "dataset_uri",
    "certified_data_build_id",
    "certified_data_artifact_sha256",
    "net_income_excluded_benefits",
    "legacy_input_renames",
    "tanf_counted_once",
    "runtime_fingerprint",
    "branch_arrays",
)
NATIONAL = (
    "health_spending_change_b",
    "federal_health_spending_change_b",
    "state_health_spending_change_b",
    "premium_tax_credit_change_b",
)
LEVELS = ("health_spending_b", "federal_health_spending_b", "state_health_spending_b", "premium_tax_credit_b")
LONGEST_LIST = 60


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class Check:
    def __init__(self):
        self.failures, self.compared, self.worst = [], 0, (0.0, "nothing")
        self.credits = []

    def fail(self, message):
        self.failures.append(message)

    def same(self, new, old, path):
        """Everything in ``old`` is in ``new`` with its value. ``new`` may hold more keys."""
        if isinstance(old, dict) and isinstance(new, dict):
            for key, value in old.items():
                if key in new:
                    self.same(new[key], value, f"{path}.{key}")
                else:
                    self.fail(f"{path}.{key} is missing")
        elif isinstance(old, list) and isinstance(new, list):
            if len(old) != len(new):
                self.fail(f"{path} has {len(new)} entries, not {len(old)}")
            for i, (a, b) in enumerate(zip(new, old)):
                self.same(a, b, f"{path}[{i}]")
        elif number(old) and number(new):
            self.compared += 1
            gap = abs(new - old)
            if gap > ABSOLUTE:
                self.worst = max(self.worst, (gap / abs(old) if old else math.inf, path))
            if not gap <= max(RELATIVE * abs(old), ABSOLUTE):
                self.fail(f"{path}: {new!r}, published {old!r}")
        else:
            self.compared += 1
            if new != old or type(new) is not type(old):
                self.fail(f"{path}: {new!r}, published {old!r}")

    def adds_up(self, what, left, right):
        if not abs(left - right) <= ADDS_UP:
            self.fail(f"{what}: {left} against {right}")

    def health(self, row, path):
        try:
            change, federal, state, credit = (row[name] for name in NATIONAL)
            states = row["state_deltas"]
            self.credits.append(
                f"{path}: health {change:+.3f}, federal {federal:+.3f}, premium tax credit "
                f"{credit:+.3f}, the rest of federal {federal - credit:+.3f}"
            )
            self.adds_up(
                f"{path} total with health",
                row["total_rev_change_with_health_b"],
                row["total_rev_change_b"] - change,
            )
            self.adds_up(f"{path} federal + state", federal + state, change)
            for name in (*NATIONAL, "tanf_change_b"):
                self.adds_up(f"{path} states' {name}", sum(s[name] for s in states.values()), row[name])
            for code, s in states.items():
                self.adds_up(
                    f"{path} {code} net with health and TANF",
                    s["state_net_change_with_health_and_tanf_b"],
                    s["state_net_change_b"] - s["tanf_change_b"] - s["state_health_spending_change_b"],
                )
        except KeyError as error:
            self.fail(f"{path} has no {error}")
            return
        if not all(math.isfinite(v) for v in (change, federal, state, credit)):
            self.fail(f"{path} health spending isn't finite")

    def levels(self, context):
        try:
            total, federal, state, credit = (context[name] for name in LEVELS)
        except KeyError as error:
            self.fail(f"the baseline context has no {error}")
            return
        self.adds_up("baseline federal + state", federal + state, total)
        if not (state > 0 and federal > credit > 0):
            self.fail(f"baseline health levels {[context[name] for name in LEVELS]}")

    def short(self, value, path):
        if isinstance(value, dict):
            if len(value) > 1000:
                self.fail(f"{path} holds {len(value)} keys")
            for key, item in value.items():
                self.short(item, f"{path}.{key}")
        elif isinstance(value, list):
            if len(value) > LONGEST_LIST:
                self.fail(f"{path} holds a list of {len(value)}")
            for item in value:
                self.short(item, path)

    def report(self):
        print(f"compared {self.compared} published values; largest relative gap over {ABSOLUTE} "
              f"is {self.worst[0]:.2e} at {self.worst[1]}")
        if self.credits:
            print("changes in $ billions, not checked against each other:")
        for line in self.credits:
            print("  ", line)
        for message in self.failures[:200]:
            print("FAIL", message)
        print(f"{len(self.failures)} failures" if self.failures else "CHECK PASS")
        return 1 if self.failures else 0


def published_units(doc):
    """Each published row under the prefix the runner gives its unit's checkpoint key."""
    units = {f"grid:{row['scenario']['label']}": row for row in doc["scenarios"]}
    tests = doc["sensitivities"]
    for row in tests["realization"]:
        units[f"realization:{row['scenario']['realization_rate']}"] = row
    for row in tests["capital_scope_excluding_retirement"]:
        units[f"capital_scope:{row['scenario']['name']}"] = row
    return units


def check_output(old, new):
    check = Check()
    for part in ("year", "baseline", "scenarios", "sensitivities"):
        check.same(new[part], old[part], part)
    for field in SAME_METADATA:
        if field in old["metadata"]:
            check.same(new["metadata"].get(field), old["metadata"][field], f"metadata.{field}")
    removed = new["metadata"]["tanf_counted_once"]["programs_removed"]
    listed = new["metadata"]["health_programs"]["tanf_programs_in_state_benefits"]
    if removed != ["ma_tafdc"] or listed:
        check.fail(f"TANF: took {removed} out of state benefits, which still list {listed}")
    check.levels(new["baseline"]["context"])
    for name, row in published_units(new).items():
        check.health(row, name)
    check.short(new, "output")
    return check


def check_checkpoint(old, lines):
    check, units, found = Check(), published_units(old), 0
    for line in lines:
        record = json.loads(line)
        name, payload = record["key"].rsplit("@", 1)[0], record["payload"]
        found += 1
        check.short(payload, name)
        if name == "baseline":
            check.same(payload["row"], old["baseline"], "baseline")
            check.levels(payload["row"]["context"])
            states = payload["medicaid_denominator_by_state"]
            if len(states) != 51 or not all(value > 0 for value in states.values()):
                check.fail(f"the baseline's Medicaid denominators cover {len(states)} states")
        else:
            check.same(payload, units[name], name)
            check.health(payload, name)
    if not found:
        check.fail("the checkpoint holds no unit")
    return check


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        published = json.load(f)
    if sys.argv[2] == "--checkpoint":
        with open(sys.argv[3]) as f:
            result = check_checkpoint(published, [line for line in f if line.strip()])
    else:
        with open(sys.argv[2]) as f:
            result = check_output(published, json.load(f))
    sys.exit(result.report())
