# Property tax sensitivity of the income-shift paper

The Microcosm national file behind the income-shift paper carries about half of homeowners' property tax
([PolicyEngine/microcosm#2242](https://github.com/PolicyEngine/microcosm/issues/2242)). This test asks how far the
paper's figures move once owners have it.

It runs the paper's own sweep, at commit 43841e7 and with the paper's package versions, on the paper's file as
published (`base`) and with two fills (`acs`, `survey`). `build_data.py` describes the fills. Each version runs on five
slices of one household in five, and the workflow also tries the whole file at the 10% shift.

The file has no mortgage payments, home insurance or association fees either, so owners' shelter costs in SNAP stay too
low in every version here.

## Checks, set before the first run

Trust the fills' results only if the runner reproduces the paper:

- `base full` gives the published figures at 0% and 10%: baseline federal revenue of $2,595.16B and an all-government
  change of −$151.858B, each within $0.01B, and rates within 0.0001.
- If the whole file doesn't fit on a runner, the mean of the five `base` slices comes within 1% of both dollar figures.
  A slice sets its own capital factor, so the mean won't match exactly.

Slices already carry five times the weight, so dollar figures combine by averaging. Gini coefficients, poverty rates and
decile changes don't average cleanly: read them from the whole-file runs, or give the range across slices.

The workflow uploads aggregates only. This branch is a record of the test; it isn't meant to merge.
