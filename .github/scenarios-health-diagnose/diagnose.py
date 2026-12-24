"""Explain a scenario's change in health spending, as national totals.

usage (from the repository root, each command in its own process):
  python diagnose.py collect baseline SCRATCH           one simulation; people's arrays go to SCRATCH
  python diagnose.py collect "Rapid / expansive" SCRATCH    one more, priced as the study prices it
  python diagnose.py tables baseline|LABEL SCRATCH OUT  totals from SCRATCH, written to OUT

SCRATCH holds people's records: keep it in the runner's temporary folder and never upload it. OUT
holds totals only, in people rounded to 1,000 and dollars rounded to $1 million, and no cell with
fewer than 30 sample records behind it: ``fold`` adds a smaller cell to others until none is left.
`tables` writes OUT first, then exits 1 if its totals differ from the study's run (expected.json).

The simulations, the shock, the prices and the payers' accounting are the study's own functions.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
YEAR = 2030
MIN_RECORDS = 30
#: $1 million: float32 rounding on a $977 billion total.
TOLERANCE_B = 1e-3

GROUPS = (
    "adult expansion",
    "parent",
    "child",
    "pregnant",
    "aged",
    "disabled",
    "other adults (ages 19-20, section 1115, state rules)",
)
#: policyengine-us's Medicaid categories. Those marked None are aged at 65 and over, disabled under 65.
CATEGORY_GROUP = {
    "ADULT": 0,
    "PARENT": 1,
    "INFANT": 2,
    "YOUNG_CHILD": 2,
    "OLDER_CHILD": 2,
    "PREGNANT": 3,
    "SSI_RECIPIENT": None,
    "SENIOR_OR_DISABLED": None,
    "MEDICALLY_NEEDY": None,
    "WORKING_DISABLED_BUY_IN": None,
    "HEALTHIER_MISSISSIPPI_WAIVER": None,
    "YOUNG_ADULT": 6,
    "SECTION_1115_MEC_ADULT": 6,
    "NONE": 6,
}
#: (name, who is counted, prefix of its arrays)
PROGRAMS = (
    ("Medicaid", "people", "medicaid"),
    ("CHIP", "people", "chip"),
    ("Medicare Savings Programs", "people", "msp"),
    ("Premium tax credit", "tax units", "ptc"),
    ("Basic Health Program", "tax units", "bhp"),
)
TIERED = ("NY", "VT")
FEW = {"withheld": f"fewer than {MIN_RECORDS} sample records in it or in what it would reveal"}


# --- One simulation ---------------------------------------------------------------


def medicaid_groups(category, age):
    """The index in GROUPS of each person's Medicaid category."""
    names, index = np.unique(np.asarray(category).astype(str), return_inverse=True)
    unknown = set(names.tolist()) - set(CATEGORY_GROUP)
    if unknown:
        raise ValueError(f"no group for the Medicaid categories {sorted(unknown)}")
    by_name = np.array([-1 if CATEGORY_GROUP[n] is None else CATEGORY_GROUP[n] for n in names.tolist()])
    group = by_name[index]
    return np.where(group >= 0, group, np.where(np.asarray(age) >= 65, 4, 5)).astype(np.int8)


def employer_coverage(get):
    """Whether each person has employer coverage, and the variable that says so.

    ``has_esi`` if the data hold it, else a premium an employer pays for the person, else nobody.
    """
    covered = get("has_esi", bool)
    if covered.any():
        return covered, "has_esi"
    covered = get("employer_sponsored_insurance_premiums") > 0
    return covered, "employer_sponsored_insurance_premiums > 0" if covered.any() else None


def person_arrays(sim, year, health_tanf, split_calls):
    """Each person's and tax unit's programs, after ``household_frame`` ran on ``sim``."""

    def get(name, kind=float):
        return np.asarray(sim.calculate(name, period=year), dtype=kind)

    # CHIP and Medicare Savings Programs that no government pays for, which the study leaves out.
    # Split by program with the study's own function: one program's shares at a time.
    if len(split_calls) != 1:
        raise RuntimeError(f"the study's accounting split shares {len(split_calls)} times, not once")
    (federal, costs, fcep, pregnant, state_rule), = split_calls

    def unfunded(program):
        alone = {k: v if k.startswith(program) else np.zeros_like(v) for k, v in costs.items()}
        _, fed, state = health_tanf.state_only_split(federal, alone, fcep, pregnant, state_rule)
        return fed + state

    age = get("age")
    out = {
        "person_id": get("person_id", np.int64),
        "age": age,
        "state": np.asarray(sim.calculate("state_code_str", period=year, map_to="person")).astype("U2"),
        "tax_unit": np.asarray(sim.populations["tax_unit"].members_entity_id, dtype=np.int64),
        "weight": np.asarray(sim.get_weights("medicaid_cost", year), dtype=float),
        "unit_weight": np.asarray(sim.get_weights("assigned_aca_ptc", year), dtype=float),
        "medicaid_group": medicaid_groups(
            sim.calculate("medicaid_category", period=year, decode_enums=True), age
        ),
        "medicaid_eligible": get("is_medicaid_eligible", bool),
        "medicaid_on": get("medicaid_enrolled", bool),
        "medicaid_cost": get("medicaid_cost"),
        "chip_on": get("chip_enrolled", bool),
        "chip_cost": get("chip") - unfunded("chip"),
        "msp_cost": get("msp_cost") - unfunded("msp"),
        "ptc_cost": get("assigned_aca_ptc"),
        "bhp_cost": get("basic_health_program"),
        "in_marketplace": get("pays_aca_premium", bool),
        "employer_coverage": employer_coverage(get)[0],
    }
    for name in ("msp", "ptc", "bhp"):
        out[f"{name}_on"] = out[f"{name}_cost"] > 0
    return out


def collect(label, scratch, factory=None, year=YEAR):
    """Run one simulation the study's way and save its arrays and totals in ``scratch``."""
    sys.path.insert(0, os.getcwd())
    from analysis import branch_arrays
    from analysis.policyengine_runtime import managed_us_microsimulation, run_with_deep_stack

    @branch_arrays.sharing_where_ported()
    def run():
        _collect(label, scratch, factory or managed_us_microsimulation, year)

    run_with_deep_stack(run)


def _collect(label, scratch, factory, year):
    from analysis import compute_ai_scenarios as runner
    from analysis import health_tanf

    os.makedirs(scratch, exist_ok=True)
    sim = factory()
    runner.count_tanf_once(sim, year)
    if label == "baseline":
        priced = sim
    else:
        (scenario,) = [s for s in runner.default_scenario_grid() if s.label == label]
        with open(os.path.join(scratch, "baseline.json")) as f:
            denominators = json.load(f)["medicaid_denominator_by_state"]
        priced, _ = runner.apply_ai_scenario(
            sim, runner._branch_name(scenario), scenario, year=year, labor_income_vars=runner.LABOR_INCOME_VARS
        )
        # As runner._scenario_health_frame prices its second branch. This run calculates nothing at
        # the branch's own prices, so it needs only one.
        health_tanf.price_medicaid_at_baseline(
            priced, health_tanf.medicaid_denominator_from_states(priced, denominators, year), year
        )

    calls, split = [], health_tanf.state_only_split

    def recording(*args):
        calls.append(args)
        return split(*args)

    health_tanf.state_only_split = recording
    try:
        frame = runner._health_frame(priced, year)
    finally:
        health_tanf.state_only_split = split
    if label != "baseline":
        health_tanf.check_enrollees_priced(priced, year)

    totals = health_tanf.national_totals(frame)
    states = health_tanf.state_totals(frame)
    record = {
        "label": label,
        "totals_b": {name: totals[key] / 1e9 for name, key in runner.HEALTH_LEVELS},
        "other_state_programs_b": totals["state_health_programs"] / 1e9,
        "states_health_spending_b": {code: row["health_total"] / 1e9 for code, row in states.items()},
    }
    if label == "baseline":
        record["medicaid_denominator_by_state"] = health_tanf.medicaid_denominator_by_state(sim, year)
        record["employer_coverage_from"] = employer_coverage(
            lambda name, kind=float: np.asarray(sim.calculate(name, period=year), dtype=kind)
        )[1]
    kind = "baseline" if label == "baseline" else "scenario"
    np.savez(os.path.join(scratch, f"{kind}.npz"), **person_arrays(priced, year, health_tanf, calls))
    with open(os.path.join(scratch, f"{kind}.json"), "w") as f:
        json.dump(record, f)


# --- Cells of 30 records or more --------------------------------------------------


def allowed(cell):
    """Whether every count of records behind a cell is 0 or at least MIN_RECORDS."""
    return all(n == 0 or n >= MIN_RECORDS for n in cell["records"].values())


def add_cells(cells):
    """The sum of cells: their counts of records and their values, key by key."""
    first = cells[0]
    return {part: {k: sum(c[part][k] for c in cells) for k in first[part]} for part in first}


def fold(cells):
    """[(names, cell)] with every cell ``allowed``, or None if even their sum isn't.

    Adds the cells that aren't allowed together, then the cell with the fewest records that makes
    the sum allowed (or, if no one cell does, the smallest, again and again). A total less the cells
    shown is then never a cell under 30 records.
    """
    left = {name: cell for name, cell in cells.items() if allowed(cell)}
    pooled = {name: cell for name, cell in cells.items() if name not in left}
    if not pooled:
        return [((name,), cell) for name, cell in cells.items()]
    while not allowed(add_cells(list(pooled.values()))):
        if not left:
            return None
        by_size = sorted(left, key=lambda name: sum(left[name]["records"].values()))
        makes = [n for n in by_size if allowed(add_cells([*pooled.values(), left[n]]))]
        # A cell with no records behind it hides nothing, so prefer one that has some.
        some = [n for n in by_size if any(left[n]["records"].values())]
        name = (makes or some or by_size)[0]
        pooled[name] = left.pop(name)
    return [((name,), cell) for name, cell in left.items()] + [
        (tuple(name for name in cells if name in pooled), add_cells(list(pooled.values())))
    ]


# --- Totals -----------------------------------------------------------------------


def people(value):
    return int(round(float(value), -3))


def billions(value):
    return round(float(value) / 1e9, 3) + 0.0


def average(cost, count):
    return int(round(cost / count)) if count else None


def level_cell(mask, cost, weight):
    return {
        "records": {"enrolled": int(mask.sum())},
        "values": {"count": float(weight[mask].sum()), "cost": float((cost * weight)[mask].sum())},
    }


def change_cell(on0, on1, cost0, cost1, weight):
    """One cell's flows. ``on0`` and ``on1`` say who is in the cell in each run."""
    enter, leave, stay = on1 & ~on0, on0 & ~on1, on0 & on1
    moved = stay & (np.abs(cost1 - cost0) > 0.01)

    def total(mask, cost=None):
        return float((weight if cost is None else weight * cost)[mask].sum())

    return {
        "records": {
            "before": int(on0.sum()),
            "after": int(on1.sum()),
            "changed": int((enter | leave | moved).sum()),
        },
        # ``shown_change`` leaves out the flows that have too few; the change itself stands.
        "flow_records": {
            "entering": int(enter.sum()),
            "leaving": int(leave.sum()),
            "staying": int(moved.sum()),
        },
        "values": {
            "before": total(on0),
            "after": total(on1),
            "entering": total(enter),
            "leaving": total(leave),
            "cost_before": total(on0, cost0),
            "cost_after": total(on1, cost1),
            "cost_entering": total(enter, cost1),
            "cost_leaving": total(leave, cost0),
            "cost_staying_change": total(stay, cost1 - cost0),
        },
    }


def split(v):
    """A cell's spending change as (enrollment, cost per enrollee), each at the two runs' average."""
    n0, n1, s0, s1 = v["before"], v["after"], v["cost_before"], v["cost_after"]
    if not n0 or not n1:
        return s1 - s0, 0.0
    c0, c1 = s0 / n0, s1 / n1
    return (n1 - n0) * (c0 + c1) / 2, (c1 - c0) * (n0 + n1) / 2


def flows_to_hide(cell):
    """Which of a cell's flows to leave out, so that no flow under 30 records can be worked out.

    The three flows' spending adds up to the cell's change. Few stayers at another cost hide with
    the leavers' spending, whose sum with theirs is all a reader can then get. Few entrants or
    leavers hide all three.
    """
    ok = {k: n == 0 or n >= MIN_RECORDS for k, n in cell["flow_records"].items()}
    if all(ok.values()):
        return "none"
    if ok["entering"] and ok["leaving"] and cell["flow_records"]["leaving"]:
        return "stayers"
    return "all"


def shown_change(cell, counts=True, hide=None):
    v = cell["values"]
    enrollment, price = split(v)
    hide = hide or flows_to_hide(cell)
    out = {
        "spending_before_b": billions(v["cost_before"]),
        "spending_after_b": billions(v["cost_after"]),
        "spending_change_b": billions(v["cost_after"] - v["cost_before"]),
        "spending_on_entrants_b": billions(v["cost_entering"]),
        "spending_on_leavers_b": billions(v["cost_leaving"]),
        "cost_change_of_those_who_stay_b": billions(v["cost_staying_change"]),
    }
    if counts:
        out = {
            "enrolled_before": people(v["before"]),
            "enrolled_after": people(v["after"]),
            "entering": people(v["entering"]),
            "leaving": people(v["leaving"]),
            "average_cost_before": average(v["cost_before"], v["before"]),
            "average_cost_after": average(v["cost_after"], v["after"]),
            "average_cost_of_entrants": average(v["cost_entering"], v["entering"]),
            "average_cost_of_leavers": average(v["cost_leaving"], v["leaving"]),
            **out,
            "change_from_enrollment_b": billions(enrollment),
            "change_from_cost_per_enrollee_b": billions(price),
        }
    few = ()
    if hide == "all":
        few = (
            "entering",
            "leaving",
            "average_cost_of_entrants",
            "average_cost_of_leavers",
            "spending_on_entrants_b",
            "spending_on_leavers_b",
            "cost_change_of_those_who_stay_b",
        )
    elif hide == "stayers":
        few = ("average_cost_of_leavers", "spending_on_leavers_b", "cost_change_of_those_who_stay_b")
    return {k: None if k in few else value for k, value in out.items()}


def rows(cells, shown, pooled=None):
    """``fold``'s cells under their names joined by " + ", or why there are none."""
    folded = fold(cells)
    if folded is None:
        return FEW
    return {
        " + ".join(names): (shown if len(names) == 1 or pooled is None else pooled)(cell)
        for names, cell in folded
    }


def program(arrays, prefix, unit):
    weight = arrays["weight" if unit == "people" else "unit_weight"]
    return arrays[f"{prefix}_on"], arrays[f"{prefix}_cost"], weight


def baseline_tables(a, record):
    def shown(cell):
        v = cell["values"]
        return {
            "enrolled": people(v["count"]),
            "spending_b": billions(v["cost"]),
            "average_cost": average(v["cost"], v["count"]),
        }

    def shown_pooled(cell):
        return {"spending_b": billions(cell["values"]["cost"])}

    on, cost, weight = program(a, "medicaid", "people")
    groups = {
        name: level_cell(on & (a["medicaid_group"] == i), cost, weight) for i, name in enumerate(GROUPS)
    }
    # Drop groups nobody is in: nothing stands behind them.
    groups = {k: c for k, c in groups.items() if c["records"]["enrolled"]}
    programs = {}
    for name, unit, prefix in PROGRAMS:
        cell = level_cell(*program(a, prefix, unit))
        if cell["records"]["enrolled"]:
            programs[f"{name} ({unit})"] = cell
    esi, eligible = a["employer_coverage"], a["medicaid_eligible"]
    return {
        "totals_b": {k: round(v, 3) for k, v in record["totals_b"].items()},
        "other_state_programs_b": round(record["other_state_programs_b"], 3),
        "programs": rows(programs, shown, shown_pooled),
        "medicaid_by_group": rows(groups, shown),
        "medicaid_eligible": people(weight[eligible].sum()),
        "employer_coverage_is_read_from": record["employer_coverage_from"],
        "people_with_employer_coverage_in_the_data": people(weight[esi].sum()) if esi.any() else None,
        "medicaid_enrollees_with_employer_coverage": rows(
            {
                "with employer coverage": level_cell(on & esi, cost, weight),
                "without": level_cell(on & ~esi, cost, weight),
            },
            shown,
        )
        if esi.any()
        else {"withheld": "the data hold no employer coverage"},
    }


def any_program(a):
    """Whether each person has any of PROGRAMS: for a tax unit's credit, as a member it covers."""
    ptc, bhp = a["ptc_on"][a["tax_unit"]], a["bhp_on"][a["tax_unit"]]
    return a["medicaid_on"] | a["chip_on"] | a["msp_on"] | (ptc & a["in_marketplace"]) | bhp


def in_unit(a, person):
    """Whether any member of each tax unit is flagged."""
    return np.bincount(a["tax_unit"], weights=person, minlength=len(a["unit_weight"])) > 0


def entrant_cell(mask, cost, weight):
    return {
        "records": {"entering": int(mask.sum())},
        "values": {"entering": float(weight[mask].sum()), "cost": float((cost * weight)[mask].sum())},
    }


def shown_entrants(cell):
    v = cell["values"]
    return {"entering": people(v["entering"]), "spending_b": billions(v["cost"])}


def scenario_tables(a, b, base, scen):
    """What changes from run ``a``, the baseline, to run ``b``."""
    for name in ("person_id", "age", "state", "tax_unit", "weight", "unit_weight", "employer_coverage"):
        if not np.array_equal(a[name], b[name]):
            raise ValueError(f"the two runs differ in {name}, so their people don't line up")
    covered = any_program(a)
    covered_unit = in_unit(a, covered)
    esi = a["employer_coverage"]
    tiered = np.isin(a["state"], TIERED)
    # A tax unit counts as having employer coverage, or a program, if any member does.
    # Each tax unit lies in one household, so in one state.
    tiered_unit = in_unit(a, tiered)

    change = 1e9 * (scen["totals_b"]["health_spending_b"] - base["totals_b"]["health_spending_b"])
    programs, employer, place_parts = {}, {}, {True: [], False: []}
    half_all, half_new, with_a_program = {}, {}, {}
    for name, unit, prefix in PROGRAMS:
        on0, cost0, weight = program(a, prefix, unit)
        on1, cost1, _ = program(b, prefix, unit)
        if not (on0 | on1).any():
            continue
        label = f"{name} ({unit})"
        programs[label] = change_cell(on0, on1, cost0, cost1, weight)
        enter = on1 & ~on0
        has_esi, before, place = (esi, covered, tiered) if unit == "people" else (
            in_unit(a, esi), covered_unit, tiered_unit
        )
        employer[label] = {
            "with employer coverage in the data": entrant_cell(enter & has_esi, cost1, weight),
            "without": entrant_cell(enter & ~has_esi, cost1, weight),
        }
        half_all[label] = entrant_cell(enter, cost1, weight)
        half_new[label] = entrant_cell(enter & ~before, cost1, weight)
        for where in (True, False):
            here = place == where
            place_parts[where].append(change_cell(on0 & here, on1 & here, cost0, cost1, weight))
        with_a_program[label] = entrant_cell(enter & before, cost1, weight)

    # Programs whose row blanks its entrants. Their other tables of flows are withheld, and if they
    # have 1 to 29 entrants in all, those stay in full in the half-enrollment lines, which would
    # otherwise give them away as the rest of a total.
    folded = fold(programs) or [(tuple(programs), None)]
    alone = {n[0] for n, c in folded if len(n) == 1 and c and flows_to_hide(c) != "all"}
    blank = [(n, c) for n, c in folded if c is None or flows_to_hide(c) == "all"]
    entrants_blank = sum(half_all[name]["records"]["entering"] for names, _ in blank for name in names)
    whole = [name for names, _ in blank for name in names] if 0 < entrants_blank < MIN_RECORDS else []
    halving = [name for name in programs if name not in whole]

    on0, cost0, weight = program(a, "medicaid", "people")
    on1, cost1, _ = program(b, "medicaid", "people")
    groups = {
        name: change_cell(
            on0 & (a["medicaid_group"] == i), on1 & (b["medicaid_group"] == i), cost0, cost1, weight
        )
        for i, name in enumerate(GROUPS)
    }
    groups = {k: c for k, c in groups.items() if c["records"]["before"] + c["records"]["after"]}
    enter, leave = on1 & ~on0, on0 & ~on1
    after = any_program(b)

    def halved(cells):
        if not halving:
            return FEW
        cell = add_cells([cells[name] for name in halving])
        if not allowed(cell):
            return FEW
        return {
            "spending_on_these_entrants_b": billions(cell["values"]["cost"]),
            "change_if_half_enroll_b": billions(change - cell["values"]["cost"] / 2),
        }

    def group_flows(run, mask, cost):
        return {
            name: entrant_cell(mask & (run["medicaid_group"] == i), cost, weight)
            for i, name in enumerate(GROUPS)
        }

    # Where the Medicaid line hides what leavers cost, the tables of leavers can't show it either,
    # and where it hides every flow, no table of entrants or leavers can.
    hide = flows_to_hide(change_cell(on0, on1, cost0, cost1, weight))
    medicaid_alone = "Medicaid (people)" in alone

    def flow_rows(cells, shown):
        return rows(cells, shown) if medicaid_alone else FEW

    def shown_leavers(cell):
        v = cell["values"]
        return {
            "leaving": people(v["entering"]),
            "spending_b": billions(v["cost"]) if hide == "none" else None,
        }

    def leavers_by_employer():
        if not esi.any():
            return {"withheld": "the data hold no employer coverage"}
        # Less the table of coverage after, this would give the leavers with another program by
        # employer coverage, so those cells must be allowed too.
        others = [entrant_cell(leave & after & e, cost0, weight) for e in (esi, ~esi)]
        if not all(allowed(cell) for cell in others):
            return FEW
        return flow_rows(
            {
                "with employer coverage in the data": entrant_cell(leave & esi, cost0, weight),
                "without": entrant_cell(leave & ~esi, cost0, weight),
            },
            shown_leavers,
        )

    newly = b["medicaid_eligible"] & ~a["medicaid_eligible"]
    takes = {
        "enroll": entrant_cell(newly & on1, cost1, weight),
        "don't enroll": entrant_cell(newly & ~on1, cost1, weight),
    }
    places = {
        "New York and Vermont": add_cells(place_parts[True]),
        "other states": add_cells(place_parts[False]),
    }
    # The two places add up to the nation, so what one hides the other must.
    hides = {flows_to_hide(c) for c in places.values()}
    place_hide = next(h for h in ("all", "stayers", "none") if h in hides)
    return {
        "health_spending_change_b": billions(change),
        "programs": rows(
            programs, shown_change, lambda c: shown_change(c, counts=False)
        ),
        "other_state_programs_change_b": billions(
            1e9 * (scen["other_state_programs_b"] - base["other_state_programs_b"])
        ),
        "medicaid_by_group": {
            "note": "Blank: too few sample records. Entering and leaving a group include people who stay on Medicaid in another group.",
            **rows(groups, shown_change),
        },
        "medicaid_entrants_by_group": flow_rows(group_flows(b, enter, cost1), shown_entrants),
        "medicaid_leavers_by_group": flow_rows(group_flows(a, leave, cost0), shown_leavers),
        "entrants_by_employer_coverage": {
            label: rows(cells, shown_entrants) if label in alone else FEW
            for label, cells in employer.items()
        }
        if esi.any()
        else {"withheld": "the data hold no employer coverage"},
        "medicaid_entrants_by_coverage_before": flow_rows(
            {
                "had another of these programs": entrant_cell(enter & covered, cost1, weight),
                "had none, with employer coverage in the data": entrant_cell(
                    enter & ~covered & esi, cost1, weight
                ),
                "had none, no employer coverage": entrant_cell(enter & ~covered & ~esi, cost1, weight),
            },
            shown_entrants,
        ),
        "medicaid_leavers_by_coverage_after": flow_rows(
            {
                "has another of these programs": entrant_cell(leave & after, cost0, weight),
                "has none, with employer coverage in the data": entrant_cell(
                    leave & ~after & esi, cost0, weight
                ),
                "has none, no employer coverage": entrant_cell(leave & ~after & ~esi, cost0, weight),
            },
            shown_leavers,
        ),
        "medicaid_leavers_by_employer_coverage": leavers_by_employer(),
        "people_newly_eligible_for_medicaid": flow_rows(takes, shown_entrants),
        "new_york_and_vermont": rows(
            places, lambda c: shown_change(c, counts=False, hide=place_hide)
        ),
        "if_half_of_entrants_enroll": {
            "note": "Takes away half of the spending on entrants and keeps the rest as simulated."
            + (f" Too few entrants to show, so left whole: {', '.join(whole)}." if whole else ""),
            "half of everyone who enters a program": halved(half_all),
            # Withheld too where the rest of the entrants would be a cell under 30.
            "half of those who had none of these programs before": halved(half_new)
            if halving and allowed(add_cells([with_a_program[name] for name in halving]))
            else FEW,
        },
    }


# --- Against the study's run ------------------------------------------------------


def near(what, got, want, failures):
    if not abs(got - want) <= TOLERANCE_B:
        failures.append(f"{what}: {got:.6f}, the study's run has {want:.6f}")


def level_failures(record, arrays, expected):
    """Differences in a baseline run from the study's, and in our programs from its total."""
    failures = []
    for name, want in expected["baseline"]["totals_b"].items():
        near(f"baseline {name}", record["totals_b"][name], want, failures)
    for name, want in expected["baseline"]["results_md_b"].items():
        if round(record["totals_b"][name], 1) != want:
            failures.append(f"baseline {name}: {record['totals_b'][name]:.3f}, RESULTS.md has {want}")
    for code, want in expected["baseline"]["medicaid_denominator_by_state"].items():
        got = record["medicaid_denominator_by_state"].get(code, 0.0)
        if not abs(got - want) <= 1e-6 * want:
            failures.append(f"baseline Medicaid denominator in {code}: {got}, the study's run has {want}")
    return failures + parts_failures(record, arrays)


def parts_failures(record, arrays):
    """The programs' spending must add up to the study's total and its premium tax credit."""
    failures, parts = [], record["other_state_programs_b"]
    for _, unit, prefix in PROGRAMS:
        on, cost, weight = program(arrays, prefix, unit)
        if (cost[~on] != 0).any() or not np.isfinite(cost).all():
            failures.append(f"{record['label']}: {prefix} costs money for people outside it")
        spending = float((cost * weight).sum()) / 1e9
        parts += spending
        if prefix == "ptc":
            near(f"{record['label']} premium tax credit", spending, record["totals_b"]["premium_tax_credit_b"], failures)
    near(f"{record['label']} programs added up", parts, record["totals_b"]["health_spending_b"], failures)
    return failures


def change_failures(base, scen, arrays, expected):
    want, failures = expected["scenarios"][scen["label"]], []
    got = {k: scen["totals_b"][k] - base["totals_b"][k] for k in base["totals_b"]}
    for name, value in want["changes_b"].items():
        near(f"{scen['label']} change in {name}", got[name], value, failures)
    if round(got["health_spending_b"], 1) != want["results_md_b"]:
        failures.append(
            f"{scen['label']}: {got['health_spending_b']:+.3f}, RESULTS.md has {want['results_md_b']:+}"
        )
    states = set(want["states_health_spending_change_b"])
    if states != set(scen["states_health_spending_b"]):
        failures.append(f"{scen['label']}: the states differ from the study's")
    for code in sorted(states & set(scen["states_health_spending_b"])):
        near(
            f"{scen['label']} {code}",
            scen["states_health_spending_b"][code] - base["states_health_spending_b"][code],
            want["states_health_spending_change_b"][code],
            failures,
        )
    return failures + parts_failures(scen, arrays)


def load(scratch, kind):
    with np.load(os.path.join(scratch, f"{kind}.npz"), allow_pickle=False) as f:
        arrays = {k: f[k] for k in f.files}
    with open(os.path.join(scratch, f"{kind}.json")) as f:
        return arrays, json.load(f)


def tables(label, scratch, out, expected):
    a, base = load(scratch, "baseline")
    failures = level_failures(base, a, expected)
    doc = {"label": label, "year": YEAR, "source": expected["source"], "baseline": baseline_tables(a, base)}
    if label != "baseline":
        b, scen = load(scratch, "scenario")
        if scen["label"] != label:
            raise SystemExit(f"{scratch} holds {scen['label']}, not {label}")
        doc["change"] = scenario_tables(a, b, base, scen)
        failures += change_failures(base, scen, b, expected)
    doc["differences_from_the_study"] = failures
    text = json.dumps(doc, indent=1)
    with open(out, "w") as f:
        f.write(text + "\n")
    print(text)
    for failure in failures:
        print("FAIL", failure)
    print(f"{len(failures)} failures" if failures else "CHECK PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    command, name, folder, *rest = sys.argv[1:]
    if command == "collect":
        collect(name, folder)
    elif command == "tables":
        with open(os.path.join(HERE, "expected.json")) as f:
            sys.exit(tables(name, folder, rest[0], json.load(f)))
    else:
        raise SystemExit(__doc__)
