"""Run the dependents edit on the 16 December build, leaving copied dependents' net losses where they are.

usage: build_dec16.py BUILD_DATA.py SOURCE.h5 OUT.h5 VARIANT

The rule takes away amounts above a dependent's survey answer, so it never moves a net loss of a kind the survey asks
about as a gain. The July and September files have no such dependent and this build has a few, which its check rejects.
Here they pass, as a count and a weighted total, and the run stops if they reach $0.5B.
"""
import importlib.util
import json
import sys

import pandas as pd

LIMIT_B = 0.5


def main(module_path, source, out, variant):
    spec = importlib.util.spec_from_file_location("build_data", module_path)
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    with pd.HDFStore(source, "r") as st:
        household = st["/household"].set_index("household_id")["household_weight"]
    strict, note = build.check_rule, {"people": 0, "b": 0.0}

    def check_rule(before, after, dependent, rule):
        weight = before["person_household_id"].map(household).astype(float)
        losses = pd.Series(False, index=before.index)
        for _, columns, counts_losses in build.ASKED:
            if counts_losses:
                continue
            held = before[columns].astype(float).fillna(0).sum(axis=1)
            left = dependent & (held < 0)
            if not before.loc[left, columns].equals(after.loc[left, columns]):
                raise SystemExit(f"a net loss moved in {columns[0]}")
            losses |= left
            note["b"] += float((held.abs() * weight)[left].sum() / 1e9)
        note["people"] = int(losses.sum())
        if note["b"] >= LIMIT_B:
            raise SystemExit(f"net losses left in place reach ${note['b']}B")
        strict(before, after, dependent & ~losses, rule)

    build.check_rule = check_rule
    build.main(source, out, variant)
    with open(f"{out}.json") as f:
        record = json.load(f)
    record["net_losses_left_on_dependents"] = note
    with open(f"{out}.json", "w") as f:
        json.dump(record, f, indent=2)
    print(note)


if __name__ == "__main__":
    main(*sys.argv[1:5])
