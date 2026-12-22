"""Rerun the scenarios with incomes that grow at the per-capita rate. Copied into analysis/ by the workflow.

policyengine-us 1.764.6 grows each person's income by growth in a national total and also grows the weights by
population, so population growth counts twice (PolicyEngine/policyengine-us#9526, merged after 1.764.6). This divides
each national total by population where the data file is extended to later years, and changes nothing else.

usage: population_growth.py MODULE ARGS...   e.g. analysis.sep_scenarios --data D.h5 --output O.json --checkpoint C.jsonl
"""
import runpy
import sys

from policyengine_us.data import economic_assumptions

TOTALS = ("calibration.gov.cbo.", "calibration.gov.irs.soi.")
POPULATION = "calibration.gov.census.populations.total"
resolve = economic_assumptions._resolve_parameter
used = set()


def per_capita(parameters, path):
    total = resolve(parameters, path)
    if total is None or not path.startswith(TOTALS):
        return total
    if path not in used:
        used.add(path)
        print(f"per capita: {path}", flush=True)
    population = resolve(parameters, POPULATION)
    return lambda period: total(period) / population(period)


economic_assumptions._resolve_parameter = per_capita
sys.argv = sys.argv[1:]
runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
