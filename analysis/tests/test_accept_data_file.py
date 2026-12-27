"""The checks on a new microdata file, with limits set before the file existed."""

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from analysis import accept_data_file as accept

ROOT = Path(__file__).resolve().parents[2]


def _status(checks, number):
    found = {check.status for check in checks if check.number == number}
    assert found, number
    return found


# -------------------------------------------------------------- a made-up good file


def _row(item, target=100e9, off=0.0):
    return {"name": accept.TARGETS[item] + "@2024", "target": target,
            "final_estimate": target * (1 + off / 100)}


def _good():
    totals = {
        "sha256": "abc", "households": 90_000,
        "columns": {"person": ["person_id", "source_year", "would_claim_wic"],
                    "household": ["household_id", "household_source_id"]},
        "sep_withdrawals_b": 3.0, "copied_dependents_business_b": 0.0, "farm_rent_net_b": 6.0,
        "self_employment_net_b": {"self_employment_income": 60.0,
                                  "sstb_self_employment_income": 40.0},
        "positive_capital_b": dict.fromkeys(accept.CAPITAL, 10.0),
        "largest_household_share_pct": {"taken": 0.2, "given": 3.0},
        "largest_record_share_pct": {"taken": 0.1, "given": 2.0},
        "large_gains": {"records": 1234, "share_of_gains_pct": 40.0},
    }
    acceptance = {
        "model_version": "9.9.9", "dataset_sha256": "abc",
        "baseline_2024": {"federal_income_tax_b": 100.0, "snap_b": 100.0,
                          "medicaid_enrollment_m": 70.0},
        "dependents_own_tax_2026": {"survey": {"tax_b": 8.0, "people_m": 40.0},
                                    "copies": {"tax_b": 10.0, "people_m": 40.0},
                                    "total_b": 18.0, "largest_record_b": 0.5},
        "spm_poverty_rate_2026": 0.12, "returns_over_10m_2024": 30_000,
        "medicaid_spending_b": {"2026": 1000.0, "2030": 1200.0},
    }
    return {
        "totals": totals,
        "manifest": {
            "artifacts": {"file": {"kind": "microdata", "sha256": "abc"}},
            "certification": {"tier": "certified", "code": {"git_dirty": False}},
            "stored_inputs": {"registered_non_variables": ["source_year", "household_source_id"]},
        },
        "diagnostics": {"n_records": 90_000, "targets": [
            _row(item, 70e6 if item == "Medicaid enrollment" else 100e9)
            for item in accept.TARGETS]},
        "acceptance": acceptance,
        "september_totals": {"sha256": accept.SEPTEMBER_SHA256, "positive_capital_b": dict.fromkeys(accept.CAPITAL, 10.0)},
        "september_acceptance": {"model_version": "9.9.9",
                                 "dataset_sha256": accept.SEPTEMBER_SHA256, "spm_poverty_rate_2026": 0.12},
        "engine": {"model_version": "9.9.9",
                   "variables": ["person_id", "household_id", "takes_up_wic_if_eligible"]},
    }


def _changed(*path_and_value):
    *path, last, value = path_and_value
    inputs = _good()
    node = inputs
    for key in path:
        node = node[key]
    node[last] = value
    if last == "tax_b":
        tax = inputs["acceptance"]["dependents_own_tax_2026"]
        tax["total_b"] = tax["survey"]["tax_b"] + tax["copies"]["tax_b"]
    return accept.evaluate(**inputs)


def _off_target(item, off):
    inputs = _good()
    for row in inputs["diagnostics"]["targets"]:
        if row["name"].startswith(accept.TARGETS[item]):
            row["final_estimate"] = row["target"] * (1 + off / 100)
    # Keep check 14 out of it: this engine agrees with the file's own.
    for key, name, unit, _ in accept.ENGINE_TOTALS:
        if name == item:
            inputs["acceptance"]["baseline_2024"][key] *= 1 + off / 100
    return accept.evaluate(**inputs)


def test_a_row_is_found_whatever_year_it_targets_and_never_guessed():
    rows = _good()["diagnostics"]
    for row in rows["targets"]:
        row["name"] = row["name"].replace("ty2022", "ty2023")
    rental = accept.find_target(rows, "rental and royalty income")
    assert ".ty2023." in rental["name"]
    with pytest.raises(ValueError, match="2 calibration rows"):
        accept.find_target({"targets": [rental, rental]}, "rental and royalty income")
    assert not accept.find_target({"targets": []}, "wages")


def test_a_file_that_passes_every_check_is_accepted():
    result = accept.evaluate(**_good())
    assert result["accepted"] and result["route"] == accept.WHOLE_FILE
    assert {check.number for check in result["checks"]} == {1, *range(3, 16)}
    assert "ACCEPTED. Start the full runs." in accept.report(result)
    assert all(check.status == "report" for check in result["reports"])


FAILS = [
    (1, ("totals", "sha256", "abd")),
    (1, ("manifest", "certification", "tier", "candidate")),
    (1, ("manifest", "certification", "code", "git_dirty", True)),
    (3, ("engine", "variables", ["person_id", "takes_up_wic_if_eligible"])),
    (3, ("manifest", "stored_inputs", "registered_non_variables", ["source_year"])),
    (4, ("totals", "sep_withdrawals_b", 0.9)),
    (4, ("totals", "sep_withdrawals_b", 5.1)),
    (5, ("totals", "copied_dependents_business_b", 0.1)),
    (6, ("acceptance", "dependents_own_tax_2026", "copies", "tax_b", 16.1)),
    (7, ("acceptance", "dependents_own_tax_2026", "largest_record_b", 1.9)),
    (14, ("acceptance", "baseline_2024", "federal_income_tax_b", 103.1)),
    (14, ("acceptance", "baseline_2024", "snap_b", 94.9)),
    (14, ("acceptance", "baseline_2024", "medicaid_enrollment_m", 73.6)),
    (15, ("acceptance", "spm_poverty_rate_2026", 0.1351)),
    (15, ("acceptance", "spm_poverty_rate_2026", 0.1049)),
]


@pytest.mark.parametrize("number, change", FAILS)
def test_each_check_fails_past_its_limit(number, change):
    if change[:2] == ("totals", "sha256"):
        inputs = _good()
        inputs["totals"]["sha256"] = inputs["acceptance"]["dataset_sha256"] = change[-1]
        result = accept.evaluate(**inputs)
    else:
        result = _changed(*change)
    assert result["failed"] == [number]
    assert not result["accepted"]


@pytest.mark.parametrize("change", [
    ("totals", "sep_withdrawals_b", 1.0), ("totals", "sep_withdrawals_b", 5.0),
    ("acceptance", "dependents_own_tax_2026", "copies", "tax_b", 16.0),
    ("acceptance", "dependents_own_tax_2026", "largest_record_b", 1.8),
])
def test_a_result_on_its_limit_passes(change):
    assert _changed(*change)["accepted"]


CALIBRATION = (
    (8, 25, ("rental and royalty income",)),
    (9, 10, ("net capital gains", "partnership and S corporation income",
             "qualified dividends", "taxable pensions", "taxable IRA withdrawals")),
    (10, 3, ("wages",)),
    (11, 4, ("adjusted gross income",)),
    (12, 5, ("federal income tax",)),
    (13, 10, ("SNAP benefits",)),
)


@pytest.mark.parametrize("number, limit, items", CALIBRATION)
def test_each_total_fails_past_its_limit_on_either_side(number, limit, items):
    for item in items:
        for side in (-1, 1):
            assert _off_target(item, side * (limit + 0.1))["failed"] == [number], item
            assert _off_target(item, side * limit)["accepted"], item
            assert _off_target(item, side * (limit - 0.1))["accepted"], item


def test_the_limits_are_the_ones_fixed_before_the_file():
    assert accept.WITHIN == CALIBRATION
    assert accept.ENGINE_TOTALS == (
        ("federal_income_tax_b", "federal income tax", 1e9, 3),
        ("snap_b", "SNAP benefits", 1e9, 5),
        ("medicaid_enrollment_m", "Medicaid enrollment", 1e6, 5),
    )
    assert set(accept.TARGETS) == {
        *(item for _, _, items in CALIBRATION for item in items),
        "Medicaid enrollment", "self-employment income",
    }
    assert {number: limit for number, limit, _ in accept.WITHIN} == {
        8: 25, 9: 10, 10: 3, 11: 4, 12: 5, 13: 10,
    }
    assert [limit for *_, limit in accept.ENGINE_TOTALS] == [3, 5, 5]
    assert accept.SEP_RANGE_B == (1, 5)
    assert (accept.DEPENDENT_TAX_RATIO, accept.ONE_RECORD_SHARE_PCT, accept.POVERTY_POINTS) == (
        2, 10, 1.5)
    assert (accept.SELF_EMPLOYMENT_RATIO, accept.BASE_CHANGE_PCT, accept.ONE_HOUSEHOLD_SHARE_PCT) == (
        1.25, 25, 5)


@pytest.mark.parametrize("households, expected", [
    (110_000, accept.WHOLE_FILE), (110_001, accept.STATE_GROUPS), (400_000, accept.STATE_GROUPS),
])
def test_the_number_of_households_picks_the_route_and_stops_nothing(households, expected):
    result = _changed("totals", "households", households)
    assert result["route"] == expected
    assert result["accepted"]


@pytest.mark.parametrize("number, change", [
    (1, ("manifest", None)), (3, ("engine", None)), (4, ("totals", "sep_withdrawals_b", None)),
    (5, ("totals", "copied_dependents_business_b", None)), (6, ("acceptance", None)),
    (7, ("acceptance", None)), (8, ("diagnostics", None)), (14, ("acceptance", None)),
    (15, ("september_acceptance", None)),
])
def test_a_missing_input_never_passes(number, change):
    result = _changed(*change)
    assert _status(result["checks"], number) == {"not run"}
    assert not result["accepted"] and not result["failed"]
    assert result["advice"] == "Finish the checks that haven't run."


def test_the_route_needs_only_the_calibration_file():
    inputs = _good()
    assert accept.evaluate(diagnostics=inputs["diagnostics"])["route"] == accept.WHOLE_FILE


def test_nothing_given_accepts_nothing():
    result = accept.evaluate()
    assert not result["accepted"] and result["not_run"] == [1, *range(3, 16)]


def test_only_check_14_failing_blames_the_engines():
    alone = _changed("acceptance", "baseline_2024", "snap_b", 90.0)
    assert "the engine the release pins" in alone["advice"]
    inputs = _good()
    inputs["acceptance"]["baseline_2024"]["snap_b"] = 90.0
    inputs["totals"]["sep_withdrawals_b"] = 10.0
    assert "Start no full run" in accept.evaluate(**inputs)["advice"]


def test_poverty_compares_one_engine():
    result = _changed("september_acceptance", "model_version", "9.9.8")
    assert _status(result["checks"], 15) == {"not run"}


@pytest.mark.parametrize("change", [
    ("acceptance", "dataset_sha256", "abd"), ("acceptance", "dataset_sha256", None),
    # The new file's own job can't stand in for September's.
    ("september_acceptance", "dataset_sha256", "abc"),
    ("september_acceptance", "dataset_sha256", None), ("september_totals", "sha256", "abc"),
    ("engine", "model_version", "9.9.8"),
])
def test_inputs_about_another_file_or_engine_are_refused(change):
    with pytest.raises(ValueError, match="another|don't name"):
        _changed(*change)


def test_the_september_file_is_the_one_behind_the_shift_page():
    sweep = json.loads((ROOT / "src/data/shiftSweepData.json").read_text())
    bundle = sweep["metadata"]["policyengine_bundle"]
    assert bundle["runtime_dataset_sha256"] == accept.SEPTEMBER_SHA256


def test_zero_tax_has_no_record_share_or_positive_survey_rate():
    inputs = _good()
    tax = inputs["acceptance"]["dependents_own_tax_2026"]
    tax["survey"]["tax_b"] = tax["copies"]["tax_b"] = 0
    tax.update(total_b=0, largest_record_b=0)
    assert accept.evaluate(**inputs)["failed"] == [6]


# -------------------------------------------------------------------- reports


def _said(result, start):
    (check,) = [check for check in result["reports"] if check.name.startswith(start)]
    return check.found


def test_reports_never_stop_a_run():
    inputs = _good()
    inputs["totals"].update(
        farm_rent_net_b=9.0, largest_household_share_pct={"taken": 0.1, "given": 7.0},
        self_employment_net_b={"self_employment_income": 100.0, "sstb_self_employment_income": 50.0},
        columns={"person": ["person_id"], "household": ["household_id"]},
    )
    inputs["totals"]["positive_capital_b"].update(rental_income=30.0, s_corp_income=None)
    inputs["acceptance"].update(returns_over_10m_2024=1, medicaid_spending_b={"2030": 981.0})
    result = accept.evaluate(**inputs)
    assert result["accepted"]
    assert _said(result, "Self-employment") == (
        "1.50 times the IRS total: run the self-employment test"
    )
    assert _said(result, "Returns above") == "1; the IRS counts 30,382 for 2023"
    assert _said(result, "Positive capital") == "rental_income +200%; s_corp_income in one file only"
    assert "7.0% of the income given, over the mark" in _said(result, "Largest household")
    assert _said(result, "Baseline Medicaid") == "2030: $981B, -20% against CMS's $1,226B"
    assert _said(result, "Farm rent") == "$9.0B; the IRS total for 2023 is $6.3B"
    assert "source_year, household_source_id" in _said(result, "Columns the sampling")


def test_the_reports_describe_the_largest_gains():
    result = accept.evaluate(**_good())
    assert _said(result, "Records with net capital gains above $2 million") == (
        "1,234 hold 40.0% of all gains"
    )
    assert _said(result, "Largest record") == "0.1% of the income taken; 2.0% of the income given"


def test_one_self_employment_column_is_not_both():
    result = _changed("totals", "self_employment_net_b", "sstb_self_employment_income", None)
    (check,) = [c for c in result["reports"] if c.name.startswith("Self-employment")]
    assert check.status == "not run"


def test_a_comparison_with_september_needs_septembers_totals():
    result = _changed("september_totals", None)
    (check,) = [c for c in result["reports"] if c.name.startswith("Positive capital")]
    assert check.status == "not run"


# ------------------------------------------------------------ totals from tables


def _tables():
    household = pd.DataFrame({"household_id": [1, 2], "household_weight": [1e6, 2e6]})
    person = pd.DataFrame({
        "person_household_id": [1, 1, 2, 2],
        "person_support_channel": ["survey", "survey", "puf_tax_detail", "puf_tax_detail"],
        "tax_unit_role_input": ["HEAD", "DEPENDENT", "HEAD", "DEPENDENT"],
        "employment_income_before_lsr": [1000.0, 0.0, 500.0, 0.0],
        "self_employment_income_before_lsr": [-400.0, 0.0, 0.0, 1000.0],
        "long_term_capital_gains_before_response": [0.0, 0.0, 3000.0, -1000.0],
        "partnership_income": [5000.0, 7000.0, 9000.0, 300.0],
        "s_corp_income": [0.0, 0.0, 0.0, -300.0],
        "taxable_sep_distributions": [100.0, None, 200.0, 0.0],
    })
    return household, person


def test_totals_weight_every_person_by_household():
    totals = accept.file_totals(*_tables())
    assert totals["households"] == 2
    assert totals["sep_withdrawals_b"] == pytest.approx(0.5)
    assert totals["self_employment_net_b"]["self_employment_income"] == pytest.approx(1.6)
    assert totals["self_employment_net_b"]["sstb_self_employment_income"] is None
    # Gains only: the loss isn't part of what a shift scales.
    assert totals["positive_capital_b"]["long_term_capital_gains"] == pytest.approx(6.0)
    assert totals["farm_rent_net_b"] is None
    assert totals["largest_household_share_pct"] == {
        "taken": pytest.approx(75.0), "given": pytest.approx(100.0),
    }
    assert totals["largest_record_share_pct"]["taken"] == pytest.approx(50.0)


def test_large_gains_count_records_over_the_mark():
    household, person = _tables()
    person["short_term_capital_gains"] = [2e6, 2e6 + 1, -3000.0, 5e6]
    person["long_term_capital_gains_before_response"] = [0.0, 0.0, 3000.0, -1e6]
    totals = accept.file_totals(household, person)
    # Weighted by 1, 1, 2 and 2 million: 2, 2, 0 and 8 trillion dollars.
    assert totals["large_gains"]["records"] == 2
    assert totals["large_gains"]["share_of_gains_pct"] == pytest.approx(100 * 10 / 12, abs=1e-4)
    # Four records in two households, on positive amounts of each type.
    assert totals["largest_record_share_pct"]["given"] == 71
    household["household_weight"] = [0.0, 2e6]
    assert accept.file_totals(household, person)["large_gains"]["records"] == 1
    without = person.drop(columns="short_term_capital_gains")
    assert accept.file_totals(household, without)["large_gains"] is None


def test_a_copied_dependents_loss_cannot_hide_a_gain():
    household, person = _tables()
    assert accept.file_totals(household, person)["copied_dependents_business_b"] == pytest.approx(1.2)
    person.loc[3, ["partnership_income", "s_corp_income"]] = 0.0
    assert accept.file_totals(household, person)["copied_dependents_business_b"] == 0


def test_every_copy_counts_where_the_file_numbers_them():
    household, person = _tables()
    person["person_support_clone_index"] = [0, 1, 0, 0]
    found = accept.file_totals(household, person)["copied_dependents_business_b"]
    assert found == pytest.approx(8.2)


@pytest.mark.parametrize("column", ["person_support_channel", "tax_unit_role_input",
                                    "partnership_income", "s_corp_income"])
def test_dependents_on_copies_are_unknown_without_every_column(column):
    household, person = _tables()
    totals = accept.file_totals(household, person.drop(columns=column))
    assert totals["copied_dependents_business_b"] is None


def test_a_person_without_a_household_is_refused():
    household, person = _tables()
    with pytest.raises(ValueError, match="no household weight"):
        accept.file_totals(household.iloc[:1], person)


@pytest.mark.parametrize("format", ["table", "fixed"])
def test_reading_a_file_gives_the_tables_totals(tmp_path, format):
    pytest.importorskip("tables")
    household, person = _tables()
    path = tmp_path / "file.h5"
    with pd.HDFStore(path, "w") as store:
        store.put("/household", household, format=format)
        store.put("/person", person.drop(columns="taxable_sep_distributions"), format=format)
    found = accept.read_file(path)
    expected = accept.file_totals(household, person.drop(columns="taxable_sep_distributions"))
    assert {key: found[key] for key in expected} == expected
    assert found["columns"]["household"] == ["household_id", "household_weight"]
    assert found["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    with pd.HDFStore(path, "r") as store:
        pieces = accept._read_table(store, "/person", accept._wanted_columns(), chunk=3)
    assert accept.file_totals(household, pieces) == expected


@pytest.mark.parametrize("field", ["person_support_channel", "tax_unit_role_input"])
def test_only_business_income_needs_classification(field):
    h, p = _tables()
    p.loc[3, field] = None
    assert accept.file_totals(h, p)["copied_dependents_business_b"] is None
    p.loc[3, list(accept.FILERS_ONLY)] = 0
    assert accept.file_totals(h, p)["copied_dependents_business_b"] == 0


@pytest.mark.parametrize("key,value", [
    ("total_b", 18.00002), ("largest_record_b", -0.1), ("largest_record_b", 10.1),
    ("people_m", 0), ("people_m", -1), ("tax_b", float("inf")), ("total_b", float("nan")),
])
def test_dependent_tax_validation(key, value):
    job = _good()["acceptance"]
    tax = job["dependents_own_tax_2026"]
    record = tax if key in tax else tax["survey"]
    record[key] = value
    with pytest.raises(ValueError, match=key):
        accept.check_dependents_tax(job)
    del record[key]
    assert all(c.status == "not run" for c in accept.check_dependents_tax(job))


def test_tax_per_head_uses_each_population():
    job = _good()["acceptance"]
    tax = job["dependents_own_tax_2026"]
    tax["total_b"] = 18.000017
    for population, expected in [(24, "FAILS"), (25, "passes"), (26, "passes")]:
        tax["copies"]["people_m"] = population
        assert accept.check_dependents_tax(job)[0].status == expected


@pytest.mark.parametrize("suffix", ["", "@2023", "@2025", "@2024@2024"])
def test_only_the_estimate_for_2024_counts(suffix):
    inputs = _good()
    row = accept.find_target(inputs["diagnostics"], "SNAP benefits")
    row["name"] = row["name"].replace("@2024", suffix)
    assert accept.evaluate(**inputs)["not_run"] == [13, 14]


def test_missing_fields_affect_only_their_checks():
    inputs = _good()
    del inputs["totals"]["households"], inputs["diagnostics"]["n_records"]
    del inputs["totals"]["large_gains"]["records"]
    del inputs["totals"]["self_employment_net_b"]["self_employment_income"]
    del accept.find_target(inputs["diagnostics"], "wages")["target"]
    result = accept.evaluate(**inputs)
    assert result["not_run"] == [10] and result["route"] is None
    assert _said(result, "Records with") == _said(result, "Self-employment") == "no input"


@pytest.mark.parametrize("delta,passed", [(-2e-9, True), (-5e-10, False), (2e-9, False)])
def test_strict_business_limit(delta, passed):
    assert _changed("totals", "copied_dependents_business_b", 1e-6 + delta)["accepted"] is passed


@pytest.mark.parametrize("amount,rounded", [(54, 5), (56, 6)])
def test_public_shares_and_warning_use_whole_percent(amount, rounded):
    h = pd.DataFrame({"household_id": range(21), "household_weight": 1})
    p = pd.DataFrame({"person_household_id": range(21),
                      "employment_income": [amount] + [(1000 - amount) / 20] * 20})
    totals = accept.file_totals(h, p)
    for kind in ("record", "household"):
        assert totals[f"largest_{kind}_share_pct"]["taken"] == rounded
        assert ("over the mark" in _said(accept.evaluate(totals=totals), "Largest " + kind)) == (rounded > 5)


@pytest.mark.parametrize("field", ["household_weight", "s_corp_income", "person_support_clone_index"])
def test_errors_name_only_the_column(field):
    h, p = _tables()
    (h if field in h else p)[field] = "private"
    with pytest.raises(ValueError, match=field) as error:
        accept.file_totals(h, p)
    assert "private" not in str(error.value)


@pytest.mark.parametrize("rate", [0.105, 0.135])
def test_both_poverty_limits_include_rounding(rate):
    assert _changed("acceptance", "spm_poverty_rate_2026", rate)["accepted"]


@pytest.mark.parametrize("key,base,limit", [
    ("federal_income_tax_b", 100, 3), ("snap_b", 100, 5), ("medicaid_enrollment_m", 70, 5),
])
@pytest.mark.parametrize("side", [-1, 1])
def test_both_engine_boundaries(key, base, limit, side):
    for margin, passed in [(-2e-9, True), (0, True), (5e-10, True), (2e-9, False)]:
        value = base * (1 + side * (limit + margin) / 100)
        assert _changed("acceptance", "baseline_2024", key, value)["accepted"] is passed


def test_missing_manifest_fields_and_invalid_estimates_do_not_pass():
    inputs = _good()
    del inputs["manifest"]["artifacts"]["file"]["sha256"]
    del inputs["manifest"]["certification"]["code"]["git_dirty"]
    del inputs["engine"]["variables"]
    accept.find_target(inputs["diagnostics"], "wages")["final_estimate"] = float("nan")
    assert accept.evaluate(**inputs)["not_run"] == [1, 3, 10]


def test_the_command_applies_the_checks(tmp_path, capsys):
    arguments, inputs = ["check"], _good()
    calibration = json.dumps(inputs["diagnostics"])
    listed = inputs["manifest"]["artifacts"]
    listed["calibration"] = {
        "kind": "diagnostics", "sha256": hashlib.sha256(calibration.encode()).hexdigest(),
    }
    for name, content in inputs.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(content))
        arguments += [f"--{name.replace('_', '-')}", str(path)]
    out = tmp_path / "out.json"
    assert accept.main([*arguments, "--json", str(out)]) == 0
    assert "ROUTE    2. 90,000 households: whole file on one machine" in capsys.readouterr().out
    assert json.loads(out.read_text())["accepted"] is True
    listed["file"]["sha256"] = "abd"
    (tmp_path / "manifest.json").write_text(json.dumps(inputs["manifest"]))
    assert accept.main(arguments) == 1
    del listed["calibration"]
    (tmp_path / "manifest.json").write_text(json.dumps(inputs["manifest"]))
    with pytest.raises(ValueError, match="doesn't list"):
        accept.main(arguments)
