"""What the 2030 scenarios do with each money column a data file stores.

The scenarios change labor and capital income. A data file stores some of that
income in pieces that policyengine-us reads apart from the total: partnership and
S corporation income, public and private pensions, the tips inside wages. A
scenario that changes only the total leaves every formula that reads a piece at
its baseline value. So each stored money column is on one list here:

- moved: the income the scenarios change;
- derived: what moves because that income does, by the same factor;
- held: other income, which stays at its baseline value;
- not income: expenses, assets, debts and the like.

``check_columns`` stops a run on a column that is on none of them, so that a
column a new data file adds is read by a person before any result uses it.

Usage, to list a file's money columns without running a simulation:
    python -m analysis.income_columns PATH.h5
"""

from __future__ import annotations

import re

import numpy as np

from .labor_inputs import (
    BUSINESS_WAGE_BILLS,
    LABOR_VARS,
    STORED_INPUT_SUFFIX,
    WAGE_COMPONENTS,
    WAGE_DEFERRALS,
)

#: The stored inputs that policyengine-us adds to make a capital total (``adds``).
CAPITAL_PARTS = {
    "long_term_capital_gains": ("long_term_capital_gains_before_response",),
    "partnership_s_corp_income": ("partnership_income", "s_corp_income"),
    "taxable_pension_income": (
        "taxable_public_pension_income",
        "taxable_private_pension_income",
    ),
}
#: Inputs that mark part of a capital total for some tax rules. Passive
#: partnership and S corporation income counts for the net investment income tax.
CAPITAL_SUBSETS = {
    "partnership_s_corp_income": ("passive_partnership_s_corp_income",),
}

#: What a total adds besides its stored inputs: responses to a policy, which are
#: zero in these static runs of current law.
RESPONSES = frozenset(
    {
        "capital_gains_behavioral_response",
        "employment_income_behavioral_response",
        "self_employment_income_behavioral_response",
        "sstb_self_employment_income_behavioral_response",
        "employer_payroll_tax_fixed_employer_cost_change",
    }
)

#: Capital income the scenarios change. Wider than the income shift's list, which
#: leaves out passthrough business income and taxable retirement distributions.
#: The Budget Lab counts both as capital: it splits passthrough profits between
#: the factors (``ai_scenarios.PASSTHROUGH_CAPITAL_SHARE``) and treats taxable
#: pension and IRA distributions as capital income in its decomposition.
CAPITAL_VARS = (
    "long_term_capital_gains",
    "short_term_capital_gains",
    "taxable_interest_income",
    "qualified_dividend_income",
    "non_qualified_dividend_income",
    "rental_income",
    "partnership_s_corp_income",
    "taxable_pension_income",
    "taxable_ira_distributions",
)

MOVED = frozenset(LABOR_VARS + CAPITAL_VARS)

DERIVED = frozenset(
    tuple(f"{name}{STORED_INPUT_SUFFIX}" for name in LABOR_VARS)
    + WAGE_COMPONENTS
    + WAGE_DEFERRALS
    + BUSINESS_WAGE_BILLS
    + tuple(part for parts in CAPITAL_PARTS.values() for part in parts)
    + tuple(part for parts in CAPITAL_SUBSETS.values() for part in parts)
)

#: Some of these mark part of the income that moves, for one tax rule: gains on
#: collectibles, interest on federal bonds. The scenarios have always held them, so
#: the tax rules that read only the marked part still see its baseline value.
#: Holding partners' net earnings from self-employment is a simplification. A
#: scenario moves a quarter of partnership and S corporation profits with capital
#: income and the rest with labor income (``ai_scenarios.PASSTHROUGH_CAPITAL_SHARE``).
#: The part that moves with labor could change partners' self-employment tax, and
#: the scenarios, the published ones included, leave that change out.
HELD = frozenset(
    """
    alimony_income boarder_income roomer_income debt_relief gambling_winnings
    illicit_income miscellaneous_income salt_refund_income strike_benefits
    tax_exempt_strike_benefits claim_of_right_repayment

    farm_income farm_operations_income farm_rent_income
    estate_income estate_royalty_income passive_estate_income
    estate_income_net_investment_income_adjustment

    partnership_self_employment_net_earnings
    eitc_passive_income_also_in_earned_income s_corp_shareholder_medicare_wages
    qualified_reit_and_ptp_income qualified_bdc_income

    tax_exempt_interest_income us_govt_interest_person us_bonds_for_higher_ed
    in_oos_municipal_obligation_interest_add_back
    investment_income_elected_form_4952 investment_income_form_4952

    collectibles_gain_or_loss long_term_capital_gains_on_collectibles
    long_term_capital_gains_on_small_business_stock
    long_term_capital_gains_on_assets_eligible_for_vt_exclusion
    non_sch_d_capital_gains schedule_d_capital_gain_distributions
    section_1202_gain unrecaptured_section_1250_gain
    unrecaptured_section_1250_gain_before_losses property_sales_net_capital_gain
    other_net_gain

    taxable_401k_distributions taxable_403b_distributions
    taxable_sep_distributions keogh_distributions taxable_roth_conversions
    tax_exempt_401k_distributions tax_exempt_403b_distributions
    tax_exempt_ira_distributions tax_exempt_sep_distributions
    savers_credit_relevant_able_distributions form_4972_lumpsum_distributions
    tax_exempt_private_pension_income tax_exempt_public_pension_income
    taxable_federal_pension_income csrs_retirement_pay pension_survivors
    noncovered_government_pension noncovered_other_pension
    retirement_benefits_from_ss_exempt_employment railroad_benefits
    amt_non_agi_income

    military_basic_pay military_retirement_pay military_retirement_pay_survivors
    military_service_income state_or_federal_salary hourly_wage
    self_employment_income_last_year employment_income_last_year
    puerto_rico_income specified_possession_income qualified_medicaid_waiver_payments
    dependent_care_employer_benefits

    social_security social_security_dependents social_security_disability
    social_security_retirement social_security_survivors
    social_security_dependents_reported social_security_disability_reported
    social_security_retirement_reported social_security_survivors_reported
    social_security_retirement_data_year_reported
    ssi_reported spm_unit_snap spm_unit_energy_subsidy
    spm_unit_school_lunch_subsidy fdpir housing_designated_welfare
    general_assistance gi_cash_assistance financial_assistance
    educational_assistance child_support_received workers_compensation
    unemployment_compensation pfml_benefits survivor_benefits veterans_benefits
    disability_benefits disability_benefits_before_minimum_retirement_age
    tax_exempt_disability_benefits total_disability_payments
    life_insurance_benefits
    spm_unit_net_income_reported spm_unit_total_income_reported
    """.split()
)

NOT_INCOME = frozenset(
    """
    casualty_loss gambling_losses early_withdrawal_penalty
    long_term_capital_gains_basis long_term_capital_loss_carryover
    qualified_retirement_penalty deceased_spousal_unused_exclusion_amount
    home_mortgage_interest investment_interest_expense student_loan_interest
    second_residence_mortgage_interest auto_loan_interest
    qualified_passenger_vehicle_loan_interest
    qualified_passenger_vehicle_loan_interest_person
    rent pre_subsidy_rent mortgage_payments care_and_support_payments_from_tax_filer
    home_equity net_worth personal_property
    esi_self_only_required_contribution esi_family_required_contribution
    medicare_part_b_premiums_reported
    excess_payroll_tax_withheld excess_withheld_payroll_tax unreported_payroll_tax
    amt_foreign_tax_credit foreign_tax_credit_potential recapture_of_investment_credit
    general_business_credit prior_year_minimum_tax_credit refundable_payroll_tax_credit
    other_credits net_premium_tax_credit foreign_housing_deduction
    foreign_earned_income_exclusion_amount foreign_housing_exclusion
    foreign_earned_income_exclusion_allocable_deductions
    foreign_earned_income_exclusion_disallowed_deductions
    claim_of_right_prior_year_tax_decrease
    actual_state_and_local_sales_tax major_purchase_sales_tax
    cbo_corporate_income_tax cbo_excise_tax
    investment_in_529_plan_indv k12_tuition_and_fees health_savings_account_ald
    health_savings_account_ald_person domestic_production_ald
    able_contributions_person new_clean_vehicle_msrp used_clean_vehicle_sale_price
    unadjusted_basis_qualified_property sstb_unadjusted_basis_qualified_property
    home_mortgage_points second_residence_mortgage_points
    care_and_support_costs broadband_cost phone_cost tax_preparation_fees
    homeowners_association_fees homeowners_insurance
    foreign_earned_income_exclusion first_home_mortgage_interest
    second_home_mortgage_interest heating_expense_person tuition_and_fees
    health_insurance_premiums_without_medicare_part_b
    self_employed_pension_contributions_desired snap_self_employment_income_expense
    household_rental_property_value household_rental_property_equity
    household_rental_property_debt
    prior_energy_efficient_home_improvement_credits
    prior_energy_efficient_window_credits
    heating_expense_last_year non_public_school_tuition cost_of_attending_college
    household_vehicles_value
    ct_section_179_expense_add_back in_section_179_expense_add_back
    in_nol_add_back in_tax_add_back in_other_add_backs
    oh_section_179_expense_add_back oh_other_add_backs
    in_bonus_depreciation_add_back oh_bonus_depreciation_add_back
    az_charitable_contributions_to_qualifying_charitable_organizations
    az_charitable_contributions_to_qualifying_foster_care_organizations
    ms_charitable_contributions_to_qualifying_foster_care_organizations
    other_limited_miscellaneous_deductions
    household_income_ami_ratio tax_unit_income_ami_ratio
    social_security_survivors_worker_benefit_ratio
    social_security_dependents_worker_benefit_ratio
    social_security_retirement_data_year social_security_retirement_data_year_age
    """.split()
)

#: Numbers the model gives no unit that aren't amounts of money.
NOT_MONEY = frozenset(
    """
    age family_id
    person_weight household_weight family_weight marital_unit_weight
    tax_unit_weight spm_unit_weight projected_year_reweighted
    person_count household_count tax_unit_count spm_unit_count
    pell_grant_months_in_school average_home_energy_use_in_state
    ky_service_credit_months_pre_1998 ky_service_credit_months_post_1997
    head_start_age_at_public_school_cutoff head_start_compulsory_school_age
    """.split()
)

#: Endings that name an expense, an asset, a debt or a tax.
NOT_INCOME_ENDING = re.compile(
    r"_(expenses?|expenditures|premiums|donations|donations_(non_)?50_pct_orgs"
    r"|contributions(_desired|_last_year)?|taxes|assets|debt|balance|value|equity)$"
)
#: Words that may name income, which an ending alone never excuses.
INCOME_WORD = re.compile(
    r"(^|_)(income|earn|wage|salar|gain|dividend|interest|distribution|pension"
    r"|retire|annuit|royalt|rental|benefit|compensation|profit|bonus|pay(_|$))"
)


def list_of(name):
    """The list a money column is on: moved, derived, held, not income, or None."""
    for label, names in (
        ("moved", MOVED),
        ("derived", DERIVED),
        ("held", HELD),
        ("not income", NOT_INCOME),
    ):
        if name in names:
            return label
    if NOT_INCOME_ENDING.search(name) and not INCOME_WORD.search(name):
        return "not income"
    return None


def _is_money(name, variable):
    """Whether a model variable is an amount of money, as far as the model says.

    policyengine-us gives some amounts no unit: railroad benefits in 1.764.6,
    state add-backs and the public use file's columns in 2.x. So a number
    without a unit counts as money unless ``NOT_MONEY`` names it.
    """
    if getattr(variable, "value_type", None) is not float:
        return False
    unit = getattr(variable, "unit", None)
    if unit is None:
        return name not in NOT_MONEY
    return "currency" in str(unit).lower()


def money_columns(system, names):
    """The ``names`` that a tax-benefit system defines as amounts of money."""
    variables = system.variables
    return sorted(
        name
        for name in set(names)
        if name in variables and _is_money(name, variables[name])
    )


def stored_columns(sim):
    """The inputs a simulation's data file stores; none for a stand-in."""
    if getattr(sim, "tax_benefit_system", None) is None:
        return []
    return money_columns(
        sim.tax_benefit_system, getattr(sim, "input_variables", None) or ()
    )


def check_columns(sim):
    """Refuse a simulation whose data stores a money column on no list here."""
    unlisted = [name for name in stored_columns(sim) if list_of(name) is None]
    if unlisted:
        raise ValueError(
            f"the data file stores {unlisted}, which analysis/income_columns.py "
            "doesn't list. Decide whether the scenarios move each one and add it "
            "to a list."
        )


def check_parts(sim):
    """Refuse a model that builds an income total from an input not listed here.

    Follows each total's ``adds`` to its inputs. The scenarios set a total and
    its listed parts, so an input missing here would stay at its baseline.
    """
    variables = getattr(getattr(sim, "tax_benefit_system", None), "variables", None)
    for total in sorted(MOVED) if variables else ():
        # Only labor income has a stored input the scenarios set by its suffix.
        stored = (f"{total}{STORED_INPUT_SUFFIX}",) if total in LABOR_VARS else ()
        parts = CAPITAL_PARTS.get(total, stored)
        queue = [total]
        while queue:
            for name in getattr(variables.get(queue.pop()), "adds", None) or ():
                if name in RESPONSES:
                    continue
                if name not in parts:
                    raise ValueError(
                        f"the model adds {name} to make {total}, and "
                        "analysis/income_columns.py doesn't list it as a part"
                    )
                queue.append(name)


def scale_parts(baseline, branch, year, total, factor):
    """Scale what ``baseline`` stores behind ``total`` by ``factor``, on ``branch``.

    ``factor`` is each person's own change in the total. Returns the names set.
    """
    variables = getattr(getattr(baseline, "tax_benefit_system", None), "variables", {})
    names = [
        name
        for name in CAPITAL_PARTS.get(total, ()) + CAPITAL_SUBSETS.get(total, ())
        if name in variables
    ]
    for name in names:
        values = np.asarray(baseline.calculate(name, period=year), dtype=float)
        branch.set_input(name, year, values * factor)
    return names


def main(argv=None):
    """Print each money column a file stores and the list it is on."""
    import argparse

    import pandas as pd
    from policyengine_us.system import system

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="a US data file with one table for each entity")
    args = parser.parse_args(argv)
    names = set()
    with pd.HDFStore(args.path, mode="r") as store:
        for table in store.keys():
            if table != "/_time_period":
                names.update(store.select(table, stop=0).columns)
    if not names:
        raise SystemExit(f"{args.path} holds no tables to read columns from")
    columns = money_columns(system, names)
    for name in columns:
        print(f"{list_of(name) or 'NOT LISTED':11s} {name}")
    unlisted = [name for name in columns if list_of(name) is None]
    print(f"{len(columns)} money columns, {len(unlisted)} not listed")
    return 1 if unlisted else 0


if __name__ == "__main__":
    raise SystemExit(main())
