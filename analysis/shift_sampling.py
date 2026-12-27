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


def _line(row, field, path):
    row = row or {}
    limits = row.get("interval_95_b") or []
    if row.get(field) is None:
        raise ValueError(f"{path}: missing {field}")
    if len(limits) != 2 or None in limits:
        raise ValueError(f"{path}: incomplete interval_95_b")
    return {"change_b": row[field], "interval_95_b": limits}


def combine(inputs, committed=True):
    """Check both named files before using their records or reporting differences."""
    if len(inputs) != 2:
        raise ValueError("expected two interval files")
    for path, data in inputs:
        upload.check(data, upload.INTERVALS, str(path))

    runs, dates = {}, {}
    for path, data in inputs:
        data = data or {}
        meta = data.get("metadata") or {}
        intervals = data.get("intervals") or []
        if len(intervals) != 1 or (intervals[0] or {}).get("shift_pct") != 10:
            raise ValueError(f"{path}: expected one interval at shift_pct 10")
        interval = intervals[0]
        year = data.get("year")
        if year is None or meta.get("year", year) != year:
            raise ValueError(f"{path}: missing or inconsistent year")
        for source, fields in ((meta, (*RECORD, "run_date")), (interval, SAMPLING)):
            for name in fields:
                if source.get(name) is None:
                    raise ValueError(f"{path}: missing {name}")
        version = meta["policyengine_us_version"]
        if meta.get("country_model_version", version) != version:
            raise ValueError(f"{path}: inconsistent country_model_version")
        if committed and meta["code_commit"].endswith(DIRTY):
            raise ValueError(f"{path}: code_commit has uncommitted changes")

        overrides = esi.overrides_of(data)
        if overrides.keys() - {esi.PARAMETER}:
            raise ValueError(f"{path}: unexpected parameter_overrides")
        key = KEYS.get(overrides.get(esi.PARAMETER, esi.DEFAULT_MULTIPLIER))
        if key is None or key in runs:
            raise ValueError(f"{path}: invalid or duplicate Medicaid multiplier")

        record = {
            "year": year,
            **{name: meta[name] for name in RECORD},
            **{name: interval[name] for name in SAMPLING},
        }
        states = interval.get("states_with_payroll")
        if not states or (
            "states" in interval and states.keys() != (interval["states"] or {}).keys()
        ):
            raise ValueError(f"{path}: missing or inconsistent states_with_payroll")
        if not runs:
            shared = record
            codes = states.keys()
        else:
            for name in shared:
                if record[name] != shared[name]:
                    raise ValueError(f"{path}: different {name}")
            if codes != states.keys():
                raise ValueError(f"{path}: different states_with_payroll")

        dates[key] = meta["run_date"]
        runs[key] = {
            "nation": _line(interval.get("revenue"), "total_rev_change_b", f"{path}: revenue"),
            "states": {
                code: _line(row, "state_net_change_with_payroll_b", f"{path}: {code}")
                for code, row in states.items()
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
