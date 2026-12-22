"""Write the paper's household file with tax-record income moved off copied dependents, or not.

usage: build_data.py SOURCE.h5 OUT.h5 base|narrow|survey|survey_cap|survey_back|drop|drop_income|filers_all_wide|wide

The Microcosm file behind the paper adds a copy of each survey household with predicted tax-record amounts. A step
splits each tax unit's predicted total across its people by what each reported; where nobody reported any, the first
person listed gets all of it, even a dependent (PolicyEngine/microcosm#2105). ``base`` leaves the file as it is.
``narrow`` moves an amount only where that fallback shows: a copied dependent who is listed first in the unit and holds
all of it. ``wide`` moves every amount the step wrote on any copied dependent, wages and Social Security aside,
including amounts the person may really have. ``survey`` sits between them: each copied dependent goes back to what
they reported in the survey, which every copy still carries in the raw survey columns, and gives up every amount of a
kind the survey doesn't ask about. All three move the difference to the tax unit's head, so unit totals hold.

``drop`` is ``survey`` with the difference removed instead of moved, in case that income doesn't belong in the home.
``survey_cap`` is ``survey`` with rent and farm income only taken away, like every other kind. ``survey`` sets those two to
the reported amount even where the copy holds less, which takes $2.0B from heads who mostly hold none of it.
``drop_income`` is ``survey_cap`` with the difference removed instead of moved, and every deduction left in place: the model counts a dependent's mortgage interest, property
tax and donations on the parents' return, so removing them would take a real deduction from the family.
``survey_back`` is ``survey_cap`` with shortfalls returned too: where a copied dependent holds less than they reported, the
difference is added. Family totals rise by it, because the heads hold almost none of it (mostly Social Security).
``filers_all_wide`` is Microcosm's own rule, run from its own code (microcosm/): where a copy's whole unit is found on its
survey record, dependents keep no more than they reported there; elsewhere, their whole amount of each kind that reaches
matched dependents almost only by the fallback moves to the head.

This is an approximation made to bracket the effect on the paper. It isn't Microcosm's fix.
"""

import json
import os
import shutil
import sys

import numpy as np
import pandas as pd

# The amounts the step writes on people (PUF_TAX_DETAIL_DEFAULT_PERSON_OUTPUTS and the business columns at microcosm
# cae8640, which built this file's parent), less wages and Social Security, plus the retirement withdrawals that copied
# dependents hold and the survey half doesn't.
COLUMNS = [
    "self_employment_income_before_lsr", "taxable_interest_income", "qualified_dividend_income",
    "non_qualified_dividend_income", "tax_exempt_interest_income", "short_term_capital_gains",
    "long_term_capital_gains_before_response", "long_term_capital_gains_on_collectibles", "non_sch_d_capital_gains",
    "taxable_private_pension_income", "taxable_ira_distributions", "alimony_income", "alimony_expense",
    "salt_refund_income", "charitable_cash_donations", "charitable_non_cash_donations", "real_estate_taxes",
    "home_mortgage_interest", "investment_interest_expense", "investment_income_elected_form_4952",
    "student_loan_interest", "educator_expense", "qualified_tuition_expenses", "casualty_loss",
    "unreimbursed_business_employee_expenses", "traditional_ira_contributions_desired",
    "self_employed_pension_contributions_desired", "rental_income", "estate_income", "farm_income",
    "farm_operations_income", "farm_rent_income", "miscellaneous_income", "partnership_income", "s_corp_income",
    "partnership_self_employment_net_earnings", "qualified_bdc_income", "qualified_reit_and_ptp_income",
    "sstb_self_employment_income_before_lsr", "sstb_unadjusted_basis_qualified_property",
    "sstb_w2_wages_from_qualified_business", "unadjusted_basis_qualified_property", "w2_wages_from_qualified_business",
    "taxable_sep_distributions", "taxable_401k_distributions", "taxable_403b_distributions",
]
# The flag that decides whether each kind of business income can take the pass-through deduction goes with the income.
FLAGS = {
    "estate_income": "estate_income_would_be_qualified",
    "farm_operations_income": "farm_operations_income_would_be_qualified",
    "farm_rent_income": "farm_rent_income_would_be_qualified",
    "partnership_income": "partnership_s_corp_income_would_be_qualified",
    "rental_income": "rental_income_would_be_qualified",
    "self_employment_income_before_lsr": "self_employment_income_would_be_qualified",
    "sstb_self_employment_income_before_lsr": "sstb_self_employment_income_would_be_qualified",
}

# What the survey asked, for ``survey``: raw survey columns, the model's columns of that kind, and whether losses count.
# Wages are left out because copied dependents' wages already equal their survey wages.
ASKED = [
    (["SEMP_VAL"], ["self_employment_income_before_lsr", "sstb_self_employment_income_before_lsr"], False),
    (["INT_VAL"], ["taxable_interest_income", "tax_exempt_interest_income"], False),
    (["DIV_VAL"], ["qualified_dividend_income", "non_qualified_dividend_income"], False),
    (["CAP_VAL"], ["long_term_capital_gains_before_response", "short_term_capital_gains"], False),
    (["PNSN_VAL"], ["taxable_private_pension_income", "tax_exempt_private_pension_income"], False),
    (["DST_VAL1", "DST_VAL2", "DST_VAL1_YNG", "DST_VAL2_YNG"],
     ["taxable_ira_distributions", "taxable_sep_distributions", "taxable_401k_distributions",
      "taxable_403b_distributions", "tax_exempt_ira_distributions"], False),
    (["RNT_VAL"], ["rental_income"], True),
    (["FRSE_VAL"], ["farm_operations_income"], True),
    (["SS_VAL"], ["social_security_retirement", "social_security_disability", "social_security_survivors",
                  "social_security_dependents"], False),
]
# Amounts the step ties to the person's own wages or studies, which stay put under ``survey``.
OWN = ["educator_expense", "qualified_tuition_expenses", "casualty_loss", "traditional_ira_contributions_desired"]


# Deductions and other amounts paid, which ``drop_income`` leaves alone.
PAID = [
    "alimony_expense", "charitable_cash_donations", "charitable_non_cash_donations", "real_estate_taxes",
    "home_mortgage_interest", "investment_interest_expense", "investment_income_elected_form_4952",
    "student_loan_interest", "unreimbursed_business_employee_expenses", "self_employed_pension_contributions_desired",
]


def shortfalls(person, dependent, weight):
    """What copied dependents reported above what they hold, by the column it goes back to."""
    back = {}
    surveyed = (person["person_support_channel"].astype(str) != "puf_tax_detail") & (
        person["tax_unit_role_input"].astype(str) == "DEPENDENT")
    for raw, columns, losses in ASKED:
        reported = person[raw].astype(float).fillna(0).sum(axis=1)
        if losses:
            held = person[columns[0]].astype(float).fillna(0)
            short = reported - held.clip(lower=reported.clip(upper=0), upper=reported.clip(lower=0))
            back[columns[0]] = short.where(dependent & (short.abs() > 1), 0.0)
            continue
        reported = reported.clip(lower=0)
        short = (reported - person[columns].astype(float).fillna(0).sum(axis=1)).clip(lower=0)
        # Social Security goes to the type that dependents in the survey half mostly get.
        size = {c: float((person[c].astype(float).fillna(0) * weight)[surveyed].sum()) for c in columns}
        column = max(size, key=size.get) if raw == ["SS_VAL"] else columns[0]
        back[column] = short.where(dependent & (short > 1), 0.0)
    return back


def kept_under_survey(person, cap=False):
    """The amount of each column a copied dependent keeps when they go back to what they reported."""
    asked = {c for _, columns, _ in ASKED for c in columns}
    keep = {c: person[c].astype(float) if c in OWN else 0.0 * person[c].astype(float) for c in COLUMNS if c not in asked}
    for raw, columns, losses in ASKED:
        reported = person[raw].astype(float).fillna(0).sum(axis=1)
        held = person[columns].astype(float)
        if losses:
            low, high = reported.clip(upper=0), reported.clip(lower=0)
            keep[columns[0]] = held[columns[0]].fillna(0).clip(lower=low, upper=high) if cap else reported
            continue
        total = held.sum(axis=1)
        share = (reported.clip(lower=0) / total.where(total > 0)).clip(upper=1).fillna(1.0)
        share = share.where((total - reported.clip(lower=0)) > 1, 1.0)
        for c in columns:
            keep[c] = held[c] * share
    return keep


def check_rule(before, after, dependent, variant):
    """Stop unless every copied dependent ends where ``survey_cap``, ``drop_income`` or ``survey_back`` says."""
    for raw, columns, losses in ASKED:
        reported = before[raw].astype(float).fillna(0).sum(axis=1)
        reported = reported if losses else reported.clip(lower=0)
        a = before[columns].astype(float).fillna(0).sum(axis=1)[dependent]
        b = after[columns].astype(float).fillna(0).sum(axis=1)[dependent]
        r = reported[dependent]
        if variant == "survey_back":
            wrong = (b - r).abs() > 1.01
        else:  # never above the answer or the amount held, and never on the other side of zero
            wrong = (b.abs() > r.abs() + 1.01) | (b.abs() > a.abs() + 1.01) | (b * a < 0) | (b * r < 0)
        if wrong.any():
            raise SystemExit(f"{variant}: {int(wrong.sum())} dependents break the rule on {raw[0]}")
    if variant == "drop_income":
        for c in PAID:
            if not after[c].equals(before[c]):
                raise SystemExit(f"drop_income changed {c}")


def microcosm_rule(household, person, arm):
    """``person`` after one arm of Microcosm's tax_effect.py, its columns, and which people that arm can compare."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "microcosm"))
    from tax_effect import COLUMNS as THEIRS, KEYS, SIGNED, moved, places, survey_of, widened

    h = household.set_index("household_id")
    at = places(person[KEYS].reset_index(drop=True), person["person_household_id"].map(h["household_source_id"]).to_numpy())
    columns = [c for c in THEIRS if c in person.columns]
    inputs = {c: person[c].astype(float).fillna(0).to_numpy() for c in columns}
    kinds = widened(inputs, at, person["person_household_id"].map(h["household_weight"]).to_numpy(float))
    result = person.copy()
    for c in columns:
        new = moved(inputs[c], at, arm, c in SIGNED, survey_of(c, inputs), c in kinds)
        changed = new != inputs[c]
        if changed.any():
            result[c] = np.where(changed, new, person[c].astype(float).to_numpy())
    return result, columns, kinds, at["use"]


def move(household, person, variant):
    """``person`` with the misplaced amounts on each tax unit's head, and a summary."""
    if variant == "filers_all_wide":
        weight = person["person_household_id"].map(household.set_index("household_id")["household_weight"])
        copied = person["person_support_channel"].astype(str) == "puf_tax_detail"
        result, columns, kinds, matched = microcosm_rule(household, person, variant)
        check(person, result, person["person_tax_unit_id"], copied, weight, {c: 0.0 * weight for c in columns})
        note = {"kinds_moved_on_unmatched_copies": kinds, "matched_people": int(matched.sum())}
        half = lambda t, c: float(((t[c].astype(float) - person[c].astype(float)).abs() * weight).sum() / 2e9)
        note["moved_b"] = {c: half(result, c) for c in columns if half(result, c) > 0}
        # How far ``survey``, which reads each copy's own raw answers, is from Microcosm's filers_all where both apply.
        survey, _ = move(household, person, "survey")
        theirs = microcosm_rule(household, person, "filers_all")[0]
        apart = {c: ((survey[c].astype(float) - theirs[c].astype(float)).abs() * weight)[matched].sum() / 1e9 for c in columns}
        note["survey_against_filers_all_on_matched_people_b"] = {c: float(v) for c, v in apart.items() if v > 1e-6}
        note["survey_moved_on_matched_people_b"] = {
            c: float(((survey[c].astype(float) - person[c].astype(float)).abs() * weight)[matched].sum() / 1e9) for c in columns
        }
        return result, note
    unit = person["person_tax_unit_id"]
    role = person["tax_unit_role_input"].astype(str)
    copied = person["person_support_channel"].astype(str) == "puf_tax_detail"
    dependent = copied & (role == "DEPENDENT")
    first = ~person.duplicated("person_tax_unit_id")
    heads = person.index[role == "HEAD"]
    head_of = pd.Series(heads, index=unit[heads])
    if not head_of.index.is_unique or not unit.isin(head_of.index).all():
        raise SystemExit("every tax unit needs exactly one head")
    weight = person["person_household_id"].map(household.set_index("household_id")["household_weight"])
    result = person.copy()
    moved = {}
    if variant in ("survey", "survey_cap", "survey_back", "drop", "drop_income"):
        keep = kept_under_survey(person, cap=variant in ("survey_cap", "survey_back", "drop_income"))
    else:
        keep = {c: 0.0 * person[c].astype(float) for c in COLUMNS}
    if variant == "drop_income":
        keep.update({c: person[c].astype(float) for c in PAID})
    for column in keep:
        values = person[column].astype(float) - keep[column]
        take = dependent & (values != 0)
        if variant == "narrow":
            holders = (values != 0).groupby(unit).transform("sum")
            take &= first & (holders == 1)
        rows = person.index[take]
        if not len(rows):
            continue
        to = head_of[unit[rows]].to_numpy()
        new = person[column].astype(float)
        new[rows] = keep[column][rows]
        if variant not in ("drop", "drop_income"):
            new = new.add(pd.Series(values[rows].to_numpy(), index=to).groupby(level=0).sum(), fill_value=0.0)
        result[column] = new
        flag = FLAGS.get(column)
        if flag and variant not in ("drop", "drop_income"):
            result.loc[to[person.loc[rows, flag].to_numpy(bool)], flag] = True
        moved[column] = {
            "b": float((values * weight)[rows].sum() / 1e9),
            "abs_b": float((values.abs() * weight)[rows].sum() / 1e9),
            "people": int(len(rows)),
        }
    gain = {c: 0.0 * weight for c in keep}
    if variant in ("drop", "drop_income"):
        gain = {c: (keep[c] - person[c].astype(float)).where(dependent, 0.0) for c in keep}
    if variant == "survey_back":
        for c, short in shortfalls(person, dependent, weight).items():
            result[c] = result[c].astype(float) + short
            gain[c] = gain.get(c, 0.0 * weight) + short
        moved["shortfalls_returned_b"] = {c: float((g * weight).sum() / 1e9) for c, g in gain.items() if g.any()}
    check(person, result, unit, copied, weight, gain)
    if variant in ("survey_cap", "survey_back", "drop_income"):
        check_rule(person, result, dependent, variant)
    return result, moved


def check(before, after, unit, copied, weight, gain):
    """Only copied people change, and each tax unit's and the nation's totals change only by ``gain``."""
    columns = list(gain)
    assert before.index.equals(after.index) and list(before.columns) == list(after.columns)
    kept = [c for c in before.columns if c not in columns and c not in FLAGS.values()]
    assert before[kept].equals(after[kept])
    assert before[~copied].astype(object).equals(after[~copied].astype(object))
    for c in columns:
        a, b = before[c].astype(float) + gain[c], after[c].astype(float)
        assert np.allclose(a.groupby(unit).sum(), b.groupby(unit).sum(), rtol=1e-9, atol=1e-4), c
        assert np.isclose((a * weight).sum(), (b * weight).sum(), rtol=1e-9, atol=1), c


def main(source, out, variant):
    if variant not in ("base", "narrow", "survey", "survey_cap", "survey_back", "drop", "drop_income", "filers_all_wide", "wide"):
        raise SystemExit(f"unknown variant {variant}")
    note = {"variant": variant}
    if os.path.exists(f"{source}.json"):
        with open(f"{source}.json") as f:
            note["applied_first"] = json.load(f)
    shutil.copyfile(source, out)
    if variant != "base":
        with pd.HDFStore(out, "a") as st:
            person, note["moved"] = move(st["/household"], st["/person"], variant)
            st.put("/person", person, format="table")
        with pd.HDFStore(out, "r") as st:
            pd.testing.assert_frame_equal(st["/person"], person)
    with open(f"{out}.json", "w") as f:
        json.dump(note, f, indent=2)
    print(json.dumps(note, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:4])
