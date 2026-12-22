"""Total the Additional Medicare Tax in one case, in $B. Copied into analysis/ by the workflow.

usage: medicare_tax.py DATA.h5 CASE OUT.json    CASE: baseline, or a Rapid wage spread, or shares_fixed
"""
import json
import sys

from analysis import branch_arrays
from analysis.ai_scenarios import TARGET_YEAR, apply_ai_scenario, build_scenario
from analysis.policyengine_runtime import managed_us_microsimulation

VARIABLES = ("additional_medicare_tax", "employee_social_security_tax", "employee_medicare_tax", "employer_social_security_tax",
             "employer_medicare_tax", "self_employment_tax", "employment_income")
data, case, out = sys.argv[1:]
with branch_arrays.sharing_where_ported():
    if not branch_arrays.metadata()["shared_until_first_read"]:
        raise SystemExit("branches don't share arrays on this core")
    sim = managed_us_microsimulation(dataset=data, allow_unmanaged=True)
    if case != "baseline":
        shape = {"hold_shares_fixed": True} if case == "shares_fixed" else {"inequality": case}
        sim, _ = apply_ai_scenario(sim, f"rapid_{case}", build_scenario("Rapid", realization_rate=1.0, **shape), year=TARGET_YEAR)
    totals = {v: float(sim.calculate(v, map_to="household", period=TARGET_YEAR).sum()) / 1e9 for v in VARIABLES}
print(case, totals, flush=True)
with open(out, "w") as f:
    json.dump(totals, f, indent=2)
