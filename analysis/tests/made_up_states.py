"""Made-up households in every state, for the tests of a run in groups of states.

Random draws with a fixed seed. Nothing here comes from a survey.
"""

import numpy as np
import pandas as pd

from analysis.state_groups import STATES, TIME_PERIOD, UNITS

#: States where policyengine-us needs a county, and one of their counties.
COUNTIES = {2: "02013", 6: "06037", 9: "09001", 36: "36061", 46: "46003"}

#: Income by variable: the share of adults who have it, and its scale in dollars.
INCOMES = {
    "taxable_interest_income": (0.3, 2e3),
    "qualified_dividend_income": (0.15, 6e3),
    "non_qualified_dividend_income": (0.15, 2e3),
    "long_term_capital_gains_before_response": (0.1, 2e4),
    "short_term_capital_gains": (0.05, 3e3),
    "rental_income": (0.05, 1e4),
    "taxable_private_pension_income": (0.1, 2e4),
    "taxable_ira_distributions": (0.05, 1.5e4),
    "partnership_income": (0.03, 5e4),
}


def tables(households=600, seed=0):
    """The six tables policyengine-us loads. Each state gets at least two households."""
    r = np.random.default_rng(seed)
    fips = np.array(sorted(STATES))
    states = np.concatenate([fips, fips, r.choice(fips, households - 2 * len(fips))])
    r.shuffle(states)
    adults = r.integers(1, 3, households)
    size = adults + r.choice([0, 0, 0, 1, 2, 3], households)
    home = np.repeat(np.arange(households), size)
    position = np.concatenate([np.arange(n) for n in size])
    adult = position < adults[home]
    people = len(home)
    age = np.where(adult, r.integers(20, 90, people), r.integers(0, 18, people))
    works = adult & (age < 70) & (r.random(people) < 0.75)

    def some(rows, share, amounts):
        return np.where(rows & (r.random(people) < share), np.round(amounts, 2), 0.0)

    # Adults share a marital unit; each child has one of their own.
    _, marital = np.unique(home * 100 + np.where(adult, 0, position + 1), return_inverse=True)
    person = {"person_id": np.arange(people) + 1}
    for unit in ("household", "tax_unit", "spm_unit", "family"):
        person[f"person_{unit}_id"] = home + 1
    person |= {
        "person_marital_unit_id": marital + 1,
        "age": age.astype(float),
        "is_female": r.random(people) < 0.5,
        "employment_income_before_lsr": some(works, 1, np.exp(r.normal(10.6, 0.9, people))),
        "self_employment_income_before_lsr": some(works, 0.1, r.normal(2e4, 3e4, people)),
        "sstb_self_employment_income_before_lsr": some(works, 0.03, r.uniform(1e4, 2e5, people)),
        "tip_income": some(works, 0.05, r.uniform(500, 5e3, people)),
        "social_security_retirement": some(age >= 66, 1, r.uniform(8e3, 3e4, people)),
        "has_esi": works & (r.random(people) < 0.6),
        "immigration_status_str": np.where(r.random(people) < 0.04, "UNDOCUMENTED", "CITIZEN"),
        "is_disabled": adult & (r.random(people) < 0.08),
        "takes_up_medicaid_if_eligible": r.random(people) < 0.9,
        # Two survey years, and survey households that several records copy.
        "source_year": np.repeat(r.integers(2022, 2024, households), size),
    }
    for variable, (share, scale) in INCOMES.items():
        amounts = r.exponential(scale, people) * np.exp(r.normal(0, 1, people))
        if variable == "short_term_capital_gains":
            amounts = amounts * r.choice([-1, 1], people)
        person[variable] = some(adult, share, amounts)

    made = {unit: pd.DataFrame({f"{unit}_id": np.arange(households) + 1}) for unit in UNITS}
    made["marital_unit"] = pd.DataFrame({"marital_unit_id": np.arange(marital.max() + 1) + 1})
    made["household"]["state_fips"] = states
    made["household"]["county_fips"] = [COUNTIES.get(s, f"{s:02d}001") for s in states.tolist()]
    made["household"]["household_weight"] = np.round(r.uniform(2e4, 4e5, households), 6)
    made["household"]["household_source_id"] = r.integers(0, households // 3, households)
    made["spm_unit"]["takes_up_snap_if_eligible"] = r.random(households) < 0.8
    made["spm_unit"]["spm_unit_pre_subsidy_childcare_expenses"] = np.where(
        size > adults, np.round(r.exponential(3e3, households), 2), 0.0
    )
    made["tax_unit"]["takes_up_eitc"] = r.random(households) < 0.85
    return {"person": pd.DataFrame(person), **made}


def write(path, made, year=2024):
    """Save the tables as a data file policyengine-us loads."""
    with pd.HDFStore(path, mode="w") as store:
        for name, table in made.items():
            store.put(name, table, format="table", data_columns=True, track_times=False)
        store.put(TIME_PERIOD, pd.Series([year]), format="table", track_times=False)
    return str(path)
