"""Check state changes against each unit's own baseline.

    python -m analysis.large_gains_check OUT/large_gains_check.json UNIT.json ...
"""

import argparse

from . import compute_shift_sweep as sweep
from . import conclusion_rules, join_units, shift_drivers, upload
from . import esi_sensitivity as esi
from .fiscal import net_fiscal_impact
from .run_unit import _guard
from .shift_sampling import KEYS, RECORD
from .state_payroll_by_state import OWN_PAYROLL

KINDS = ("as_run", "states")
FIELDS = {
    "shift_pct": upload.NUMBER,
    "multipliers": dict.fromkeys(KEYS.values(), dict.fromkeys(KINDS, upload.By(upload.STATES, upload.NUMBER))),
    "metadata": {
        "year": upload.NUMBER, "dataset_end_year": upload.NUMBER, **RECORD,
        "run_dates": dict.fromkeys(KEYS.values(), dict.fromkeys(KINDS, upload.DATE)),
    },
}


def state_changes(unit):
    before, after = sorted(unit["levels"], key=lambda level: level["shift_pct"])
    row = {
        "shift_pct": 10,
        "state_deltas": sweep._state_delta_rows(after["states"], before["states"]),
        **sweep._fiscal_row(net_fiscal_impact(after["components"], before["components"])),
    }
    payroll = join_units.payroll_file({"unit": unit})
    changes = payroll["scenarios"][1]["states"]
    own = {code: {key: state[key + "_change_b"] for key in OWN_PAYROLL}
           for code, state in changes.items()}
    return conclusion_rules._state_nets(row, payroll), own


def combine(inputs):
    units = {}
    base = None
    for path, unit in inputs:
        alternative = isinstance(unit, dict) and "alternative" in unit
        shift_drivers.validate(path, unit, alternative, gains_check=True)
        with _guard(path, "all", "parameter_overrides"):
            overrides = esi.overrides_of(unit)
            if overrides.keys() - {esi.PARAMETER}:
                raise ValueError("unexpected override")
            multiplier = KEYS[overrides.get(esi.PARAMETER, esi.DEFAULT_MULTIPLIER)]
        kind = "states" if alternative else "as_run"
        if (multiplier, kind) in units:
            raise ValueError(f"{path}: repeated unit and multiplier")
        with _guard(path, "all", "matching constants and metadata"):
            record = shift_drivers.comparable(unit)
            bundle = record["metadata"].setdefault("policyengine_bundle", {})
            bundle.pop("parameter_overrides", None)
            base = base or record
            differences = join_units._differences(base, record)
        if differences:
            raise ValueError(f"{path}: differs in {', '.join(differences[:5])}")
        units[multiplier, kind] = path, unit
    results, dates, payroll = {}, {}, {}
    for multiplier in KEYS.values():
        results[multiplier], dates[multiplier] = {}, {}
        for kind in KINDS:
            if (multiplier, kind) not in units:
                raise ValueError(f"missing unit: {kind} at {multiplier}")
            path, unit = units[multiplier, kind]
            with _guard(path, "all", "state net and payroll changes"):
                results[multiplier][kind], own = state_changes(unit)
            # In $ billion. Jobs may run on processors that round differently.
            if any(abs(value - own[code][key]) > 1e-6
                   for code, state in payroll.get(kind, {}).items() for key, value in state.items()):
                raise ValueError(f"{path}: payroll_states changes differ between multipliers")
            payroll[kind] = own
            dates[multiplier][kind] = unit["metadata"]["run_date"]
    result = {
        "shift_pct": 10,
        "multipliers": results,
        "metadata": {
            "year": base["year"], "dataset_end_year": base["dataset_end_year"],
            **{key: base["metadata"][key] for key in RECORD},
            "run_dates": dates,
        },
    }
    missing = upload.missing(result, FIELDS, "large_gains_check")
    if missing:
        raise ValueError(missing[0])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output")
    parser.add_argument("units", nargs="+")
    args = parser.parse_args(argv)
    try:
        result = combine((path, shift_drivers.read(path)) for path in args.units)
        upload.write(result, args.output, FIELDS)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
