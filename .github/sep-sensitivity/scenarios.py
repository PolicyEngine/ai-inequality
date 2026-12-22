"""Run #108's October scenarios on one data file, resuming from a checkpoint. Copied into analysis/ by the workflow."""
import argparse
import functools
import json
import os
import sys
import time

from analysis.compute_ai_scenarios import EXIT_MORE_UNITS, UnitBudgetExhausted, run_ai_scenarios
from analysis.policyengine_runtime import managed_us_microsimulation

parser = argparse.ArgumentParser()
for name in ("--data", "--output", "--checkpoint"):
    parser.add_argument(name, required=True)
parser.add_argument("--max-new-units", type=int)
args = parser.parse_args()
try:
    result = run_ai_scenarios(
        verbose=True,
        checkpoint_path=args.checkpoint,
        max_new_units=args.max_new_units,
        input_version="v1.0.1",
        microsim_factory=functools.partial(managed_us_microsimulation, dataset=args.data, allow_unmanaged=True),
    )
except UnitBudgetExhausted:
    sys.exit(EXIT_MORE_UNITS)
with open(f"{args.data}.json") as f:
    data = json.load(f)
result["sensitivity"] = {
    "test": "specified service business income shocked as labor income",
    "data": data,
    "source_dataset": os.environ["SOURCE_URL"],
    "source_sha256": os.environ["SOURCE_SHA256"],
    "analysis_commit": os.environ["ANALYSIS_COMMIT"],
    "run": os.environ["RUN_URL"],
    "run_date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
with open(args.output, "w") as f:
    json.dump(result, f, indent=2, default=float)
