"""Which conclusions of the two US studies a rerun keeps, and which it changes.

From the repository root:

    python -m analysis.conclusion_rules --run DIR [--bridge DIR] [--published PLACE]
        [--self-employment DIR] [--json OUT.json]

DIR holds a run's result files at the paths they have in this repository. PLACE
can also be ``git:REF``. ``--bridge`` is the same run on the earlier data file,
which the rule on the spread of wages needs. ``--self-employment`` is the test run
on the copy that ``scale_self_employment`` makes, with that income scaled to the IRS
total.

The limits below were set on 24 December 2026, before the rebuilt data file
existed. Change one only before that file is opened, and write the date and the
reason beside it.

Each rule gives one of three verdicts:

* ``keep``: the results support the sentence as it stands.
* ``change``: they don't. ``otherwise`` says what to write instead.
* ``incomplete``: nothing contradicts the sentence, but a result the rule needs
  is missing. Never read it as ``keep``.

``met`` answers a narrower question: do the results at hand pass the rule's
limit? It is True, False, or None if they can't say.

General rules, for every sentence:

* Say "rises" or "falls" only if the 95% sampling interval excludes zero, where
  we compute one (``clear_direction``).
* Say "most" or "largest" only if the lead passes the limit (``leads_by``).
  Otherwise name the group.
* If a headline changes sign, find out whether the model or the data did it, and
  which type of income, before publishing. ``changed_signs`` lists them.
* If the self-employment test changes whether a conclusion holds, its sentence says
  that the result depends on that income. ``depends_on_self_employment`` lists them.
* ``compare_runs`` lists every other published figure that changes sign or rank.
  Rewrite those sentences too.

A new size replaces the old number and never blocks publication by itself.

Files a run may hold beyond the ones in this repository, all under
``analysis/outputs``:

``shift_drivers.json``, the alternatives at a 10% shift::

    {"shift_pct": 10, "base_total_rev_change_b": ...,
     "alternatives": {<each name in ALTERNATIVES>: {"total_rev_change_b": ...}}}

``shift_sampling.json``, 95% sampling intervals at a 10% shift, with each state's
own payroll taxes in its change::

    {"shift_pct": 10, "multipliers": {"0.22": {
        "nation": {"change_b": ..., "interval_95_b": [low, high]},
        "states": {"AL": {"change_b": ..., "interval_95_b": [low, high]}, ...}},
     "1.00": {...}}}

``shift_sampling`` makes it from two of ``join_units``'s interval files.

``ai_scenarios_esi_1.00.json``: Rapid at a Medicaid multiplier of 1.0, in the
shape of ``ai_scenarios.json``. Every run at another multiplier must record it as
the sweep does, in ``metadata.policyengine_bundle.parameter_overrides``.

``ai_scenarios_intervals.json``: what ``join_scenario_units --intervals-output``
writes. The rules read Rapid's poverty and revenue intervals with the forecast
shift. A whole-file run gives only poverty in ``data_sensitivity.json``.

``large_gains_check.json``: each state's change at a 10% shift, with its own
payroll taxes, once the few largest records' capital gains are spread over more
records::

    {"shift_pct": 10, "multipliers": {
        "0.22": {"states": {"AL": ..., ...}, "as_run": {"AL": ..., ...}},
        "1.00": {...}}}

``as_run`` repeats the run's own results, so that a check of another run is refused.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass, field

from .accept_data_file import over
from .ai_scenarios import TARGET_YEAR
from .compare_runs import (
    PAYROLL,
    SCENARIOS,
    SWEEP,
    Place,
    check_record,
    check_same,
    own_payroll_taxes,
    run_identity,
    sign,
)
from .constants import YEAR
from .esi_sensitivity import DEFAULT_MULTIPLIER, PARAMETER
from .upload import STATES

NEUTRAL = "Give the figures, with no direction"
KEEP, CHANGE, INCOMPLETE = "keep", "change", "incomplete"

#: Amounts in $ billion, shares in percent, poverty in percentage points.
LIMITS = {
    "cost_rates_differ_cents": 2.0,
    "tax_share_of_loss_pct": 55.0,
    "health_share_of_loss_pct": (18.0, 22.0),
    "state_change_b": 0.02,
    "california_lead_b": 0.5,
    "decile_lead_points": 0.5,
    "gini_gap": 0.002,
    "driver_lead_b": 5.0,
    "revenue_gain_kept_pct": (40.0, 60.0),
    "wage_spread_poverty_points": 0.5,
    "wage_spread_revenue_b": 20.0,
    "close_to_zero_b": 10.0,
    "capital_tax_share_of_gap_pct": 80.0,
}

#: The Medicaid multiplier: 0.22 is the model's value.
MULTIPLIERS = ("0.22", "1.00")
#: The six alternatives with runs of their own, at a 10% shift. The run at a
#: multiplier of 1.0 makes the seventh.
ALTERNATIVES = (
    "job_losses_one_in_ten",
    "losses_among_high_earners",
    "half_of_new_gains_unrealized",
    "wider_capital_base",
    "employer_savings_to_capital",
    "employer_savings_to_wages",
)
MULTIPLIER_ALTERNATIVE = "medicaid_multiplier_1.00"
#: The states other than Washington without a broad income tax in 2026.
NO_INCOME_TAX = ("AK", "FL", "NH", "NV", "SD", "TN", "TX", "WY")
SPREADS = ("compressive", "proportional", "expansive")

MULTIPLIER_RUNS = (
    "analysis/outputs/esi_sensitivity/sweep_full_esi_1.00.json",
    "analysis/outputs/esi_sensitivity/sweep_10pct_esi_1.00.json",
)
DRIVERS = "analysis/outputs/shift_drivers.json"
SAMPLING = "analysis/outputs/shift_sampling.json"
SCENARIOS_MULTIPLIER = "analysis/outputs/ai_scenarios_esi_1.00.json"
SCENARIO_INTERVALS = "analysis/outputs/ai_scenarios_intervals.json"
SCENARIO_SAMPLING = "analysis/outputs/data_sensitivity.json"
LARGE_GAINS = "analysis/outputs/large_gains_check.json"
LARGE_GAINS_NOTE = (
    "A conclusion about one state needs a separate check with the largest capital gains "
    "spread over more records before it is kept."
)


@dataclass
class Result:
    key: str
    study: str
    conclusion: str
    keep_if: str
    otherwise: str
    met: bool | None
    verdict: str
    #: The number whose sign the conclusion rests on, if it rests on one.
    headline: float | None = None
    numbers: dict = field(default_factory=dict)
    missing: list = field(default_factory=list)
    note: str = ""


# ---------------------------------------------------------------- general rules


def every(tests):
    """Three-way ``all``: False if any test fails, None if any can't be run."""
    tests = list(tests)
    if any(test is False for test in tests):
        return False
    return None if any(test is None for test in tests) else True


def clear_direction(interval):
    """"rises", "falls", or None if the interval holds zero. Refuses no interval."""
    low, high = interval
    if not (math.isfinite(low) and math.isfinite(high) and low <= high):
        raise ValueError(f"not an interval: {interval}")
    if over(low):
        return "rises"
    return "falls" if over(0, high) else None


def leads_by(values, name):
    """How far ``name``'s value is above the largest of the others."""
    return values[name] - max(v for other, v in values.items() if other != name)


def _verdict(met, missing):
    if met is False:
        return CHANGE
    return INCOMPLETE if met is None or missing else KEEP


def _result(key, study, conclusion, keep_if, otherwise, met, *, missing=(), **more):
    missing = list(missing)
    return Result(
        key, study, conclusion, keep_if, otherwise, met, _verdict(met, missing),
        missing=missing, **more,
    )


def _check_multiplier(document, expected, what):
    """A run changes no parameter but the multiplier, and records the one it used."""
    bundle = document["metadata"].get("policyengine_bundle") or {}
    used = {PARAMETER: DEFAULT_MULTIPLIER} | (bundle.get("parameter_overrides") or {})
    if used != {PARAMETER: float(expected)}:
        raise ValueError(f"{what} should be at a multiplier of {expected}, and used {used}")


def _check_year(document, path):
    expected = YEAR if path == SWEEP or path in MULTIPLIER_RUNS else TARGET_YEAR
    for record in (document, document["metadata"]):
        if "year" in record and record["year"] != expected:
            raise ValueError(f"{path}: year {record['year']}, expected {expected}")


def _read_multiplier(place, path, run):
    """The same run at a Medicaid multiplier of 1.0, or None if it isn't there."""
    found = place.read_optional(path)
    if found is not None:
        _check_year(found, path)
        _check_multiplier(found, MULTIPLIERS[1], path)
        if run_identity(found, path) != run_identity(run):
            raise ValueError(f"{path} has another engine or data file: not one run")
    return found


def _check_ten(document, what):
    if document["shift_pct"] != 10:
        raise ValueError(f"{what} must be at a 10% shift")


# ----------------------------------------------------------------- income shift


def _state_nets(row, payroll):
    own = own_payroll_taxes(payroll, row)
    return {
        code: state["state_net_change_b"] + own[code]
        for code, state in row.get("state_deltas", {}).items() if code in own
    }


def shift_numbers(place):
    """The numbers the income-shift rules read, from one run's files."""
    sweep = place.read(SWEEP)
    _check_year(sweep, SWEEP)
    run_identity(sweep, SWEEP)
    _check_multiplier(sweep, MULTIPLIERS[0], SWEEP)
    rows = {row["shift_pct"]: row for row in sweep["scenarios"]}
    facts = sweep["metadata"]["baseline_facts"]
    ten = rows[10]
    numbers = {
        "total_b": {p: row["total_rev_change_b"] for p, row in rows.items()},
        "labor_b": 1000 * facts["positive_labor_income_t"],
        "taxes_b": ten["household_tax_change_b"] + ten["employer_payroll_change_b"],
        "health_b": ten["health_change_b"],
        "gini_rise": {
            p: {
                name: row[f"{name}_gini"] - rows[0][f"{name}_gini"]
                for name in ("market", "net")
            }
            for p, row in rows.items()
        },
        "deciles_pct": {},
        "states_b": {},
        "states_gains_spread_b": {},
        "intervals_b": {},
        "alternatives_b": {},
    }
    seen = set()
    for scenario in (facts.get("decile_impacts") or {}).get("scenarios", []):
        if scenario["shift_pct"] == 10:
            for row in scenario.get("deciles", []):
                decile = row.get("decile")
                if decile in seen:
                    numbers.setdefault("decile_errors", []).append(f"duplicate decile {decile}")
                seen.add(decile)
                if type(decile) is not int or decile not in range(1, 11):
                    numbers.setdefault("decile_errors", []).append(f"unexpected decile {decile}")
                elif row.get("pct_change") is not None:
                    numbers["deciles_pct"][decile] = row["pct_change"]

    raised = next(
        (r for r in (_read_multiplier(place, path, sweep) for path in MULTIPLIER_RUNS) if r), None
    )
    raised = raised and next((r for r in raised["scenarios"] if r["shift_pct"] == 10), None)
    payroll = place.read_optional(PAYROLL)
    if payroll is not None:
        check_record(PAYROLL, payroll, sweep)
        numbers["states_b"]["0.22"] = _state_nets(ten, payroll)
        if raised:
            numbers["states_b"]["1.00"] = _state_nets(raised, payroll)
    spread = place.read_optional(LARGE_GAINS)
    if spread:
        _check_ten(spread, LARGE_GAINS)
        for multiplier, found in spread["multipliers"].items():
            if multiplier not in MULTIPLIERS:
                raise ValueError(f"{LARGE_GAINS}: unexpected multiplier {multiplier}")
            as_run = found.get("as_run") or {}
            if set(as_run) != STATES:
                numbers.setdefault("spread_errors", []).append(
                    f"as_run at {multiplier}: {sorted(STATES ^ set(as_run))}"
                )
            for code, change in numbers["states_b"].get(multiplier, {}).items():
                if code not in as_run:
                    continue
                check_same(
                    as_run[code], change, f"{LARGE_GAINS}'s {code} change at {multiplier}"
                )
            numbers["states_gains_spread_b"][multiplier] = found.get("states") or {}

    if raised:
        numbers["alternatives_b"][MULTIPLIER_ALTERNATIVE] = raised["total_rev_change_b"]
    drivers = place.read_optional(DRIVERS)
    if drivers:
        _check_ten(drivers, DRIVERS)
        check_same(
            drivers["base_total_rev_change_b"], ten["total_rev_change_b"], f"{DRIVERS}'s base case"
        )
        for name, row in drivers["alternatives"].items():
            if name not in ALTERNATIVES:
                raise ValueError(f"{DRIVERS}: unexpected alternative {name}")
            numbers["alternatives_b"][name] = row["total_rev_change_b"]

    sampling = place.read_optional(SAMPLING)
    if sampling:
        _check_ten(sampling, SAMPLING)
        points = {
            "0.22": ten["total_rev_change_b"],
            "1.00": raised["total_rev_change_b"] if raised else None,
        }
        for multiplier, found in sampling["multipliers"].items():
            intervals = {}
            nation = found.get("nation") or {}
            if multiplier not in points:
                raise ValueError(f"{SAMPLING}: unexpected multiplier {multiplier}")
            if (nation.get("interval_95_b") is not None and nation.get("change_b") is not None
                    and points[multiplier] is not None):
                intervals["US"] = tuple(nation["interval_95_b"])
                check_same(
                    found["nation"]["change_b"], points[multiplier],
                    f"{SAMPLING}'s national change at {multiplier}",
                )
            nets = numbers["states_b"].get(multiplier, {})
            for code, state in (found.get("states") or {}).items():
                if code == "US":
                    raise ValueError(f"{SAMPLING}: US is not a state")
                if state.get("interval_95_b") is None or state.get("change_b") is None:
                    continue
                if code in nets:
                    check_same(
                        state["change_b"], nets[code], f"{SAMPLING}'s {code} change at {multiplier}"
                    )
                intervals[code] = tuple(state["interval_95_b"])
            numbers["intervals_b"][multiplier] = intervals
    return numbers


def classify_state(change, interval):
    """"loses", "gains" or "unclear"; None if only the interval is missing."""
    if not over(abs(change), LIMITS["state_change_b"]):
        return "unclear"
    if interval is None:
        return None
    direction = clear_direction(interval)
    if direction != ("rises" if over(change) else "falls"):
        return "unclear"
    return "gains" if over(change) else "loses"


def state_classes(numbers, multiplier):
    intervals = numbers["intervals_b"].get(multiplier, {})
    return {
        code: classify_state(change, intervals.get(code))
        for code, change in numbers["states_b"].get(multiplier, {}).items()
    }


def _states_are(numbers, multiplier, codes, wanted):
    """Whether each of ``codes`` is ``wanted``, with a missing interval as None.

    A state on the wrong side of zero fails even before it has an interval.
    """
    nets, classes = numbers["states_b"].get(multiplier, {}), state_classes(numbers, multiplier)
    sign = 1 if wanted == "gains" else -1
    for code in codes:
        if code not in nets:
            yield None
        elif not over(sign * nets[code]):
            yield False
        else:
            yield None if classes[code] is None else classes[code] == wanted


def _missing_states(numbers, multipliers):
    missing = []
    for m in multipliers:
        for name, key in (("changes", "states_b"), ("sampling intervals", "intervals_b")):
            codes = set(numbers[key].get(m, {}))
            if key == "intervals_b":
                codes.discard("US")
            if codes != STATES:
                missing.append(f"state {name} at {m}: {sorted(STATES ^ codes)}")
    return missing


def _state_result(n, multipliers, key, conclusion, keep_if, otherwise, met, **more):
    return _result(key, "shift", conclusion, keep_if, otherwise, met,
                   missing=_missing_states(n, multipliers), **more)


def _one_state(result, n, holds):
    """``result``, once the state changes with the largest gains spread out pass too.

    ``holds`` takes one table and gives True, False or, if the table can't say, None.
    """
    spread = n["states_gains_spread_b"]
    missing = list(n.get("spread_errors", []))
    for m in MULTIPLIERS:
        if m in spread and set(spread[m]) != STATES:
            missing.append(f"gains spread at {m}: {sorted(STATES ^ set(spread[m]))}")
    result.note = LARGE_GAINS_NOTE
    result.missing.extend(missing)
    if not all(m in spread for m in MULTIPLIERS):
        result.missing.append("check with the largest gains spread out")
    failed = any(
        holds({code: v for code, v in states.items() if code in STATES}) is False
        for states in spread.values()
    )
    result.verdict = CHANGE if failed else _verdict(result.met, result.missing)
    return result


def governments_lose(n):
    base, alternatives = n["total_b"][10], n["alternatives_b"]
    intervals = {m: n["intervals_b"].get(m, {}).get("US") for m in MULTIPLIERS}
    absent = [name for name in (*ALTERNATIVES, MULTIPLIER_ALTERNATIVE) if name not in alternatives]
    above = sorted(name for name, total in alternatives.items() if over(total))
    missing = [f"national sampling interval at {m}" for m, v in intervals.items() if v is None]
    met = every([
        over(0, base),
        all(over(0, total) for total in alternatives.values()),
        None if absent else True,
        *(None if v is None else clear_direction(v) == "falls" for v in intervals.values()),
    ])
    return _result(
        "governments_lose", "shift", "Governments lose at a 10% shift",
        "below zero in the base case and every alternative, with both intervals below zero",
        "Rewrite the paper around a base case above zero" if over(base)
        else "Put the alternative above zero in the abstract" if above else NEUTRAL,
        met, headline=base,
        numbers={"base_b": base, "alternatives_b": alternatives, "above_zero": above,
                 "interval_95_b": intervals},
        missing=[f"alternative: {name}" for name in absent]
        + missing,
    )


def cost_changes_slowly(n):
    cents = {
        p: -100 * n["total_b"][p] / (p / 100 * n["labor_b"]) for p in (10, 50) if p in n["total_b"]
    }
    return _result(
        "cost_changes_slowly", "shift", "The cost per dollar changes slowly up to 50%",
        "the 10% and 50% rates differ by under 2 cents", 'Give both rates and drop "slowly"',
        over(LIMITS["cost_rates_differ_cents"], abs(cents[10] - cents[50])) if 50 in cents else None,
        numbers={"cents_per_dollar": cents}, missing=[] if 50 in cents else ["the 50% shift"],
    )


def lower_taxes_cost_more(n):
    total, taxes = n["total_b"][10], n["taxes_b"]
    share = 100 * taxes / total if over(0, total) else None
    return _result(
        "lower_taxes_cost_more", "shift", "Lower taxes cost more than higher spending",
        "taxes are over 55% of the loss", NEUTRAL,
        share is not None and over(share, LIMITS["tax_share_of_loss_pct"]),
        numbers={"taxes_b": taxes, "spending_b": taxes - total, "tax_share_pct": share},
    )


def health_is_a_fifth(n):
    total = n["total_b"][10]
    share = 100 * n["health_b"] / -total if over(0, total) else None
    low, high = LIMITS["health_share_of_loss_pct"]
    return _result(
        "health_is_a_fifth", "shift", "Health is about a fifth of the loss",
        "18% to 22%", NEUTRAL, share is not None and not (over(low, share) or over(share, high)),
        numbers={"health_b": n["health_b"], "health_share_pct": share},
    )


def states_lose_or_gain(n):
    nets, classes = n["states_b"].get("0.22", {}), state_classes(n, "0.22")
    groups = {
        kind: sorted(code for code, found in classes.items() if found == kind)
        for kind in ("loses", "gains", "unclear")
    }
    small = [code for code in nets if not over(abs(nets[code]), LIMITS["state_change_b"])]
    tests = [None if found is None else found != "unclear" for found in classes.values()]
    return _state_result(
        n, ("0.22",), "states_lose_or_gain", "Every state loses or gains",
        "each state's interval excludes zero and its change is over $20M",
        "Report clear losers, clear gainers and unclear, never one count of 51",
        every(tests) if tests else None,
        numbers={"below_zero": sum(v < 0 for v in nets.values()),
                 "above_zero": sum(v > 0 for v in nets.values()),
                 "within_20m": sorted(small), "clear": groups},
    )


def new_york_loses(n):
    tests = [t for m in MULTIPLIERS for t in _states_are(n, m, ("NY",), "loses")]
    changes = {m: n["states_b"][m]["NY"] for m in MULTIPLIERS if "NY" in n["states_b"].get(m, {})}
    result = _state_result(
        n, MULTIPLIERS, "new_york_loses", "New York loses",
        "a clear loser at multipliers 0.22 and 1.0", NEUTRAL,
        every(tests), headline=changes.get("0.22"),
        numbers={"change_b": changes},
    )
    return _one_state(
        result, n,
        lambda states: over(-LIMITS["state_change_b"], states["NY"]) if "NY" in states else None,
    )


def _california_lead(states):
    """California's lead over the states at hand, or None with nothing to compare.

    It can only shrink when the others arrive.
    """
    known = {code: change for code, change in states.items() if code in STATES}
    return leads_by(known, "CA") if {"CA"} < set(known) else None


def california_gains_most(n):
    tests = [t for m in MULTIPLIERS for t in _states_are(n, m, ("CA",), "gains")]
    leads = {m: _california_lead(n["states_b"].get(m, {})) for m in MULTIPLIERS}
    tests += [None if lead is None else over(lead, LIMITS["california_lead_b"])
              for lead in leads.values()]
    changes = {m: n["states_b"][m]["CA"] for m in MULTIPLIERS if "CA" in n["states_b"].get(m, {})}
    result = _state_result(
        n, MULTIPLIERS, "california_gains_most", "California gains most",
        "a clear gainer at both multipliers, and ahead of the next state by over $0.5B",
        NEUTRAL,
        every(tests), headline=changes.get("0.22"),
        numbers={"change_b": changes, "lead_b": leads},
    )

    def holds(states):
        lead = _california_lead(states)
        return every([
            over(states["CA"], LIMITS["state_change_b"]) if "CA" in states else None,
            None if lead is None else over(lead, LIMITS["california_lead_b"]),
        ])

    return _one_state(result, n, holds)


def states_without_income_tax_lose(n):
    nets = n["states_b"].get("0.22", {})
    changes = {code: nets[code] for code in NO_INCOME_TAX if code in nets}
    return _state_result(
        n, ("0.22",), "states_without_income_tax_lose",
        "The eight states without a broad income tax lose",
        "each is a clear loser", NEUTRAL,
        every(_states_are(n, "0.22", NO_INCOME_TAX, "loses")),
        headline=sum(changes.values()) if changes else None,
        numbers={"change_b": changes,
                 "within_20m": sorted(c for c, v in changes.items()
                                      if not over(abs(v), LIMITS["state_change_b"]))},
    )


def fifth_decile_loses_most(n):
    losses = {decile: -change for decile, change in n["deciles_pct"].items()}
    missing = list(n.get("decile_errors", []))
    if set(losses) != set(range(1, 11)):
        missing.append(f"decile table at a 10% shift: {sorted(set(range(1, 11)) ^ set(losses))}")
    known = 5 in losses and not n.get("decile_errors")
    lead = leads_by(losses, 5) if known and len(losses) > 1 else None
    return _result(
        "fifth_decile_loses_most", "shift", "The fifth decile loses most, in percent",
        "below zero and ahead by 0.5 points or more", NEUTRAL,
        every([
            over(losses[5]) if known else None,
            None if lead is None else not over(LIMITS["decile_lead_points"], lead),
        ]),
        numbers={"change_pct": n["deciles_pct"], "lead_points": lead},
        missing=missing,
    )


def taxes_and_benefits_dampen(n, shift):
    rise = n["gini_rise"].get(shift)
    gap = rise and rise["market"] - rise["net"]
    return _result(
        f"taxes_and_benefits_dampen_{shift}", "shift",
        f"Taxes and benefits dampen the rise in inequality at a {shift}% shift",
        "both Ginis rise and the net Gini rises by at least 0.002 less",
        NEUTRAL,
        None if rise is None else (
            over(rise["market"]) and over(rise["net"]) and not over(LIMITS["gini_gap"], gap)
        ), headline=gap,
        numbers={"gap": gap}, missing=[] if rise else [f"the {shift}% shift"],
    )


def one_assumption_matters_most(n):
    base = n["total_b"][10]
    effects = {name: abs(total - base) for name, total in n["alternatives_b"].items()}
    absent = [name for name in (*ALTERNATIVES, MULTIPLIER_ALTERNATIVE) if name not in effects]
    met = first = lead = None
    if not absent:
        first = max(effects, key=effects.get)
        lead = leads_by(effects, first)
        met = over(lead, LIMITS["driver_lead_b"])
    return _result(
        "one_assumption_matters_most", "shift", "One assumption matters most",
        "its effect leads the next by over $5B", "List them", met,
        numbers={"effect_b": effects, "first": first, "lead_b": lead},
        missing=[f"alternative: {name}" for name in absent],
    )


def shift_results(numbers):
    return [
        governments_lose(numbers),
        cost_changes_slowly(numbers),
        lower_taxes_cost_more(numbers),
        health_is_a_fifth(numbers),
        states_lose_or_gain(numbers),
        new_york_loses(numbers),
        california_gains_most(numbers),
        states_without_income_tax_lose(numbers),
        fifth_decile_loses_most(numbers),
        *(taxes_and_benefits_dampen(numbers, shift) for shift in (10, 50, 100)),
        one_assumption_matters_most(numbers),
    ]


# --------------------------------------------------------------- 2030 scenarios

#: Net revenue counting health coverage is the main measure, as in the shift
#: study. ``without`` is printed beside it.
MEASURES = {"with": "total_rev_change_with_health_b", "without": "total_rev_change_b"}


BUDGET_LAB_VERSION = "v1.0.1"


def _by_label(run):
    return {row["scenario"]["label"]: row for row in run["scenarios"]}


def _revenue(row):
    return {name: row[key] for name, key in MEASURES.items() if row.get(key) is not None}


def _spread(run):
    rows = _by_label(run)
    return {spread: _revenue(rows[f"Rapid / {spread}"]) for spread in ("compressive", "expansive")}


def budget_lab_numbers(run):
    """How far our Rapid totals exceed the Budget Lab's, without the corporate estimate.

    None if the run follows other Budget Lab inputs: the two sides wouldn't match.
    """
    from . import reconcile_budget_lab as bridge

    if run["metadata"].get("budget_lab_version") != BUDGET_LAB_VERSION:
        return None
    theirs = bridge.load_theirs(bridge.THEIRS_PATH)
    sides = {spread: bridge.compare(run, theirs, "Rapid", spread) for spread in SPREADS}
    added = bridge.tax_on_added_capital(run, theirs)
    gap = bridge.gap(
        sides["proportional"]["ours"], sides["proportional"]["full_year"], "microsim_total"
    )
    return {
        "excess_pct": {
            spread: 100 * (bridge.ratio(s["ours"], s["full_year"], "microsim_total") - 1)
            for spread, s in sides.items()
        },
        "gap_b": gap,
        "capital_tax_gap_b": added["ours"]["tax"] - added["theirs"]["tax"],
    }


def _check_settings(path, run, other, kind, published=None):
    _check_year(other, path)
    engine, data = run_identity(run, path)
    other_engine, other_data = run_identity(other, f"{kind} {path}")
    if kind == "bridge" and (engine != other_engine or data == other_data):
        field = "country_model_version" if engine != other_engine else "dataset_sha256"
        raise ValueError(f"{path}: {field}: the bridge must be the same engine on another data file")
    if engine != other_engine:
        raise ValueError(f"{kind} {path}: country_model_version differs")
    if kind == "self-employment" and data == other_data:
        raise ValueError(f"{kind} {path}: dataset_sha256: the test needs the scaled copy")
    if path == SCENARIOS:
        for key in ("budget_lab_version", "shock_revision"):
            expected = run["metadata"].get(key)
            if expected in (None, "") or other["metadata"].get(key) != expected:
                raise ValueError(f"{kind} {path}: {key} missing or different")
    if published:
        original = run_identity(published.read(path), path)[1]
        if original == other_data:
            return
        if path == SCENARIOS and kind == "bridge":
            from .accept_data_file import SEPTEMBER_SHA256
            from .ingest_rerun import JULY_SHA256

            if (original, other_data) == (JULY_SHA256, SEPTEMBER_SHA256):
                return
        raise ValueError(f"{kind} {path}: dataset_sha256 differs from the published run")


def _rapid_intervals(place, run, poverty, revenue):
    """Read Rapid's forecast-shift intervals and match them to the estimates."""
    grouped = "state_groups" in run["metadata"]
    path = SCENARIO_INTERVALS if grouped else SCENARIO_SAMPLING
    document = place.read_optional(path)
    unit = {}
    if document is not None:
        if grouped:
            for name in ("year", "metadata"):
                if document.get(name) != run[name]:
                    raise ValueError(f"{path}: {name} differs: not one run")
            unit = next((u for u in document["intervals"]
                         if u["key"] == "grid:Rapid / proportional"), {})
        else:
            check_record(path, document, run)
            unit = {"poverty": document.get("sampling")}

    def interval(name, field, estimate, bounds):
        found = unit.get(name)
        if not found or estimate is None or found.get(bounds) is None:
            return None
        check_same(found[field], estimate, f"{path}'s {name} change")
        return tuple(found[bounds])

    result = {"poverty_interval": interval("poverty", "change_points", poverty, "interval_95_points")}
    if grouped:
        result["revenue_interval"] = interval("revenue", MEASURES["with"], revenue, "interval_95_b")
    return result


def scenario_numbers(place, bridge=None, published=None):
    """The numbers the 2030 rules read. ``bridge`` holds the earlier data file's run."""
    run = place.read(SCENARIOS)
    _check_year(run, SCENARIOS)
    run_identity(run, SCENARIOS)
    earlier = bridge and bridge.read(SCENARIOS)
    if earlier is not None:
        _check_settings(SCENARIOS, run, earlier, "bridge", published)
    rows, baseline = _by_label(run), run["baseline"]["spm_poverty_rate"]
    points = {label: 100 * (row["spm_poverty_rate"] - baseline) for label, row in rows.items()}
    (unrealized,) = [
        row for row in run["sensitivities"]["realization"]
        if row["scenario"]["realization_rate"] == 0
    ]
    numbers = {
        "revenue_b": {label: _revenue(row) for label, row in rows.items()},
        "unrealized_b": _revenue(unrealized),
        "poverty_points": points,
        **_rapid_intervals(place, run, points["Rapid / proportional"],
                           rows["Rapid / proportional"].get(MEASURES["with"])),
        "spread_b": {},
        "budget_lab": budget_lab_numbers(run),
    }
    for name, where, base in (("new", place, run), ("bridge", bridge, earlier)):
        if base:
            _check_multiplier(base, MULTIPLIERS[0], f"the {name} file's run")
            raised = _read_multiplier(where, SCENARIOS_MULTIPLIER, base)
            for multiplier, found in zip(MULTIPLIERS, (base, raised)):
                if found:
                    numbers["spread_b"][f"{name} file, {multiplier}"] = _spread(found)
    return numbers


NO_HEALTH = "net revenue counting health coverage"
NO_BUDGET_LAB = f"a run on the Budget Lab's {BUDGET_LAB_VERSION} inputs"


def rapid_raises_revenue(n):
    revenue = n["revenue_b"]["Rapid / proportional"]
    main = revenue.get("with")
    met = None if main is None else over(main)
    missing = [NO_HEALTH] if main is None else []
    numbers = {"revenue_b": revenue}
    if "revenue_interval" in n:
        interval = numbers["interval_95_b"] = n["revenue_interval"]
        if interval is None:
            missing.append("revenue sampling interval")
        met = every([met, None if interval is None else clear_direction(interval) == "rises"])
    return _result(
        "rapid_raises_revenue", "scenarios", "Rapid with the forecast shift raises net revenue",
        "the change and its 95% interval, where computed, are both above zero",
        "New first finding", met, headline=main,
        numbers=numbers, missing=missing,
    )


def _share_kept(n, measure):
    kept = n["revenue_b"]["Rapid / proportional"].get(measure)
    fixed = n["revenue_b"]["Rapid / shares fixed"].get(measure)
    if kept is None or fixed is None:
        return None
    return 100 * kept / fixed if over(fixed) else None


def shift_takes_half(n):
    share = {m: _share_kept(n, m) for m in MEASURES}
    low, high = LIMITS["revenue_gain_kept_pct"]
    main = share["with"]
    fixed = n["revenue_b"]["Rapid / shares fixed"].get("with")
    return _result(
        "shift_takes_half", "scenarios",
        "The shift takes back about half of Rapid's revenue gain",
        "40% to 60% kept", NEUTRAL,
        False if fixed is not None and not over(fixed) else (
            None if main is None else not (over(low, main) or over(main, high))
        ),
        numbers={"kept_pct": share},
        missing=[NO_HEALTH] if fixed is None or "with" not in n["revenue_b"]["Rapid / proportional"] else [],
    )


def poverty_falls_slightly(n):
    interval, change = n["poverty_interval"], n["poverty_points"]["Rapid / proportional"]
    return _result(
        "poverty_falls_slightly", "scenarios", "Poverty falls slightly with the shift",
        "the interval excludes zero", NEUTRAL,
        over(0, change) and (None if interval is None else clear_direction(interval) == "falls"),
        headline=change,
        numbers={"change_points": change, "interval_95_points": interval},
        missing=[] if interval else ["poverty sampling interval"],
    )


def poverty_follows_wage_spread(n):
    limit = LIMITS["wage_spread_poverty_points"]
    changes = {s: n["poverty_points"][f"Rapid / {s}"] for s in ("compressive", "expansive")}
    return _result(
        "poverty_follows_wage_spread", "scenarios",
        "Poverty falls if wages narrow and rises if they widen",
        "opposite signs, each at least 0.5 points", "Rewrite the finding",
        not over(changes["compressive"], -limit) and not over(limit, changes["expansive"]),
        numbers={"change_points": changes},
    )


def wider_wages_raise_more(n):
    """Four runs must agree: two data files, each at two Medicaid multipliers.

    An order that holds in all four but favors narrower wages contradicts the
    sentence, so it changes too.
    """
    limit = LIMITS["wage_spread_revenue_b"]
    wanted = [f"{file} file, {m}" for file in ("bridge", "new") for m in MULTIPLIERS]
    leads = {
        measure: {
            cell: found["expansive"][measure] - found["compressive"][measure]
            for cell, found in n["spread_b"].items()
            if measure in found["expansive"] and measure in found["compressive"]
        }
        for measure in MEASURES
    }
    main = leads["with"]

    def both_rise(cell):
        return all(over(n["spread_b"][cell][case]["with"]) for case in ("compressive", "expansive"))

    met = every(None if cell not in main else both_rise(cell) and over(main[cell], limit)
                for cell in wanted)
    opposite = sorted(
        cell for cell, lead in main.items()
        if cell in leads["without"] and lead * leads["without"][cell] < 0
    )
    reversed_everywhere = all(
        cell in main and both_rise(cell) and over(-limit, main[cell]) for cell in wanted
    )
    return _result(
        "wider_wages_raise_more", "scenarios", "Revenue rises more if wages widen",
        "both rise and the wider case leads by over $20B on both files and at "
        "multipliers 0.22 and 1.0",
        "Revenue rises more if wages narrow" if reversed_everywhere
        else NEUTRAL,
        met, headline=main.get("new file, 0.22"),
        numbers={"wider_less_narrower_b": leads, "measures_disagree": opposite},
        missing=[f"{cell}, {NO_HEALTH}" for cell in wanted if cell not in main],
        note="The measures with and without health give opposite orders: say so in the finding."
        if opposite else "",
    )


def revenue_rises_unrealized(n):
    main, limit = n["unrealized_b"].get("with"), LIMITS["close_to_zero_b"]
    return _result(
        "revenue_rises_unrealized", "scenarios",
        "Revenue still rises if no new capital income is realized",
        "over $10B",
        '"Falls"' if main is not None and over(-limit, main) else '"Close to zero"',
        None if main is None else over(main, limit), headline=main,
        numbers={"revenue_b": n["unrealized_b"]}, missing=[] if main is not None else [NO_HEALTH],
    )


def slow_has_a_direction(n):
    revenue = {s: n["revenue_b"][f"Slow / {s}"] for s in SPREADS}
    main = {s: r.get("with") for s, r in revenue.items()}
    limit = LIMITS["close_to_zero_b"]
    return _result(
        "slow_has_a_direction", "scenarios",
        "Revenue rises or falls in the Slow scenarios with the shift",
        "over $10B from zero", NEUTRAL,
        every(None if v is None else over(abs(v), limit) for v in main.values()),
        numbers={"revenue_b": revenue},
        missing=[] if None not in main.values() else [NO_HEALTH],
    )


def totals_exceed_budget_lab(n):
    excess = n["budget_lab"] and n["budget_lab"]["excess_pct"]
    return _result(
        "totals_exceed_budget_lab", "scenarios", "Our totals exceed the Budget Lab's",
        "all three above zero", "State each",
        excess and all(over(v) for v in excess.values()),
        numbers={"excess_pct": excess}, missing=[] if excess else [NO_BUDGET_LAB],
    )


def gap_is_tax_on_capital(n):
    found, gap, share, met = n["budget_lab"], None, None, None
    if found:
        gap = found["gap_b"]
        share = 100 * found["capital_tax_gap_b"] / gap if over(gap) else None
        met = share is not None and not over(LIMITS["capital_tax_share_of_gap_pct"], share)
    return _result(
        "gap_is_tax_on_capital", "scenarios",
        "Nearly all of that gap is tax on capital income, with the wage spread unchanged",
        "80% or more", "Drop the cause", met,
        numbers={"gap_b": gap, "capital_tax_share_pct": share},
        missing=[] if found else [NO_BUDGET_LAB],
    )


def scenario_results(numbers):
    return [
        rapid_raises_revenue(numbers),
        shift_takes_half(numbers),
        poverty_falls_slightly(numbers),
        poverty_follows_wage_spread(numbers),
        wider_wages_raise_more(numbers),
        revenue_rises_unrealized(numbers),
        slow_has_a_direction(numbers),
        totals_exceed_budget_lab(numbers),
        gap_is_tax_on_capital(numbers),
    ]


# ---------------------------------------------------------------------- output


def results(place, bridge=None, published=None):
    if bridge:
        _check_settings(SWEEP, place.read(SWEEP), bridge.read(SWEEP), "bridge", published)
    return [
        *shift_results(shift_numbers(place)),
        *scenario_results(scenario_numbers(place, bridge, published)),
    ]


def changed_signs(published, bridge, new):
    """Headlines whose sign differs from the published one, and which step did it."""
    columns = [{r.key: r.headline for r in column} for column in (published, bridge, new)]
    found = []
    for key, now in columns[2].items():
        before, between = columns[0].get(key), columns[1].get(key)
        if before is None or now is None or sign(before) == sign(now):
            continue
        step = "unknown: no bridge figure"
        if between is not None:
            step = "data" if sign(between) == sign(before) else "model"
        found.append({"key": key, "published": before, "bridge": between, "new": now, "step": step})
    return found


def depends_on_self_employment(found, test):
    """Rules whose complete verdicts differ between the run and the test."""
    verdicts = {r.key: r.verdict for r in test if r.verdict != INCOMPLETE}
    return [
        {"key": r.key, "conclusion": r.conclusion, "met": r.verdict == KEEP,
         "met_in_test": verdicts[r.key] == KEEP}
        for r in found if r.verdict != INCOMPLETE and verdicts.get(r.key, r.verdict) != r.verdict
    ]


def self_employment_untested(found, test):
    """Rules the run answers but the scaled copy cannot."""
    missing = {r.key: r.missing for r in test if r.verdict == INCOMPLETE}
    return [
        {"key": r.key, "conclusion": r.conclusion, "missing": missing[r.key]}
        for r in found if r.verdict != INCOMPLETE and r.key in missing
    ]


def _short(value):
    if isinstance(value, float):
        return f"{value:.4g}" if abs(value) < 1 else f"{value:,.2f}"
    if isinstance(value, dict):
        return ", ".join(f"{k}: {_short(v)}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(map(_short, value)) + "]"
    return str(value)


def report(found, signs=(), depends=(), untested=()):
    """Every result in lines, changed sentences first."""
    order = (CHANGE, INCOMPLETE, KEEP)
    lines = []
    for result in sorted(found, key=lambda r: order.index(r.verdict)):
        lines.append(f"{result.verdict.upper():10s} [{result.study}] {result.conclusion}")
        lines.append(f"           keep if: {result.keep_if}")
        for name, value in result.numbers.items():
            if value not in (None, {}, [], ""):
                lines.append(f"           {name}: {_short(value)}")
        if result.verdict == CHANGE:
            lines.append(f"           instead: {result.otherwise}")
        if result.missing:
            lines.append(f"           missing: {'; '.join(result.missing)}")
        if result.note:
            lines.append(f"           note: {result.note}")
    for moved in signs:
        lines.append(
            f"SIGN       {moved['key']}: {_short(moved['published'])} published, "
            f"{_short(moved['bridge'])} bridge, {_short(moved['new'])} new; step: {moved['step']}"
        )
    for rule in depends:
        lines.append(
            f"DEPENDS    {rule['key']}: say that the result depends on self-employment income"
        )
    for rule in untested:
        lines.append(f"UNTESTED   {rule['key']}: missing: {'; '.join(rule['missing'])}")
    counts = {v: sum(r.verdict == v for r in found) for v in (KEEP, CHANGE, INCOMPLETE)}
    lines.append(", ".join(f"{count} {verdict}" for verdict, count in counts.items()))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", required=True)
    parser.add_argument("--bridge")
    parser.add_argument("--published")
    parser.add_argument("--self-employment")
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    run, bridge = Place(args.run), args.bridge and Place(args.bridge)
    published = args.published and Place(args.published)
    found = results(run, bridge, published)
    signs, depends, untested = [], [], []
    if args.self_employment:
        test = Place(args.self_employment)
        for path in (SWEEP, SCENARIOS):
            _check_settings(path, run.read(path), test.read(path), "self-employment")
        tested = results(test, bridge, published)
        depends = depends_on_self_employment(found, tested)
        untested = self_employment_untested(found, tested)
    if args.published:
        signs = changed_signs(
            results(published), results(bridge) if bridge else [], found
        )
    print(f"{run.stamp(SWEEP)}\n{run.stamp(SCENARIOS)}\n")
    print(report(found, signs, depends, untested))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(
                {"limits": LIMITS, "stamps": [run.stamp(SWEEP), run.stamp(SCENARIOS)],
                 "results": [asdict(r) for r in found], "changed_signs": signs,
                 "depends_on_self_employment": depends, "self_employment_untested": untested},
                handle, indent=2,
            )
    # 1 while a rule still lacks a result. A changed conclusion isn't an error.
    return int(any(result.verdict == INCOMPLETE for result in found))


if __name__ == "__main__":
    raise SystemExit(main())
