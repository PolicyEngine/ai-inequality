"""2030 baseline and Rapid with wider wages, whole and in groups of states. Throwaway: the study's
own scenario code gets the national constant through a patch here, until it takes one itself.

usage (from the repository root, PYTHONPATH=.):
  scenario.py check DATA.h5 GROUPS WORK OUT       whole against groups, every number, exit 1 on a gap
  scenario.py constant PLAN.json CONSTANT.json    first pass over the plan's groups
  scenario.py group FILE.h5 CONSTANT.json SUMS.json COLUMNS.npz
"""
import gc
import json
import os
import subprocess
import sys

import numpy as np

from analysis import ai_scenarios as A
from analysis import branch_arrays, check_state_groups, health_tanf, national_constants, run_unit, state_groups
from analysis import compute_shift_sweep as sweep
from analysis.compute_decile_impacts import _decile_stats, baseline_deciles, impacts_table
from analysis.fiscal import net_fiscal_impact, revenue_components, state_revenue_components
from analysis.metrics import distribution_measures, result_series, result_sums, results, weighted_series
from analysis.policyengine_runtime import run_with_deep_stack

Y = 2030
SCENARIO = A.build_scenario("Rapid", inequality="expansive")
LAMBDA = SCENARIO.inequality_lambda
OWN_CONSTANT = A._labor_log_normalization
SIDES = ("0", "1")


def spread_sums(sim):
    """The two sums that set the wage spread's constant: w*y and w*y*(y^(lambda-1) - 1)."""
    _, y, w = A._labor_totals(sim, Y)
    kept = (y > 0) & (w > 0)
    income = w[kept] * y[kept]
    return {"income": float(income.sum()), "change": float((income * np.expm1((LAMBDA - 1) * np.log(y[kept]))).sum())}


def constant(plan, out):
    parts = [spread_sums(national_constants.simulate(g["file"], Y)) for g in plan["groups"]]
    total = national_constants.add_up(parts)
    value = float(-np.log1p(total["change"] / total["income"]))
    with open(out, "w") as f:
        json.dump({"lambda": LAMBDA, "log_constant": value, **total}, f)
    print("lambda", LAMBDA, "log constant", value, flush=True)


def simulate_sides(path, log_constant, end):
    """Baseline and scenario, one after the other. log_constant None lets the study compute its own."""
    sums, columns = {}, {}
    A._labor_log_normalization = OWN_CONSTANT if log_constant is None else (lambda values, weights, lam: log_constant)
    with branch_arrays.sharing_where_ported():
        for side in SIDES:
            sim = run_unit.refuse_cross_state_formulas(national_constants.simulate(path, end))
            branch = sim if side == "0" else A.apply_ai_scenario(sim, "rapid", SCENARIO, year=Y)[0]
            series = result_series(branch, Y)
            frame = health_tanf.household_frame(branch, Y)
            sums[side] = {
                "results": result_sums(series),
                "components": revenue_components(branch, year=Y, health_frame=frame),
                "states": state_revenue_components(branch, year=Y, health_frame=frame),
                "health_gaps": health_tanf.frame_gaps(frame),
            }
            columns["household_id"] = np.asarray(sim.calculate("household_id", period=Y))
            columns["weight"] = np.asarray(series["net_income"].weights, dtype=float)
            for name, key in (
                ("market_income", "market_income"),
                ("net_income", "net_income"),
                ("net_income_with_health", "net_income_including_health_benefits"),
            ):
                columns[f"{name}_{side}"] = np.asarray(series[key].values)
            del sim, branch, series, frame
            gc.collect()
    return sums, columns


def one(path, constant_path, sums_path, columns_path, end):
    log_constant = None
    if constant_path != "own":
        with open(constant_path) as f:
            log_constant = json.load(f)["log_constant"]
    sums, columns = simulate_sides(path, log_constant, end)
    np.savez(columns_path, **columns)
    with open(sums_path, "w") as f:
        json.dump(sums, f)


def published(sums, columns):
    """What the scenarios publish from these sums and columns, with the study's own functions."""
    deciles = baseline_deciles(columns["market_income_0"], columns["weight"])
    out = {"rows": [], "gaps": {}}
    for side in SIDES:
        health_tanf.check_national_gaps(sums[side]["health_gaps"])
        distribution = distribution_measures(
            *(weighted_series(columns[f"{n}_{side}"], columns["weight"]) for n in ("net_income", "net_income_with_health", "market_income"))
        )
        delta = net_fiscal_impact(sums[side]["components"], sums["0"]["components"])
        out["rows"].append(
            {
                **results(side, sums[side]["results"], distribution),
                "fiscal": sweep._fiscal_row(delta),
                "states": sweep._state_delta_rows(sums[side]["states"], sums["0"]["states"]),
            }
        )
    out["deciles"] = impacts_table(
        {int(s): _decile_stats(columns[f"net_income_{s}"].astype(float), columns["weight"], deciles) for s in SIDES}
    )
    # Dollar totals in the study's unit, so $1,000 is the limit for each.
    for row in out["rows"]:
        for key in [k for k in row if k.endswith(("_revenue", "_total"))]:
            row[f"{key}_b"] = row.pop(key) / 1e9
    return out


def check(data, groups, work, out):
    os.makedirs(work, exist_ok=True)
    data, work = os.path.abspath(data), os.path.abspath(work)

    def child(*args):
        subprocess.run([sys.executable, "-u", __file__, *args], check=True)

    def read(stem):
        with open(f"{stem}.json") as f, np.load(f"{stem}.npz", allow_pickle=False) as c:
            return json.load(f), {name: c[name] for name in c.files}

    child("whole", data, f"{work}/whole.json", f"{work}/whole.npz")
    plan = state_groups.cut(data, work, groups, max_people=sys.maxsize)
    child("constant", f"{work}/{state_groups.PLAN}", f"{work}/constant.json")
    parts, columns = [], []
    for i, group in enumerate(plan["groups"]):
        print(f"group {i + 1} of {groups}", flush=True)
        child("group", group["file"], f"{work}/constant.json", f"{work}/part_{i}.json", f"{work}/part_{i}.npz")
        sums, own = read(f"{work}/part_{i}")
        with np.load(group["rows"], allow_pickle=False) as rows:
            if not np.array_equal(rows["household_id"], own["household_id"]):
                raise SystemExit("other households than the cut's")
            own["row"] = rows["row"]
        parts.append(sums)
        columns.append(own)
    pooled = run_unit.pool(columns, plan["households"])
    added = {
        side: {
            **{k: national_constants.add_up([p[side][k] for p in parts]) for k in ("results", "components", "health_gaps")},
            "states": run_unit._join_states([p[side]["states"] for p in parts]),
        }
        for side in SIDES
    }
    whole_sums, whole_columns = read(f"{work}/whole")
    whole, grouped = published(whole_sums, whole_columns), published(added, pooled)
    run_unit.write_upload(whole, f"{out}/whole.json")
    run_unit.write_upload(grouped, f"{out}/grouped.json")
    if not np.array_equal(whole_columns["household_id"], pooled["household_id"]):
        raise SystemExit("the two runs hold different households, or another order")
    gap = max(
        float(np.abs(whole_columns[k].astype(float) - pooled[k].astype(float)).max())
        for k in pooled
        if k.endswith(SIDES)
    )
    return check_state_groups.report(whole, grouped, gap)


def main():
    command, *a = sys.argv[1:]
    if command == "check":
        sys.exit(1 if check(a[0], int(a[1]), a[2], a[3]) else 0)
    if command == "constant":
        with open(a[0]) as f:
            run_with_deep_stack(constant, json.load(f), a[1])
    elif command == "group":
        run_with_deep_stack(one, a[0], a[1], a[2], a[3], Y)
    elif command == "whole":
        run_with_deep_stack(one, a[0], "own", a[1], a[2], None)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
