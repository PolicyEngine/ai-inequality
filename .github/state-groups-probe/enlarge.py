"""Copy a data file's households N times under new ids. usage: enlarge.py DATA.h5 N OUT.h5

Gives a file of about the size the next one may have, to time and to measure memory only. Weights are
divided by N, so totals stay the country's. The result stays on the runner.
"""
import sys

import pandas as pd

from analysis import state_groups

source, copies, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
with pd.HDFStore(source, mode="r") as store:
    tables = {"person": store["person"], **{unit: store[unit] for unit in state_groups.UNITS}}
    period = store[state_groups.TIME_PERIOD]

#: Every column that holds a unit's id, with the unit whose ids it holds.
holds = {("person", "person_id"): "person"}
for unit in state_groups.UNITS:
    holds[unit, f"{unit}_id"] = holds["person", f"person_{unit}_id"] = unit
if state_groups.CLAIMANT in tables["person"]:
    holds["person", state_groups.CLAIMANT] = "tax_unit"
step = {unit: int(table[f"{unit}_id"].max()) + 1 for unit, table in tables.items()}

with pd.HDFStore(out, mode="w") as store:
    for name, table in tables.items():
        parts = []
        for copy in range(copies):
            part = table.copy()
            for (where, column), unit in holds.items():
                if where == name:
                    ids = part[column]
                    # A claimant of zero or less names nobody.
                    part[column] = ids.where(ids <= 0, ids + copy * step[unit]) if column == state_groups.CLAIMANT else ids + copy * step[unit]
            for column in part.columns:
                if column.endswith("_weight"):
                    part[column] = part[column] / copies
            parts.append(part)
        whole = pd.concat(parts, ignore_index=True)
        del parts
        store.put(name, whole, format="table", data_columns=True, index=False, track_times=False)
        print(name, len(table), "to", len(whole), flush=True)
        del whole
    store.put(state_groups.TIME_PERIOD, period, format="table", track_times=False)
