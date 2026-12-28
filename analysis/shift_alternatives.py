"""Test six ways to move a tenth of positive labor income to capital.

Draw workers in a fixed random order until their lost earnings reach the target,
or cut one share of all the earnings of workers at or above the national 90th
percentile, rounded down to a whole $1,000.
Recognize only half of new long-term gains, or spread the shift over a wider
base including a quarter of pass-through profits and taxable pensions and IRAs.
Pay the ordinary shift's employer payroll tax savings to capital or to wages.
The savings stay fixed. We count payroll tax on the extra wages once and
do not pay it out again.

People who lose jobs get no new unemployment benefits and keep the hours
and employer coverage in the data.
"""

from math import fsum

import numpy as np

from . import income_columns, national_constants as nc
from .constants import CAPITAL_INCOME_VARS, YEAR
from .labor_inputs import LABOR_VARS, move_with_labor, set_labor_income

JOBS = "job_losses_one_in_ten"
HIGH = "losses_among_high_earners"
HALF = "half_of_new_gains_unrealized"
WIDE = "wider_capital_base"
CAPITAL = "employer_savings_to_capital"
WAGES = "employer_savings_to_wages"
NAMES = (JOBS, HIGH, HALF, WIDE, CAPITAL, WAGES)
SPREAD = "gains_spread"
PAYROLL = (CAPITAL, WAGES)
WAGE = "employment_income"
GAINS = "long_term_capital_gains"
STORED = "long_term_capital_gains_before_response"
PARTNERS = "partnership_s_corp_income"
EXTRA = (PARTNERS, "taxable_pension_income", "taxable_ira_distributions")


def draw(ids):
    """Mix the file's person ids with a fixed seed using SplitMix64."""
    x = np.asarray(ids, dtype=np.uint64) + np.uint64(0x9E3779B97F4A7C15)
    x = (x ^ (x >> 30)) * np.uint64(0xBF58476D1CE4E5B9)
    x = (x ^ (x >> 27)) * np.uint64(0x94D049BB133111EB)
    return x ^ (x >> 31)


def amounts(sim, key):
    return np.asarray(sim.calculate(key, period=YEAR), dtype=float)


def workers(sim):
    wages = sim.calculate(WAGE, period=YEAR)
    weights = np.asarray(wages.weights, dtype=float)
    income = sum(np.maximum(amounts(sim, key), 0) for key in LABOR_VARS)
    return income, weights


def person_ids(sim, path):
    import pandas as pd

    ids = np.asarray(sim.calculate("person_id", period=YEAR))
    actual = pd.read_hdf(path, "person", columns=["person_id"])["person_id"].to_numpy()
    if actual.dtype.kind not in "iu" or not np.array_equal(ids, actual):
        raise ValueError("person_id differs from the data file")
    return actual


def collect(sim, name, path):
    """Keep only the columns needed to locate the national cut."""
    if name == SPREAD:
        if {"capital_gains", "net_capital_gains"}.intersection(sim.input_variables or ()):
            raise ValueError("capital_gains or net_capital_gains input")
        gains = sim.calculate(GAINS, period=YEAR)
        return np.asarray(gains, dtype=float), np.asarray(gains.weights, dtype=float)
    if name == WIDE:
        income_columns.check_columns(sim)
        income_columns.check_parts(sim)
        return nc.positive_totals(sim, EXTRA, YEAR)
    income, weights = workers(sim)
    ids = person_ids(sim, path) if name == JOBS else None
    return income, weights, ids


def spread_settings(parts):
    """Fill the largest weighted gains first, then scale the rest together."""
    gains, weights = (np.concatenate(column) for column in zip(*parts))
    active = (weights > 0) & (gains > 0)
    values = weights[active] * gains[active]
    total = fsum(values)
    limit = total / 1000
    if not np.any(values > limit):
        return {"limit": limit, "factor": 1.0, "total": total}
    high = gains[active] > 1_000_000
    low = values[~high]
    capped = int(np.count_nonzero(low >= limit))
    fixed = fsum(low[low < limit])
    free = np.sort(values[high])
    # Compare capacity with the total before rounding each capped contribution.
    needed = total * (1000 - capped - len(free)) / 1000
    if fixed < needed or not len(free):
        return None
    if fixed == needed:
        factor = limit / free[0]
    else:
        while True:
            factor = (total - fixed - capped * limit) / fsum(free)
            count = int(np.searchsorted(free, limit / factor, side="left"))
            if count == len(free) or count == 0:
                break
            capped += len(free) - count
            free = free[:count]
    return {"limit": limit, "factor": float(max(1, factor)), "total": total}


def spread_values(gains, weights, settings):
    changed = gains.astype(float)
    active = (weights > 0) & (gains > 0)
    changed[active & (gains > 1_000_000)] *= settings["factor"]
    over = active & (changed * weights > settings["limit"])
    changed[over] = settings["limit"] / weights[over]
    return changed


def national_settings(name, totals, parts, savings=0):
    national = nc.national_totals(totals)
    freed = 0.1 * national.labor
    if not (freed > 0 and national.capital > 0):
        raise ValueError("expected positive labor_income and capital_income")
    settings = {"labor": -freed, "capital": freed, "rate": freed / national.capital,
                "wages": 0.9}
    if name == WIDE:
        extra = nc.add_up(parts)
        base = national.capital + 0.25 * extra[PARTNERS] + sum(extra[k] for k in EXTRA[1:])
        settings["rate"] = freed / base
    elif name == HALF:
        settings["capital"] -= settings["rate"] * totals["capital_income"][GAINS] / 2
    elif name == CAPITAL:
        settings["capital"] += savings
        settings["rate"] = settings["capital"] / national.capital
    elif name == WAGES:
        settings["labor"] += savings
        settings["wages"] += savings / totals["labor_income"][WAGE]
    elif name in (HIGH, JOBS):
        income, weights = (np.concatenate([part[i] for part in parts]) for i in (0, 1))
        active = (income > 0) & (weights > 0)
        y, w = income[active], weights[active]
        if name == HIGH:
            order = np.lexsort((w, y))
            cumulative = np.cumsum(w[order])
            line = y[order[np.searchsorted(cumulative, 0.9 * cumulative[-1])]] // 1000 * 1000
            high = order[y[order] >= line]
            share = freed / (w[high] * y[high]).sum()
            if not share <= 1:
                raise ValueError("high earners' share exceeds one")
            settings.update(line=float(line), share=float(share))
        else:
            ids = np.concatenate([part[2] for part in parts])
            if len(np.unique(ids)) != len(ids):
                raise ValueError("duplicate person_id")
            ids = ids[active]
            order = np.lexsort((ids, draw(ids)))
            losses = (w * y)[order]
            cumulative = np.cumsum(losses)
            i = np.searchsorted(cumulative, freed)
            remaining = freed - (cumulative[i - 1] if i else 0)
            settings.update(last=int(ids[order[i]]), share=float(remaining / losses[i]))
    else:
        raise ValueError("unknown alternative")
    return settings


def retention(sim, name, settings):
    if name not in (JOBS, HIGH):
        return 0.9
    y, w = workers(sim)
    active = (y > 0) & (w > 0)
    if name == HIGH:
        return np.where(active & (y >= settings["line"]), 1 - settings["share"], 1)
    ids = np.asarray(sim.calculate("person_id", period=YEAR))
    last = settings["last"]
    hashes, end = draw(ids), draw([last])[0]
    earlier = (hashes < end) | ((hashes == end) & (ids < last))
    loss = np.where(ids == last, settings["share"], earlier)
    return np.where(active, 1 - loss, 1)


class CheckedInputs:
    """Remember the exact arrays until the branch can read all inputs back."""

    def __init__(self, branch):
        self.branch = branch
        self.expected = {}

    def set_input(self, key, year, values):
        self.expected[key] = values.copy()
        self.branch.set_input(key, year, values)

    def check(self):
        for key, values in self.expected.items():
            held = np.asarray(self.branch.calculate(key, period=YEAR))
            if not np.array_equal(held, values.astype(held.dtype)):
                raise ValueError(f"branch changed {key}")


def set_gains(sim, inputs, raw, shifted):
    variables = getattr(getattr(sim, "tax_benefit_system", None), "variables", {})
    if STORED in variables:
        before = amounts(sim, STORED)
        if before.any() or STORED in (getattr(sim, "input_variables", None) or ()):
            if not np.array_equal(before, raw):
                raise ValueError("long_term_capital_gains differs from stored input")
            inputs.set_input(STORED, YEAR, shifted)
    inputs.set_input(GAINS, YEAR, shifted)


def apply(sim, name, settings):
    """Return the branch and the weighted changes before engine rounding."""
    if name == WIDE:
        income_columns.check_columns(sim)
        income_columns.check_parts(sim)
    branch = sim.get_branch(name)
    inputs = CheckedInputs(branch)
    keep = retention(sim, name, settings)
    changes = {"labor": 0.0, "capital": 0.0}
    for key in (*LABOR_VARS, *scaled(name)):
        result = sim.calculate(key, period=YEAR)
        raw = np.asarray(result, dtype=float)
        if key in LABOR_VARS:
            rate = settings["wages"] if key == WAGE and name == WAGES else keep
            factor = np.where(raw > 0, rate, 1)
            if key == WAGE:
                wage_factor = factor
            shifted = raw * factor
            set_labor_income(sim, inputs, key, YEAR, shifted)
            kind = "labor"
        else:
            rate = settings["rate"]
            if key == PARTNERS:
                rate *= 0.25
            if key == GAINS and name == HALF:
                rate /= 2
            factor = np.where(raw > 0, 1 + rate, 1)
            shifted = raw * factor
            if key == GAINS:
                set_gains(sim, inputs, raw, shifted)
            else:
                if name == WIDE:
                    income_columns.scale_parts(sim, inputs, YEAR, key, factor)
                inputs.set_input(key, YEAR, shifted)
            kind = "capital"
        changes[kind] += float(((shifted - raw) * np.asarray(result.weights, dtype=float)).sum())
    move_with_labor(sim, inputs, YEAR, wage_factor, 0.9)
    inputs.check()
    return branch, changes


def scaled(name):
    """The capital incomes that an alternative scales."""
    return (*CAPITAL_INCOME_VARS, *(EXTRA if name == WIDE else ()))


def check_factors(name, national, settings, before, after):
    """Refuse a group whose capital income didn't grow by the country's factors.

    The allowance covers the float32 values policyengine-us stores.
    """
    added = settings["capital"] if name == CAPITAL else 0.1 * national.labor
    common = settings["rate"] if name == WIDE else added / national.capital
    for key, start in before.items():
        rate = common * (0.25 if key == PARTNERS else 0.5 if (name, key) == (HALF, GAINS) else 1)
        if not abs(after[key] - (1 + rate) * start) <= 1e-6 * (1 + rate) * start:
            raise ValueError(f"{key} grew by another factor")


def check_changes(changes, settings, national):
    for kind in ("labor", "capital"):
        if not abs(changes[kind] - settings[kind]) <= nc.RELATIVE_TOLERANCE * getattr(national, kind):
            raise ValueError(f"{kind}_income_change_b misses the national target")
