"""The probe before the full set: do the largest group and an average one fit the runner?

usage (from the repository root, PYTHONPATH=.):
  probe.py cut DATA.h5 GROUPS WORK         cut the file (run under unit.sh: its peak is a check)
  probe.py tasks WORK CONSTANTS.json       write the task files; prints "LABEL FILE" lines
  probe.py states WORK CONSTANTS.json      write a task for each group
  probe.py picks WORK                      prints "LABEL GROUP.h5" for the scenario's groups
  probe.py verdict UNITS.log               the limits; exit 1 if one is broken or a unit is missing
"""
import json
import re
import sys

from analysis import run_unit, state_groups

GB = 1024
#: label prefix: (most seconds, most MB of memory plus swap in use)
LIMITS = {
    "cut": (None, 14 * GB),
    "shift-largest": (14 * 60, 12 * GB),
    "shift-average": (14 * 60, 12 * GB),
    "pair-average": (15 * 60, 12 * GB),
    "scenario-largest": (15 * 60, 12 * GB),
    "scenario-average": (15 * 60, 12 * GB),
}


def picks(plan):
    """The group with the most people, and the one nearest the average."""
    size = [g["people"] for g in plan["groups"]]
    mean = sum(size) / len(size)
    return {"largest": size.index(max(size)), "average": min(range(len(size)), key=lambda i: abs(size[i] - mean))}


def plan_in(work):
    with open(f"{work}/{state_groups.PLAN}") as f:
        return json.load(f)


def main():
    command, *a = sys.argv[1:]
    if command == "cut":
        # The probe finds out what fits, so it sets no limit on a group's people.
        plan = state_groups.cut(a[0], a[2], int(a[1]), max_people=sys.maxsize)
        for g in plan["groups"]:
            print(g["states"], g["households"], "households", g["people"], "people")
    elif command == "tasks":
        plan = plan_in(a[0])
        with open(a[1]) as f:
            constants = json.load(f)
        chosen = picks(plan)
        for label, group, levels, intervals in (
            ("shift-largest", chosen["largest"], [100], False),
            ("shift-average", chosen["average"], [100], False),
            ("pair-average", chosen["average"], [0, 10], True),
        ):
            task = list(run_unit._group_tasks(plan, constants, levels, a[0], intervals, {}))[group]
            path = f"{a[0]}/{label}.task.json"
            with open(path, "w") as f:
                json.dump(task, f)
            print(label, path)
    elif command == "states":
        # One line a group: LABEL TASK.json GROUP.h5. The label carries the size.
        plan = plan_in(a[0])
        with open(a[1]) as f:
            constants = json.load(f)
        tasks = run_unit._group_tasks(plan, constants, [100], a[0], False, {})
        for group, task in zip(plan["groups"], tasks, strict=True):
            state = "-".join(f"{code:02d}" for code in group["states"])
            path = f"{a[0]}/state_{state}.task.json"
            with open(path, "w") as f:
                json.dump(task, f)
            print(f"fips{state}-{group['people']}-people", path, group["file"])
    elif command == "picks":
        plan = plan_in(a[0])
        for label, i in picks(plan).items():
            print(f"scenario-{label}", plan["groups"][i]["file"])
    elif command == "verdict":
        with open(a[0]) as f:
            log = f.read()
        found = {
            m[1]: (int(m[2]), int(m[3]), int(m[4]))
            for m in re.finditer(r"^UNIT (\S+) rc (\d+) after (\d+) s; peak in use (\d+) MB", log, re.M)
        }
        broken = 0
        for label, (seconds, megabytes) in LIMITS.items():
            if label not in found:
                print(f"MISSING {label}")
                broken += 1
                continue
            rc, took, peak = found[label]
            ok = rc == 0 and peak < megabytes and (seconds is None or took <= seconds)
            broken += not ok
            limit = "no time limit" if seconds is None else f"limit {seconds / 60:.0f} min"
            print(f"{'ok  ' if ok else 'OVER'} {label}: {took / 60:.1f} min ({limit}), {peak / GB:.1f} GB (limit {megabytes / GB:.0f}), rc {rc}")
        sys.exit(1 if broken else 0)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
