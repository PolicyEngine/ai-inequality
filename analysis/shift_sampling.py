"""Pair the 10% shift's national and state intervals at two Medicaid multipliers.

    python -m analysis.shift_sampling OUT/shift_sampling.json DEFAULT.json FULL.json
"""

import argparse
import json

from . import esi_sensitivity as esi, upload
from .run_record import DIRTY

KEYS = {esi.DEFAULT_MULTIPLIER: "0.22", 1.0: "1.00"}
RECORD = {
    name: upload.RUN[name]
    for name in (
        "dataset_sha256", "policyengine_version", "policyengine_us_version",
        "policyengine_core_version", "code_commit",
    )
}
SAMPLING = {name: upload.INTERVAL[name] for name in ("draws", "seed", "clusters", "covers")}
LINE = {"change_b": upload.NUMBER, "interval_95_b": upload.RANGE}
#: What each input must hold.
INPUT = {
    "year": upload.NUMBER,
    "metadata": {**RECORD, "run_date": upload.DATE},
    "intervals": upload.INTERVALS["intervals"],
}
FIELDS = {
    "shift_pct": upload.NUMBER,
    "metadata": {
        "year": upload.NUMBER, **RECORD, **SAMPLING,
        "run_dates": dict.fromkeys(KEYS.values(), upload.DATE),
    },
    "multipliers": dict.fromkeys(
        KEYS.values(), {"nation": LINE, "states": upload.By(upload.STATES, LINE)}
    ),
}


def _line(row, field):
    return {"change_b": row[field], "interval_95_b": row["interval_95_b"]}


def combine(inputs, committed=True):
    """The output from ``(path, contents)`` pairs, which it checks before it uses any.

    ``committed=False`` lets code with uncommitted changes pass, for a test.
    """
    if len(inputs) != 2:
        raise ValueError("expected two interval files")
    for path, data in inputs:
        upload.check(data, upload.INTERVALS, str(path))

    runs, dates = {}, {}
    for path, data in inputs:
        problems = upload.missing(data, INPUT, str(path))
        if problems:
            raise ValueError("; ".join(problems[:5]))
        meta, intervals = data["metadata"], data["intervals"]
        if len(intervals) != 1 or intervals[0]["shift_pct"] != 10:
            raise ValueError(f"{path}: expected one interval at shift_pct 10")
        interval = intervals[0]
        if committed and meta["code_commit"].endswith(DIRTY):
            raise ValueError(f"{path}: code_commit has uncommitted changes")

        overrides = esi.overrides_of(data)
        if overrides.keys() - {esi.PARAMETER}:
            raise ValueError(f"{path}: unexpected parameter_overrides")
        key = KEYS.get(overrides.get(esi.PARAMETER, esi.DEFAULT_MULTIPLIER))
        if key is None or key in runs:
            raise ValueError(f"{path}: invalid or duplicate Medicaid multiplier")

        record = {
            "year": data["year"],
            **{name: meta[name] for name in RECORD},
            **{name: interval[name] for name in SAMPLING},
        }
        states = interval["states_with_payroll"]
        if not runs:
            shared = record
        for name in shared:
            if record[name] != shared[name]:
                raise ValueError(f"{path}: different {name}")

        dates[key] = meta["run_date"]
        runs[key] = {
            "nation": _line(interval["revenue"], "total_rev_change_b"),
            "states": {
                code: _line(states[code], "state_net_change_with_payroll_b")
                for code in sorted(states)
            },
        }
    return {
        "shift_pct": 10,
        "metadata": {**shared, "run_dates": dict(sorted(dates.items()))},
        "multipliers": dict(sorted(runs.items())),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output")
    parser.add_argument("inputs", nargs=2)
    args = parser.parse_args(argv)
    inputs = []
    for path in args.inputs:
        with open(path) as source:
            try:
                inputs.append((path, json.load(source)))
            except ValueError:
                raise ValueError(f"{path}: invalid JSON") from None
    upload.write(combine(inputs), args.output, FIELDS)


if __name__ == "__main__":
    main()
