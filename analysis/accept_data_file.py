"""Check a new microdata file before any full run uses it.

From the repository root:

    python -m analysis.accept_data_file totals FILE.h5 --out totals.json
    python -m analysis.accept_data_file engine --out engine.json
    python -m analysis.accept_data_file check --totals totals.json
        --engine engine.json --manifest release_manifest.json
        --diagnostics calibration_diagnostics.json --acceptance acceptance.json
        --september-totals september_totals.json
        --september-acceptance september_acceptance.json [--json OUT.json]

``totals`` runs on the machine that holds the household file. It writes national
totals and counts, and no record's amounts, so its output can leave that machine.
``engine`` lists the variables of the policyengine-us installed beside it.
``check`` applies the limits and exits 0 only if the file is accepted. It prints
the file's results, so run it on your own machine and not in a public job.

Fifteen checks have limits, set on 24 December 2026, before the file existed.
Change one only before the file is opened, and write the date and the reason
beside it. Fourteen of them stop the run when they fail. The number of
households picks the route instead: a file that is too large for one GitHub
machine runs by groups of states. The other checks only report.

A check whose input is missing counts as not run, and the file isn't accepted
until every stopping check has run and passed. Inputs that describe another file
or another engine are refused.

Dollar totals compare the file's own 2024 estimate with its own target, both in
``calibration_diagnostics.json``. An item there can have targets from several
sources, so ``TARGETS`` names one row for each.

``acceptance.json`` holds what needs a simulation. Run the same job on the
September file, for check 15. Both must carry their engine and data file::

    {"model_version": "...", "dataset_sha256": "...",
     "baseline_2024": {"federal_income_tax_b": ..., "snap_b": ...,
                       "medicaid_enrollment_m": ...},
     "dependents_own_tax_2026": {
         "survey": {"tax_b": ..., "people_m": ...},
         "copies": {"tax_b": ..., "people_m": ...},
         "total_b": ..., "largest_record_b": ...},
     "spm_poverty_rate_2026": ...,
     "returns_over_10m_2024": ...,
     "medicaid_spending_b": {"2026": ..., "2030": ...}}

``baseline_2024`` must measure what the targets of the same rows measure: income
tax after credits other than refundable ones, SNAP benefits, and Medicaid
enrollment without CHIP.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass

import pandas as pd

from .policyengine_runtime import LEGACY_INPUT_RENAMES

PASSES, FAILS, NOT_RUN, REPORT = "passes", "FAILS", "not run", "report"

#: One GitHub machine holds a file of this many households. A larger one runs by
#: groups of states.
ONE_MACHINE_HOUSEHOLDS = 110_000
#: The September file, ``populace-us-2024-spm-20260915``.
SEPTEMBER_SHA256 = "6496cc4393d4d3c6574f76eca231de5898c803b9067645591fd5c4d3e65aee84"
WHOLE_FILE, STATE_GROUPS = "whole file on one machine", "groups of states"

SEP_RANGE_B = (1.0, 5.0)
DEPENDENT_TAX_RATIO = 2.0
ONE_RECORD_SHARE_PCT = 10.0
POVERTY_POINTS = 1.5

_IRS = "irs_soi.ty2022.historic_table_2.us.all."
_CBO = "cbo.revenue_projection.ty2024.income_by_source."
#: The calibration row each check reads. January's rows can target a later tax
#: year, so ``find_target`` takes the year from the file.
TARGETS = {
    "rental and royalty income": _IRS + "rental_royalty_income_amount",
    "net capital gains": _CBO + "net_capital_gain.projected_amount",
    "partnership and S corporation income": _IRS + "partnership_scorp_income_amount",
    "qualified dividends": _CBO + "qualified_dividend_income.projected_amount",
    "taxable pensions": _IRS + "taxable_pension_income_amount",
    "taxable IRA withdrawals": _IRS + "taxable_ira_distributions_amount",
    "wages": _CBO + "wages_and_salaries.projected_amount",
    "adjusted gross income": _CBO + "adjusted_gross_income.projected_amount",
    "federal income tax": _IRS + "income_tax_liability_amount",
    "SNAP benefits": "usda_snap.fy2024.national_benefits.national_total.total_benefits",
    "Medicaid enrollment":
        "cms_medicaid.month2024_12.state_enrollment.us.total_medicaid_enrollment",
    "self-employment income": _IRS + "schedule_c_income_amount",
}
#: (check number, how close the estimate must be to the target in percent, items).
WITHIN = (
    (8, 25.0, ("rental and royalty income",)),
    (9, 10.0, ("net capital gains", "partnership and S corporation income",
               "qualified dividends", "taxable pensions", "taxable IRA withdrawals")),
    (10, 3.0, ("wages",)),
    (11, 4.0, ("adjusted gross income",)),
    (12, 5.0, ("federal income tax",)),
    (13, 10.0, ("SNAP benefits",)),
)
#: Check 14: the acceptance job's 2024 total, its calibration row, the unit, the limit.
ENGINE_TOTALS = (
    ("federal_income_tax_b", "federal income tax", 1e9, 3.0),
    ("snap_b", "SNAP benefits", 1e9, 5.0),
    ("medicaid_enrollment_m", "Medicaid enrollment", 1e6, 5.0),
)

#: Official totals the reports compare with.
#: IRS Statistics of Income, Table 1.4, tax year 2023 (23in14ar.xls): returns
#: with adjusted gross income of $10 million or more, and farm rental net income
#: less net loss.
IRS_RETURNS_OVER_10M = 30_382
IRS_FARM_RENT_B = 6.281620
#: CMS, National Health Expenditure Projections 2025-34, Table 3, June 2026.
CMS_MEDICAID_B = {"2026": 1057.1, "2030": 1226.4}
SELF_EMPLOYMENT_RATIO = 1.25
BASE_CHANGE_PCT = 25.0
ONE_HOUSEHOLD_SHARE_PCT = 5.0
#: A record with more than this in net capital gains counts as a large one.
LARGE_GAIN = 2_000_000

SEP = "taxable_sep_distributions"
FARM_RENT = "farm_rent_income"
SELF_EMPLOYMENT = ("self_employment_income", "sstb_self_employment_income")
LABOR = ("employment_income", *SELF_EMPLOYMENT)
#: Business income that only a filer reports.
FILERS_ONLY = ("partnership_income", "s_corp_income")
GAINS = ("long_term_capital_gains", "short_term_capital_gains")
#: The types either study scales, as the file stores them. The first six are the
#: income shift's.
SHIFT_CAPITAL = (
    "long_term_capital_gains", "short_term_capital_gains", "taxable_interest_income",
    "qualified_dividend_income", "non_qualified_dividend_income", "rental_income",
)
CAPITAL = (
    *SHIFT_CAPITAL, "partnership_income", "s_corp_income", "taxable_private_pension_income",
    "taxable_public_pension_income", "taxable_ira_distributions",
)
#: The model stores some inputs under a name of their own.
STORED_SUFFIXES = ("_before_lsr", "_before_response")
#: What the sampling scripts cluster on.
SAMPLING_COLUMNS = {"person": ("source_year",), "household": ("household_source_id",)}
TABLES = ("household", "person", "tax_unit", "spm_unit", "family", "marital_unit")


@dataclass
class Check:
    number: int | None
    name: str
    status: str
    found: str
    limit: str = ""


# ------------------------------------------------------- totals from the file


def stored_name(columns, variable):
    """The column that holds ``variable``, or None."""
    names = (*(variable + suffix for suffix in STORED_SUFFIXES), variable)
    return next((name for name in names if name in columns), None)


def over(value, limit=0):
    """Treat differences within a billionth of the limit's unit as ties."""
    return value > limit + 1e-9


def _numeric(column):
    try:
        values = pd.to_numeric(column, errors="raise").astype(float)
        if (column.notna() & values.isna()).any() or values.abs().eq(math.inf).any():
            raise ValueError
        return values
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"Expected numbers in {column.name}") from None


def _amounts(person, variable):
    name = stored_name(person.columns, variable)
    return None if name is None else _numeric(person[name]).fillna(0.0)


def _copies(person):
    """People on tax-record copies of a survey household, or None if unmarked."""
    key = "person_support_clone_index"
    clone = _numeric(person[key]) if key in person else pd.Series(index=person.index, dtype=float)
    channel = _marker(person, "person_support_channel")
    return ((clone > 0) | channel.eq("puf_tax_detail").fillna(False)).mask(
        clone.isna() & channel.isna()
    )


def _marker(person, key):
    column = person.get(key, pd.Series(index=person.index, dtype="string"))
    return column.astype("string").str.strip().replace("", pd.NA)


def file_totals(household, person):
    """National totals, counts and shares from the two tables. No record's own amounts."""
    weights = _numeric(household.set_index("household_id")["household_weight"])
    if not weights.index.is_unique:
        raise ValueError("a household id appears twice")
    weight = person["person_household_id"].map(weights).astype(float)
    if weight.isna().any():
        raise ValueError("a person has no household weight")

    def total(variable, part=lambda amount: amount):
        amount = _amounts(person, variable)
        return None if amount is None else float((part(amount) * weight).sum() / 1e9)

    def positive(amount):
        return amount.clip(lower=0)

    totals = {
        "households": len(household),
        "sep_withdrawals_b": total(SEP),
        "farm_rent_net_b": total(FARM_RENT),
        "self_employment_net_b": {v: total(v) for v in SELF_EMPLOYMENT},
        "positive_capital_b": {v: total(v, positive) for v in CAPITAL},
        "copied_dependents_business_b": None,
        "largest_household_share_pct": {},
        "largest_record_share_pct": {},
        "large_gains": None,
    }

    copies = _copies(person)
    held = [_amounts(person, v) for v in FILERS_ONLY]
    if not any(a is None for a in held):
        role = _marker(person, "tax_unit_role_input")
        there = copies & role.eq("DEPENDENT")
        # Losses count too, so that they can't cancel gains.
        gross = sum(amount.abs() for amount in held)
        unknown = copies.isna() | (copies & role.isna())
        if not (unknown & gross.ne(0)).any():
            totals["copied_dependents_business_b"] = float((gross * weight)[there].sum() / 1e9)

    # At any shift, a household gives in proportion to its positive labor income
    # and receives in proportion to its positive capital income.
    for side, variables in (("taken", LABOR), ("given", SHIFT_CAPITAL)):
        amounts = [a for a in (_amounts(person, v) for v in variables) if a is not None]
        if not amounts:
            continue
        by_record = sum(positive(a) for a in amounts) * weight
        by_household = by_record.groupby(person["person_household_id"].to_numpy()).sum()
        if by_record.sum() > 0:
            for name, by in (("household", by_household), ("record", by_record)):
                # A precise public share and the total reveal one weighted amount.
                totals[f"largest_{name}_share_pct"][side] = round(100 * by.max() / by.sum())

    gains = [_amounts(person, v) for v in GAINS]
    if not any(a is None for a in gains):
        net = sum(gains)
        large, dollars = (over(net, LARGE_GAIN)) & (weight > 0), positive(net) * weight
        totals["large_gains"] = {
            "records": int(large.sum()),
            "share_of_gains_pct":
                float(100 * dollars[large].sum() / dollars.sum()) if dollars.sum() > 0 else 0.0,
        }
    return totals


def _wanted_columns():
    names = {SEP, FARM_RENT, *LABOR, *CAPITAL, *FILERS_ONLY}
    names |= {name + suffix for name in names for suffix in STORED_SUFFIXES}
    return names | {
        "person_household_id", "person_support_clone_index", "person_support_channel",
        "tax_unit_role_input",
    }


def _read_table(store, name, wanted, chunk=50_000):
    """Only the ``wanted`` columns, in pieces, so a large file fits in memory."""
    rows = store.get_storer(name).nrows
    if not rows:  # a fixed-format table can't be read in pieces
        table = store[name]
        return table[[c for c in table if c in wanted]]
    pieces = [
        piece[[c for c in piece if c in wanted]]
        for piece in (
            store.select(name, start=start, stop=start + chunk) for start in range(0, rows, chunk)
        )
    ]
    return pd.concat(pieces, ignore_index=True)


def read_file(path):
    """The file's totals, columns and SHA-256."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(1 << 24):
            digest.update(block)
    columns = {}
    with pd.HDFStore(path, "r") as store:
        for table in TABLES:
            if f"/{table}" in store.keys():
                columns[table] = list(store.select(f"/{table}", start=0, stop=1).columns)
        household = _read_table(store, "/household", {"household_id", "household_weight"})
        person = _read_table(store, "/person", _wanted_columns())
    return {
        "sha256": digest.hexdigest(), "columns": columns, **file_totals(household, person),
    }


def engine_variables():
    """Every variable the installed policyengine-us knows, and its version."""
    from importlib.metadata import version

    from policyengine_us import CountryTaxBenefitSystem

    return {
        "model_version": version("policyengine-us"),
        "variables": sorted(CountryTaxBenefitSystem().variables),
    }


# --------------------------------------------------------------------- checks


def find_target(diagnostics, item):
    """The one calibration row for ``item``, whatever year it targets."""

    def any_year(name):
        return re.sub(r"\.(ty|fy|cy|month)\d{4}(_\d{2})?\.", r".\1.", name)

    wanted = any_year(TARGETS[item]) + "@2024"
    found = [row for row in diagnostics.get("targets") or []
             if any_year(row.get("name") or "") == wanted]
    if len(found) > 1:
        raise ValueError(f"{item}: {len(found)} calibration rows match {TARGETS[item]}")
    return found[0] if found else {}


def _off(estimate, target):
    return 100 * (estimate / target - 1)


def _limit(number, name, value, passes, found, limit):
    """A check that stops the run. ``value`` None means its input is missing."""
    if value is None or math.isnan(value):
        return Check(number, name, NOT_RUN, found or "no input", limit)
    passed = math.isfinite(value) and passes(value)
    return Check(number, name, PASSES if passed else FAILS, found, limit)


def check_release(manifest, sha):
    name, limit = "Release is certified, from a clean commit, and matches the file", "exact"
    if manifest is None or not sha:
        return Check(1, name, NOT_RUN, "no manifest or no file sha256", limit)
    listed = [a.get("sha256") for a in (manifest.get("artifacts") or {}).values() if a.get("kind") == "microdata"]
    if not listed or not all(listed):
        return Check(1, name, NOT_RUN, "no microdata sha256", limit)
    found = {"sha256 matches": sha in listed}
    certification = manifest.get("certification")
    if certification and certification.get("tier") is not None and (
        certification.get("code") or {}
    ).get("git_dirty") is not None:
        found["certified"] = certification.get("tier") == "certified"
        found["clean commit"] = (certification.get("code") or {}).get("git_dirty") is False
    detail = ", ".join(f"{what}: {'yes' if ok else 'no'}" for what, ok in found.items())
    if not all(found.values()):
        return Check(1, name, FAILS, detail, limit)
    if "certified" not in found:
        return Check(1, name, NOT_RUN, f"{detail}; the manifest has no certification", limit)
    return Check(1, name, PASSES, detail, limit)


def route(households):
    return WHOLE_FILE if not over(households, ONE_MACHINE_HOUSEHOLDS) else STATE_GROUPS


def check_columns(columns, manifest, engine):
    name = "Every stored column is a model input or on the release's list of others"
    listed = ((manifest or {}).get("stored_inputs") or {}).get("registered_non_variables")
    if not engine or engine.get("variables") is None or not engine.get("model_version"):
        engine = None
    if not columns or None in columns.values() or engine is None or listed is None:
        missing = [what for what, held in (
            ("columns", columns), ("the model's variables", engine),
            ("the release's list", listed is not None)) if not held]
        return Check(3, name, NOT_RUN, f"no {', no '.join(missing)}", "none left over")
    known = set(engine["variables"]) | set(listed)
    # The runtime maps these to the model's own name when it loads the file.
    known |= {old for old, new in LEGACY_INPUT_RENAMES.items() if new in known}
    left = sorted({c for names in columns.values() for c in names} - known)
    return Check(
        3, f"{name} ({engine['model_version']})", FAILS if left else PASSES,
        ", ".join(left) or "none left over", "none left over",
    )


def check_dependents_tax(acceptance):
    """Checks 6 and 7: who pays the tax on dependents' own income."""
    tax = (acceptance or {}).get("dependents_own_tax_2026")
    ratio = share = None
    if tax:
        def number(record, key, prefix=""):
            value = (record or {}).get(key)
            if value is not None and (
                type(value) not in (int, float) or not math.isfinite(value)
                or (key == "people_m" and value <= 0)
            ):
                raise ValueError(f"acceptance.json: invalid dependents_own_tax_2026.{prefix}{key}")
            return value

        halves = ("survey", "copies")
        amounts = {h: number(tax.get(h), "tax_b", h + ".") for h in halves}
        people = {h: number(tax.get(h), "people_m", h + ".") for h in halves}
        largest, total = number(tax, "largest_record_b"), number(tax, "total_b")
        if None in (*amounts.values(), *people.values(), largest, total):
            tax = None
        elif not math.isclose(total, sum(amounts.values()), rel_tol=1e-6):
            raise ValueError("acceptance.json: total_b differs from survey plus copies")
        elif not 0 <= largest <= max(amounts.values()):
            raise ValueError("acceptance.json: largest_record_b outside the halves")
    if tax:
        per_head = {h: 1000 * amounts[h] / people[h] for h in halves}
        ratio = per_head["copies"] / per_head["survey"] if per_head["survey"] > 0 else math.inf
        share = 100 * largest / total if total > 0 else math.inf if largest > 0 else 0.0
    return [
        _limit(
            6, "Dependents' own federal tax per head, tax-record copies against survey records",
            ratio, lambda v: not over(v, DEPENDENT_TAX_RATIO),
            tax and f"{ratio:.1f} times (${per_head['copies']:,.0f} against "
            f"${per_head['survey']:,.0f})", "2 times or less",
        ),
        _limit(
            7, "One record's share of dependents' own federal tax", share,
            lambda v: not over(v, ONE_RECORD_SHARE_PCT), tax and f"{share:.0f}%", "10% or less",
        ),
    ]


def check_totals_near_targets(diagnostics):
    for number, limit, items in WITHIN:
        for item in items:
            off = None
            if diagnostics:
                row = find_target(diagnostics, item)
                if (row.get("final_estimate") is not None and row.get("target")
                        and math.isfinite(row["target"])):
                    off = _off(row["final_estimate"], row["target"])
            yield _limit(
                number, f"{item[0].upper()}{item[1:]} against its target", off,
                lambda v, limit=limit: not over(abs(v), limit),
                None if off is None else f"{off:+.1f}%", f"within {limit:g}%",
            )


def check_engine(diagnostics, acceptance):
    """Check 14: the new engine's 2024 totals against the file's own engine's."""
    totals = (acceptance or {}).get("baseline_2024") or {}
    for key, item, unit, limit in ENGINE_TOTALS:
        off = None
        if diagnostics and totals.get(key) is not None:
            estimate = find_target(diagnostics, item).get("final_estimate")
            if estimate and math.isfinite(estimate):
                off = _off(totals[key] * unit, estimate)
        yield _limit(
            14, f"{item[0].upper()}{item[1:]}, this engine against the file's own", off,
            lambda v, limit=limit: not over(abs(v), limit),
            None if off is None else f"{off:+.1f}%", f"within {limit:g}%",
        )


def check_poverty(acceptance, september):
    name, limit = "SPM poverty in 2026 against the September file", "within 1.5 points"
    rates = [(job or {}).get("spm_poverty_rate_2026") for job in (acceptance, september)]
    if None in rates:
        return Check(15, name, NOT_RUN, "needs the acceptance job on both files", limit)
    engines = [job.get("model_version") for job in (acceptance, september)]
    if not all(engines):
        return Check(15, name, NOT_RUN, "missing model_version", limit)
    if engines[0] != engines[1]:
        return Check(15, name, NOT_RUN, f"two engines: {' and '.join(engines)}", limit)
    change = 100 * (rates[0] - rates[1])
    return _limit(
        15, name, change, lambda v: not over(abs(v), POVERTY_POINTS),
        f"{100 * rates[0]:.1f}% against {100 * rates[1]:.1f}% ({change:+.2f} points)", limit,
    )


def refuse_mixed_inputs(totals, acceptance, september_totals, september, engine):
    """Each input must name the file and engine it describes. A missing name fails."""
    if totals and totals.get("sha256") and acceptance and acceptance.get("dataset_sha256") != totals["sha256"]:
        raise ValueError("the acceptance job ran on another file, or doesn't name its file")
    if september and september.get("dataset_sha256") != SEPTEMBER_SHA256:
        raise ValueError("the September acceptance job ran on another file, or doesn't name it")
    if september_totals and september_totals.get("sha256") != SEPTEMBER_SHA256:
        raise ValueError("the September totals are another file's, or don't name it")
    if (engine and engine.get("model_version") and acceptance and acceptance.get("model_version")
            and acceptance["model_version"] != engine["model_version"]):
        raise ValueError("the acceptance job ran on another engine than the list of variables")


def stopping_checks(totals, manifest, diagnostics, acceptance, september, engine):
    totals = totals or {}
    sep, misplaced = totals.get("sep_withdrawals_b"), totals.get("copied_dependents_business_b")
    low, high = SEP_RANGE_B
    return [
        check_release(manifest, totals.get("sha256")),
        check_columns(totals.get("columns"), manifest, engine),
        _limit(4, "Taxable SEP withdrawals", sep, lambda v: not (over(low, v) or over(v, high)),
               None if sep is None else f"${sep:,.1f}B", "$1B to $5B"),
        # Under $1,000 is rounding.
        _limit(5, "Partnership and S corporation income on copied dependents", misplaced,
               lambda v: over(1e-6, v), None if misplaced is None else f"${misplaced:,.1f}B", "$0"),
        *check_dependents_tax(acceptance),
        *check_totals_near_targets(diagnostics),
        *check_engine(diagnostics, acceptance),
        check_poverty(acceptance, september),
    ]


# -------------------------------------------------------------------- reports


def _reported(name, found, limit=""):
    return Check(None, name, REPORT if found else NOT_RUN, found or "no input", limit)


def reports(totals, diagnostics, acceptance, september_totals):
    totals, acceptance, earlier = totals or {}, acceptance or {}, september_totals or {}

    amounts = [(totals.get("self_employment_net_b") or {}).get(v) for v in SELF_EMPLOYMENT]
    target = find_target(diagnostics or {}, "self-employment income").get("target")
    found = None
    if None not in amounts and target and all(map(math.isfinite, (*amounts, target))):
        ratio = sum(amounts) * 1e9 / target
        found = f"{ratio:.2f} times the IRS total"
        if over(ratio, SELF_EMPLOYMENT_RATIO):
            found += ": run the self-employment test"
    yield _reported("Self-employment income, both columns", found, "1.25 times")

    returns = acceptance.get("returns_over_10m_2024")
    yield _reported(
        "Returns above $10 million",
        None if returns is None else f"{returns:,.0f}; the IRS counts {IRS_RETURNS_OVER_10M:,} for 2023",
    )

    now, before = totals.get("positive_capital_b") or {}, earlier.get("positive_capital_b") or {}
    if now and before:
        moved = []
        for variable in CAPITAL:
            a, b = before.get(variable), now.get(variable)
            if a is None and b is None:
                continue
            if not a or b is None:
                moved.append(f"{variable} in one file only")
            elif over(abs(_off(b, a)), BASE_CHANGE_PCT):
                moved.append(f"{variable} {_off(b, a):+.0f}%")
        found = "; ".join(moved) or "none"
    else:
        found = None
    yield _reported(
        "Positive capital income by type that moved over 25% from the September file", found
    )

    for name in ("household", "record"):
        shares = totals.get(f"largest_{name}_share_pct") or {}
        found = "; ".join(
            f"{share:.1f}% of the income {side}"
            + (", over the mark" if over(share, ONE_HOUSEHOLD_SHARE_PCT) else "")
            for side, share in shares.items() if share is not None
        )
        yield _reported(f"Largest {name}'s share of the income a shift moves", found, "5%")

    large = totals.get("large_gains")
    yield _reported(
        f"Records with net capital gains above ${LARGE_GAIN / 1e6:g} million",
        None if not large or large.get("records") is None or large.get("share_of_gains_pct") is None
        else f"{large['records']:,} hold {large['share_of_gains_pct']:.1f}% of all gains",
    )

    spending = acceptance.get("medicaid_spending_b") or {}
    found = "; ".join(
        f"{year}: ${spending[year]:,.0f}B, {_off(spending[year], official):+.0f}% "
        f"against CMS's ${official:,.0f}B"
        for year, official in CMS_MEDICAID_B.items() if spending.get(year) is not None
    )
    yield _reported("Baseline Medicaid spending", found)

    rent = totals.get("farm_rent_net_b")
    yield _reported(
        "Farm rent, net of losses",
        None if rent is None
        else f"${rent:,.1f}B; the IRS total for 2023 is ${IRS_FARM_RENT_B:.1f}B",
    )

    columns = totals.get("columns")
    if columns:
        gone = [
            c for table, names in SAMPLING_COLUMNS.items() for c in names
            if c not in (columns.get(table) or ())
        ]
        found = (
            f"missing {', '.join(gone)}: rewrite the clusters before the sampling jobs"
            if gone else "all there"
        )
    else:
        found = None
    yield _reported("Columns the sampling scripts need", found)



# --------------------------------------------------------------------- output


def evaluate(*, totals=None, manifest=None, diagnostics=None, acceptance=None,
             september_totals=None, september_acceptance=None, engine=None):
    """All checks, the route, and whether to go on."""
    refuse_mixed_inputs(totals, acceptance, september_totals, september_acceptance, engine)
    households = (totals or {}).get("households")
    if households is None and diagnostics:
        households = diagnostics.get("n_records")
    if households is not None and (type(households) not in (int, float)
                                   or not math.isfinite(households) or households < 0):
        raise ValueError("totals.households or calibration_diagnostics.n_records is invalid")
    checks = stopping_checks(
        totals, manifest, diagnostics, acceptance, september_acceptance, engine
    )
    failed = sorted({c.number for c in checks if c.status == FAILS})
    unrun = sorted({c.number for c in checks if c.status == NOT_RUN})
    if failed == [14] and not unrun:
        advice = (
            "Only check 14 fails: the engines disagree, and the file may be sound. Run both "
            "files on the engine the release pins."
        )
    elif failed:
        advice = "Start no full run, and don't edit the file. Report the failed checks to its builders."
    elif unrun:
        advice = "Finish the checks that haven't run."
    else:
        advice = "Start the full runs."
    return {
        "accepted": not failed and not unrun,
        "failed": failed,
        "not_run": unrun,
        "households": households,
        "route": None if households is None else route(households),
        "advice": advice,
        "checks": checks,
        "reports": list(reports(totals, diagnostics, acceptance, september_totals)),
    }


def report(result):
    lines = []
    if not result["route"]:
        lines.append("not run  2. No household count")
    else:
        lines.append(f"ROUTE    2. {result['households']:,} households: {result['route']}")
    for check in (*result["checks"], *result["reports"]):
        number = f"{check.number:>2}. " if check.number else "    "
        limit = f" (limit: {check.limit})" if check.limit else ""
        lines.append(f"{check.status:8s}{number}{check.name}: {check.found}{limit}")
    lines.append(("ACCEPTED. " if result["accepted"] else "NOT ACCEPTED. ") + result["advice"])
    return "\n".join(lines)


def _load(path):
    if path is None:
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def refuse_unlisted(path, manifest):
    """The release's manifest lists the calibration file by its sha256."""
    with open(path, "rb") as handle:
        sha = hashlib.sha256(handle.read()).hexdigest()
    listed = [a.get("sha256") for a in (manifest.get("artifacts") or {}).values()]
    if sha in listed:
        return True
    if not listed or not all(listed):
        return False
    raise ValueError(f"the release manifest doesn't list {path}: another release's file?")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    totals = commands.add_parser("totals", help="national totals from the household file")
    totals.add_argument("file")
    totals.add_argument("--out", required=True)
    engine = commands.add_parser("engine", help="the installed policyengine-us's variables")
    engine.add_argument("--out", required=True)
    check = commands.add_parser("check", help="apply every check")
    for name in ("totals", "manifest", "diagnostics", "acceptance", "september-totals",
                 "september-acceptance", "engine", "json"):
        check.add_argument(f"--{name}")
    args = parser.parse_args(argv)
    if args.command in ("totals", "engine"):
        found = read_file(args.file) if args.command == "totals" else engine_variables()
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(found, handle, indent=2)
        return 0
    manifest = _load(args.manifest)
    diagnostics = _load(args.diagnostics)
    if manifest and args.diagnostics and not refuse_unlisted(args.diagnostics, manifest):
        diagnostics = None
    result = evaluate(
        totals=_load(args.totals), manifest=manifest,
        diagnostics=diagnostics, acceptance=_load(args.acceptance),
        september_totals=_load(args.september_totals),
        september_acceptance=_load(args.september_acceptance), engine=_load(args.engine),
    )
    print(report(result))
    if args.json:
        checks = {kind: [asdict(c) for c in result[kind]] for kind in ("checks", "reports")}
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump({**result, **checks}, handle, indent=2)
    return int(not result["accepted"])


if __name__ == "__main__":
    raise SystemExit(main())
