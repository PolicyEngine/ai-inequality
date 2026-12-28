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
        names = [data.stored_name(columns, variable) for variable in data.SELF_EMPLOYMENT]
        if None in names:
            raise ValueError(f"{path}: self-employment income is missing")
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
    part = Path(f"{output}.part")
    part.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(source, part)
        with pd.HDFStore(part, "r+") as store:
            table = store.get_storer("/person").table
            for name, values in amounts.items():
                scaled = (values.astype(float) * factor).astype(values.dtype)
                for start in range(0, len(scaled), CHUNK):
                    piece = scaled[start:start + CHUNK]
                    table.modify_column(start, start + len(piece), colname=name, column=piece)
        if not isclose(_total(*_read(part)), target, rel_tol=1e-6):
            raise ValueError("the copy's self-employment income isn't the target")
        os.replace(part, output)
    finally:
        part.unlink(missing_ok=True)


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
