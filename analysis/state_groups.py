"""Cut a data file into groups of whole states that each fit in a runner's memory.

The policyengine-us formulas a run in groups uses add up across households only
within a state (the Medicaid cost indices), so a simulation of whole states gives
every household what the whole country's simulation gives it. Three formulas
don't: two rank households over the country, and Medicaid's long-term-care income
test depends on which states are present. ``run_unit`` (the income shift) and
``run_scenario_unit`` (the 2030 scenarios) refuse them, run the groups one after
another and add them up. The few numbers they need from the whole country come
from ``national_constants``.

``cut`` writes, for each group, a data file policyengine-us loads and the row
that each of its households has in the source file, because some measures break
ties by row. It also numbers the survey households over the whole file: records
that copy one survey household count as one draw in a sampling interval.

It refuses a file with a missing state, with a unit whose members live in
different households, or with a state too large for one group.

Needs pandas and PyTables, not policyengine-us.
"""

from __future__ import annotations

import contextlib
import gc
import hashlib
import json
import os

import numpy as np
import pandas as pd

GROUPS = 20
#: A group's largest number of person records. A group of 50,000 peaks at about
#: 8 GB on policyengine-us 2.247.2, and memory grows by about 0.12 GB per 1,000.
MAX_PEOPLE = 85_000

#: The tables policyengine-us loads (``policyengine_us.data.dataset_schema``).
UNITS = ("household", "tax_unit", "spm_unit", "family", "marital_unit")
TIME_PERIOD = "_time_period"
#: FIPS codes of the 50 states and DC.
STATES = frozenset(set(range(1, 57)) - {3, 7, 14, 43, 52})

#: The person and household columns that name the survey household a record
#: came from.
SURVEY_YEAR = "source_year"
SURVEY_HOUSEHOLD = "household_source_id"
#: The tax unit that claims a person, which Medicaid looks up by id.
CLAIMANT = "medicaid_claiming_tax_unit_id"

PLAN = "plan.json"


def sha256(path):
    with open(path, "rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def check_work_dir(work_dir, output_dir):
    """``work_dir`` as one path without links, for the caller to use from here on.

    Refuses to keep household records in a folder whose files are uploaded. The
    path given won't do: ``out/link/..`` is one folder to the system and another
    once a program shortens it.
    """
    work, output = (os.path.realpath(folder or ".") for folder in (work_dir, output_dir))
    if os.path.commonpath([work, output]) == output:
        raise ValueError(
            f"--work-dir takes household records, so it can't be in {output}, "
            "where the output goes. Give a folder outside it"
        )
    return work


def plan_groups(people_by_state, groups=GROUPS, max_people=MAX_PEOPLE):
    """States in ``groups`` lists: largest state first, each into the smallest group so far."""
    if not 1 <= groups <= len(people_by_state):
        raise ValueError(f"can't make {groups} groups of {len(people_by_state)} states")
    sizes = [0] * groups
    members = [[] for _ in range(groups)]
    for state, people in sorted(people_by_state.items(), key=lambda item: (-item[1], item[0])):
        smallest = min(range(groups), key=lambda i: (sizes[i], i))
        members[smallest].append(int(state))
        sizes[smallest] += int(people)
    if max(sizes) > max_people:
        raise ValueError(
            f"a group would hold {max(sizes):,} people, over the limit of {max_people:,}: "
            "use more groups, or a larger machine if one state is over it alone"
        )
    return [sorted(states) for states in members]


def _unique_ids(table, column):
    ids = pd.Index(table[column])
    if not ids.is_unique or ids.hasnans:
        raise ValueError(f"{column} must be unique and never missing")
    return ids


def unit_households(person, tables):
    """The household row of each person and of each unit, by table name.

    Refuses people without a household, households without people, and a unit
    whose members live in more than one household or that has no members: a cut
    by state could split it.
    """
    households = _unique_ids(tables["household"], "household_id")
    home = households.get_indexer(person["person_household_id"])
    if (home < 0).any():
        raise ValueError("a person belongs to no household in the file")
    if len(np.unique(home)) != len(households):
        raise ValueError("a household has no people")
    _unique_ids(person, "person_id")
    rows = {"person": home, "household": np.arange(len(households))}
    for unit in UNITS[1:]:
        ids = _unique_ids(tables[unit], f"{unit}_id")
        member_of = ids.get_indexer(person[f"person_{unit}_id"])
        if (member_of < 0).any():
            raise ValueError(f"a person belongs to no {unit} in the file")
        lowest = np.full(len(ids), len(households))
        highest = np.full(len(ids), -1)
        np.minimum.at(lowest, member_of, home)
        np.maximum.at(highest, member_of, home)
        if (highest < 0).any():
            raise ValueError(f"a {unit} has no people")
        if (lowest != highest).any():
            raise ValueError(f"a {unit} crosses households")
        rows[unit] = lowest
    if CLAIMANT in person:
        claimant = pd.Index(tables["tax_unit"]["tax_unit_id"]).get_indexer(person[CLAIMANT])
        known = (claimant >= 0) & (person[CLAIMANT].to_numpy() > 0)
        if (rows["tax_unit"][claimant[known]] != home[known]).any():
            raise ValueError(f"{CLAIMANT} crosses households")
    return rows


def survey_households(person, household, home):
    """Each household's survey household, or None without its columns.

    Numbered from 0 in the order the file's people first name them. A resampling
    with a fixed seed depends on the numbers, and the published poverty interval
    numbers them this way. Refuses a missing name, which would draw unrelated
    households as one, and a household whose people name different years.
    """
    if SURVEY_YEAR not in person or SURVEY_HOUSEHOLD not in household:
        return None
    if person[SURVEY_YEAR].isna().any() or household[SURVEY_HOUSEHOLD].isna().any():
        raise ValueError("a household names no survey household")
    if (person[SURVEY_YEAR].groupby(home).nunique() > 1).any():
        raise ValueError(f"the people of one household have different {SURVEY_YEAR}s")
    first_person = np.full(len(household), len(person))
    np.minimum.at(first_person, home, np.arange(len(person)))
    keys = pd.MultiIndex.from_arrays(
        [person[SURVEY_YEAR].to_numpy()[first_person], household[SURVEY_HOUSEHOLD].to_numpy()]
    )
    in_order = np.argsort(first_person, kind="stable")
    numbers = np.empty(len(household), dtype=np.int64)
    numbers[in_order], _ = keys[in_order].factorize()
    return numbers


def _states_of(household):
    states = pd.to_numeric(household["state_fips"], errors="coerce").to_numpy(dtype=float)
    known = np.isin(states, sorted(STATES))
    lacking = sorted(STATES - {int(state) for state in np.unique(states[known])})
    if lacking or not known.all():
        # Not the values: a wrong column here could hold ids.
        raise ValueError(
            f"the file must hold the 50 states and DC: it lacks {lacking}, and "
            f"{int((~known).sum())} households name no state"
        )
    return states.astype(int)


def cut(source, folder, groups=GROUPS, max_people=MAX_PEOPLE):
    """Write the groups into ``folder`` and return the plan, which ``plan.json`` also holds.

    Each group gets ``group_NN.h5``, the data file, and ``group_NN.npz``, with
    each household's id, row in the source and survey household number. Records
    keep their order. A folder that already holds this cut is used as it is. If
    writing fails, no file of this cut stays.
    """
    source = os.path.abspath(source)
    digest = sha256(source)
    plan_path = os.path.join(folder, PLAN)
    if os.path.exists(plan_path):
        with open(plan_path) as saved:
            plan = json.load(saved)
        if (plan["source"]["sha256"], len(plan["groups"])) != (digest, groups):
            raise ValueError(f"{folder} holds another cut")
        return plan
    os.makedirs(folder, exist_ok=True)

    with pd.HDFStore(source, mode="r") as store:
        names = {key.strip("/") for key in store.keys()}
        lacking = sorted({"person", TIME_PERIOD, *UNITS} - names)
        if lacking:
            raise ValueError(f"the file has no {', '.join(lacking)} table")
        # policyengine-us reads no other table, so the groups leave them out.
        # A table of weights would mean a household counts in several states.
        left_out = sorted(names - {"person", TIME_PERIOD, *UNITS})
        if any("weight" in name.lower() for name in left_out):
            raise ValueError(f"the file holds weights in a table of their own: {left_out}")
        person = store["person"]
        tables = {unit: store[unit] for unit in UNITS}
        time_period = store[TIME_PERIOD]

    rows = unit_households(person, tables)
    states = _states_of(tables["household"])
    survey = survey_households(person, tables["household"], rows["person"])
    people = pd.Series(states[rows["person"]]).value_counts().to_dict()
    members = plan_groups(people, groups, max_people)
    group_of_state = {state: i for i, group in enumerate(members) for state in group}
    group_of_household = np.array([group_of_state[state] for state in states.tolist()])

    plan = {
        "source": {
            "name": os.path.splitext(os.path.basename(source))[0],
            "path": source,
            "sha256": digest,
        },
        "households": len(states),
        "people": len(person),
        "survey_households": None if survey is None else int(survey.max()) + 1,
        "tables_left_out": left_out,
        "groups": [],
    }
    stems = [os.path.join(os.path.abspath(folder), f"group_{i:02d}") for i in range(groups)]
    try:
        _write_groups(
            plan, members, stems, person, tables, time_period, rows, survey, group_of_household
        )
        with open(plan_path, "w") as out:
            json.dump(plan, out, indent=2)
    except BaseException:
        for path in [plan_path, *(stem + end for stem in stems for end in (".h5", ".npz"))]:
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)
        raise
    return plan


def _write_groups(
    plan, members, stems, person, tables, time_period, rows, survey, group_of_household
):
    """Write each group's two files and add it to ``plan``."""
    for i, (group, stem) in enumerate(zip(members, stems)):
        kept = np.flatnonzero(group_of_household == i)
        counts = {}
        with pd.HDFStore(f"{stem}.h5", mode="w") as out:
            for name, table in (("person", person), *tables.items()):
                part = table[group_of_household[rows[name]] == i].reset_index(drop=True)
                counts[name] = len(part)
                # Without index=False, PyTables indexes every column, which takes
                # longer than writing them and which nothing reads.
                out.put(
                    name, part, format="table", data_columns=True, index=False, track_times=False
                )
            out.put(TIME_PERIOD, time_period, format="table", track_times=False)
        if counts["marital_unit"] < 2:
            # policyengine-us pairs SSI spouses another way in a simulation
            # that holds one marital unit.
            raise ValueError(f"the group of states {group} is too small")
        np.savez(
            f"{stem}.npz",
            row=kept,
            household_id=tables["household"]["household_id"].to_numpy()[kept],
            **({} if survey is None else {"survey_household": survey[kept]}),
        )
        plan["groups"].append(
            {
                "file": f"{stem}.h5",
                "sha256": sha256(f"{stem}.h5"),
                "rows": f"{stem}.npz",
                "rows_sha256": sha256(f"{stem}.npz"),
                "states": group,
                "households": counts["household"],
                "people": counts["person"],
            }
        )
        gc.collect()


def delete(plan):
    """Delete the group files, which hold household records."""
    for group in plan["groups"]:
        for name in ("file", "rows"):
            if os.path.exists(group[name]):
                os.remove(group[name])
    folder = os.path.dirname(plan["groups"][0]["file"])
    if os.path.exists(os.path.join(folder, PLAN)):
        os.remove(os.path.join(folder, PLAN))
