"""Split the sweep rerun's change from the published sweep into its sources.

The published sweep here is the one ``PUBLISHED_REF`` holds
(``src/data/shiftSweepData.json`` at that commit), not the one on main now. It
ran on the runtime and microdata the rerun pins: policyengine 5.0.1,
policyengine-us 1.764.6 and build p. Its code differed from the rerun's in three ways that move
results, before this branch counted TANF once and counted health coverage:

- each shifted branch spread its state's fixed Medicaid spending over that
  branch's own enrollees (``medicaid_slcsp_state_denominator``), where
  ``health_tanf.price_medicaid_at_baseline`` now gives every branch the
  baseline's cost per enrollee;
- it counted Head Start and Early Head Start in household net income, which
  ``policyengine_runtime.NET_INCOME_EXCLUDED_BENEFITS`` now leaves out;
- its shift set only the built labor variables, ``employment_income`` and
  ``self_employment_income``, so the formulas that read their stored
  ``*_before_lsr`` inputs saw pre-shift earnings (see ``labor_inputs``); it
  also left service-business income and the inputs that move with wages
  uncut (``labor_inputs.cut_labor``), which this diagnostic puts back too.

It needs that runtime: from policyengine-us 2.180.1 the model prices each
branch's Medicaid enrollees at the baseline itself, so no configuration here
can put back the published pricing. The December 2026 rerun on 2.201.4 has its
own decomposition.

From the repository root, on the pinned runtime:

    python -m analysis.diagnose_sweep_change run published OUT.json
    python -m analysis.diagnose_sweep_change run medicaid_at_baseline OUT.json
    python -m analysis.diagnose_sweep_change run head_start_excluded OUT.json
    python -m analysis.diagnose_sweep_change report RERUN.json PUBLISHED_RUN.json MEDICAID_AT_BASELINE_RUN.json HEAD_START_EXCLUDED_RUN.json [--published-ref REF]

``run`` runs ``run_shift_sweep`` at shifts of 0 and 10% with the published
code put back: ``published`` puts back all three differences,
``medicaid_at_baseline`` the last two and ``head_start_excluded`` only the
shift's. It saves the result with its decile impacts under
``metadata.baseline_facts``, where the sweep file keeps them. Under
``metadata.diagnose_configuration`` it counts the shifted branches whose
pricing stored the Medicaid denominator the sweep passed, those it left to
price over their own enrollees, and any other. ``report`` checks from each
run's metadata that its configuration took, and that the ``published`` run
reproduces the published sweep. It then splits the revenue, distribution and
decile changes at those shifts into steps that add up to them, in this order:
the reproduction gap (what the ``published`` run misses of the published
values, which for the deciles includes the published deciles' older
tie-breaking), pricing Medicaid at the baseline's cost per enrollee, excluding
Head Start, moving all the labor inputs (the stored values, service-business
income and what moves with wages), counting TANF once and counting health
coverage. Its field table starts from the ``published`` run instead.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import tempfile
from pathlib import Path

from .compare_shift_sweeps import _deciles_at, _load_old, earlier_state_total, earlier_total

SHIFT_LEVELS = (0.0, 0.1)
CONFIGURATIONS = {
    "published": {"medicaid_at_baseline": False, "count_head_start": True, "stored_labor_inputs": False},
    "medicaid_at_baseline": {"medicaid_at_baseline": True, "count_head_start": True, "stored_labor_inputs": False},
    "head_start_excluded": {"medicaid_at_baseline": True, "count_head_start": False, "stored_labor_inputs": False},
}
#: The runs in order. Each code step is the change from one run to the next,
#: and the last step is the change from the last run to the rerun.
RUNS = ("published", "medicaid_at_baseline", "head_start_excluded")
CODE_STEPS = (
    ("medicaid_at_baseline", "Medicaid priced at baseline"),
    ("head_start", "Head Start left out"),
    ("labor_inputs", "All labor inputs moved"),
)
#: The first step in each table: what the ``published`` run misses of the
#: published values. For the deciles it includes their older tie-breaking.
REPRODUCTION = "Reproduction gap"
HEAD_START = ["early_head_start", "head_start"]
#: A field moves in a step when it changes by more than this: $0.05B for
#: fields in $B, and 0.0001 for rates, shares and Gini coefficients.
SHOWN = {"b": 0.05, "rate": 1e-4}
#: The reproduction allows float noise only: $1,000 for fields in $B and
#: 1e-9 for the rest, plus one part in 10^12 of the value.
REPRODUCED = {"b": 1e-6, "rate": 1e-9}
#: Fields this branch redefined to count health coverage and TANF. The
#: published values match ``total_rev_change_published_definition_b`` and each
#: state's ``state_net_excluding_health_tanf_change_b``.
REDEFINED = ("total_rev_change_b", "revenue_change_b")
REDEFINED_STATE = ("state_net_change_b",)
DISTRIBUTION = (
    ("net_gini", "Net Gini"),
    ("net_gini_including_health_benefits", "Net Gini with health benefits"),
    ("market_gini", "Market Gini"),
    ("net_top_10_share", "Net top 10% share"),
    ("net_top_1_share", "Net top 1% share"),
    ("net_top_0_1_share", "Net top 0.1% share"),
    ("spm_poverty_rate", "SPM poverty rate"),
)


#: The labor income the published shift cut.
PUBLISHED_LABOR_VARS = ("employment_income", "self_employment_income")
#: What it did, for the record of a run that puts it back.
PUBLISHED_DESCRIPTION = (
    "Positive employment and self-employment income fall by the selected share, "
    "and the same weighted total goes to positive capital income: long- and "
    "short-term capital gains, taxable interest, qualified and non-qualified "
    "dividends, and rental income. We scale every positive amount by one common "
    "factor, so each person gains in proportion to the capital income they "
    "already receive, and losses stay as they are. Income from specified service "
    "businesses, tips, overtime premiums, retirement deferrals and business wage "
    "bills stay at their baseline values. We simulate current law with no "
    "behavioral responses."
)


def _price_medicaid_over_own_enrollees(branch, denominator, year):
    """The published sweep's pricing: a branch spreads its state's spending over its own enrollees."""
    return None


def _set_built_labor_income_only(baseline, branch, variable, year, values):
    """The published shift's step: set the built labor variable alone."""
    import numpy as np

    branch.set_input(variable, year, np.asarray(values, dtype=float))
    return None


def _published_cut_labor(baseline, branch, year, shift_pct):
    """The published shift's labor cut, in ``labor_inputs.cut_labor``'s form.

    It cut positive wages and ``self_employment_income`` alone, in the built
    variables only, and left service-business income and the inputs that move
    with wages as they were.
    """
    import numpy as np

    cuts = {}
    for variable in PUBLISHED_LABOR_VARS:
        result = baseline.calculate(variable, period=year)
        raw = np.asarray(result, dtype=float)
        cut = np.where(raw > 0, raw * shift_pct, 0.0)
        _set_built_labor_income_only(baseline, branch, variable, year, raw - cut)
        cuts[variable] = (cut, np.asarray(result.weights, dtype=float))
    return cuts


def _pricing_kind(branch, holder, held_before, denominator, year):
    """How a pricing call left a branch's Medicaid denominator: see ``configuration``."""
    import numpy as np

    if not holder.get_known_periods():
        return "own_enrollees"
    stored = holder.get_array(year, branch.branch_name)
    if held_before or stored is None:
        return "other"
    stored = np.asarray(stored)
    passed = np.asarray(denominator, dtype=float).astype(stored.dtype)
    return "baseline" if np.array_equal(stored, passed) else "other"


@contextlib.contextmanager
def configuration(name):
    """Put back the published code that ``name`` calls for while the block runs.

    It yields the configuration's settings with ``medicaid_pricing_calls``.
    Each time the sweep prices a shifted branch while the block runs, it reads
    the branch's Medicaid denominator. It counts the branch under ``baseline``
    if the pricing stored the denominator the sweep passed, under
    ``own_enrollees`` if the branch holds none, and under ``other`` if the
    branch held one before the pricing or holds a different one after it.
    """
    from . import (
        compute_shift_sweep,
        health_tanf,
        labor_capital_shift,
        policyengine_runtime,
        run_record,
    )

    settings = CONFIGURATIONS[name]
    saved = (
        health_tanf.price_medicaid_at_baseline,
        policyengine_runtime.NET_INCOME_EXCLUDED_BENEFITS,
        labor_capital_shift.cut_labor,
        compute_shift_sweep.LABOR_VARS,
        compute_shift_sweep.SHIFT_SWEEP_DESCRIPTION,
        run_record.LABOR_VARS,
    )
    calls = {"baseline": 0, "own_enrollees": 0, "other": 0}
    pricing = saved[0] if settings["medicaid_at_baseline"] else _price_medicaid_over_own_enrollees

    def counted_pricing(branch, denominator, year):
        holder = branch.get_holder(health_tanf.MEDICAID_DENOMINATOR)
        held_before = bool(holder.get_known_periods())
        result = pricing(branch, denominator, year)
        calls[_pricing_kind(branch, holder, held_before, denominator, year)] += 1
        return result

    try:
        health_tanf.price_medicaid_at_baseline = counted_pricing
        if settings["count_head_start"]:
            policyengine_runtime.NET_INCOME_EXCLUDED_BENEFITS = ()
        if not settings["stored_labor_inputs"]:
            labor_capital_shift.cut_labor = _published_cut_labor
            # The run records the labor income it cut, and totals it.
            compute_shift_sweep.LABOR_VARS = PUBLISHED_LABOR_VARS
            compute_shift_sweep.SHIFT_SWEEP_DESCRIPTION = PUBLISHED_DESCRIPTION
            run_record.LABOR_VARS = PUBLISHED_LABOR_VARS
        yield {**settings, "medicaid_pricing_calls": calls}
    finally:
        (
            health_tanf.price_medicaid_at_baseline,
            policyengine_runtime.NET_INCOME_EXCLUDED_BENEFITS,
            labor_capital_shift.cut_labor,
            compute_shift_sweep.LABOR_VARS,
            compute_shift_sweep.SHIFT_SWEEP_DESCRIPTION,
            run_record.LABOR_VARS,
        ) = saved


def run(name, out_path):
    """Run the sweep at 0 and 10% in configuration ``name``; save it to ``out_path``."""
    from .compute_decile_impacts import decile_impacts
    from .compute_shift_sweep import run_shift_sweep

    with tempfile.TemporaryDirectory(prefix="diagnose_sweep_change-") as folder:
        with configuration(name) as settings:
            result = run_shift_sweep(
                shift_levels=list(SHIFT_LEVELS), microdata_output_dir=folder
            )
        facts = result["metadata"].setdefault("baseline_facts", {})
        facts["decile_impacts"] = decile_impacts(folder)
    result["metadata"]["diagnose_configuration"] = {"name": name, **settings}
    Path(out_path).write_text(json.dumps(result, indent=2))
    return result


def _row(payload, shift_pct):
    return {row["shift_pct"]: row for row in payload["scenarios"]}[shift_pct]


def _kind(field):
    return "b" if field.endswith("_b") else "rate"


def _numbers(row):
    return {
        field: value
        for field, value in row.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        and field != "shift_pct"
    }


def _comparable(row):
    """A row's numbers, states included, on the published definitions."""
    numbers = _numbers(row)
    numbers["total_rev_change_published_definition_b"] = earlier_total(row)
    for field in REDEFINED:
        numbers.pop(field, None)
    for code, state in (row.get("state_deltas") or {}).items():
        values = _numbers(state)
        values["state_net_excluding_health_tanf_change_b"] = earlier_state_total(state)
        for field in REDEFINED_STATE:
            values.pop(field, None)
        numbers.update({f"state_deltas.{code}.{field}": value for field, value in values.items()})
    return numbers


def reproduction_gaps(published, published_run, shift_pcts=(0, 10)):
    """Each value the ``published`` run fails to reproduce, with both values.

    It compares every number both rows carry, each state's included, and
    compares the redefined totals on the published definition.
    """
    gaps = []
    for shift_pct in shift_pcts:
        before = _comparable(_row(published, shift_pct))
        again = _comparable(_row(published_run, shift_pct))
        for field in sorted(before.keys() & again.keys()):
            allowed = REPRODUCED[_kind(field)] + 1e-12 * abs(before[field])
            if abs(again[field] - before[field]) > allowed:
                gaps.append(
                    {
                        "shift_pct": shift_pct,
                        "field": field,
                        "published": before[field],
                        "reproduced": again[field],
                    }
                )
    return gaps


def _expected_pricing_calls(name, payload):
    """The pricing calls a run in configuration ``name`` makes: one per shifted branch."""
    shifted = sum(1 for row in payload["scenarios"] if row["shift_pct"])
    kind = "baseline" if CONFIGURATIONS[name]["medicaid_at_baseline"] else "own_enrollees"
    return {"baseline": 0, "own_enrollees": 0, "other": 0, kind: shifted}


def configuration_problems(runs):
    """Ways the runs' metadata show a configuration that didn't take.

    ``runs`` holds one run per name in ``RUNS``, in that order.
    """
    problems = []
    if len(runs) != len(RUNS):
        problems.append(f"{len(runs)} runs given, not {len(RUNS)}: {', '.join(RUNS)}")
    for payload, name in zip(runs, RUNS):
        excluded = [] if CONFIGURATIONS[name]["count_head_start"] else HEAD_START
        metadata = payload["metadata"]
        recorded = metadata.get("diagnose_configuration") or {}
        if recorded.get("name") != name:
            problems.append(f"the {name} run records configuration {recorded.get('name')!r}")
        calls, expected = recorded.get("medicaid_pricing_calls"), _expected_pricing_calls(name, payload)
        if calls != expected:
            problems.append(f"the {name} run records Medicaid pricing calls {calls}, not {expected}")
        bundle = metadata.get("policyengine_bundle") or {}
        if bundle.get("net_income_excluded_benefits") != excluded:
            problems.append(
                f"the {name} run left {bundle.get('net_income_excluded_benefits')} "
                f"out of net income, not {excluded}"
            )
    return problems


def _code_steps(values):
    """Each code step's change, from one run's value to the next's."""
    return {key: after - before for (key, _), before, after in zip(CODE_STEPS, values, values[1:])}


def total_steps(published, runs, rerun, shift_pct=10):
    """The net revenue change at ``shift_pct``, in $B, from the published sweep to the rerun."""
    totals = [earlier_total(_row(payload, shift_pct)) for payload in (*runs, rerun)]
    row = _row(rerun, shift_pct)
    steps = {
        "published": earlier_total(_row(published, shift_pct)),
        "reproduced": totals[0],
        "reproduction": totals[0] - earlier_total(_row(published, shift_pct)),
        **_code_steps(totals),
        "tanf_counted_once": row["tanf_in_state_benefits_change_b"],
        "health": -row["health_change_b"],
        "rerun": row["total_rev_change_b"],
    }
    explained = [key for key, _ in CODE_STEPS] + ["tanf_counted_once", "health"]
    steps["unexplained"] = steps["rerun"] - (
        steps["reproduced"] + sum(steps[name] for name in explained)
    )
    return steps


def field_steps(runs, rerun, shift_pct=10):
    """Every field a code step moves at ``shift_pct``."""
    numbers = [_numbers(_row(payload, shift_pct)) for payload in (*runs, rerun)]
    out = []
    for field in sorted(set.intersection(*(set(n) for n in numbers))):
        values = [n[field] for n in numbers]
        steps = _code_steps(values)
        if max(abs(change) for change in steps.values()) > SHOWN[_kind(field)]:
            out.append({"field": field, "reproduced": values[0], **steps, "rerun": values[-1]})
    return out


def distribution_steps(published, runs, rerun, shift_pct):
    """Each distribution measure at ``shift_pct``, step by step."""
    rows = [_row(payload, shift_pct) for payload in (published, *runs, rerun)]
    out = []
    for field, label in DISTRIBUTION:
        if any(row.get(field) is None for row in rows):
            continue
        values = [row[field] for row in rows]
        out.append(
            {
                "field": field,
                "label": label,
                "published": values[0],
                "reproduced": values[1],
                "reproduction": values[1] - values[0],
                **_code_steps(values[1:]),
                "rerun": values[-1],
            }
        )
    return out


def decile_steps(published, runs, rerun, shift_pct=10):
    """Each decile's change in mean net income at ``shift_pct``, in percent, step by step."""
    deciles = [_deciles_at(payload, shift_pct) for payload in (published, *runs, rerun)]
    out = []
    for decile in sorted(set.intersection(*(set(d) for d in deciles))):
        values = [d[decile]["pct_change"] for d in deciles]
        out.append(
            {
                "decile": decile,
                "published": values[0],
                "reproduction": values[1] - values[0],
                **_code_steps(values[1:]),
                "rerun": values[-1],
            }
        )
    return out


def _signed(value, spec):
    """``value`` with its sign, rounded first so float noise never prints -0."""
    digits = int(spec.rsplit(".", 1)[1].rstrip("f"))
    return f"{round(value, digits) + 0.0:+{spec}}"


def _header(names, label_column=True):
    """A table's header and alignment rows; numbers align right, a label column left."""
    align = ["---" if label_column and i == 0 else "---:" for i in range(len(names))]
    return ["| " + " | ".join(names) + " |", "|" + "|".join(align) + "|"]


def report(published, runs, rerun):
    """Markdown for the pull request."""
    labels = [label for _, label in CODE_STEPS]
    keys = [key for key, _ in CODE_STEPS]
    lines = []
    problems = configuration_problems(runs)
    gaps = reproduction_gaps(published, runs[0])
    if problems:
        lines += ["Configuration problems:", ""] + [f"- {problem}" for problem in problems] + [""]
    if gaps:
        lines += [f"The published configuration misses {len(gaps)} of the published values:", ""]
        lines += [
            f"- {gap['shift_pct']}%: `{gap['field']}` {gap['published']!r} published, {gap['reproduced']!r} reproduced"
            for gap in gaps
        ]
    else:
        lines.append(
            "The published configuration reproduces every published value it compares at "
            "0% and 10% (within $1,000, or 1e-9 for rates). It doesn't compare the deciles: "
            "their table's reproduction gap shows what it misses of them."
        )
    steps = total_steps(published, runs, rerun)
    lines += ["", "Net revenue change at a 10% shift ($B, 2026):", ""]
    lines += _header(
        ["Published", REPRODUCTION, *labels, "TANF counted once", "Health coverage", "Rerun"], False
    )
    lines.append(
        "| "
        + " | ".join(
            [f"{steps['published']:,.2f}"]
            + [
                _signed(steps[name], ",.2f")
                for name in ["reproduction", *keys, "tanf_counted_once", "health"]
            ]
            + [f"{steps['rerun']:,.2f}"]
        )
        + " |"
    )
    lines += [
        "",
        f"The steps leave ${_signed(steps['unexplained'], '.4f')}B unexplained.",
        "",
        f"Fields the first {len(CODE_STEPS)} steps move by more than $0.05B (or 0.0001) at 10%:",
        "",
    ]
    lines += _header(["Field", "Published configuration", *labels, "Rerun"])
    for row in field_steps(runs, rerun):
        spec = ",.2f" if _kind(row["field"]) == "b" else ".4f"
        lines.append(
            f"| `{row['field']}` | {row['reproduced']:{spec}} | "
            + " | ".join(_signed(row[key], spec) for key in keys)
            + f" | {row['rerun']:{spec}} |"
        )
    for shift_pct in (0, 10):
        lines += ["", f"Distribution at a {shift_pct}% shift:", ""]
        lines += _header(["Measure", "Published", REPRODUCTION, *labels, "Rerun"])
        for row in distribution_steps(published, runs, rerun, shift_pct):
            lines.append(
                f"| {row['label']} | {row['published']:.4f} | "
                + " | ".join(_signed(row[key], ".4f") for key in ["reproduction", *keys])
                + f" | {row['rerun']:.4f} |"
            )
    lines += ["", "Change in mean net income by decile at a 10% shift (%):", ""]
    lines += _header(["Decile", "Published", REPRODUCTION, *labels, "Rerun"], False)
    for row in decile_steps(published, runs, rerun):
        lines.append(
            f"| {row['decile']} | {row['published']:+.2f} | "
            + " | ".join(_signed(row[key], ".2f") for key in ["reproduction", *keys])
            + f" | {row['rerun']:+.2f} |"
        )
    return "\n".join(lines)


#: main just before this branch's sweep (a78aa97), whose site data hold the
#: published sweep. A fixed commit, since main holds the rerun once the branch
#: merges.
PUBLISHED_REF = "a78aa979a05d5be3028324ff2cc8fe0fd72ed346"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="run the sweep at shifts of 0 and 10%% in one configuration")
    run_parser.add_argument("configuration", choices=sorted(CONFIGURATIONS))
    run_parser.add_argument("out")
    report_parser = commands.add_parser("report", help="split the rerun's change into its sources")
    report_parser.add_argument("rerun")
    for name in RUNS:
        report_parser.add_argument(f"{name}_run", help=f"the {name} run's output")
    report_parser.add_argument(
        "--published-ref",
        default=PUBLISHED_REF,
        help="git ref whose site data hold the published sweep (default: main before this sweep, a78aa97)",
    )
    args = parser.parse_args(argv)
    if args.command == "run":
        run(args.configuration, args.out)
        return 0
    payloads = []
    for path in [args.rerun] + [getattr(args, f"{name}_run") for name in RUNS]:
        with open(path) as f:
            payloads.append(json.load(f))
    rerun, runs = payloads[0], payloads[1:]
    published = _load_old(None, args.published_ref)
    print(report(published, runs, rerun))
    if configuration_problems(runs) or reproduction_gaps(published, runs[0]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
