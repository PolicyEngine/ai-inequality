"""The rules on what a rerun's results let the pages and papers say."""

import copy
import json
from pathlib import Path

import pytest

from analysis import conclusion_rules as rules
from analysis import join_scenario_units
from analysis.compare_runs import PAYROLL, SCENARIOS, STATE_PAYROLL, SWEEP, Place
from analysis.upload import STATES as ALL_STATES

ROOT = Path(__file__).resolve().parents[2]


def _write(root, files):
    for path, content in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(json.dumps(content))
    return Place(root)


def _keyed(results):
    keyed = {result.key: result for result in results}
    assert len(keyed) == len(results)
    return keyed


# ------------------------------------------------------ the published scenarios


@pytest.fixture(scope="module")
def scenarios():
    return _keyed(rules.scenario_results(rules.scenario_numbers(Place(ROOT))))


def test_published_scenarios(scenarios):
    """They hold no health spending, so no rule on the main measure can keep a sentence."""
    assert {key: result.verdict for key, result in scenarios.items()} == {
        "rapid_raises_revenue": "incomplete",
        "shift_takes_half": "incomplete",
        "poverty_falls_slightly": "keep",
        "poverty_follows_wage_spread": "keep",
        "wider_wages_raise_more": "incomplete",
        "revenue_rises_unrealized": "incomplete",
        "slow_has_a_direction": "incomplete",
        "totals_exceed_budget_lab": "keep",
        "gap_is_tax_on_capital": "keep",
    }


def test_sizes_in_the_published_scenarios(scenarios):
    def numbers(key):
        return scenarios[key].numbers

    assert round(numbers("rapid_raises_revenue")["revenue_b"]["without"]) == 273
    assert round(numbers("shift_takes_half")["kept_pct"]["without"]) == 46
    poverty = numbers("poverty_falls_slightly")
    assert round(poverty["change_points"], 2) == -0.17
    assert [round(x, 2) for x in poverty["interval_95_points"]] == [-0.30, -0.06]
    spread = numbers("poverty_follows_wage_spread")["change_points"]
    assert (round(spread["compressive"], 2), round(spread["expansive"], 2)) == (-1.60, 1.63)
    lead = numbers("wider_wages_raise_more")["wider_less_narrower_b"]["without"]
    assert lead["new file, 0.22"] == pytest.approx(82.0, abs=0.05)
    assert round(numbers("revenue_rises_unrealized")["revenue_b"]["without"]) == 27
    slow = numbers("slow_has_a_direction")["revenue_b"].values()
    assert [round(revenue["without"]) for revenue in slow] == [3, 6, 9]
    excess = numbers("totals_exceed_budget_lab")["excess_pct"].values()
    assert [round(x) for x in excess] == [88, 49, 26]
    assert numbers("gap_is_tax_on_capital")["capital_tax_share_pct"] > 90


# -------------------------------------------------------------- made-up results

STATES = {code: -0.5 for code in ALL_STATES} | {"NY": -0.4, "CA": 3.0, "MA": 0.4}


def _intervals(states, total):
    return {code: (v - 0.01, v + 0.01) for code, v in states.items()} | {
        "US": (total - 5, total + 5)
    }


#: Results that keep every sentence.
SHIFT = {
    "total_b": {0: 0.0, 10: -150.0, 50: -700.0, 100: -1100.0},
    "labor_b": 12_500.0,
    "taxes_b": -95.0,
    "health_b": 30.0,
    "gini_rise": {p: {"market": 0.02 * p, "net": 0.02 * p - 0.003} for p in (10, 50, 100)},
    "deciles_pct": {d: -1.0 for d in range(1, 10)} | {5: -4.0, 10: 6.0},
    "states_b": {m: STATES for m in rules.MULTIPLIERS},
    "states_gains_spread_b": {m: STATES for m in rules.MULTIPLIERS},
    "intervals_b": {m: _intervals(STATES, -150.0) for m in rules.MULTIPLIERS},
    "alternatives_b": {name: -145.0 for name in rules.ALTERNATIVES}
    | {rules.MULTIPLIER_ALTERNATIVE: -170.0},
}


def _both(value):
    return {"with": value, "without": value}


SPREAD = {"compressive": _both(200.0), "expansive": _both(260.0)}
#: The made-up runs below use the model at its own multiplier, or say otherwise.
RAISED = {rules.PARAMETER: 1.0}
SCENARIO = {
    "revenue_b": {
        "Rapid / shares fixed": _both(600.0), "Rapid / proportional": _both(300.0),
        **{f"Slow / {spread}": _both(-12.0) for spread in rules.SPREADS},
    },
    "unrealized_b": _both(27.0),
    "poverty_points": {"Rapid / compressive": -1.6, "Rapid / proportional": -0.17,
                       "Rapid / expansive": 1.6},
    "poverty_interval": (-0.3, -0.06),
    "spread_b": {f"{file} file, {m}": SPREAD for file in ("bridge", "new")
                 for m in rules.MULTIPLIERS},
    "budget_lab": {"excess_pct": dict.fromkeys(rules.SPREADS, 30.0), "gap_b": 75.0,
                   "capital_tax_gap_b": 70.0},
}


def _fresh(node):
    """A copy in which no two entries share a dict, as ``STATES`` and ``SPREAD`` do here."""
    return {key: _fresh(value) for key, value in node.items()} if isinstance(node, dict) else node


def _with(base, *path_and_value):
    """``base`` with one value replaced, or removed if the value is ``...``."""
    *path, last, value = path_and_value
    changed = _fresh(base)
    node = changed
    for key in path:
        node = node[key]
    if value is ...:
        del node[last]
    else:
        node[last] = value
    return changed


def _all_results(base):
    apply = rules.shift_results if "labor_b" in base else rules.scenario_results
    return _keyed(apply(base))


@pytest.mark.parametrize("base", [SHIFT, SCENARIO], ids=["shift", "scenarios"])
def test_results_that_pass_every_limit_keep_every_sentence(base):
    for key, result in _all_results(base).items():
        assert (result.verdict, result.met, result.missing) == ("keep", True, []), key


FIRES = [
    ("governments_lose", _with(SHIFT, "alternatives_b", "wider_capital_base", 1.0)),
    ("governments_lose", _with(SHIFT, "total_b", 10, 1.0)),
    ("governments_lose", _with(SHIFT, "intervals_b", "0.22", "US", (-300.0, 1.0))),
    ("cost_changes_slowly", _with(SHIFT, "total_b", 50, -624.0)),
    ("cost_changes_slowly", _with(SHIFT, "total_b", 50, -876.0)),
    ("lower_taxes_cost_more", _with(SHIFT, "taxes_b", -82.5)),
    ("health_is_a_fifth", _with(SHIFT, "health_b", 26.9)),
    ("health_is_a_fifth", _with(SHIFT, "health_b", 33.1)),
    ("states_lose_or_gain", _with(SHIFT, "states_b", "0.22", "MA", 0.02)),
    ("states_lose_or_gain", _with(SHIFT, "intervals_b", "0.22", "MA", (-0.1, 0.9))),
    ("new_york_loses", _with(SHIFT, "states_b", "1.00", "NY", 0.4)),
    ("new_york_loses", _with(SHIFT, "states_b", "0.22", "NY", -0.019)),
    ("new_york_loses", _with(SHIFT, "intervals_b", "1.00", "NY", (-0.9, 0.1))),
    ("california_gains_most", _with(SHIFT, "states_b", "1.00", "MA", 2.5)),
    ("california_gains_most", _with(SHIFT, "states_b", "0.22", "CA", -3.0)),
    ("california_gains_most", _with(SHIFT, "intervals_b", "1.00", "CA", (-1.0, 7.0))),
    *(("new_york_loses", _with(SHIFT, "states_gains_spread_b", m, "NY", -0.019))
      for m in rules.MULTIPLIERS),
    ("california_gains_most", _with(SHIFT, "states_gains_spread_b", "0.22", "MA", 2.5)),
    ("california_gains_most", _with(SHIFT, "states_gains_spread_b", "1.00", {
        **dict.fromkeys(STATES, -0.6), "CA": 0.01})),
    ("states_without_income_tax_lose", _with(SHIFT, "states_b", "0.22", "WY", -0.0177)),
    ("states_without_income_tax_lose", _with(SHIFT, "states_b", "0.22", "TX", 0.5)),
    # The wrong side of zero fails even before there are intervals.
    ("states_without_income_tax_lose",
     _with(_with(SHIFT, "states_b", "0.22", "TX", 0.5), "intervals_b", {})),
    ("states_without_income_tax_lose", _with(SHIFT, "intervals_b", "0.22", "SD", (-1.0, 0.1))),
    ("fifth_decile_loses_most", _with(SHIFT, "deciles_pct", 6, -3.6)),
    ("fifth_decile_loses_most", _with(SHIFT, "deciles_pct", 6, -5.0)),
    *((f"taxes_and_benefits_dampen_{p}", _with(SHIFT, "gini_rise", p, "net", 0.02 * p - 0.0019))
      for p in (10, 50, 100)),
    ("taxes_and_benefits_dampen_100", _with(SHIFT, "gini_rise", 100, "net", 2.1)),
    ("one_assumption_matters_most",
     _with(SHIFT, "alternatives_b", "job_losses_one_in_ten", -165.0)),
    ("rapid_raises_revenue", _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", -1.0)),
    ("shift_takes_half", _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", 239.0)),
    ("shift_takes_half", _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", 361.0)),
    ("shift_takes_half", _with(SCENARIO, "revenue_b", "Rapid / shares fixed", "with", -1.0)),
    ("poverty_falls_slightly", _with(SCENARIO, "poverty_interval", (-0.3, 0.01))),
    ("poverty_falls_slightly", _with(SCENARIO, "poverty_points", "Rapid / proportional", 0.1)),
    ("poverty_follows_wage_spread",
     _with(SCENARIO, "poverty_points", "Rapid / compressive", -0.49)),
    ("poverty_follows_wage_spread", _with(SCENARIO, "poverty_points", "Rapid / expansive", -0.6)),
    *(("wider_wages_raise_more", _with(SCENARIO, "spread_b", cell, "expansive", "with", 219.0))
      for cell in SCENARIO["spread_b"]),
    ("wider_wages_raise_more",
     _with(SCENARIO, "spread_b", "new file, 1.00", "expansive", "with", 150.0)),
    ("revenue_rises_unrealized", _with(SCENARIO, "unrealized_b", "with", 9.9)),
    ("slow_has_a_direction", _with(SCENARIO, "revenue_b", "Slow / expansive", "with", 9.9)),
    ("totals_exceed_budget_lab", _with(SCENARIO, "budget_lab", "excess_pct", "expansive", -1.0)),
    ("gap_is_tax_on_capital", _with(SCENARIO, "budget_lab", "capital_tax_gap_b", 59.9)),
    ("gap_is_tax_on_capital", _with(SCENARIO, "budget_lab", "gap_b", -5.0)),
]


@pytest.mark.parametrize("key, numbers", FIRES, ids=[f"{i}-{k}" for i, (k, _) in enumerate(FIRES)])
def test_a_result_past_its_limit_changes_the_sentence(key, numbers):
    result = _all_results(numbers)[key]
    assert result.verdict == "change" and result.otherwise


def test_the_limits_are_the_ones_fixed_before_the_file():
    assert rules.LIMITS == {
        "cost_rates_differ_cents": 2, "tax_share_of_loss_pct": 55,
        "health_share_of_loss_pct": (18, 22), "state_change_b": 0.02, "california_lead_b": 0.5,
        "decile_lead_points": 0.5, "gini_gap": 0.002, "driver_lead_b": 5,
        "revenue_gain_kept_pct": (40, 60), "wage_spread_poverty_points": 0.5,
        "wage_spread_revenue_b": 20, "close_to_zero_b": 10, "capital_tax_share_of_gap_pct": 80,
    }


@pytest.mark.parametrize("key, numbers, kept", [
    # "0.5 points or more", "18% to 22%", "at least": the limit itself passes.
    ("fifth_decile_loses_most", _with(SHIFT, "deciles_pct", 6, -3.5), True),
    ("health_is_a_fifth", _with(SHIFT, "health_b", 27.0), True),
    ("health_is_a_fifth", _with(SHIFT, "health_b", 33.0), True),
    ("shift_takes_half", _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", 240.0), True),
    ("shift_takes_half", _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", 360.0), True),
    ("gap_is_tax_on_capital", _with(SCENARIO, "budget_lab", "capital_tax_gap_b", 60.0), True),
    ("poverty_follows_wage_spread", _with(SCENARIO, "poverty_points",
                                          {"Rapid / compressive": -0.5, "Rapid / proportional": 0.0,
                                           "Rapid / expansive": 0.5}), True),
    # "over", "under", "above zero": the limit itself fails.
    ("governments_lose", _with(SHIFT, "alternatives_b", "wider_capital_base", 0.0), False),
    ("governments_lose", _with(SHIFT, "total_b", 10, 0.0), False),
    ("cost_changes_slowly", _with(SHIFT, "total_b", 50, -625.0), False),
    ("california_gains_most", _with(SHIFT, "states_b", "0.22", "MA", 2.5), False),
    ("california_gains_most", _with(SHIFT, "states_gains_spread_b", "0.22", "MA", 2.5), False),
    ("new_york_loses", _with(SHIFT, "states_gains_spread_b", "0.22", "NY", -0.02), False),
    ("one_assumption_matters_most",
     _with(SHIFT, "alternatives_b", "job_losses_one_in_ten", -165.0), False),
    ("rapid_raises_revenue", _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", 0.0), False),
    ("wider_wages_raise_more",
     _with(SCENARIO, "spread_b", "new file, 0.22", "expansive", "with", 220.0), False),
    ("revenue_rises_unrealized", _with(SCENARIO, "unrealized_b", "with", 10.0), False),
    ("slow_has_a_direction", _with(SCENARIO, "revenue_b", "Slow / expansive", "with", -10.0), False),
    ("totals_exceed_budget_lab", _with(SCENARIO, "budget_lab", "excess_pct", "expansive", 0.0), False),
])
def test_a_result_on_its_limit(key, numbers, kept):
    assert _all_results(numbers)[key].verdict == ("keep" if kept else "change")


def test_every_rule_fires_on_some_made_up_result():
    assert {key for key, _ in FIRES} == {*_all_results(SHIFT), *_all_results(SCENARIO)}


LACKS = [
    ("governments_lose", _with(SHIFT, "alternatives_b", "wider_capital_base", ...)),
    ("governments_lose", _with(SHIFT, "alternatives_b", rules.MULTIPLIER_ALTERNATIVE, ...)),
    ("governments_lose", _with(SHIFT, "intervals_b", "0.22", "US", ...)),
    ("cost_changes_slowly", _with(SHIFT, "total_b", 50, ...)),
    ("states_lose_or_gain", _with(SHIFT, "intervals_b", "0.22", "MA", ...)),
    ("states_lose_or_gain", _with(SHIFT, "states_b", "0.22", ...)),
    ("new_york_loses", _with(SHIFT, "intervals_b", "1.00", ...)),
    ("new_york_loses", _with(SHIFT, "states_b", "1.00", ...)),
    ("california_gains_most", _with(SHIFT, "intervals_b", "0.22", "CA", ...)),
    ("california_gains_most", _with(SHIFT, "states_b", "1.00", ...)),
    ("new_york_loses", _with(SHIFT, "states_gains_spread_b", "1.00", ...)),
    ("california_gains_most", _with(SHIFT, "states_gains_spread_b", {})),
    ("states_without_income_tax_lose", _with(SHIFT, "intervals_b", "0.22", "WY", ...)),
    ("fifth_decile_loses_most", _with(SHIFT, "deciles_pct", {})),
    ("taxes_and_benefits_dampen_50", _with(SHIFT, "gini_rise", 50, ...)),
    ("one_assumption_matters_most",
     _with(SHIFT, "alternatives_b", "employer_savings_to_wages", ...)),
    ("rapid_raises_revenue", _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", ...)),
    ("shift_takes_half", _with(SCENARIO, "revenue_b", "Rapid / shares fixed", "with", ...)),
    ("poverty_falls_slightly", _with(SCENARIO, "poverty_interval", None)),
    *(("wider_wages_raise_more", _with(SCENARIO, "spread_b", cell, ...))
      for cell in SCENARIO["spread_b"]),
    ("revenue_rises_unrealized", _with(SCENARIO, "unrealized_b", "with", ...)),
    ("slow_has_a_direction", _with(SCENARIO, "revenue_b", "Slow / expansive", "with", ...)),
    ("totals_exceed_budget_lab", _with(SCENARIO, "budget_lab", None)),
    ("gap_is_tax_on_capital", _with(SCENARIO, "budget_lab", None)),
]


@pytest.mark.parametrize("key, numbers", LACKS, ids=[f"{i}-{k}" for i, (k, _) in enumerate(LACKS)])
def test_a_missing_result_never_keeps_the_sentence(key, numbers):
    assert _all_results(numbers)[key].verdict == "incomplete"


def test_a_sentence_on_one_state_says_what_it_waits_for():
    for key in ("new_york_loses", "california_gains_most"):
        result = _all_results(_with(SHIFT, "states_gains_spread_b", {}))[key]
        assert result.missing == ["check with the largest gains spread out"]
        assert "largest capital gains" in result.note


def test_an_order_reversed_everywhere_reverses_the_sentence():
    """Passing 'over $20B, in the same order' the other way round isn't a keep."""
    numbers = _with(SCENARIO, "spread_b", {
        cell: {"compressive": {"with": 330.0, "without": 230.0},
               "expansive": {"with": 220.0, "without": 310.0}}
        for cell in SCENARIO["spread_b"]
    })
    result = _all_results(numbers)["wider_wages_raise_more"]
    assert result.verdict == "change"
    assert result.otherwise == "Revenue rises more if wages narrow"
    assert result.numbers["measures_disagree"] == sorted(SCENARIO["spread_b"])
    assert "opposite orders" in result.note


def test_what_to_write_depends_on_which_side_failed():
    base = _all_results(_with(SHIFT, "total_b", 10, 5.0))["governments_lose"]
    assert "Rewrite the paper" in base.otherwise
    falls = _all_results(_with(SCENARIO, "unrealized_b", "with", -12.0))["revenue_rises_unrealized"]
    assert falls.otherwise == '"Falls"'
    near = _all_results(_with(SCENARIO, "unrealized_b", "with", 5.0))["revenue_rises_unrealized"]
    assert near.otherwise == '"Close to zero"'
    # Only an order reversed in all four runs reverses the sentence.
    mixed = _with(SCENARIO, "spread_b", "new file, 1.00", "expansive", "with", 150.0)
    lacking = _with(SCENARIO, "spread_b", {
        "new file, 0.22": {"compressive": _both(260.0), "expansive": _both(200.0)}})
    for numbers in (mixed, lacking):
        result = _all_results(numbers)["wider_wages_raise_more"]
        assert result.verdict == "change" and result.otherwise == "Give the figures, with no direction"


@pytest.mark.parametrize("change, interval, expected", [
    (-0.5, (-0.6, -0.4), "loses"), (0.5, (0.4, 0.6), "gains"), (0.5, (-0.1, 1.1), "unclear"),
    (0.02, (0.01, 0.03), "unclear"), (0.0201, (0.01, 0.03), "gains"),
    (0.5, (-0.6, -0.4), "unclear"), (0.01, None, "unclear"), (0.5, None, None),
])
def test_a_state_is_clear_only_past_both_limits(change, interval, expected):
    assert rules.classify_state(change, interval) == expected


def test_direction_needs_an_interval_without_zero():
    assert rules.clear_direction((0.1, 0.2)) == "rises"
    assert rules.clear_direction((-0.2, -0.1)) == "falls"
    assert rules.clear_direction((-0.1, 0.0)) is None
    with pytest.raises(ValueError):
        rules.clear_direction((0.2, 0.1))


# --------------------------------------------------------------- files together


def _sweep_row(shift, total, market=0.0, net=0.0, states=None):
    return {
        "shift_pct": shift, "total_rev_change_b": total, "household_tax_change_b": total / 5,
        "employer_payroll_change_b": 2 * total / 5, "health_change_b": -total / 5,
        "market_gini": 0.5 + market, "net_gini": 0.4 + net,
        "employee_state_payroll_tax_change_b": -0.2,
        "state_deltas": {code: {"state_net_change_b": v} for code, v in (states or {}).items()},
    }


def _made_up_run():
    """A sweep, its run at the other multiplier and its payroll taxes, at the files' paths."""
    # Before its own payroll taxes. Only California and New York levy any here.
    states = dict.fromkeys(sorted(ALL_STATES), -0.5) | {"CA": 3.0, "NY": -0.3, "MA": 0.4}
    taxes = {code: dict.fromkeys(STATE_PAYROLL, 0.0) for code in states}
    for code in ("CA", "NY"):
        taxes[code]["employee_state_payroll_tax_change_b"] = -0.1
    deciles = {d: -1.0 for d in range(1, 10)} | {5: -4.0, 10: 6.0}

    def metadata(**overrides):
        return {
            "country_model_version": "9.9.9", "run_date": "2030-01-01", "code_commit": "abc",
            "policyengine_bundle": {"runtime_dataset_sha256": "a" * 64, **overrides},
        }

    return {
        SWEEP: {
            "metadata": {**metadata(), "baseline_facts": {
                "positive_labor_income_t": 12.5,
                "decile_impacts": {"scenarios": [{"shift_pct": 10, "deciles": [
                    {"decile": d, "pct_change": v} for d, v in deciles.items()]}]},
            }},
            "scenarios": [
                _sweep_row(0, 0.0), _sweep_row(10, -150.0, 0.02, 0.015, states),
                _sweep_row(50, -700.0, 0.1, 0.09), _sweep_row(100, -1100.0, 0.2, 0.19),
            ],
        },
        rules.MULTIPLIER_RUNS[1]: {
            "metadata": metadata(parameter_overrides=RAISED),
            "scenarios": [_sweep_row(10, -165.0, 0.02, 0.015, states)],
        },
        PAYROLL: {"scenarios": [{"shift_pct": 10, "states": taxes}]},
    }


def test_a_sweep_alone_completes_only_the_rules_it_can_answer(tmp_path):
    found = _keyed(rules.shift_results(rules.shift_numbers(_write(tmp_path, _made_up_run()))))
    waiting = {"governments_lose", "states_lose_or_gain", "new_york_loses",
               "california_gains_most", "states_without_income_tax_lose",
               "one_assumption_matters_most"}
    assert {key: result.verdict for key, result in found.items()} == {
        key: "incomplete" if key in waiting else "keep" for key in found
    }
    # Each state's change counts the payroll taxes it levies.
    assert found["new_york_loses"].numbers["change_b"]["0.22"] == pytest.approx(-0.4)
    assert found["california_gains_most"].numbers["change_b"]["1.00"] == pytest.approx(2.9)
    assert found["health_is_a_fifth"].numbers["health_share_pct"] == pytest.approx(20)
    assert found["cost_changes_slowly"].numbers["cents_per_dollar"] == pytest.approx(
        {10: 12.0, 50: 11.2})


def _complete_run(root, *, alternatives=-145.0):
    """The made-up sweep with the three files that later runs add."""
    place = _write(root, _made_up_run())
    numbers = rules.shift_numbers(place)
    raised = numbers["alternatives_b"][rules.MULTIPLIER_ALTERNATIVE]

    def entry(value):
        return {"change_b": value, "interval_95_b": [value - 1e-4, value + 1e-4]}

    return _write(root, {
        rules.DRIVERS: {
            "shift_pct": 10, "base_total_rev_change_b": numbers["total_b"][10],
            "alternatives": {
                name: {"total_rev_change_b": alternatives} for name in rules.ALTERNATIVES
            },
        },
        rules.SAMPLING: {
            "shift_pct": 10,
            "multipliers": {
                m: {"nation": entry(total),
                    "states": {c: entry(v) for c, v in numbers["states_b"][m].items()}}
                for m, total in (("0.22", numbers["total_b"][10]), ("1.00", raised))
            },
        },
        rules.LARGE_GAINS: {
            "shift_pct": 10,
            "multipliers": {
                m: {"states": states, "as_run": states} for m, states in numbers["states_b"].items()
            },
        },
    })


def test_the_files_that_later_runs_add_complete_the_shift_rules(tmp_path):
    found = _keyed(rules.shift_results(rules.shift_numbers(_complete_run(tmp_path))))
    assert {result.verdict for result in found.values()} == {"keep"}
    clear = found["states_lose_or_gain"].numbers["clear"]
    assert [len(clear[kind]) for kind in ("loses", "gains", "unclear")] == [49, 2, 0]


@pytest.mark.parametrize("path, edit", [
    (rules.DRIVERS, lambda d: d.update(base_total_rev_change_b=-151.0)),
    (rules.SAMPLING, lambda d: d["multipliers"]["0.22"]["nation"].update(change_b=-151.0)),
    (rules.SAMPLING, lambda d: d["multipliers"]["1.00"]["states"]["NY"].update(change_b=-0.1)),
    (rules.LARGE_GAINS, lambda d: d["multipliers"]["0.22"]["as_run"].update(NY=-0.1)),
    (PAYROLL, lambda d: d["scenarios"][0]["states"]["NY"].update(
        employee_state_payroll_tax_change_b=-0.2)),
    (rules.MULTIPLIER_RUNS[1], lambda d: d["metadata"].update(country_model_version="2.0.0")),
    (rules.MULTIPLIER_RUNS[1], lambda d: d["metadata"]["policyengine_bundle"].update(
        runtime_dataset_sha256="0" * 64)),
])
def test_files_from_another_run_are_refused(tmp_path, path, edit):
    place = _complete_run(tmp_path)
    document = place.read(path)
    edit(document)
    _write(tmp_path, {path: document})
    with pytest.raises(ValueError, match="not one run"):
        rules.shift_numbers(place)


def _edited(root, path, edit):
    place = Place(root)
    document = place.read(path)
    edit(document)
    return _write(root, {path: document})


@pytest.mark.parametrize("path, overrides", [
    (rules.MULTIPLIER_RUNS[1], {}), (rules.MULTIPLIER_RUNS[1], {rules.PARAMETER: 0.5}),
    (rules.MULTIPLIER_RUNS[1], {**RAISED, "gov.other": 1.0}), (SWEEP, RAISED),
])
def test_a_run_at_another_multiplier_is_refused(tmp_path, path, overrides):
    _complete_run(tmp_path)
    place = _edited(tmp_path, path, lambda d: d["metadata"]["policyengine_bundle"].update(
        parameter_overrides=overrides))
    with pytest.raises(ValueError, match="should be at a multiplier"):
        rules.shift_numbers(place)


@pytest.mark.parametrize("path", [rules.DRIVERS, rules.SAMPLING, rules.LARGE_GAINS])
def test_a_file_at_another_shift_is_refused(tmp_path, path):
    _complete_run(tmp_path)
    place = _edited(tmp_path, path, lambda d: d.update(shift_pct=20))
    with pytest.raises(ValueError, match="10% shift"):
        rules.shift_numbers(place)


@pytest.fixture
def scenario_places(tmp_path):
    """The published scenarios, with made-up health spending, on two files."""
    run = json.loads((ROOT / SCENARIOS).read_text())
    health = {"Rapid / compressive": -60.0, "Rapid / expansive": 0.0}
    for row in [*run["scenarios"], *run["sensitivities"]["realization"]]:
        added = health.get(row["scenario"]["label"], 5.0)
        row["total_rev_change_with_health_b"] = row["total_rev_change_b"] - added
    sampling = json.loads((ROOT / rules.SCENARIO_SAMPLING).read_text())
    places = {}
    for name in ("bridge", "new"):
        run["metadata"]["policyengine_bundle"]["runtime_dataset_sha256"] = ("b" if name == "bridge" else "a") * 64
        raised = copy.deepcopy(run)
        raised["metadata"]["policyengine_bundle"]["parameter_overrides"] = RAISED
        places[name] = _write(tmp_path / name, {
            SCENARIOS: run, rules.SCENARIOS_MULTIPLIER: raised, rules.SCENARIO_SAMPLING: sampling,
        })
    return places


def test_a_full_set_of_scenario_files_completes_the_rules(scenario_places):
    numbers = rules.scenario_numbers(scenario_places["new"], scenario_places["bridge"])
    found = _keyed(rules.scenario_results(numbers))
    assert "incomplete" not in {result.verdict for result in found.values()}
    assert len(numbers["spread_b"]) == 4
    # 315 against 293: over the limit.
    assert found["wider_wages_raise_more"].verdict == "keep"
    assert found["slow_has_a_direction"].verdict == "change"


def test_a_poverty_interval_from_another_run_is_refused(scenario_places):
    sampling = scenario_places["new"].read(rules.SCENARIO_SAMPLING)
    sampling["sampling"]["change_points"] = -0.2
    _write(Path(scenario_places["new"].where), {rules.SCENARIO_SAMPLING: sampling})
    with pytest.raises(ValueError, match="not one run"):
        rules.scenario_numbers(scenario_places["new"])


@pytest.fixture
def grouped(scenario_places):
    """A run in groups of states, and what gives its interval file for some units."""
    place = scenario_places["new"]
    run = place.read(SCENARIOS)
    change = rules.scenario_numbers(place)["poverty_points"]["Rapid / proportional"]
    labels = ("Slow / proportional", "Rapid / compressive", "Rapid / proportional")
    keys = [f"grid:{label}" for label in labels]
    run["metadata"]["state_groups"] = {
        "units": [{"key": key} for key in ("baseline", *keys)], "code_commit": "c" * 40}
    _write(Path(place.where), {SCENARIOS: run})

    def intervals(change=change, keys=keys):
        saved = [{"key": key, "interval": {"poverty": {
            "change_points": change, "interval_95_points": [change - n, change + n],
        }}} for n, key in enumerate(keys, 1)]
        return json.loads(json.dumps(join_scenario_units.interval_file(saved, run)))

    return place, change, keys, intervals


def _poverty_interval(place, document):
    _write(Path(place.where), {rules.SCENARIO_INTERVALS: document})
    return rules.scenario_numbers(place)["poverty_interval"]


def test_a_run_in_groups_gives_its_poverty_interval(grouped):
    place, change, keys, intervals = grouped
    # The other file is there too, with a change that agrees.
    assert place.read(rules.SCENARIO_SAMPLING)
    assert rules.scenario_numbers(place)["poverty_interval"] is None
    assert _poverty_interval(place, intervals()) == (change - 3, change + 3)
    assert _poverty_interval(place, intervals(keys=keys[:2])) is None


@pytest.mark.parametrize("edit, message", [
    (lambda d: d["metadata"]["state_groups"].update(code_commit="d" * 40), "metadata differs"),
    (lambda d: d["metadata"]["policyengine_bundle"].update(parameter_overrides={"a": 1}),
     "metadata differs"),
    (lambda d: d["metadata"].update(year=2031), "metadata differs"),
    (lambda d: d["metadata"].pop("state_groups"), "metadata differs"),
    (lambda d: d["metadata"].clear(), "metadata differs"),
    (lambda d: d.pop("metadata"), "metadata differs"),
    (lambda d: d.update(year=2031), "year differs"),
    (lambda d: d["intervals"][2]["poverty"].update(change_points=9.0), "poverty change"),
])
def test_an_interval_file_of_another_run_is_refused(grouped, edit, message):
    place, *_, intervals = grouped
    document = intervals()
    edit(document)
    with pytest.raises(ValueError, match=f"ai_scenarios_intervals.json.*{message}.*not one run"):
        _poverty_interval(place, document)


def test_the_sampling_file_of_another_engine_is_refused(scenario_places):
    place = scenario_places["new"]
    _edited(Path(place.where), rules.SCENARIO_SAMPLING, lambda d: d.update(policyengine_us="2.0.0"))
    with pytest.raises(ValueError, match="policyengine_us differs"):
        rules.scenario_numbers(place)


@pytest.mark.parametrize("edit", [
    lambda m: m["policyengine_bundle"].update(runtime_dataset_sha256="a" * 64),
    lambda m: m.update(country_model_version="2.0.0"),
])
def test_the_bridge_is_the_same_engine_on_another_file(scenario_places, edit):
    bridge = Path(scenario_places["bridge"].where)
    for path in (SCENARIOS, rules.SCENARIOS_MULTIPLIER):
        _edited(bridge, path, lambda d: edit(d["metadata"]))
    with pytest.raises(ValueError, match="same engine on another data file"):
        rules.scenario_numbers(scenario_places["new"], scenario_places["bridge"])


@pytest.mark.parametrize("file", ["bridge", "new"])
def test_the_scenarios_copied_as_their_own_multiplier_run_are_refused(scenario_places, file):
    where = Path(scenario_places[file].where)
    _write(where, {rules.SCENARIOS_MULTIPLIER: Place(where).read(SCENARIOS)})
    with pytest.raises(ValueError, match="should be at a multiplier"):
        rules.scenario_numbers(scenario_places["new"], scenario_places["bridge"])


def test_a_run_on_older_budget_lab_inputs_is_not_compared_with_the_new_ones(scenario_places):
    place = _edited(Path(scenario_places["new"].where), SCENARIOS,
                    lambda d: d["metadata"].update(budget_lab_version="v1.0.0"))
    assert rules.scenario_numbers(place)["budget_lab"] is None


def test_a_changed_sign_names_the_step():
    keep = _all_results(SCENARIO)["rapid_raises_revenue"]
    flip = _all_results(FIRES[[k for k, _ in FIRES].index("rapid_raises_revenue")][1])[
        "rapid_raises_revenue"
    ]
    assert rules.changed_signs([keep], [keep], [keep]) == []
    assert [c["step"] for c in rules.changed_signs([keep], [keep], [flip])] == ["data"]
    assert [c["step"] for c in rules.changed_signs([keep], [flip], [flip])] == ["model"]
    assert "no bridge" in rules.changed_signs([keep], [], [flip])[0]["step"]
    # The smallest headline is a gap between two Ginis, far below 1.
    gap = _all_results(SHIFT)["taxes_and_benefits_dampen_10"]
    closed = _all_results(_with(SHIFT, "gini_rise", 10, "net", 0.201))["taxes_and_benefits_dampen_10"]
    assert [c["key"] for c in rules.changed_signs([gap], [gap], [closed])] == [gap.key]
    # The same from below zero to above it.
    assert [c["step"] for c in rules.changed_signs([flip], [keep], [keep])] == ["model"]
    assert [c["step"] for c in rules.changed_signs([flip], [flip], [keep])] == ["data"]


def test_a_conclusion_that_the_self_employment_test_changes_is_listed():
    found = _all_results(SHIFT).values()
    # The test has no 50% shift, so it can't answer the rule on the cost per dollar.
    changed = _with(_with(SHIFT, "health_b", 40.0), "total_b", 50, ...)
    listed = rules.depends_on_self_employment(found, _all_results(changed).values())
    assert listed == [{"key": "health_is_a_fifth", "met": True, "met_in_test": False,
                       "conclusion": "Health is about a fifth of the loss"}]
    assert "depends on self-employment income" in rules.report(found, depends=listed)
    assert rules.depends_on_self_employment(found, found) == []


@pytest.mark.parametrize("m", rules.MULTIPLIERS)
@pytest.mark.parametrize("upper,verdict", [
    (-2e-9, "keep"), (-5e-10, "change"), (0, "change"), (2e-9, "change"), (None, "incomplete"),
])
def test_both_national_intervals(m, upper, verdict):
    interval = ... if upper is None else (-1, upper)
    result = rules.governments_lose(_with(SHIFT, "intervals_b", m, "US", interval))
    assert result.verdict == verdict
    if upper is None:
        assert m in str(result.missing)
    elif verdict == "change":
        assert result.otherwise == "Give the figures, with no direction"


@pytest.mark.parametrize("name", [rules.MULTIPLIER_ALTERNATIVE, "other"])
def test_driver_names_are_reserved(tmp_path, name):
    _complete_run(tmp_path)
    place = _edited(tmp_path, rules.DRIVERS, lambda doc: doc["alternatives"].update(
        {name: {"total_rev_change_b": -100}}))
    with pytest.raises(ValueError, match=name):
        rules.shift_numbers(place)


@pytest.mark.parametrize("field", ["states_b", "intervals_b", "states_gains_spread_b"])
@pytest.mark.parametrize("code", ["DC", "NY", "CA", "ZZ"])
def test_state_tables_have_exact_membership(field, code):
    n = _with(SHIFT, field, "0.22", code,
              ... if code != "ZZ" else ((-2, -1) if field == "intervals_b" else -1))
    checks = [rules.new_york_loses, rules.california_gains_most]
    if field != "states_gains_spread_b":
        checks.extend([rules.states_without_income_tax_lose, rules.states_lose_or_gain])
    for check in checks:
        result = check(n)
        assert result.verdict == "incomplete" and code in str(result.missing)


@pytest.mark.parametrize("decile", [0, 1, 5, 10, 11])
def test_deciles_each_once(tmp_path, decile):
    files = _made_up_run()
    rows = files[SWEEP]["metadata"]["baseline_facts"]["decile_impacts"]["scenarios"][0]["deciles"]
    rows.append({"decile": decile, "pct_change": -4 if decile == 5 else -1})
    result = rules.fifth_decile_loses_most(rules.shift_numbers(_write(tmp_path, files)))
    assert result.verdict == "incomplete" and str(decile) in str(result.missing)
    if decile in (1, 5, 10):
        result = rules.fifth_decile_loses_most(_with(SHIFT, "deciles_pct", decile, ...))
        assert result.verdict == "incomplete" and str(decile) in str(result.missing)


@pytest.mark.parametrize("value", [-2e-9, 0, 5e-10, 2e-9])
def test_claimed_directions(value):
    n = _with(SHIFT, "deciles_pct", dict.fromkeys(range(1, 11), 2) | {5: -value})
    assert rules.fifth_decile_loses_most(n).met is (value > 1e-9)
    n = _with(SHIFT, "gini_rise", 10, {"market": value + .002 - 5e-10, "net": value})
    assert rules.taxes_and_benefits_dampen(n, 10).met is (value > 1e-9)
    for cell in SCENARIO["spread_b"]:
        n = _with(SCENARIO, "spread_b", cell, "compressive", "with", value)
        assert rules.wider_wages_raise_more(n).met is (value > 1e-9)


@pytest.mark.parametrize("total", [-100, 0, 100])
def test_fallback_does_not_claim_a_combined_loss(total):
    n = _with(SHIFT, "states_b", "0.22", "TX", total + 3.5)
    result = rules.states_without_income_tax_lose(n)
    if total >= 0:
        assert result.verdict == "change" and result.otherwise == "Give the figures, with no direction"
    else:
        assert result.verdict == "keep"


@pytest.mark.parametrize("kind", ["bridge", "self-employment"])
@pytest.mark.parametrize("path", [SWEEP, SCENARIOS])
def test_companion_settings(tmp_path, kind, path):
    def doc(letter):
        return {"metadata": {"dataset_sha256": letter * 64, "country_model_version": "1",
                             "budget_lab_version": "v1", "shock_revision": 2}}

    run = doc("a")
    other = doc("b")
    published = _write(tmp_path, {path: doc("b")}) if kind == "bridge" else None
    rules._check_settings(path, run, other, kind, published)
    fields = ["country_model_version"]
    if path == SCENARIOS:
        fields.extend(["budget_lab_version", "shock_revision"])
    for field in fields:
        for value in ("other", ...):
            with pytest.raises(ValueError, match=field):
                rules._check_settings(path, run, _with(other, "metadata", field, value), kind, published)
    if published:
        with pytest.raises(ValueError, match="dataset_sha256"):
            rules._check_settings(path, run, doc("c"), kind, published)


@pytest.mark.parametrize("field", ["budget_lab_version", "shock_revision"])
def test_bridge_rejects_other_scenario_inputs(scenario_places, field):
    bridge = scenario_places["bridge"]
    _edited(Path(bridge.where), SCENARIOS, lambda d: d["metadata"].update({field: "other"}))
    with pytest.raises(ValueError, match=field):
        rules.scenario_numbers(scenario_places["new"], bridge)


def test_spread_requires_the_whole_as_run_table(tmp_path):
    _complete_run(tmp_path)
    place = _edited(tmp_path, rules.LARGE_GAINS,
                    lambda doc: doc["multipliers"]["1.00"]["as_run"].pop("DC"))
    result = rules.california_gains_most(rules.shift_numbers(place))
    assert result.verdict == "incomplete" and "DC" in str(result.missing)


def test_zero_is_its_own_sign():
    def column(value):
        return [rules.rapid_raises_revenue(
            _with(SCENARIO, "revenue_b", "Rapid / proportional", "with", value))]

    assert rules.changed_signs(column(-1), column(0), column(0))[0]["step"] == "model"
    assert not rules.changed_signs(column(-5e-7), [], column(5e-7))


def test_spread_check_can_change_the_verdict_alone():
    keep = rules.new_york_loses(SHIFT)
    change = rules.new_york_loses(_with(SHIFT, "states_gains_spread_b", "1.00", "NY", 1))
    incomplete = rules.new_york_loses(_with(SHIFT, "states_gains_spread_b", {}))
    assert keep.met and change.met
    assert rules.depends_on_self_employment([keep], [change])[0]["key"] == keep.key
    assert not rules.depends_on_self_employment([incomplete], [change])
    assert not rules.depends_on_self_employment([change], [incomplete])


def test_the_command_reports_and_flags_missing_results(tmp_path, capsys):
    run = tmp_path / "run"
    files = _made_up_run()
    (table,) = files[SWEEP]["metadata"]["baseline_facts"]["decile_impacts"]["scenarios"]
    table["deciles"][5]["pct_change"] = -3.9
    files[SCENARIOS] = json.loads((ROOT / SCENARIOS).read_text())
    _write(run, files)
    out, test = tmp_path / "out.json", tmp_path / "test"
    with pytest.raises(ValueError, match="scaled copy"):
        rules.main(["--run", str(run), "--self-employment", str(run)])
    capsys.readouterr()
    _write(test, {path: json.loads(json.dumps(files[path]).replace(
        rules.run_identity(files[path], path)[1], "c" * 64)) for path in (SWEEP, SCENARIOS)})
    assert rules.main(["--run", str(run), "--self-employment", str(test), "--json", str(out)]) == 1
    printed = capsys.readouterr().out
    assert "policyengine-us 9.9.9" in printed and "policyengine-us 1.764.6" in printed
    assert "instead: Give the figures, with no direction" in printed
    saved = json.loads(out.read_text())
    assert len(saved["results"]) == 22
    assert saved["depends_on_self_employment"] == []
    assert saved["limits"]["wage_spread_revenue_b"] == 20.0


def test_a_known_failure_shows_before_the_other_files_arrive():
    alone = {"intervals_b": {}, "alternatives_b": {}, "states_gains_spread_b": {}}
    gains = _with(SHIFT, "states_b", "0.22", "NY", 0.4)
    for key, numbers in (("governments_lose", _with(SHIFT, "total_b", 10, 5.0)),
                         ("new_york_loses", gains)):
        test = rules.shift_results({**numbers, **alone})
        assert next(r for r in test if r.key == key).verdict == "change"
        listed = rules.depends_on_self_employment(rules.shift_results(SHIFT), test)
        assert key in {rule["key"] for rule in listed}
    partial = _with(gains, "intervals_b", "1.00", "WY", ...)
    assert rules.new_york_loses(partial).verdict == "change"


@pytest.mark.parametrize("option", ["--bridge", "--self-employment"])
@pytest.mark.parametrize("path", [SWEEP, SCENARIOS])
def test_the_command_checks_each_companion_run(tmp_path, option, path):
    for name in ("run", "other"):
        for file in (SWEEP, SCENARIOS):
            document = json.loads((ROOT / file).read_text())
            if name == "other":
                document["metadata"]["dataset_sha256"] = "b" * 64
                document["metadata"]["policyengine_bundle"].pop("runtime_dataset_sha256", None)
                if file == path:
                    document["metadata"]["country_model_version"] = "0"
            (tmp_path / name / file).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name / file).write_text(json.dumps(document))
    with pytest.raises(ValueError, match="country_model_version"):
        rules.main(["--run", str(tmp_path / "run"), option, str(tmp_path / "other")])


@pytest.mark.parametrize("path", [SWEEP, SCENARIOS])
def test_the_command_holds_the_bridge_to_the_published_data_file(tmp_path, path):
    """Only ``path`` differs from the published run's data file."""
    for name in ("run", "bridge"):
        for file in (SWEEP, SCENARIOS):
            document = json.loads((ROOT / file).read_text())
            if name == "run" or file == path:
                document["metadata"]["dataset_sha256"] = ("a" if name == "run" else "b") * 64
                document["metadata"]["policyengine_bundle"].pop("runtime_dataset_sha256", None)
            (tmp_path / name / file).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name / file).write_text(json.dumps(document))
    with pytest.raises(ValueError, match="published run"):
        rules.main(["--run", str(tmp_path / "run"), "--bridge", str(tmp_path / "bridge"),
                    "--published", str(ROOT)])


def test_a_partial_table_can_fail_a_conclusion_and_never_keep_one():
    def without_wyoming(numbers, *path):
        return _with(numbers, *path, "WY", ...)

    spread, plain = ("states_gains_spread_b", "0.22"), ("states_b", "0.22")
    for rule, code, wrong in ((rules.new_york_loses, "NY", 0.4),
                              (rules.california_gains_most, "MA", 99.0)):
        for table in (spread, plain):
            assert rule(without_wyoming(SHIFT, *table)).verdict == "incomplete"
            failed = without_wyoming(_with(SHIFT, *table, code, wrong), *table)
            assert rule(failed).verdict == "change"
    partial = _with(SHIFT, "deciles_pct", 1, ...)
    assert rules.fifth_decile_loses_most(partial).verdict == "incomplete"
    assert rules.fifth_decile_loses_most(_with(partial, "deciles_pct", 5, 1.0)).verdict == "change"
    assert rules.fifth_decile_loses_most(_with(SHIFT, "deciles_pct", {5: 1.0})).verdict == "change"
    for alone, verdict in (({"CA": -0.4}, "change"), ({"CA": 9.0}, "incomplete"), ({}, "incomplete")):
        assert rules.california_gains_most(_with(SHIFT, *spread, alone)).verdict == verdict


@pytest.mark.parametrize("table", ["states_gains_spread_b", "states_b"])
def test_an_unknown_state_takes_no_lead(table):
    found = rules.california_gains_most(_with(SHIFT, table, "0.22", "ZZ", 99.0))
    assert found.verdict == "incomplete" and "ZZ" in str(found.missing)


def test_the_gains_check_holds_the_two_multipliers_only(tmp_path):
    place = _complete_run(tmp_path)
    _edited(tmp_path, rules.LARGE_GAINS,
            lambda doc: doc["multipliers"].update({"0.50": doc["multipliers"]["0.22"]}))
    with pytest.raises(ValueError, match="unexpected multiplier 0.50"):
        rules.shift_numbers(place)


@pytest.mark.parametrize("path,original,bridge", [
    (SCENARIOS, "july", "september"),
    (SCENARIOS, "september", "july"),
    (SCENARIOS, "july", "other"),
    (SCENARIOS, "other", "september"),
    (SWEEP, "july", "september"),
])
def test_bridge_data_pair(tmp_path, path, original, bridge):
    from analysis.accept_data_file import SEPTEMBER_SHA256
    from analysis.ingest_rerun import JULY_SHA256

    hashes = {"july": JULY_SHA256, "september": SEPTEMBER_SHA256, "other": "b" * 64}

    def record(digest):
        return {"metadata": {"country_model_version": "2", "dataset_sha256": digest,
                             "budget_lab_version": "v1", "shock_revision": 2}}

    published = _write(tmp_path, {path: record(hashes[original])})
    args = path, record("a" * 64), record(hashes[bridge]), "bridge", published
    if path == SCENARIOS and (original, bridge) == ("july", "september"):
        rules._check_settings(*args)
    else:
        with pytest.raises(ValueError, match="published run"):
            rules._check_settings(*args)


@pytest.mark.parametrize("bounds, verdict", [
    ([1, 500], "keep"), ([-5, -1], "change"), ([-1, 500], "change"),
    ([0, 500], "change"), ([-5, 0], "change"), (None, "incomplete"),
])
def test_grouped_revenue_direction(grouped, bounds, verdict):
    place, _, _, intervals = grouped
    document = intervals()
    if bounds:
        estimate = rules.scenario_numbers(place)["revenue_b"]["Rapid / proportional"]["with"]
        document["intervals"][2]["revenue"] = {
            "total_rev_change_with_health_b": estimate, "interval_95_b": bounds,
        }
    _write(Path(place.where), {rules.SCENARIO_INTERVALS: document})
    result = rules.rapid_raises_revenue(rules.scenario_numbers(place))
    assert result.verdict == verdict
    if bounds:
        assert result.numbers["interval_95_b"] == tuple(bounds)


def test_grouped_revenue_without_interval_file(grouped):
    place, *_ = grouped
    result = rules.rapid_raises_revenue(rules.scenario_numbers(place))
    assert result.verdict == "incomplete"


def test_grouped_revenue_from_another_run(grouped):
    place, _, _, intervals = grouped
    document = intervals()
    document["intervals"][2]["revenue"] = {
        "total_rev_change_with_health_b": 999, "interval_95_b": [998, 1000],
    }
    _write(Path(place.where), {rules.SCENARIO_INTERVALS: document})
    with pytest.raises(ValueError, match="ai_scenarios_intervals.json.*revenue.*not one run"):
        rules.scenario_numbers(place)


@pytest.mark.parametrize("name, path, year", [
    ("new", SWEEP, 2026), ("bridge", SWEEP, 2026),
    ("new", rules.MULTIPLIER_RUNS[1], 2026),
    ("new", SCENARIOS, 2030), ("bridge", SCENARIOS, 2030),
    ("new", rules.SCENARIOS_MULTIPLIER, 2030),
    ("bridge", rules.SCENARIOS_MULTIPLIER, 2030),
])
@pytest.mark.parametrize("metadata", [False, True])
def test_wrong_study_year(scenario_places, name, path, year, metadata):
    for label, place in scenario_places.items():
        files = _made_up_run()
        files[SWEEP]["metadata"]["policyengine_bundle"]["runtime_dataset_sha256"] = (
            "a" if label == "new" else "b"
        ) * 64
        _write(Path(place.where), files)
    place = scenario_places[name]
    document = place.read(path)
    (document["metadata"] if metadata else document)["year"] = 2040
    _write(Path(place.where), {path: document})
    with pytest.raises(ValueError, match=f"{path}.*2040.*{year}"):
        rules.results(scenario_places["new"], scenario_places["bridge"])


@pytest.mark.parametrize("line", [
    "fed_income_tax_change_b", "payroll_change_b", "refundable_credits_change_b",
    "state_refundable_credits_change_b", "local_refundable_credits_change_b",
])
def test_missing_tax_line(line):
    from analysis.reconcile_budget_lab import our_side

    row = dict(Place(ROOT).read(SCENARIOS)["scenarios"][0])
    row.update(local_income_tax_change_b=0, local_refundable_credits_change_b=0)
    del row[line]
    with pytest.raises(ValueError, match=line):
        our_side(row)


def test_self_employment_comparison_uses_bridge_and_reports_gaps(scenario_places, tmp_path, capsys):
    run, bridge, test = tmp_path / "new", tmp_path / "bridge", tmp_path / "test"
    files = _made_up_run()
    _write(run, files)
    _write(bridge, json.loads(json.dumps(files).replace("a" * 64, "b" * 64)))

    # Leave out the poverty interval and change the fifth decile's lead.
    for path in (SCENARIOS, rules.SCENARIOS_MULTIPLIER):
        files[path] = scenario_places["new"].read(path)
    (table,) = files[SWEEP]["metadata"]["baseline_facts"]["decile_impacts"]["scenarios"]
    table["deciles"][5]["pct_change"] = -3.9
    _write(test, json.loads(json.dumps(files).replace("a" * 64, "c" * 64)))

    out = tmp_path / "out.json"
    assert rules.main([
        "--run", str(run), "--bridge", str(bridge), "--published", str(bridge),
        "--self-employment", str(test), "--json", str(out),
    ]) == 1
    printed = capsys.readouterr().out
    saved = json.loads(out.read_text())
    assert "DEPENDS    fifth_decile_loses_most:" in printed
    assert [r["key"] for r in saved["depends_on_self_employment"]] == ["fifth_decile_loses_most"]
    assert "UNTESTED   poverty_falls_slightly: missing: poverty sampling interval" in printed
    assert saved["self_employment_untested"] == [{
        "key": "poverty_falls_slightly",
        "conclusion": "Poverty falls slightly with the shift",
        "missing": ["poverty sampling interval"],
    }]
    # The wage rule needs the bridge to keep its verdict in both runs.
    wage = next(r for r in saved["results"] if r["key"] == "wider_wages_raise_more")
    assert wage["verdict"] == "keep"
