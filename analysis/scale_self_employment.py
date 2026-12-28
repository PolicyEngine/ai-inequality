"""Copy a data file with its self-employment income scaled to the IRS total.

    python -m analysis.scale_self_employment --dataset FILE.h5
        --targets calibration_diagnostics.json --output COPY.h5

Run both studies on the copy and give their results to ``conclusion_rules
--self-employment``: a conclusion that changes depends on that income. The copy is
a test of size. It isn't a corrected data file.

Every person's income from self-employment, losses included, is multiplied by one
factor, so that the two types add up to the calibration's target for the file's
year. The copy keeps last year's self-employment income, the partners' and every
other column. The same file gives the same copy, byte for byte, on any machine.
"""

import argparse
import json
import os
import shutil
import tempfile
from math import fsum, isclose
from pathlib import Path

import numpy as np
import pandas as pd

from . import accept_data_file as data
from .state_groups import TIME_PERIOD

YEAR = 2024
CHUNK = 50_000


def _read(path):
    """The stored columns of self-employment income and each person's weight."""
    with pd.HDFStore(path, "r") as store:
        if [int(year) for year in store[TIME_PERIOD]] != [YEAR]:
            raise ValueError(f"{path}: the file's year isn't {YEAR}")
        columns = store.select("/person", start=0, stop=1).columns
        # The engine reads either name. With both, one could undo a change to the other.
        stored = [name for name in columns if name == "total_self_employment_income" or name in (
            variable + end for variable in data.SELF_EMPLOYMENT for end in ("", *data.STORED_SUFFIXES))]
        names = [data.stored_name(columns, variable) for variable in data.SELF_EMPLOYMENT]
        if len(stored) != 2 or set(stored) != set(names) or any(n.endswith("_response") for n in names):
            raise ValueError(f"{path}: needs one column for each type of self-employment income")
        if not set(names) <= set(store.get_storer("/person").table.colnames):
            raise ValueError(f"{path}: self-employment income isn't stored in columns of its own")
        household = data._read_table(store, "/household", {"household_id", "household_weight"})
        person = data._read_table(store, "/person", {"person_household_id", *names})
    weights = household.set_index("household_id")["household_weight"]
    weight = person["person_household_id"].map(weights).to_numpy(dtype=float)
    return {name: person[name].to_numpy() for name in names}, weight


def _total(amounts, weight):
    # Exact, so that the order and the processor don't matter.
    total = fsum(value for column in amounts.values() for value in column.astype(float) * weight)
    if not np.isfinite(total) or total <= 0:
        raise ValueError("self-employment income has no positive total")
    return total


def scale(source, targets, output):
    """Write the copy at ``output``, which must not exist yet."""
    if os.path.lexists(output):
        raise ValueError(f"{output} exists")
    target = data.find_target(targets, "self-employment income").get("target")
    if not target or not target > 0:
        raise ValueError("the calibration has no target for self-employment income")
    amounts, weight = _read(source)
    factor = target / _total(amounts, weight)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        part = Path(folder) / output.name
        shutil.copyfile(source, part)
        with pd.HDFStore(part, "r+") as store:
            table = store.get_storer("/person").table
            for name in amounts:
                # PyTables would build the index again, with the time in it.
                if table.colinstances[name].is_indexed:
                    table.colinstances[name].remove_index()
            for name, values in amounts.items():
                scaled = (values.astype(float) * factor).astype(values.dtype)
                for start in range(0, len(scaled), CHUNK):
                    piece = scaled[start:start + CHUNK]
                    table.modify_column(start, start + len(piece), colname=name, column=piece)
        if not isclose(_total(*_read(part)), target, rel_tol=1e-6):
            raise ValueError("the copy's self-employment income isn't the target")
        os.replace(part, output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--targets", required=True, help="the release's calibration_diagnostics.json")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        scale(args.dataset, json.loads(Path(args.targets).read_text()), args.output)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
