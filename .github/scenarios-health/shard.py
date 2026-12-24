"""Compute some of the published units, resuming the baseline another job computed.

usage: python shard.py INPUTS FAMILY CHECKPOINT MAX_NEW_UNITS   (run it from the repository root)

FAMILY is one of FAMILIES. Exits 3 while units are left and 0 once the checkpoint holds them all.
Each unit's key and numbers are the ones `python -m analysis.compute_ai_scenarios` gives it, so that
command, run on the shards' checkpoints put together, writes the whole output without a simulation.
"""
import os
import sys

sys.path.insert(0, os.getcwd())

from analysis import compute_ai_scenarios as runner  # noqa: E402

FAMILIES = ("baseline", "Slow", "Moderate", "Rapid", "realization", "capital_scope")


def settings(family):
    """The `run_ai_scenarios` arguments that leave out every other family's units."""
    if family not in FAMILIES:
        raise SystemExit(f"{family} isn't one of {', '.join(FAMILIES)}")
    return {
        "scenarios": [s for s in runner.default_scenario_grid() if s.name == family],
        "realization_sweep": runner.REALIZATION_SWEEP if family == "realization" else (),
        "include_capital_scope_sensitivity": family == "capital_scope",
    }


if __name__ == "__main__":
    inputs, family, checkpoint, units = sys.argv[1:]
    try:
        runner.run_ai_scenarios(
            **settings(family),
            input_version=inputs,
            checkpoint_path=checkpoint,
            max_new_units=int(units),
            verbose=True,
        )
    except runner.UnitBudgetExhausted:
        sys.exit(runner.EXIT_MORE_UNITS)
