"""Scale rental income and long-term gains so their weighted national net totals hit given amounts ($B).

usage: SOURCE.h5 OUT.h5 COLUMN=TARGET [COLUMN=TARGET ...]

A sensitivity test, not a corrected file: the weights and every other amount stay put.
"""
import json
import shutil
import sys

import pandas as pd


def main(source, out, *pairs):
    shutil.copyfile(source, out)
    with pd.HDFStore(out, "a") as st:
        household, person = st["/household"], st["/person"]
        weight = person["person_household_id"].map(household.set_index("household_id")["household_weight"]).astype(float)
        if weight.isna().any():
            raise SystemExit("a person has no household weight")
        new, notes = person.copy(), {}
        for column, target in (p.split("=") for p in pairs):
            total = float((person[column].astype(float) * weight).sum() / 1e9)
            factor = float(target) / total
            if not 0 < factor < 1:
                raise SystemExit(f"{column}: factor {factor} from {total}")
            new[column] = (person[column].astype(float) * factor).astype(person[column].dtype)
            after = float((new[column].astype(float) * weight).sum() / 1e9)
            if abs(after - float(target)) > 0.01:
                raise SystemExit(f"{column} is {after}, not {target}")
            notes[column] = {"before_b": total, "factor": factor, "after_b": after}
        others = [c for c in person if c not in notes]
        pd.testing.assert_frame_equal(person[others], new[others])
        st.put("/person", new, format="table")
    with pd.HDFStore(out, "r") as st:
        pd.testing.assert_frame_equal(st["/person"], new)
    with open(f"{out}.json", "w") as f:
        json.dump({"scaled": notes}, f, indent=2)
    print(json.dumps(notes, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
