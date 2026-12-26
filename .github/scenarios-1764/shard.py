"""Compute the Rapid scenarios one way, resuming the baseline another job computed.

usage: python shard.py VARIANT CHECKPOINT MAX_NEW_UNITS   (run it from the repository root)

VARIANT is one of:
  baseline    the baseline alone
  totals      the shock sets each income total and leaves what goes with it, as the saved run did
  parts       ... and the stored parts of the capital totals
  all         the code as it is: ... and tips, overtime premium, deferrals and business wage bills

Units have the same keys in every variant, so give each variant its own checkpoint file.
Exits 3 while units are left and 0 once the checkpoint holds them all.
"""
import os
import sys

sys.path.insert(0, os.getcwd())

from analysis import ai_scenarios  # noqa: E402
from analysis import compute_ai_scenarios as runner  # noqa: E402

LEFT_OUT = {
    "baseline": (),
    "totals": ("scale_parts", "move_with_labor"),
    "parts": ("move_with_labor",),
    "all": (),
}


def leave_out(variant):
    """Make the steps this variant leaves out set nothing."""
    for name in LEFT_OUT[variant]:
        getattr(ai_scenarios, name)  # fails if the code renames the step
        setattr(ai_scenarios, name, lambda *args, **kwargs: [])


if __name__ == "__main__":
    variant, checkpoint, units = sys.argv[1:]
    leave_out(variant)
    grid = runner.default_scenario_grid() if variant != "baseline" else []
    try:
        runner.run_ai_scenarios(
            scenarios=[s for s in grid if s.name == "Rapid"],
            realization_sweep=(),
            include_capital_scope_sensitivity=False,
            checkpoint_path=checkpoint,
            max_new_units=int(units),
            verbose=False,  # the log is public, and the table prints poverty
        )
    except runner.UnitBudgetExhausted:
        sys.exit(runner.EXIT_MORE_UNITS)
