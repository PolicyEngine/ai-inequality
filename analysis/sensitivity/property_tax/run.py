"""Run the paper's shift sweep on one data file. usage: run.py DATA.h5 LEVELS OUT.json

LEVELS is comma-separated percentages. The household microdata the decile table needs goes to a temporary folder and is
deleted; OUT.json holds aggregates only.
"""

import functools
import importlib.metadata
import json
import os
import resource
import sys
import tempfile
import time

from analysis.compute_decile_impacts import decile_impacts
from analysis.compute_shift_sweep import run_shift_sweep
from analysis.policyengine_runtime import managed_us_microsimulation, run_with_deep_stack

data, levels, out = sys.argv[1:4]
start = time.time()
with tempfile.TemporaryDirectory() as folder:
    result = run_with_deep_stack(
        run_shift_sweep,
        shift_levels=[int(x) / 100 for x in levels.split(",")],
        microsim_factory=functools.partial(managed_us_microsimulation, dataset=data, allow_unmanaged=True),
        verbose=True,
        microdata_output_dir=folder,
    )
    result["metadata"].setdefault("baseline_facts", {})["decile_impacts"] = decile_impacts(folder)
result["sensitivity"] = {
    "test": "property tax, PolicyEngine/microcosm#2242",
    "data": json.load(open(f"{data}.json")),
    "source_dataset": os.environ["SOURCE_URL"],
    "source_sha256": os.environ["SOURCE_SHA256"],
    "acs_file_sha256": os.environ["HUS_SHA256"],
    "analysis_commit": os.environ["ANALYSIS_COMMIT"],
    "run": os.environ.get("RUN_URL"),
    "run_date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "packages": {
        n: importlib.metadata.version(n)
        for n in ("policyengine", "policyengine-us", "policyengine-core", "spm-calculator", "microdf-python")
    },
    "seconds": round(time.time() - start),
    "peak_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2),
}
with open(out, "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps({k: v for k, v in result["sensitivity"].items() if k != "data"}, indent=2))
