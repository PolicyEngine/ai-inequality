"""How much could sampling move Rapid / proportional's poverty change? Copied into analysis/ by the workflow.

usage: poverty_noise.py one DATA.h5 baseline|rapid OUT.npz    (saves each person's status; stays on the runner)
       poverty_noise.py summary DATA.h5 BASELINE.npz RAPID.npz OUT.json    (weighted totals only)

The summary resamples survey households with their copies as one cluster. It covers sampling only: not the imputed
amounts, the weights' fit to targets or the model.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

DRAWS, SEED = 4000, 20261222


def one(data, which, out):
    from analysis import branch_arrays

    # The published runs calculate inside this. Without it, branches copy every cached array and the runner runs out of memory.
    with branch_arrays.sharing_where_ported():
        if not branch_arrays.metadata()["shared_until_first_read"]:
            raise SystemExit("branches don't share arrays on this core")
        calculate(data, which, out)


def calculate(data, which, out):
    from analysis.ai_scenarios import TARGET_YEAR, apply_ai_scenario, build_scenario
    from analysis.metrics import extract_results
    from analysis.policyengine_runtime import managed_us_microsimulation

    sim = managed_us_microsimulation(dataset=data, allow_unmanaged=True)
    if which == "rapid":
        sim, _ = apply_ai_scenario(sim, "rapid_noise", build_scenario("Rapid", inequality="proportional", realization_rate=1.0), year=TARGET_YEAR)
    # The published figure, to check this script against.
    rate = extract_results(sim, which, year=TARGET_YEAR)["spm_poverty_rate"]
    poor = sim.calculate("spm_unit_is_in_spm_poverty", map_to="person", period=TARGET_YEAR)
    household = sim.calculate("household_id", map_to="person", period=TARGET_YEAR)
    ours = np.average(np.array(poor.values, float), weights=np.array(poor.weights, float))
    if abs(ours - rate) > 1e-9:
        raise SystemExit(f"poverty is {ours} here and {rate} in extract_results")
    print(f"{which}: poverty {100 * rate:.4f}%", flush=True)
    np.savez(out, poor=np.array(poor.values, float), weight=np.array(poor.weights, float), household=np.array(household.values, np.int64))


def summary(data, base_path, rapid_path, out):
    base, rapid = np.load(base_path), np.load(rapid_path)
    for name in ("weight", "household"):
        assert np.array_equal(base[name], rapid[name]), name
    with pd.HDFStore(data, "r") as st:
        person = st["/person"][["person_household_id", "source_year"]]
        link = st["/household"].set_index("household_id")["household_source_id"]
    year = person.groupby("person_household_id")["source_year"].first()
    ids = pd.Series(base["household"])
    assert ids.isin(link.index).all() and ids.isin(year.index).all()
    cluster = pd.MultiIndex.from_arrays([ids.map(year), ids.map(link)]).factorize()[0]
    w, change = base["weight"], rapid["poor"] - base["poor"]
    n = cluster.max() + 1
    total = lambda x: np.bincount(cluster, x, minlength=n)
    weights, moved = total(w), total(w * change)
    point = 100 * moved.sum() / weights.sum()
    rng = np.random.default_rng(SEED)
    draws = np.empty(DRAWS)
    for i in range(DRAWS):
        times = np.bincount(rng.integers(0, n, n), minlength=n)
        draws[i] = 100 * (times * moved).sum() / (times * weights).sum()
    size = np.sort(np.abs(moved))[::-1] / weights.sum() * 100
    result = {
        "baseline_poverty_percent": 100 * (w * base["poor"]).sum() / w.sum(),
        "change_points": point,
        "leave_poverty_points": 100 * (w * (change < 0)).sum() / w.sum(),
        "enter_poverty_points": 100 * (w * (change > 0)).sum() / w.sum(),
        "clusters": int(n),
        "clusters_that_move": int((total((change != 0) * 1.0) > 0).sum()),
        "largest_cluster_points": float(size[0]),
        "ten_largest_clusters_points": float(size[:10].sum()),
        "standard_error_points": float(draws.std(ddof=1)),
        "interval_95_points": [float(x) for x in np.percentile(draws, [2.5, 97.5])],
        "share_of_draws_with_a_fall": float((draws < 0).mean()),
        "draws": DRAWS,
        "seed": SEED,
        "covers": "sampling of survey households with their copies; not imputation, calibration or model error",
        "run": os.environ["RUN_URL"],
        "analysis_commit": os.environ["ANALYSIS_COMMIT"],
    }
    with open(out, "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    {"one": one, "summary": summary}[sys.argv[1]](*sys.argv[2:])
