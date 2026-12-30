"""Check a cloud rerun of the AI scenarios and write its results into the repo.

Each cloud job uploads one folder. ``r2-<variant>`` holds a scenario run,
``pop-july-per-capita`` one whose baseline counts population growth once, and
``pop-medicare`` the Additional Medicare Tax in each Rapid case. The jobs
run ANALYSIS_COMMIT with one patch applied, so every output records the patch's
hash, the cloud branch's commit and the run beside that commit.

The script checks every folder before it writes anything, and stops with
"Refused" at the first problem. Facts that no run produces, such as IRS totals,
carry over from the current files.

Usage:
    python -m analysis.ingest_rerun FOLDER --scenarios RUN_ID COMMIT
        --medicare RUN_ID COMMIT [--root DIR] [--check]

COMMIT is the cloud branch's commit, which no artifact records. ``--root``
reads and writes the outputs under another directory. ``--check`` stops before
writing.
"""

import argparse
import json
import math
import os
import re
import sys
from dataclasses import replace

from . import reconcile_budget_lab as bridge
from .ai_scenarios import (
    CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    CORPORATE_TAX_SCOPE_NOTE,
    build_scenario,
    default_scenario_grid,
)
from .compute_ai_scenarios import (
    JULY_CBO_GROWTH_FACTOR,
    JULY_TARGET_LABOR_SHARES,
    REALIZATION_SWEEP,
)
from .compute_state_exposure import SCOPE_NOTE
from .website_exports import ai_scenarios_website_payload

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RUN_URL = "https://github.com/PolicyEngine/ai-inequality/actions/runs/"

ANALYSIS_COMMIT = "a4a623e38b1c1b6d8a84b7201a685c7812b668da"
#: The pinned commit's runner recorded this revision with the patch identified below.
SHOCK_REVISION = 2
FIX_PATCH_SHA256 = "3b5575db7e258daaf0a5f9307502ef51aea09ab43e8b032c7c1664fffe4960eb"
PACKAGES = {
    "policyengine": "5.0.1",
    "policyengine-us": "1.764.6",
    "policyengine-core": "3.30.3",
    "spm-calculator": "0.3.1",
}
JULY_BUILD = "populace-us-2024-buildp-sparse-rmloss100-cae8640-20260728T011454Z"
JULY_SHA256 = "48b9d479fb4fd1c3537f9383ce4697d130b6f618658409d74f6233c43b994c7e"
DECEMBER_SHA256 = "23f749c812fca2c4674a51ec82d9e03c223816d26f72f3617f3856d602647f08"

PROPORTIONAL = "Rapid / proportional"
VARIANTS = ("compressive", "proportional", "expansive")
GRID = [scenario.label for scenario in default_scenario_grid()]
#: The cases that the smaller data tests run.
FIVE_CASES = [
    PROPORTIONAL,
    "Rapid / compressive",
    "Rapid / expansive",
    "Moderate / proportional",
    "Slow / proportional",
]
DEPENDENTS = ("survey_cap", "drop_income", "survey_back", "wide", "filers_all_wide")
_GAINS = "long_term_capital_gains_before_response"
#: Data test: (its key in data_sensitivity.json, the amounts it scales).
SCALED = {
    "rent": ("rent", {"rental_income"}),
    "gains": ("gains", {_GAINS}),
    "rent-gains": ("rent_and_gains", {"rental_income", _GAINS}),
}
#: The 2024 totals ($B) that the scaled amounts must reach.
SCALED_TO_B = {"rental_income": 92.3, _GAINS: 1087.4}
SEP_TO_B = 2.4
DATA_TESTS = ("dec16", *SCALED, "sep", *DEPENDENTS)
JOBS = [f"r2-{v}" for v in ("october", "july", "transfers", *DATA_TESTS, "noise")]
JOBS += ["pop-medicare", "pop-july-per-capita"]
#: The published run on the Budget Lab's July inputs, before the code fixes.
BEFORE_FIXES = "analysis/outputs/ai_scenarios_buildp_corrected.json"

#: Largest gap ($B) between a change in household net income and the sum of its
#: parts. float32 totals leave about 0.00004.
RESIDUAL_LIMIT_B = 1e-3
#: Largest gap ($B) between one total calculated in two jobs.
SAME_TOTAL_B = 1e-3
#: medicare_tax.py's totals that a scenario run also reports, as changes.
PAYROLL_LINES = {
    "employee_social_security_tax": "employee_ss_tax_change_b",
    "employer_social_security_tax": "employer_ss_tax_change_b",
    "employee_medicare_tax": "employee_medicare_tax_change_b",
    "employer_medicare_tax": "employer_medicare_tax_change_b",
    "self_employment_tax": "self_employment_tax_change_b",
}


class Refused(ValueError):
    """The artifacts aren't one complete rerun of the expected code and data."""


def require(ok, message):
    if not ok:
        raise Refused(message)


def _not_finite(token):
    raise ValueError(f"holds {token}")


def read(folder, job, name):
    path = os.path.join(folder, job, name)
    try:
        with open(path) as handle:
            text = handle.read()
        return (
            json.loads(text, parse_constant=_not_finite)
            if name.endswith(".json")
            else text
        )
    except (OSError, ValueError) as error:
        raise Refused(f"{job}/{name}: {error}") from error


def check_code(folder):
    """Refuse unless every job ran the same patched code; return the patch's hash.

    Only some jobs record the commit they patched. Their code.diff names the
    files it started from, so one diff for all jobs means one commit for all.
    """
    require(os.path.isdir(folder), f"no folder {folder}")
    present = {d for d in os.listdir(folder) if d.startswith(("r2-", "pop-"))}
    missing = sorted(set(JOBS) - present)
    require(not missing, f"no folder for {', '.join(missing)}")
    hashes, diffs = {}, {}
    for job in sorted(present):
        digest = read(folder, job, "fix_sha256").strip()
        require(re.fullmatch("[0-9a-f]{64}", digest), f"{job}: bad fix_sha256 {digest!r}")
        hashes.setdefault(digest, []).append(job)
        # git may print longer file hashes in a larger clone.
        diff = re.sub(
            r"(?m)^index (\w{7})\w*\.\.(\w{7})\w*",
            r"index \1..\2",
            read(folder, job, "code.diff"),
        )
        diffs.setdefault(diff, []).append(job)
    require(len(hashes) == 1, f"the jobs applied different patches: {hashes}")
    require(
        set(hashes) == {FIX_PATCH_SHA256},
        f"the jobs applied patch {next(iter(hashes))}, not {FIX_PATCH_SHA256}",
    )
    require(
        len(diffs) == 1 and all(diffs),
        f"the jobs ran different code: {sorted(diffs.values())}",
    )
    return next(iter(hashes))


def check_metadata(job, metadata, version):
    expected = {
        "budget_lab_version": version,
        "shock_revision": SHOCK_REVISION,
        "country_model_version": PACKAGES["policyengine-us"],
        "certified_data_build_id": JULY_BUILD,
    }
    for field, value in expected.items():
        found = metadata.get(field)
        require(found == value, f"{job}: {field} is {found!r}, not {value!r}")
    packages = metadata.get("runtime_fingerprint", {}).get("packages")
    require(packages == PACKAGES, f"{job}: ran {packages}, not {PACKAGES}")


def check_scenarios(job, run, labels=GRID, version="v1.0.1"):
    """Refuse a run with the wrong model, data, inputs or cases, or a broken sum."""
    check_metadata(job, run["metadata"], version)
    found = run["metadata"].get("certified_data_artifact_sha256")
    require(found == JULY_SHA256, f"{job}: certified data {found}, not {JULY_SHA256}")

    def inputs(scenario):
        if version == "v1.0.0":
            scenario = replace(
                scenario,
                target_labor_share=JULY_TARGET_LABOR_SHARES[scenario.name],
                cbo_growth_factor=JULY_CBO_GROWTH_FACTOR,
            )
        return scenario.to_dict()

    grid = {scenario.label: inputs(scenario) for scenario in default_scenario_grid()}
    found = [row["scenario"]["label"] for row in run["scenarios"]]
    require(found == list(labels), f"{job}: scenarios are {found}, not {list(labels)}")
    for row in run["scenarios"]:
        label = row["scenario"]["label"]
        require(
            row["scenario"] == grid[label], f"{job}: {label} has other inputs"
        )

    tests = run["sensitivities"]
    if labels is GRID:
        expected = {
            "realization": [
                build_scenario("Rapid", inequality="proportional", realization_rate=rate)
                for rate in REALIZATION_SWEEP
            ],
            "capital_scope_excluding_retirement": [
                build_scenario(name, inequality="proportional")
                for name in ("Slow", "Moderate", "Rapid")
            ],
        }
        for test, scenarios in expected.items():
            require(
                [row["scenario"] for row in tests.get(test, ())]
                == [inputs(scenario) for scenario in scenarios],
                f"{job}: {test} rows have other inputs",
            )
        for row in tests["capital_scope_excluding_retirement"]:
            require(
                row["diagnostics"]["capital_income_vars"]
                == list(CAPITAL_INCOME_VARS_EXCL_RETIREMENT),
                f"{job}: {row['scenario']['name']} still counts retirement income",
            )
    for row in [*run["scenarios"], *(r for rows in tests.values() for r in rows)]:
        off = row["identity_residual_b"]
        require(
            abs(off) < RESIDUAL_LIMIT_B,
            f"{job}: {row['scenario']['label']} net income is off by ${off}B",
        )


def check_plain(folder, job, run):
    """Refuse a data test or a changed baseline where a main run belongs."""
    edited = "sensitivity" in run or os.path.exists(os.path.join(folder, job, "data.json"))
    require(not edited, f"{job}: holds a sensitivity test, not the main run")


def check_data_test(folder, variant, run_url):
    """Load one data test, with its edit to the data checked as well."""
    job = f"r2-{variant}"
    run = read(folder, job, "ai_scenarios.json")
    check_scenarios(job, run, GRID if variant in ("dec16", "sep") else FIVE_CASES)
    december = variant == "dec16" or variant in SCALED
    record = run["sensitivity"]
    for field, value in {
        "analysis_commit": ANALYSIS_COMMIT,
        "source_sha256": DECEMBER_SHA256 if december else JULY_SHA256,
        "run": run_url,
        "data": read(folder, job, "data.json"),
    }.items():
        found = record.get(field)
        require(found == value, f"{job}: {field} is {found!r}, not {value!r}")
    data = record["data"]
    if variant in SCALED:
        edits = data.get("scaled", {})
        edited = set(edits) == SCALED[variant][1] and all(
            math.isclose(edit["after_b"], SCALED_TO_B[name], abs_tol=0.01)
            for name, edit in edits.items()
        )
    elif variant == "sep":
        edited = set(data) == {"sep"} and math.isclose(
            data["sep"]["total_b"], SEP_TO_B, abs_tol=0.01
        )
    else:
        edited = data.get("variant") == variant
    require(edited, f"{job}: data.json describes another edit")
    return run


def rename_state_taxes(run):
    """Name each state's change in all household taxes for what it holds.

    The cloud runs label it federal. The national row already has this name.
    """
    names = {"federal_tax_change_b": "household_tax_change_b"}
    for row in [
        *run["scenarios"],
        *(r for rows in run["sensitivities"].values() for r in rows),
    ]:
        row["state_deltas"] = {
            code: {names.get(field, field): value for field, value in state.items()}
            for code, state in row["state_deltas"].items()
        }


def rapid(run, variant):
    name = "shares fixed" if variant == "shares_fixed" else variant
    return next(
        r for r in run["scenarios"] if r["scenario"]["label"] == f"Rapid / {name}"
    )


def changes(run):
    """A run's baseline poverty rate and each case's change in revenue and poverty."""
    base = run["baseline"]["spm_poverty_rate"]
    return {
        "baseline_spm_poverty_rate": base,
        "scenarios": [
            {
                "label": row["scenario"]["label"],
                "total_rev_change_b": row["total_rev_change_b"],
                "spm_poverty_change_points": 100 * (row["spm_poverty_rate"] - base),
            }
            for row in run["scenarios"]
        ],
    }


def check_same(job, what, found, expected, limit=SAME_TOTAL_B):
    require(
        math.isclose(found, expected, rel_tol=0, abs_tol=limit),
        f"{job}: {what} is {found}; r2-october has {expected}",
    )


def load_transfers(folder, october):
    job = "r2-transfers"
    doc = read(folder, job, "transfer_detail.json")
    check_metadata(job, doc["metadata"], "v1.0.1")
    require(
        list(doc["scenarios"]) == list(VARIANTS), f"{job}: cases {list(doc['scenarios'])}"
    )
    off = doc["metadata"]["benefit_programs_sum_residual_b"]
    require(
        off is not None and abs(off) < RESIDUAL_LIMIT_B, f"{job}: benefits off by ${off}B"
    )
    for variant in VARIANTS:
        check_same(
            job,
            f"Rapid / {variant} benefits",
            doc["scenarios"][variant]["deltas_b"]["household_benefits"],
            rapid(october, variant)["benefits_change_b"],
        )
    return doc


def load_states(folder, october):
    job = "r2-october"
    doc = read(folder, job, "state_exposure.json")
    codes = sorted(state["state"] for state in doc["states"])
    require(
        codes == sorted(rapid(october, "proportional")["state_deltas"]),
        f"{job}: state_exposure.json holds {len(codes)} states",
    )
    for state in doc["states"]:
        # The run named Washington's base "capital_only", but one of its two taxes
        # also covers wages above $1 million.
        if state.get("modelled_base_kind") == "capital_only":
            state["modelled_base_kind"] = "narrow"
        for variant in VARIANTS:
            row = rapid(october, variant)["state_deltas"][state["state"]]
            check_same(
                job,
                f"{state['state']}, {variant}",
                state["deltas_b"][variant],
                row["state_net_change_b"],
            )
    return doc


def load_noise(folder, october, run_url, fields):
    job = "r2-noise"
    doc = read(folder, job, "noise.json")
    missing = sorted(set(fields) - set(doc))
    require(not missing, f"{job}: noise.json has no {', '.join(missing)}")
    for field, value in {"analysis_commit": ANALYSIS_COMMIT, "run": run_url}.items():
        found = doc.get(field)
        require(found == value, f"{job}: {field} is {found!r}, not {value!r}")
    base = october["baseline"]["spm_poverty_rate"]
    change = 100 * (rapid(october, "proportional")["spm_poverty_rate"] - base)
    check_same(job, "the poverty change", doc["change_points"], change, 1e-6)
    return doc


def load_medicare(folder, october):
    """The change in the Additional Medicare Tax in each Rapid case.

    Those jobs record no model or data version. Their other payroll taxes must
    match the scenario run's, which shows that they share its data and shock.
    """
    job = "pop-medicare"
    base = read(folder, job, "baseline.json")
    amounts = {}
    for case in ("shares_fixed", *VARIANTS):
        totals, row = read(folder, job, f"{case}.json"), rapid(october, case)
        for total, change in PAYROLL_LINES.items():
            check_same(job, f"{case} {total}", totals[total] - base[total], row[change])
        amounts[row["scenario"]["label"]] = (
            totals["additional_medicare_tax"] - base["additional_medicare_tax"]
        )
    return amounts


def load_once(folder, october, run_url):
    """The run that counts population growth once, on October's data and inputs."""
    job = "pop-july-per-capita"
    run = read(folder, job, "ai_scenarios.json")
    check_scenarios(job, run)
    record = run["sensitivity"]
    for field, value in {
        "analysis_commit": ANALYSIS_COMMIT,
        "source_sha256": JULY_SHA256,
        "run": run_url,
        "data": {"variant": "july-per-capita"},
    }.items():
        found = record.get(field)
        require(found == value, f"{job}: {field} is {found!r}, not {value!r}")
    excess = income_excess(october, run)
    require(
        all(3.4 < pct < 3.55 for pct in excess.values()),
        f"{job}: baseline income falls by {excess}%, not by the population growth",
    )
    return run


def income_excess(twice, once):
    """Percent by which counting population growth twice raises each 2030 income."""
    fields = ("positive_labor_income_t", "positive_capital_income_t")
    before, after = (run["baseline"]["context"] for run in (twice, once))
    return {field: 100 * (before[field] / after[field] - 1) for field in fields}


def largest_moves(before, after):
    was, now = (
        {row["label"]: row for row in changes(run)["scenarios"]} for run in (before, after)
    )
    require(was.keys() == now.keys(), "the runs to compare have different cases")
    return {
        name: max(abs(now[label][field] - was[label][field]) for label in now)
        for name, field in (
            ("revenue_b", "total_rev_change_b"),
            ("poverty_points", "spm_poverty_change_points"),
        )
    }


def rapid_totals(run, theirs, side="ours"):
    """Rapid's full-year total for each wage spread, on the Budget Lab's accounting."""
    return {
        case: bridge.compare(run, theirs, "Rapid", case)[side]["total"]
        for case in bridge.CASES
        if case != "shares fixed"
    }


def rapid_parts(run, theirs, side="ours"):
    """The amounts that add up to each of ``rapid_totals``'s totals."""
    return {
        case: {
            part: bridge.compare(run, theirs, "Rapid", case)[side][part]
            for part in ("iit_net", "payroll", "cit")
        }
        for case in bridge.CASES
        if case != "shares fixed"
    }


def fix_sizes(before_fixes, july, october, once, code):
    """How far the code fixes, and counting population growth once, move the results."""
    theirs = bridge.load_theirs(bridge.THEIRS_PATH)
    return {
        "what": "How far each fix moves the 2030 scenarios.",
        "fixes": {
            "code_errors": {
                "what": (
                    "Benefits read shocked earnings; specified service income moves "
                    "with labor income; Massachusetts's TAFDC counts once. On the "
                    "Budget Lab's July inputs."
                ),
                "before": BEFORE_FIXES,
                "after": "analysis/outputs/ai_scenarios_v1_0_0_inputs.json",
                "largest_moves": largest_moves(before_fixes, july),
            },
            "population_growth": {
                "what": (
                    "The baseline counts population growth once, as policyengine-us "
                    "does from PolicyEngine/policyengine-us#9526. No committed "
                    "scenario run includes this fix."
                ),
                "before": "analysis/outputs/ai_scenarios.json",
                "after": {
                    **code,
                    "metadata": {f: once["metadata"][f] for f in bridge.RUN_FIELDS},
                    "positive_capital_income_t": once["baseline"]["context"][
                        "positive_capital_income_t"
                    ],
                    **changes(once),
                },
                "income_excess_pct": income_excess(october, once)[
                    "positive_labor_income_t"
                ],
                "largest_moves": largest_moves(october, once),
                "budget_lab_accounting_rapid_b": {
                    "before": rapid_totals(october, theirs),
                    "after": rapid_totals(once, theirs),
                    "theirs": rapid_totals(october, theirs, "full_year"),
                    "period": bridge.FULL_YEAR,
                },
                "budget_lab_accounting_rapid_parts_b": {
                    "before": rapid_parts(october, theirs),
                    "after": rapid_parts(once, theirs),
                    "theirs": rapid_parts(october, theirs, "full_year"),
                },
            },
        },
    }


def stamp(patch_sha256, run_id, cloud_commit):
    require(re.fullmatch(r"\d+", run_id), f"bad run ID {run_id!r}")
    require(
        re.fullmatch("[0-9a-f]{40}", cloud_commit),
        f"give the cloud branch's full commit, not {cloud_commit!r}",
    )
    return {
        "analysis_commit": ANALYSIS_COMMIT,
        "fix_patch_sha256": patch_sha256,
        "cloud_commit": cloud_commit,
        "run": RUN_URL + run_id,
        "code_note": (
            "The run used analysis_commit with .github/ai-scenarios-rerun/fix.patch "
            "from cloud_commit applied. analysis_commit alone gives other results."
        ),
    }


def stamped(doc, code):
    """``doc`` with the code record beside its analysis_commit, or at the end."""
    new = {key: value for key, value in code.items() if key not in doc}
    out = {}
    for key, value in doc.items():
        out[key] = code.get(key, value)
        if key == "analysis_commit":
            out.update(new)
    return {**out, **new}


def sep_sensitivity(old, october, sep, code):
    updated = {
        **old,
        "run_date": sep["sensitivity"]["run_date"],
        "policyengine_us": sep["metadata"]["country_model_version"],
        "data_build": october["metadata"]["certified_data_build_id"],
        "source_sha256": sep["sensitivity"]["source_sha256"],
        "withdrawals": sep["sensitivity"]["data"]["sep"],
        "as_published": changes(october),
        "withdrawals_scaled": changes(sep),
    }
    return stamped(updated, code)


def data_sensitivity(old, october, tests, noise, code):
    theirs = bridge.load_theirs(bridge.THEIRS_PATH)
    december, url = tests["dec16"], code["run"]

    def totals(run):
        """Ours and theirs for Rapid / expansive, both for a full year."""
        sides = bridge.compare(run, theirs, "Rapid", "expansive")
        return sides["ours"], sides["full_year"]

    def capital(run):
        return run["baseline"]["context"]["positive_capital_income_t"]

    (ours, full_year), (later, _) = totals(october), totals(december)
    scaled = {}
    for variant, (key, _) in SCALED.items():
        edits = tests[variant]["sensitivity"]["data"]["scaled"]
        scaled[key] = {
            "scaled_2024_net_b": {
                name: {k: round(edit[k], 6) for k in ("before_b", "factor", "after_b")}
                for name, edit in edits.items()
            },
            "budget_lab_accounting_rapid_expansive_b": totals(tests[variant])[0]["total"],
            "budget_lab_accounting_rapid_b": rapid_totals(tests[variant], theirs),
            "budget_lab_accounting_rapid_parts_b": rapid_parts(tests[variant], theirs),
            **changes(tests[variant]),
        }
    was = old["later_build"]
    updated = {
        **old,
        "policyengine_us": october["metadata"]["country_model_version"],
        "later_build": {
            **was,
            "run": url,
            "source_sha256": december["sensitivity"]["source_sha256"],
            **changes(december),
            "budget_lab_accounting_rapid_expansive_b": {
                "july": ours["total"],
                "dec16": later["total"],
                "theirs": full_year["total"],
                "period": full_year["period"],
            },
            "budget_lab_accounting_rapid_b": rapid_totals(december, theirs),
            "budget_lab_accounting_rapid_parts_b": rapid_parts(december, theirs),
            "baseline_capital_income_2030_t": {
                "july": capital(october),
                "dec16": capital(december),
            },
            "scaled_to_july": {
                **was["scaled_to_july"],
                "run": url,
                # Start from the old entry to keep its key order.
                **{k: {**was["scaled_to_july"][k], **v} for k, v in scaled.items()},
            },
        },
        "dependents_income": {
            **old["dependents_income"],
            "versions": {
                variant: {
                    **version,
                    "run": url,
                    "source_sha256": tests[variant]["sensitivity"]["source_sha256"],
                    **changes(tests[variant]),
                }
                for variant, version in old["dependents_income"]["versions"].items()
            },
        },
        "sampling": {
            key: value if key == "scenario" else noise[key]
            for key, value in old["sampling"].items()
        },
    }
    return stamped(updated, code)


def dump(doc, old_text=""):
    """``doc`` as JSON in the layout of the file it replaces."""
    text = json.dumps(doc, indent=2, ensure_ascii=old_text.isascii())
    # Keep entries that the old file writes on one line.
    for line in re.findall(r'(?m)^ *"\w+": \{.+\}(?=,?$)', old_text):
        pad = line[: len(line) - len(line.lstrip())]
        entry = json.dumps(json.loads(f"{{{line}}}"), indent=2).splitlines()[1:-1]
        text = text.replace("\n".join(pad + row[2:] for row in entry), line)
    return text + ("\n" if old_text.endswith("\n") else "")


def build(folder, root, scenario_run, medicare_run):
    """Every output file's new text by path, once all the checks pass."""
    patch = check_code(folder)
    code, medicare_code = stamp(patch, *scenario_run), stamp(patch, *medicare_run)

    october = read(folder, "r2-october", "ai_scenarios.json")
    check_plain(folder, "r2-october", october)
    check_scenarios("r2-october", october)
    july = read(folder, "r2-july", "ai_scenarios_v1_0_0_inputs.json")
    check_plain(folder, "r2-july", july)
    check_scenarios("r2-july", july, version="v1.0.0")
    tests = {v: check_data_test(folder, v, code["run"]) for v in DATA_TESTS}
    transfers = load_transfers(folder, october)
    states = load_states(folder, october)
    medicare = load_medicare(folder, october)
    once = load_once(folder, october, medicare_code["run"])

    for run in (october, july):
        run["metadata"]["corporate_tax_scope_note"] = CORPORATE_TAX_SCOPE_NOTE
        rename_state_taxes(run)
    states["scope_note"] = SCOPE_NOTE
    for doc in (october, july, transfers, states):
        doc["metadata"] = stamped(doc["metadata"], code)

    old = {}

    def current(path):
        with open(os.path.join(root, path)) as handle:
            old[path] = handle.read()
        return json.loads(old[path])

    outputs, site = "analysis/outputs/", "src/data/"
    sep_path = outputs + "sep_sensitivity.json"
    data_path = outputs + "data_sensitivity.json"
    old_tests = current(data_path)
    fields = set(old_tests["sampling"]) - {"scenario"}
    noise = load_noise(folder, october, code["run"], fields)
    fields = {field: october["metadata"][field] for field in bridge.RUN_FIELDS}
    docs = {
        outputs + "ai_scenarios.json": october,
        outputs + "ai_scenarios_v1_0_0_inputs.json": july,
        outputs + "transfer_detail.json": transfers,
        outputs + "state_exposure.json": states,
        sep_path: sep_sensitivity(current(sep_path), october, tests["sep"], code),
        data_path: data_sensitivity(old_tests, october, tests, noise, code),
        outputs + "additional_medicare_tax.json": {
            "metadata": stamped(fields, medicare_code),
            "additional_medicare_tax_change_b": medicare,
        },
        outputs + "fix_sizes.json": fix_sizes(
            current(BEFORE_FIXES), july, october, once, medicare_code
        ),
        site + "aiScenariosData.json": ai_scenarios_website_payload(october),
        site + "stateExposureData.json": states,
    }
    for path in docs:
        if path not in old and os.path.exists(os.path.join(root, path)):
            current(path)
    return {path: dump(doc, old.get(path, "")) for path, doc in docs.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", help="Downloaded artifacts, one folder per job.")
    for name in ("--scenarios", "--medicare"):
        parser.add_argument(name, nargs=2, required=True, metavar=("RUN_ID", "COMMIT"))
    parser.add_argument("--root", default=ROOT, help="Repo to read and update.")
    parser.add_argument("--check", action="store_true", help="Write nothing.")
    args = parser.parse_args(argv)
    try:
        texts = build(args.folder, args.root, args.scenarios, args.medicare)
    except Refused as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 1
    for path, text in texts.items():
        if not args.check:
            with open(os.path.join(args.root, path), "w") as handle:
                handle.write(text)
        print(f"{'passes' if args.check else 'wrote'} {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
