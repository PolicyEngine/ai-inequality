"""What a run in groups may write to a file that leaves the machine: totals only.

The groups' data files and per-household columns are survey records. They stay
on the machine that ran them, but the files ``national_constants``, ``run_unit``,
``join_units`` and ``check_state_groups`` write are uploaded and published, and so
are those of the 2030 scenarios' ``run_scenario_unit``, ``join_scenario_units``
and ``check_scenario_groups`` (the ``AI_`` lists). Each has its fields listed here, down to the engine's record of itself. ``write``
refuses a file with any other field, more rows than its list may have, or a value
of another kind, and its message repeats nothing that isn't listed. ``run_unit``
checks its first group's record and revenue lines this way, so a new engine's new
field there stops a run at its start. ``missing`` names what a file lacks.

This catches records that code writes by mistake. It can't judge what a listed
text says, so it is no defense against someone who edits a file by hand.

A new field must be added here, by someone who has checked that it holds no
household's data.
"""

from __future__ import annotations

import json
import math
import os
import re
from typing import NamedTuple

STATES = frozenset(
    """
    AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT
    NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY
    """.split()
)
#: The longest text, which is the sweep's description at about 700 characters.
MAX_TEXT = 1_000

NUMBER, TEXT, FLAG = "a number", "a text", "yes or no"


class Match(NamedTuple):
    """A text that ``pattern`` describes whole."""

    pattern: str
    what: str


SHA256 = Match("[0-9a-f]{64}", "a sha256")
COMMIT = Match("[0-9a-f]{40}(-dirty)?", "a commit")
DATE = Match(r"\d{4}-\d\d-\d\d", "a date")
VERSION = Match(r"\d[\w.+!-]{0,40}|unknown", "a version")
#: A variable's name. An id can look like one, but only with a long number in it.
NAME = Match(r"(?!.*\d{5})[A-Za-z_]\w{0,150}", "a variable's name")
PARAMETER = Match(r"(?!.*\d{5})[a-z]\w*(\.\w+){1,20}", "a parameter's name")


class Rows(NamedTuple):
    """A list of at most ``most`` entries, each with the fields of ``each``.

    A complete one has at least ``least`` (``missing``).
    """

    each: object
    most: int
    least: int = 0


class Map(NamedTuple):
    """A table of at most ``most`` entries whose names ``names`` describes."""

    names: Match
    each: object
    most: int


class By(NamedTuple):
    """A table with one entry for each of ``names``, such as the states."""

    names: frozenset
    each: object


def _numbers(names):
    return dict.fromkeys(names.split(), NUMBER)


def _texts(names):
    return dict.fromkeys(names.split(), TEXT)


INCOME_VARIABLES = Rows(NAME, 30)
PROGRAMS = Rows(NAME, 60)
#: Shift levels, scenarios or units in one file.
LEVELS = 101

RUN = {
    "run_date": DATE,
    "code_commit": COMMIT,
    "dataset_sha256": SHA256,
    **_texts("dataset_name dataset_uri"),
    "policyengine_version": VERSION,
    "policyengine_us_version": VERSION,
    "policyengine_core_version": VERSION,
    "labor_income_vars": INCOME_VARIABLES,
}

TOTALS = {
    "labor_income": _numbers(
        "employment_income self_employment_income sstb_self_employment_income"
    ),
    "capital_income": _numbers(
        """
        long_term_capital_gains short_term_capital_gains taxable_interest_income
        qualified_dividend_income non_qualified_dividend_income rental_income
        """
    ),
}

CONSTANTS = {
    "study": TEXT,
    **_numbers("year dataset_end_year groups"),
    "totals": TOTALS,
    "metadata": RUN,
}

#: The policyengine record of a run on a local file, or on a release's.
BUNDLE = {
    **_texts(
        """
        managed_by bundle_id country_id model_package data_package data_version
        runtime_dataset runtime_dataset_uri runtime_dataset_source data_selection
        runtime_dataset_data_package runtime_dataset_repo_type runtime_dataset_revision
        default_dataset default_dataset_uri compatibility_basis certified_by
        certified_data_build_id data_build_fingerprint data_build_model_git_sha
        """
    ),
    "policyengine_version": VERSION,
    "model_version": VERSION,
    "data_build_model_version": VERSION,
    "runtime_dataset_sha256": SHA256,
    "certified_data_artifact_sha256": SHA256,
    "runtime_packages": dict.fromkeys(
        ("policyengine", "policyengine-us", "policyengine-core", "spm-calculator"), VERSION
    ),
    "spm": {
        "forecast_content_sha256": SHA256,
        **_texts("scenario geography_kind geography_id county_vintage as_of"),
    },
    "legacy_input_renames": Map(NAME, NAME, 200),
    "net_income_excluded_benefits": PROGRAMS,
    # What a sensitivity run set.
    "parameter_overrides": Map(PARAMETER, NUMBER, 20),
}

#: ``health_tanf.programs_metadata``.
HEALTH_PROGRAMS = {
    **dict.fromkeys(
        (
            "split_by_federal_matching",
            "federal",
            "state",
            "excluded",
            "tanf_programs_in_state_benefits",
            "tanf_states_in_state_benefits",
        ),
        PROGRAMS,
    ),
    **_texts("premium_tax_credit federal_immigration_test medicaid_pricing unfunded"),
    "medicaid_priced_from_root_index": FLAG,
}

#: ``branch_arrays.metadata``.
BRANCH_ARRAYS = {
    "shared_until_first_read": FLAG,
    "parent_copies_on_first_read": FLAG,
    "sources_frozen": FLAG,
    **_texts("by port_of"),
    "policyengine_core_version": VERSION,
}

#: ``compute_shift_sweep._metadata``, less the baseline facts.
METADATA = {
    **RUN,
    "year": NUMBER,
    **_texts(
        """
        description model_url policyengine_package country_model_package
        country_model_version data_package data_version
        """
    ),
    "policyengine_bundle": BUNDLE,
    "health_tanf_programs": HEALTH_PROGRAMS,
    "branch_arrays": BRANCH_ARRAYS,
}

DECILES = Rows(_numbers("decile weight mean_net"), 10, 10)
DECILE_SHARES = Rows(NUMBER, 10, 10)

#: ``health_tanf``'s sums, which the national and the state totals both hold.
HEALTH = _numbers(
    """
    federal_health state_health health_total health_value federal_health_split
    state_health_split federal_health_other state_health_programs state_only_coverage
    healthier_oregon_overlap unfunded_federal unfunded_state excluded_health_programs
    tanf_in_state_benefits tanf_charge premium_tax_credit ptc_value_not_in_force
    """
)
#: What ``fiscal`` adds where the engine's credits hold a repaid advance credit,
#: as policyengine-us does from 2.273.0. A unit holds all of it or none.
REPAID_CREDIT = _numbers(
    "repaid_advance_ptc_in_force household_tax_before_refundable_credits_model"
)
COMPONENTS = {
    **HEALTH,
    **REPAID_CREDIT,
    **_numbers(
        """
        household_tax_before_refundable_credits household_refundable_tax_credits
        household_refundable_tax_credits_model premium_tax_credit_in_force
        dependent_income_tax household_refundable_local_tax_credits
        household_local_benefits household_benefits employer_payroll_tax
        fed_income_tax_main_rates fed_capital_gains_tax fed_alternative_minimum_tax
        fed_net_investment_income_tax fed_nonrefundable_credits
        fed_other_income_tax_items fed_income_tax_before_refundable_credits
        employee_social_security_tax employee_medicare_tax
        employer_social_security_tax employer_medicare_tax self_employment_tax
        state_tax_before_refundable_credits state_refundable_credits state_benefits
        income_tax_refundable_credits eitc refundable_ctc snap ssi tanf wic
        health_benefits household_market_income household_net_income
        additional_medicare_tax employee_state_payroll_tax flat_tax
        local_income_tax_before_refundable_credits local_occupational_tax
        """
    ),
}
STATE_COMPONENTS = {
    **HEALTH,
    **_numbers(
        """
        household_weight household_state_tax_before_refundable_credits
        household_refundable_state_tax_credits household_state_benefits
        household_tax_before_refundable_credits household_refundable_tax_credits
        household_benefits eitc snap tanf capital_gains_tax alternative_minimum_tax
        net_investment_income_tax premium_tax_credit_in_force
        repaid_advance_ptc_in_force
        """
    ),
}
PAYROLL_TAXES = """
    employee_state_payroll_tax employer_state_payroll_tax employer_local_payroll_tax
    employer_federal_unemployment_tax additional_medicare_tax
"""
MATCH_GROUPS = _numbers("medicaid chip_child chip_pregnant_standard msp")
GAP = _numbers("residual scale")

LEVEL = {
    "shift_pct": NUMBER,
    "results": _numbers(
        """
        fed_revenue state_revenue healthcare_benefit_value_total medicaid_cost_total
        chip_benefit_total aca_ptc_total net_income_total
        net_income_including_health_benefits_total market_income_total households
        people_in_poverty people
        """
    ),
    "distribution": {
        **_numbers(
            """
            market_gini net_gini net_gini_including_health_benefits top_1_share
            top_0_1_share market_top_10_share market_top_1_share market_top_0_1_share
            """
        ),
        "decile_shares": DECILE_SHARES,
        "decile_shares_including_health_benefits": DECILE_SHARES,
    },
    "components": COMPONENTS,
    "states": By(STATES, STATE_COMPONENTS),
    "payroll_states": By(STATES, _numbers(PAYROLL_TAXES)),
    "health_gaps": {
        "federal_benefit_cost + state_benefit_cost differ from Medicaid, CHIP and MSP cost": GAP,
        "the federal and state health parts differ from healthcare_benefit_value": GAP,
    },
    "federal_match_check": MATCH_GROUPS,
    "medicaid_relative_index_max_abs_diff": NUMBER,
    "deciles": DECILES,
}

SHARE = {"label": TEXT, **_numbers("share amount_b total_b")}


def _income_chart(components):
    return {
        **_texts("title rank_variable"),
        "total_b": NUMBER,
        "components": Rows(_texts("key label description color"), 4),
        "groups": Rows(
            {
                "label": TEXT,
                **_numbers(
                    "lower_percentile upper_percentile household_weight total_b mean_per_household"
                ),
                "components_b": _numbers(components),
            },
            12,
            12,
        ),
    }


CHARTS = {
    "year": NUMBER,
    "source": {
        name: fields
        for name, fields in METADATA.items()
        if name not in ("health_tanf_programs", "branch_arrays")
    },
    "grouping": TEXT,
    "views": _texts("composition absolute shareOfTotal"),
    "market": _income_chart("labor capital otherMarket"),
    "net": _income_chart("market benefits refundableCredits taxes"),
    "capitalBenchmarks": {
        "summary": TEXT,
        "local": Rows(
            {
                **_texts("label description"),
                "shares": {"top10": SHARE, "top1": SHARE, "top01": SHARE},
            },
            3,
        ),
        "external": Rows(_texts("source url benchmark comparison"), 10),
    },
}

RANGE = Rows(NUMBER, 2, 2)
INTERVAL = {
    "covers": TEXT,
    **_numbers("shift_pct draws seed clusters"),
    "poverty": {
        **_numbers(
            """
            baseline_poverty_percent change_points leave_poverty_points
            enter_poverty_points clusters_that_move largest_cluster_points
            ten_largest_clusters_points standard_error_points
            """
        ),
        "interval_95_points": RANGE,
    },
    "revenue": {**_numbers("total_rev_change_b standard_error_b"), "interval_95_b": RANGE},
    "states_with_payroll": By(
        STATES, {**_numbers("state_net_change_with_payroll_b standard_error_b"), "interval_95_b": RANGE}
    ),
    "states": By(
        STATES, {**_numbers("state_net_change_b standard_error_b"), "interval_95_b": RANGE}
    ),
}

#: ``run_unit``'s file.
UNIT = {
    "study": TEXT,
    **_numbers("year dataset_end_year"),
    # The unit's own metadata holds no facts: the join works them out.
    "metadata": {**METADATA, "baseline_facts": {}},
    "constants": CONSTANTS,
    "baseline_fact_sums": _numbers(
        """
        positive_labor_income positive_capital_income
        households_with_positive_capital_income households
        """
    ),
    "groups": Rows({"states": Rows(NUMBER, 51, 1), **_numbers("households people")}, 51, 1),
    "levels": Rows(LEVEL, LEVELS),
    "income_charts": CHARTS,
    "interval": INTERVAL,
}

ALTERNATIVE_LEVEL = {
    key: LEVEL[key] for key in (
        "shift_pct", "components", "states", "health_gaps", "federal_match_check",
        "medicaid_relative_index_max_abs_diff",
    )
}
INCOME_CHANGES = _numbers("labor_income_change_b capital_income_change_b")
ALTERNATIVE_UNIT = {
    **{key: UNIT[key] for key in ("study", "year", "dataset_end_year", "constants", "groups")},
    "metadata": {key: field for key, field in METADATA.items() if key != "description"},
    "alternative": NAME,
    **INCOME_CHANGES,
    "levels": Rows(ALTERNATIVE_LEVEL, 1, 1),
}

SPREAD_LEVEL = {**ALTERNATIVE_LEVEL, "payroll_states": LEVEL["payroll_states"]}
SPREAD_UNIT = {**ALTERNATIVE_UNIT, "levels": Rows(SPREAD_LEVEL, 2, 2)}

HEALTH_CHANGES = """
    health_change_b federal_health_change_b state_health_change_b
    premium_tax_credit_change_b ptc_value_not_in_force_change_b
    healthier_oregon_overlap_change_b state_only_coverage_change_b
    unfunded_federal_coverage_change_b unfunded_state_coverage_change_b
    excluded_health_programs_change_b tanf_change_b tanf_state_charge_change_b
    tanf_in_state_benefits_change_b eitc_change_b snap_change_b
    state_tax_before_refundable_credits_change_b state_refundable_credits_change_b
    state_benefits_change_b
"""
#: ``compute_shift_sweep._scenario_row``.
ROW = {
    "label": TEXT,
    "state_deltas": By(
        STATES,
        _numbers(
            HEALTH_CHANGES
            + """
            state_net_change_b state_net_excluding_health_tanf_change_b
            federal_health_split_change_b state_health_split_change_b
            household_tax_before_refundable_credits_change_b
            household_refundable_tax_credits_change_b household_benefits_change_b
            capital_gains_tax_change_b amt_change_b niit_change_b household_weight
            """
        ),
    ),
    # Always empty here: marginal rates are per household.
    "federal_mtrs": Rows(NUMBER, 0),
    "federal_match_flags": MATCH_GROUPS,
    **_numbers(
        HEALTH_CHANGES
        + """
        shift_pct net_gini net_gini_including_health_benefits market_gini
        net_top_10_share net_top_1_share net_top_0_1_share
        market_top_10_share market_top_1_share market_top_0_1_share
        spm_poverty_rate fed_revenue_b
        total_rev_change_b total_rev_change_excluding_health_b
        total_rev_change_published_definition_b household_tax_change_b
        refundable_credits_change_b refundable_credits_model_change_b
        premium_tax_credit_in_force_change_b benefits_change_b employer_payroll_change_b
        fed_income_tax_before_refundable_credits_change_b fed_main_rates_change_b
        fed_capital_gains_tax_change_b fed_amt_change_b fed_niit_change_b
        fed_nonrefundable_credits_change_b fed_other_income_tax_items_change_b
        dependent_income_tax_change_b employee_ss_tax_change_b
        employee_medicare_tax_change_b employer_ss_tax_change_b
        employer_medicare_tax_change_b self_employment_tax_change_b
        refundable_ctc_change_b ssi_change_b wic_change_b health_value_change_b
        taxes_outside_charts_change_b additional_medicare_tax_change_b
        employee_state_payroll_tax_change_b flat_tax_change_b
        local_income_tax_before_refundable_credits_change_b
        local_occupational_tax_change_b local_refundable_credits_change_b
        local_benefits_change_b local_transfers_change_b market_income_change_b
        net_income_change_b identity_residual_b chart_identity_residual_b
        revenue_change_b income_tax_change_b medicaid_relative_index_max_abs_diff
        """
    ),
}

#: ``compute_shift_sweep``'s file, with the decile impacts and how the units ran.
SWEEP = {
    "year": NUMBER,
    "metadata": {
        **METADATA,
        "baseline_facts": {
            **_numbers(
                """
                labor_income_t positive_labor_income_t positive_capital_income_t
                households_with_positive_capital_income_share
                """
            ),
            "decile_impacts": {
                "methodology": TEXT,
                "baseline_mean_net_by_decile": DECILES,
                "scenarios": Rows(
                    {
                        "shift_pct": NUMBER,
                        "deciles": Rows(
                            _numbers(
                                "decile weight mean_net baseline_mean_net delta_mean_net pct_change"
                            ),
                            10,
                        ),
                    },
                    LEVELS,
                ),
            },
        },
        "state_groups": {
            "dataset_end_year": NUMBER,
            "national_totals": TOTALS,
            "units": Rows(
                {"shift_pcts": Rows(NUMBER, LEVELS), "run_date": TEXT, "groups": NUMBER}, LEVELS
            ),
        },
    },
    "scenarios": Rows(ROW, LEVELS),
}

_PAYROLL_CHANGES = {f"{name}_change_b": NUMBER for name in PAYROLL_TAXES.split()}
#: ``state_payroll_by_state``'s file.
PAYROLL = {
    "year": NUMBER,
    "variables": Rows(NAME, 5),
    "baseline_b": By(STATES, _numbers(PAYROLL_TAXES)),
    "metadata": {**RUN, "policyengine_bundle": BUNDLE},
    "scenarios": Rows(
        {
            "shift_pct": NUMBER,
            "states": By(STATES, _PAYROLL_CHANGES),
            "national": _PAYROLL_CHANGES,
        },
        LEVELS,
    ),
}

INTERVALS = {
    "year": NUMBER,
    "metadata": {**METADATA, "baseline_facts": {}},
    "intervals": Rows(INTERVAL, LEVELS),
}

#: The files the comparison writes for one side.
COMPARED = {"sweep": SWEEP, "payroll": PAYROLL, "charts": CHARTS, "intervals": INTERVALS}


def check(value, fields, path="the file"):
    """Refuse a value that isn't exactly what ``fields`` allows. None passes."""
    if value is None:
        return
    kind = type(value).__name__
    if isinstance(fields, Match):
        if not isinstance(value, str) or not re.fullmatch(fields.pattern, value):
            raise ValueError(f"{path} isn't {fields.what}")
    elif fields == TEXT:
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            raise ValueError(f"{path} isn't a text of up to {MAX_TEXT:,} characters")
    elif fields == FLAG:
        if not isinstance(value, bool):
            raise ValueError(f"{path} isn't a yes or no but a {kind}")
    elif fields == NUMBER:
        # numpy's float64 is a float, and JSON has no other numbers.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{path} isn't a single number but a {kind}")
        if not math.isfinite(value):
            raise ValueError(f"{path} isn't a finite number")
    elif isinstance(fields, Rows):
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{path} isn't a list but a {kind}")
        if len(value) > fields.most:
            raise ValueError(f"{path} has {len(value)} rows, over the limit of {fields.most}")
        for i, part in enumerate(value):
            check(part, fields.each, f"{path}[{i}]")
    elif not isinstance(value, dict):
        raise ValueError(f"{path} isn't a table but a {kind}")
    elif isinstance(fields, Map):
        if len(value) > fields.most:
            raise ValueError(f"{path} has {len(value)} entries, over the limit of {fields.most}")
        for name, part in value.items():
            check(name, fields.names, f"{path}: an entry's name")
            check(part, fields.each, f"{path}: an entry")
    else:
        listed = _fields(fields)
        unlisted = sum(name not in listed for name in value)
        if unlisted:
            # Not their names: an unlisted name can be a household's id.
            raise ValueError(
                f"{path} holds {unlisted} fields that analysis/upload.py doesn't list"
            )
        for name, part in value.items():
            check(part, listed[name], f"{path}: {name}")


def _fields(fields):
    return dict.fromkeys(fields.names, fields.each) if isinstance(fields, By) else fields


#: Fields that can hold None: two on an engine without that test, and the labor
#: income that a scenario leaves unchanged (``ai_scenarios.labor_crossover_income``):
#: None without a spread, without positive weighted labor income, or where that
#: income is too large or too small for a float.
MAY_BE_NONE = frozenset({
    "federal_match_check", "medicaid_relative_index_max_abs_diff", "labor_crossover_income",
})


# --- The 2030 scenarios ---------------------------------------------------------

#: ``national_constants.scenario_totals``.
AI_TOTALS = {
    **TOTALS,
    "capital_income": {
        **TOTALS["capital_income"],
        **_numbers("partnership_s_corp_income taxable_pension_income taxable_ira_distributions"),
    },
    "spreads": Map(Match(r"\d{1,17}\.\d{1,20}(e[+-]\d{2,3})?|\de[+-]\d{2,3}", "a spread"),
                   _numbers("base change"), 60),
}
AI_CONSTANTS = {**CONSTANTS, "totals": AI_TOTALS}
COUNTED = {"parameter": PARAMETER, "programs_removed": PROGRAMS}
#: ``policyengine_runtime.runtime_fingerprint``.
FINGERPRINT = {
    "packages": BUNDLE["runtime_packages"],
    "legacy_input_renames": BUNDLE["legacy_input_renames"],
    "net_income_excluded_benefits": PROGRAMS,
    "dataset_sha256": SHA256,
    "runtime_revision": NUMBER,
    "digest": Match("[0-9a-f]{16}", "a runtime digest"),
    "parameter_overrides": BUNDLE["parameter_overrides"],
}
#: ``compute_ai_scenarios._metadata`` and the run's own record.
AI_METADATA = {
    **RUN,
    **_texts("""description model_url corporate_tax_scope_note country_model_package
              country_model_version data_package data_version certified_data_build_id"""),
    "year": NUMBER,
    "capital_income_vars": INCOME_VARIABLES,
    "certified_data_artifact_sha256": SHA256,
    "legacy_input_renames": BUNDLE["legacy_input_renames"],
    "net_income_excluded_benefits": PROGRAMS,
    "branch_arrays": BRANCH_ARRAYS,
    "runtime_fingerprint": FINGERPRINT,
    "policyengine_bundle": BUNDLE,
    "health_programs": HEALTH_PROGRAMS,
    "tanf_counted_once": COUNTED,
}
FACTORS = _numbers("labor capital")
WAGES = _numbers("wages above workers_above workers")
#: ``ai_scenarios.shock_sums``: its sums, then its settings.
SHOCK = {
    **_numbers("""baseline_positive_labor shocked_positive_labor
                  baseline_positive_capital shocked_positive_capital"""),
    "passthrough_parts": FACTORS,
}
SETTINGS = {
    **_numbers("""target_labor_growth target_capital_growth effective_capital_growth
                  inequality_lambda labor_crossover_income"""),
    **dict.fromkeys(("labor_income_vars", "capital_income_vars", "labor_stored_inputs_set",
                     "related_inputs_set"), INCOME_VARIABLES),
}
#: ``compute_transfer_detail.program_totals``: national sums of the engine's programs and
#: aggregates, and the credit totals as that function defines them.
PROGRAM_NAME = Match(r"(?!.*\d{5})[a-z][a-z0-9_]{0,150}", "a program name")
PROGRAM_TOTALS = Map(PROGRAM_NAME, NUMBER, 120)
PROGRAM_LISTS = dict.fromkeys(("benefit_programs", "health_programs"), Rows(PROGRAM_NAME, 60, 1))
#: The sums of ``compute_ai_scenarios.baseline_sums``, then ``scenario_sums``, each with
#: the program totals that ``run_scenario_unit`` adds.
BASE_SUMS = {
    "program_totals": PROGRAM_TOTALS,
    "metrics": LEVEL["results"], "revenue": COMPONENTS, "removed_b": NUMBER,
    "flags": MATCH_GROUPS, "context": {"factors": FACTORS, "wages": WAGES},
}
AI_SUMS = {
    **{k: v for k, v in BASE_SUMS.items() if k != "context"},
    "shock": {**SHOCK, "labor_power_change": NUMBER},
    "factors": FACTORS, "wages": WAGES,
}
#: What those two return beside their sums, once the groups are joined. For the baseline,
#: ``run_scenario_unit`` adds ``local_lines`` and the two lists of programs.
COMMON_OTHER = {"states": LEVEL["states"], "cap": NUMBER, "drift": NUMBER,
                "distribution": LEVEL["distribution"], "local_lines": FLAG}
AI_OTHER = {**COMMON_OTHER, "counted_once": COUNTED, "settings": SETTINGS}
BASE_OTHER = {**COMMON_OTHER, **PROGRAM_LISTS}
AI_KEYS = _texts("key checkpoint_key")
#: A scenario's sampling interval, on the revenue that counts health coverage and TANF.
AI_INTERVAL = {
    **{k: v for k, v in INTERVAL.items() if k not in ("shift_pct", "states_with_payroll")},
    "revenue": _numbers("total_rev_change_with_health_b standard_error_b") | {"interval_95_b": RANGE},
    "states": By(STATES, _numbers("state_net_change_with_health_and_tanf_b standard_error_b")
                 | {"interval_95_b": RANGE}),
}
#: ``run_scenario_unit``'s file, for the baseline or a scenario.
AI_UNIT = {
    **AI_KEYS, "study": TEXT, **_numbers("year dataset_end_year"),
    "interval": AI_INTERVAL,
    "groups": UNIT["groups"], "constants": AI_CONSTANTS,
    "metadata": {**AI_METADATA, "move_partners_earnings": FLAG},
    "sums": {**BASE_SUMS, **AI_SUMS}, "other": {**BASE_OTHER, **AI_OTHER},
}
#: What one group's process leaves for ``run_scenario_unit``, beside its households.
AI_GROUP = {k: AI_UNIT[k] for k in ("metadata", "sums", "other")}
AI_GROUP.update(totals=AI_TOTALS, health_gaps=LEVEL["health_gaps"])

CAP = _numbers("""social_security_cap wage_income_above_cap share_of_wages_above_cap
                  share_of_workers_above_cap""")
SHARES = _numbers("modelled_labor_share modelled_capital_share")
TANF = {**COUNTED, "amount_removed_b": NUMBER}
AI_METRICS = {
    **_numbers("""market_gini net_gini net_gini_including_health_benefits spm_poverty_rate
                  net_top_10_share net_top_1_share net_top_0_1_share net_bottom_10_share
                  net_bottom_20_share market_top_10_share market_top_1_share market_top_0_1_share
                  mean_net_income mean_market_income fed_revenue_b state_revenue_b
                  medicaid_relative_index_max_abs_diff"""),
    "decile_shares": DECILE_SHARES, "federal_match_flags": MATCH_GROUPS,
}
#: ``compute_ai_scenarios.scenario_row``.
AI_ROW = {
    **AI_METRICS,
    "scenario": {
        **_texts("name label inequality"), "hold_shares_fixed": FLAG,
        **_numbers("""annual_gdp_growth target_labor_share baseline_labor_share realization_rate
                      gdp_growth capital_growth effective_capital_growth labor_growth inequality_lambda"""),
    },
    "diagnostics": {**SETTINGS, **SHOCK, **_numbers("achieved_labor_growth labor_growth_error")},
    "factor_shares": {**SHARES, **_numbers("positive_labor_income positive_capital_income")},
    "tanf_counted_once": TANF, "social_security_cap": CAP,
    "state_deltas": By(STATES, _numbers("""
        state_tax_change_b state_refundable_credits_change_b state_benefits_change_b
        state_net_change_b household_tax_change_b eitc_change_b snap_change_b household_weight
        health_spending_change_b federal_health_spending_change_b state_health_spending_change_b
        premium_tax_credit_change_b tanf_change_b state_net_change_with_health_and_tanf_b
    """)),
    **_numbers("""
        total_rev_change_b household_tax_change_b refundable_credits_change_b benefits_change_b
        employer_payroll_change_b fed_income_tax_change_b fed_main_rates_change_b
        fed_capital_gains_tax_change_b fed_amt_change_b fed_niit_change_b employee_ss_tax_change_b
        employee_medicare_tax_change_b employer_ss_tax_change_b employer_medicare_tax_change_b
        self_employment_tax_change_b state_tax_change_b state_refundable_credits_change_b
        state_benefits_change_b eitc_change_b refundable_ctc_change_b snap_change_b ssi_change_b
        tanf_change_b wic_change_b health_benefits_change_b market_income_change_b net_income_change_b
        identity_residual_b payroll_change_b dependent_income_tax_change_b additional_medicare_tax_change_b
        employee_state_payroll_tax_change_b flat_tax_change_b local_income_tax_change_b
        local_occupational_tax_change_b local_refundable_credits_change_b local_benefits_change_b
        federal_refundable_credits_change_b lines_residual_b total_rev_change_with_health_b
        health_spending_change_b federal_health_spending_change_b state_health_spending_change_b
        premium_tax_credit_change_b
    """),
}
#: ``ai_scenarios.json``, as ``join_scenario_units`` writes it.
AI_SCENARIOS = {
    "year": NUMBER,
    "metadata": {
        **AI_METADATA, "tanf_counted_once": TANF,
        "move_partners_earnings": FLAG,
        "budget_lab_version": Match(r"v1\.0\.1", "the October input version"),
        **_numbers("shock_revision output_revision"),
        "state_groups": {
            "dataset_end_year": NUMBER, "code_commit": COMMIT, "national_totals": AI_TOTALS,
            "units": Rows({**AI_KEYS, "run_date": DATE, "groups": NUMBER}, 60),
        },
    },
    "baseline": {
        **AI_METRICS, "scenario": _texts("name label"),
        "context": {
            **CAP, **SHARES,
            **_numbers("""positive_labor_income_t positive_capital_income_t health_spending_b
                          federal_health_spending_b state_health_spending_b premium_tax_credit_b"""),
        },
    },
    "scenarios": Rows(AI_ROW, 60),
    "sensitivities": {
        "realization": Rows(AI_ROW, 60),
        "capital_scope_excluding_retirement": Rows(AI_ROW, 60),
    },
}


#: What ``join_scenario_units --intervals-output`` writes.
AI_INTERVALS = {
    "year": NUMBER, "metadata": AI_SCENARIOS["metadata"],
    "intervals": Rows({"key": TEXT, **AI_INTERVAL}, 60, 1),
}
#: What ``join_scenario_units --transfer-output`` writes, as ``compute_transfer_detail`` does.
AI_TRANSFERS = {
    "year": NUMBER,
    "metadata": {
        **{k: AI_SCENARIOS["metadata"][k] for k in (
            "run_date", "budget_lab_version", "shock_revision", "policyengine_version",
            "country_model_version", "dataset_uri", "dataset_sha256", "certified_data_build_id",
            "certified_data_artifact_sha256", "legacy_input_renames", "net_income_excluded_benefits",
            "branch_arrays", "runtime_fingerprint", "state_groups",
        )},
        **PROGRAM_LISTS, "benefit_programs_sum_residual_b": NUMBER, "note": TEXT,
    },
    "baseline_totals": PROGRAM_TOTALS,
    "scenarios": dict.fromkeys(("compressive", "proportional", "expansive"),
                               {"totals": PROGRAM_TOTALS, "deltas_b": PROGRAM_TOTALS}),
}


def missing(value, fields, path):
    """What a value that ``check`` allows lacks of ``fields``, as messages.

    Leaves ``REPAID_CREDIT`` to the join, which knows whether the engine has it.
    """
    if value is None:
        return [f"{path} is missing"]
    if isinstance(fields, Rows):
        if len(value) < fields.least:
            return [f"{path} has {len(value)} rows, not {fields.least}"]
        return [
            problem
            for i, part in enumerate(value)
            for problem in missing(part, fields.each, f"{path}[{i}]")
        ]
    if not isinstance(fields, (dict, By)):
        return []
    return [
        problem
        for name, each in sorted(_fields(fields).items())
        if not (name in MAY_BE_NONE and name in value and value[name] is None)
        and not (name in REPAID_CREDIT and name not in value)
        for problem in missing(value.get(name), each, f"{path}: {name}")
    ]


def only(value, fields):
    """The parts of a table that ``fields`` lists, checked."""
    kept = {name: value[name] for name in fields if name in value}
    check(kept, fields)
    return kept


def write(value, path, fields):
    """Write ``value`` as JSON if it holds what ``fields`` lists and nothing else."""
    check(value, fields)
    text = json.dumps(value, indent=2)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as out:
        out.write(text)
