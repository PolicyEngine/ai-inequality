"""A small made-up US data file, stored the way Microcosm stores its national file.

Household tables by entity, one year, for tests that need a real engine to load a
file. No row describes anyone.
"""

import pandas as pd

#: A county for each state FIPS code used here.
COUNTIES = {6: "06037", 25: "25025", 34: "34013", 36: "36061", 48: "48201"}
YEAR = 2024
GROUPS = ("tax_unit", "spm_unit", "family", "marital_unit")


def write(path, people, year=YEAR):
    """Write ``people`` to ``path`` and return it as a string.

    ``people`` holds (household, state FIPS, age, columns) for each person, as
    ``test_health_tanf._people_dataset`` does. Each household is one unit of
    every kind, its first person heads the tax unit, and each stands for a
    million households.
    """
    from policyengine_us.data.dataset_schema import USSingleYearDataset

    persons, states, heads = [], {}, set()
    for i, (household, fips, age, columns) in enumerate(people):
        persons.append(
            {
                "person_id": i,
                "person_household_id": household,
                **{f"person_{group}_id": household for group in GROUPS},
                "age": float(age),
                "is_tax_unit_head": household not in heads,
                "is_tax_unit_dependent": household in heads and age < 18,
                **columns,
            }
        )
        heads.add(household)
        states[household] = fips
    persons = pd.DataFrame(persons)
    for column in persons:
        values = persons[column]
        flag = values.map(type).eq(bool).any()
        persons[column] = values.eq(True) if flag else values.fillna(0.0)
    ids = sorted(states)
    tables = {
        "person": persons,
        "household": pd.DataFrame(
            {
                "household_id": ids,
                "household_weight": 1e6,
                "state_fips": [states[i] for i in ids],
                "county_fips": [COUNTIES[states[i]] for i in ids],
            }
        ),
        **{group: pd.DataFrame({f"{group}_id": ids}) for group in GROUPS},
    }
    USSingleYearDataset(**tables, time_period=year).save(str(path))
    return str(path)
