"""Scale the copied half's taxable SEP withdrawals so the national total hits TARGET ($B). usage: python analysis/scale_sep_withdrawals.py SOURCE.h5 OUT.h5 TARGET

A sensitivity test for PolicyEngine/microcosm#2134, not a corrected file: the weights and every other amount stay put.
"""

import json
import shutil
import sys

import pandas as pd

COLUMN = "taxable_sep_distributions"


def scale(household, person, target):
    weight = (
        person["person_household_id"]
        .map(household.set_index("household_id")["household_weight"])
        .astype(float)
    )
    if weight.isna().any():
        raise SystemExit("a person has no household weight")
    copied = person["person_support_channel"].astype(str) == "puf_tax_detail"
    amount = person[COLUMN].astype(float) * weight / 1e9
    kept, scaled = amount[~copied].sum(), amount[copied].sum()
    if not kept < target < kept + scaled:
        raise SystemExit(f"target {target} is outside {kept} to {kept + scaled}")
    factor = (target - kept) / scaled
    out = person.copy()
    out.loc[copied, COLUMN] = (
        person.loc[copied, COLUMN].astype(float) * factor
    ).astype(person[COLUMN].dtype)
    total = (out[COLUMN].astype(float) * weight).sum() / 1e9
    if abs(total - target) > 1e-3:
        raise SystemExit(f"total is {total}, not {target}")
    others = [c for c in person if c != COLUMN]
    pd.testing.assert_frame_equal(person[others], out[others])
    pd.testing.assert_series_equal(
        person.loc[~copied, COLUMN], out.loc[~copied, COLUMN]
    )
    return out, {
        "column": COLUMN,
        "survey_half_b": kept,
        "copied_half_b": scaled,
        "factor": factor,
        "total_b": total,
    }


def main(source, out, target):
    shutil.copyfile(source, out)
    with pd.HDFStore(out, "a") as st:
        person, note = scale(st["/household"], st["/person"], float(target))
        st.put("/person", person, format="table")
    with pd.HDFStore(out, "r") as st:
        pd.testing.assert_frame_equal(st["/person"], person)
    with open(f"{out}.json", "w") as f:
        json.dump({"sep": note}, f, indent=2)
    print(json.dumps(note, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:4])
