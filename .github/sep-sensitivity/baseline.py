"""National current-law totals for 2026 on one data file, to compare with Microcosm's run of the same test.

usage: baseline.py DATA.h5 OUT.json   (prints and saves totals only)
"""
import hashlib
import importlib.metadata
import json
import os
import sys
import time

from policyengine_us import Microsimulation

YEAR = 2026
NAMES = (
    "taxable_sep_distributions", "taxable_retirement_distributions", "adjusted_gross_income", "income_tax",
    "income_tax_before_refundable_credits", "income_tax_main_rates", "dependent_income_tax", "state_income_tax",
    "household_market_income", "household_net_income", "household_benefits", "household_tax",
    "household_tax_before_refundable_credits", "household_refundable_tax_credits", "household_state_benefits",
    "employee_payroll_tax", "self_employment_tax", "snap", "ssi", "tanf", "wic", "free_school_meals",
    "reduced_price_school_meals", "social_security", "spm_unit_capped_housing_subsidy", "eitc", "refundable_ctc",
    "aca_ptc", "medicaid", "state_refundable_credits", "local_income_tax",
)
data, out = sys.argv[1:3]
try:
    sim = Microsimulation(dataset=data, dataset_end_year=YEAR)
except TypeError:
    sim = Microsimulation(dataset=data)
known = sim.tax_benefit_system.variables
with open(data, "rb") as f:
    sha = hashlib.file_digest(f, "sha256").hexdigest()
result = {
    "year": YEAR,
    "totals_b": {n: float(sim.calculate(n, YEAR).sum()) / 1e9 for n in NAMES if n in known},
    "not_in_this_model": [n for n in NAMES if n not in known],
    "data_sha256": sha,
    "data": json.load(open(f"{data}.json")),
    "packages": {n: importlib.metadata.version(n) for n in ("policyengine-us", "policyengine-core", "spm-calculator")},
    "source_sha256": os.environ["SOURCE_SHA256"],
    "run": os.environ["RUN_URL"],
    "run_date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
with open(out, "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
