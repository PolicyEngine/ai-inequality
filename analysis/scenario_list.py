"""Read grouped 2030 scenarios without loading the engine."""

import json
import math
import re
from dataclasses import fields

from .ai_scenarios import AIScenario, CAPITAL_INCOME_VARS


class _Object(list):
    """Keep JSON object pairs distinct from arrays until we check field names."""


def _fields(pairs, path, allowed, required):
    if not isinstance(pairs, _Object):
        raise ValueError(f"{path}: expected an object")
    result = {}
    for field, value in pairs:
        if field not in allowed:
            raise ValueError(f"{path}: unknown field")
        if field in result:
            raise ValueError(f"{path}.{field}: repeated field")
        result[field] = value
    for field in required:
        if field not in result:
            raise ValueError(f"{path}.{field}: missing field")
    return result


def _label(value):
    return (isinstance(value, str) and value == value.strip()
            and re.fullmatch(r"[\w ./:%-]{1,80}", value)
            and not re.search(r"\d{5}", value))


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _scenario(pairs, path):
    data = _fields(pairs, path, {f.name for f in fields(AIScenario)},
                   ("name", "annual_gdp_growth", "target_labor_share"))
    for field, value in data.items():
        if field == "name":
            valid = _label(value)
        elif field == "inequality":
            valid = isinstance(value, str)
        elif field == "hold_shares_fixed":
            valid = isinstance(value, bool)
        elif field == "horizon_years":
            valid = type(value) is int and value >= 1
        elif field == "explicit_lambda" and value is None:
            continue
        else:
            valid = _finite(value)
        if not valid:
            raise ValueError(f"{path}.{field}: invalid type or value")

    # Keep integer bases from producing unbounded integer powers.
    data["annual_gdp_growth"] = float(data["annual_gdp_growth"])
    try:
        scenario = AIScenario(**data)
    except ValueError as error:
        field = str(error).split()[0]
        if field not in ("explicit_lambda", "realization_rate", "target_labor_share"):
            field = "inequality"
        raise ValueError(f"{path}.{field}: invalid scenario") from None
    except ArithmeticError:
        raise ValueError(f"{path}.gdp_growth: calculation failed") from None
    for field in ("gdp_growth", "labor_growth", "effective_capital_growth", "inequality_lambda"):
        try:
            value = getattr(scenario, field)
        except ArithmeticError:
            raise ValueError(f"{path}.{field}: calculation failed") from None
        factor = field in ("labor_growth", "effective_capital_growth")
        if not _finite(value) or (factor and value <= -1):
            raise ValueError(f"{path}.{field}: invalid result")
    return scenario


def load(path):
    """Return scenario units in file order and capital variables in model order."""
    try:
        with open(path, encoding="utf-8") as source:
            entries = json.load(source, object_pairs_hook=_Object)
    except (ValueError, RecursionError):
        raise ValueError("Invalid scenarios JSON") from None
    if type(entries) is not list or not 1 <= len(entries) <= 59:
        raise ValueError("Expected a list of 1 to 59 scenarios")
    units = []
    seen = set()
    for i, pairs in enumerate(entries, 1):
        where = f"Entry {i}"
        entry = _fields(pairs, where, {"key", "scenario", "capital_income_vars"},
                        ("key", "scenario"))
        key = entry["key"]
        if (not _label(key) or key == "baseline" or key in seen
                or key.startswith(("realization:", "capital_scope:"))):
            raise ValueError(f"{where}.key: invalid, reserved or repeated")
        seen.add(key)
        scenario = _scenario(entry["scenario"], f"{where}.scenario")
        names = entry.get("capital_income_vars", list(CAPITAL_INCOME_VARS))
        if (type(names) is not list or not names
                or any(name not in CAPITAL_INCOME_VARS for name in names)
                or len(set(names)) != len(names)):
            raise ValueError(f"{where}.capital_income_vars: invalid list")
        units.append((key, scenario, tuple(v for v in CAPITAL_INCOME_VARS if v in names)))
    return units
