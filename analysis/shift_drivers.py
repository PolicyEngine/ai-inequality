"""Compare six alternative income shifts to the ordinary unit's baseline."""

import argparse
import json
from pathlib import Path

from . import compute_shift_sweep as sweep, esi_sensitivity as esi, join_units, upload
from .fiscal import net_fiscal_impact
from .national_constants import national_totals
from .shift_alternatives import NAMES, SPREAD
from .shift_sampling import RECORD

ROW = {**dict.fromkeys(sweep._zero_fiscal_row(), upload.NUMBER), **upload.INCOME_CHANGES}
FIELDS = {
    "shift_pct": upload.NUMBER,
    "metadata": {
        "year": upload.NUMBER, "dataset_end_year": upload.NUMBER, **RECORD,
        "run_dates": dict.fromkeys(("base", *NAMES), upload.DATE),
    },
    "base_total_rev_change_b": upload.NUMBER,
    "base": ROW,
    "alternatives": upload.By(frozenset(NAMES), ROW),
}


def read(path):
    try:
        with open(path) as source:
            return json.load(source)
    except (OSError, ValueError):
        raise ValueError(f"{path}: cannot read unit JSON") from None


def validate(path, unit, alternative=False, committed=True, *, gains_check=False):
    fields = upload.ALTERNATIVE_UNIT if alternative else upload.UNIT
    if gains_check and alternative:
        fields = upload.SPREAD_UNIT
    upload.check(unit, fields, str(path))
    required = {
        "study": upload.TEXT, "year": upload.NUMBER, "groups": fields["groups"],
        "metadata": {key: upload.RUN[key] for key in join_units.REQUIRED},
        "constants": {
            "study": upload.TEXT, "year": upload.NUMBER, "totals": upload.TOTALS,
            "metadata": {key: upload.RUN[key] for key in join_units.REQUIRED},
        },
        "levels": upload.Rows(fields["levels"].each, 2, 1),
    }
    if alternative:
        required.update(alternative=upload.NAME, **upload.INCOME_CHANGES)
    problems = upload.missing(unit, required, str(path))
    if problems:
        raise ValueError("; ".join(problems[:5]))
    if any("dataset_end_year" not in part for part in (unit, unit["constants"])):
        raise ValueError(f"{path}: missing dataset_end_year")
    if unit["study"] != "income_shift":
        raise ValueError(f"{path}: wrong study")
    if alternative and unit["alternative"] not in ((SPREAD,) if gains_check else NAMES):
        raise ValueError(f"{path}: unknown alternative")
    shifts = sorted(row["shift_pct"] for row in unit["levels"])
    if shifts != ([10] if alternative and not gains_check else [0, 10]):
        raise ValueError(f"{path}: wrong levels.shift_pct")
    overrides = esi.overrides_of(unit)
    if not gains_check and overrides and overrides != {esi.PARAMETER: esi.DEFAULT_MULTIPLIER}:
        raise ValueError(f"{path}: unexpected parameter_overrides")
    problems = join_units.unit_problems(path, unit, committed, alternative)
    if problems:
        raise ValueError("; ".join(problems[:5]))


def comparable(unit):
    shared = join_units._shared(unit)
    for key in ("description", "baseline_facts"):
        shared["metadata"].pop(key, None)
    return shared


def match(base, unit, path):
    differences = join_units._differences(comparable(base), comparable(unit))
    if differences:
        raise ValueError(f"{path}: differs from base in {', '.join(differences[:5])}")


def ordinary_levels(base):
    return tuple(row["components"] for row in sorted(base["levels"], key=lambda r: r["shift_pct"]))


def combine(inputs, committed=True):
    """Check every file before subtracting the common baseline."""
    seen = set()
    for path, unit in inputs:
        source = Path(path).resolve()
        if source in seen:
            raise ValueError(f"{path}: repeated file")
        seen.add(source)
        alternative = isinstance(unit, dict) and "alternative" in unit
        fields = upload.ALTERNATIVE_UNIT if alternative else upload.UNIT
        upload.check(unit, fields, str(path))
    units, dates = {}, {}
    for path, unit in inputs:
        alternative = isinstance(unit, dict) and "alternative" in unit
        validate(path, unit, alternative, committed)
        key = unit.get("alternative", "base")
        if key in units:
            raise ValueError(f"{path}: repeated alternative or base")
        units[key] = unit
        dates[key] = unit["metadata"]["run_date"]
    missing = {"base", *NAMES} - units.keys()
    if missing:
        raise ValueError(f"missing units: {sorted(missing)}")
    base = units["base"]
    for path, unit in inputs:
        match(base, unit, path)
    before, after = ordinary_levels(base)
    freed = 0.1 * national_totals(base["constants"]["totals"]).labor / 1e9
    ordinary = {
        **sweep._fiscal_row(net_fiscal_impact(after, before)),
        "labor_income_change_b": -freed, "capital_income_change_b": freed,
    }
    return {
        "shift_pct": 10,
        "metadata": {
            "year": base["year"], "dataset_end_year": base["dataset_end_year"],
            **{k: base["metadata"][k] for k in RECORD},
            "run_dates": dict(sorted(dates.items())),
        },
        "base_total_rev_change_b": ordinary["total_rev_change_b"],
        "base": ordinary,
        "alternatives": {
            name: {
                **sweep._fiscal_row(net_fiscal_impact(units[name]["levels"][0]["components"], before)),
                **{k: units[name][k] for k in upload.INCOME_CHANGES},
            }
            for name in NAMES
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output")
    parser.add_argument("units", nargs="+")
    args = parser.parse_args(argv)
    try:
        result = combine([(path, read(path)) for path in args.units])
        upload.write(result, args.output, FIELDS)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
