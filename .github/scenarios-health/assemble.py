"""`python -m analysis.compute_ai_scenarios`, refusing to start a simulation. Same arguments."""
import functools
import os
import sys

sys.path.insert(0, os.getcwd())

from analysis import compute_ai_scenarios as runner  # noqa: E402


def refuse():
    raise SystemExit("a unit is missing from the shards' checkpoints")


runner.run_ai_scenarios = functools.partial(runner.run_ai_scenarios, microsim_factory=refuse)
sys.exit(runner.main())
