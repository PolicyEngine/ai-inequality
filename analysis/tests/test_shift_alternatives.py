"""Compare each national shift with a person-by-person calculation."""

from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from analysis import national_constants as nc, run_unit, upload
from analysis import shift_alternatives as alt, shift_drivers as drivers
from analysis.esi_sensitivity import PARAMETER
from analysis.tests.test_state_groups import _unit

LABOR = alt.LABOR_VARS
CAPITAL = tuple(alt.CAPITAL_INCOME_VARS)
ALL = LABOR + CAPITAL + alt.EXTRA


class Column(np.ndarray):
    pass


class People:
    def __init__(self, data, weights):
        self.data = data
        self.weights = weights
        self.tax_benefit_system = SimpleNamespace(variables=dict.fromkeys(data))

    def calculate(self, key, period):
        col = self.data[key].view(Column)
        col.weights = self.weights
        return col

    def get_branch(self, name):
        return People(self.data.copy(), self.weights)

    def set_input(self, key, year, values):
        self.data[key] = values.astype(np.float32)


def people():
    rng = np.random.default_rng(37)
    data = {key: rng.integers(-10000, 30000, 120) for key in ALL}
    data.update(person_id=rng.permutation(120), tip_income=np.ones(120),
                w2_wages_from_qualified_business=np.ones(120),
                employment_income_before_lsr=data[alt.WAGE],
                partnership_income=data[alt.PARTNERS],
                taxable_private_pension_income=data["taxable_pension_income"])
    data[alt.STORED] = data[alt.GAINS]
    return People(data, rng.integers(0, 10, 120))


def reference(data, weights, name, savings):
    """Calculate every person's income independently of the grouped run."""
    ids = data["person_id"]
    rows = range(len(ids))
    y = [sum(max(0, data[k][i]) for k in LABOR) for i in rows]
    workers = [i for i in rows if weights[i] > 0 and y[i] > 0]

    def total(keys):
        return sum(weights[i] * max(0, data[k][i]) for i in rows for k in keys)

    freed = total(LABOR) / 10
    keep = [0.9] * len(ids)
    if name == alt.JOBS:
        keep = [1.] * len(ids)
        left = freed
        for i in sorted(workers, key=lambda i: (int(alt.draw([ids[i]])[0]), ids[i])):
            loss = min(left, y[i] * weights[i])
            keep[i] -= loss / (y[i] * weights[i])
            left -= loss
            if left <= 0:
                break
    if name == alt.HIGH:
        count = 0
        for i in sorted(workers, key=y.__getitem__):
            count += weights[i]
            if count >= 0.9 * sum(weights[j] for j in workers):
                line = int(y[i] / 1000) * 1000
                break
        high = [i for i in workers if y[i] >= line]
        share = freed / sum(weights[i] * y[i] for i in high)
        keep = [1 - share if i in high else 1 for i in rows]
    base = total(CAPITAL)
    if name == alt.WIDE:
        base += total([alt.PARTNERS]) / 4 + total(alt.EXTRA[1:])
    rate = (freed + (savings if name == alt.CAPITAL else 0)) / base
    expected = {k: data[k].astype(float) for k in ALL}
    for i in rows:
        for k in ALL:
            if data[k][i] <= 0:
                continue
            if k in LABOR:
                factor = keep[i]
                if k == alt.WAGE and name == alt.WAGES:
                    factor += savings / total([k])
            elif k in alt.EXTRA and name != alt.WIDE:
                factor = 1
            elif k == alt.PARTNERS:
                factor = 1 + rate / 4
            elif k == alt.GAINS and name == alt.HALF:
                factor = 1 + rate / 2
            else:
                factor = 1 + rate
            expected[k][i] *= factor
    return expected


@pytest.mark.parametrize("name", alt.NAMES)
@pytest.mark.parametrize("groups", [1, 6])
def test_every_income(name, groups):
    sim = people()
    totals = nc.shift_totals(sim)
    expected = reference(sim.data, sim.weights, name, 7200)
    order = np.random.default_rng(groups).permutation(len(sim.weights))
    chunks = np.array_split(order, groups)
    sims = [People({k: v[ix] for k, v in sim.data.items()}, sim.weights[ix]) for ix in chunks]
    parts = []
    for part in sims:
        if name == alt.WIDE:
            parts.append(alt.collect(part, name, None))
        if name in (alt.HIGH, alt.JOBS):
            parts.append((*alt.workers(part), part.data["person_id"]))
    settings = alt.national_settings(name, totals, parts, 7200)
    changes = []
    for ix, part in zip(chunks, sims):
        branch, change = alt.apply(part, name, settings)
        changes.append(change)
        for key, values in expected.items():
            np.testing.assert_allclose(branch.data[key], values[ix], atol=1e-8)
        for key, stored in [(alt.WAGE, "employment_income_before_lsr"), (alt.GAINS, alt.STORED),
                            (alt.PARTNERS, "partnership_income"),
                            ("taxable_pension_income", "taxable_private_pension_income")]:
            np.testing.assert_array_equal(branch.data[key], branch.data[stored])
        wages = part.data[alt.WAGE]
        factors = np.divide(expected[alt.WAGE][ix], wages, out=np.ones(len(ix)), where=wages > 0)
        np.testing.assert_allclose(branch.data["tip_income"], factors)
        np.testing.assert_allclose(branch.data["w2_wages_from_qualified_business"], 0.9)
    alt.check_changes(nc.add_up(changes), settings, nc.national_totals(totals))


def test_draw():
    hashes = alt.draw(np.arange(100000))
    assert hashes.dtype == np.uint64
    assert int(hashes[0]) == 0xe220a8397b1dcdaf
    assert 9600 < (hashes < 2**64 // 10).sum() < 10400


@pytest.mark.parametrize("kind", ["labor", "capital"])
def test_millionth(kind):
    settings = {"labor": -10., "capital": 10.}
    with pytest.raises(ValueError, match=kind):
        alt.check_changes({**settings, kind: settings[kind] * 1.000001},
                          settings, nc.NationalTotals(100, 100))


def test_wrong_engine_values(monkeypatch):
    sim = people()
    monkeypatch.setattr(People, "set_input", lambda *args: None)
    with pytest.raises(ValueError, match="branch changed"):
        alt.apply(sim, alt.HALF, {"rate": .2})


def test_wrong_gains():
    sim = people()
    sim.data[alt.STORED] = sim.data[alt.GAINS] + 1
    with pytest.raises(ValueError, match=alt.GAINS):
        alt.apply(sim, alt.HALF, {"rate": .2})


def test_invalid_workers():
    totals = nc.shift_totals(people())
    with pytest.raises(ValueError, match="share"):
        alt.national_settings(alt.HIGH, totals, [(np.ones(3), np.ones(3), None)])
    with pytest.raises(ValueError, match="duplicate"):
        alt.national_settings(alt.JOBS, totals, [(np.ones(3),) * 3])


def test_other_person_ids(tmp_path):
    pytest.importorskip("tables")
    import pandas as pd

    sim = people()
    path = tmp_path / "people.h5"
    pd.DataFrame({"person_id": np.arange(120)}).to_hdf(path, key="person", format="table")
    with pytest.raises(ValueError, match="person_id"):
        alt.person_ids(sim, path)


@pytest.mark.parametrize("levels,options", [
    ("0,10", []), ("9", []), ("10", ["--intervals"]), ("10", ["--keep-groups"]),
    ("10", ["--base-unit", "file"]),
])
def test_bad_options(levels, options):
    refuse_options(alt.HIGH, levels, options)


def refuse_options(name, levels, options):
    with pytest.raises(SystemExit) as error:
        run_unit.main(["--levels", levels, "--alternative", name, "--dataset", "x",
                       "--constants", "x", "--work-dir", "x", "--output", "x", *options])
    assert error.value.code == 2


@pytest.mark.parametrize("name", alt.PAYROLL)
def test_needs_base(name):
    refuse_options(name, "10", [])


@pytest.fixture
def inputs():
    base = _unit([0, 10])
    unit = {k: base[k] for k in upload.ALTERNATIVE_UNIT if k in base}
    unit["levels"] = [{k: base["levels"][1][k] for k in upload.ALTERNATIVE_LEVEL}]
    unit.update(labor_income_change_b=-1, capital_income_change_b=1)
    return [("ordinary", base)] + [(name, deepcopy(dict(unit, alternative=name))) for name in alt.NAMES]


def test_order_and_format(inputs):
    with pytest.raises(ValueError):
        upload.check(inputs[1][1], upload.UNIT)
    result = drivers.combine(inputs)
    assert result == drivers.combine(inputs[::-1])
    upload.check(result, drivers.FIELDS)


MESSAGES = [
    ("missing", "missing units"),
    ("repeat", "repeated alternative or base"),
    ("file", "repeated file"),
    ("unknown", "unknown alternative"),
    ("null", "alternative is missing"),
    ("absent", "2 fields that"),
    ("dirty", "uncommitted changes"),
    ("levels", "employer_savings_to_wages: wrong levels.shift_pct"),
    ("base", "ordinary: wrong levels.shift_pct"),
    ("missing field", "eitc is missing"),
    ("sum", "snap don't add up"),
    ("states", "each state once"),
    ("constants", "constants.totals.labor_income.employment_income"),
    ("branch_arrays", "metadata.branch_arrays"),
    ("dataset_end_year", "constants.dataset_end_year"),
    ("code_commit", "metadata.code_commit"),
    ("policyengine_us_version", "metadata.policyengine_us_version"),
    ("dataset_sha256", "metadata.dataset_sha256"),
    ("override", "unexpected parameter_overrides"),
    ("other", "unexpected parameter_overrides"),
    ("unlisted", "1 fields that"),
    ("record", "run_date is missing"),
    ("study", "wrong study"),
    ("no horizon", "missing dataset_end_year"),
]


@pytest.mark.parametrize("fault,message", MESSAGES)
def test_refusals(inputs, fault, message):
    path, unit = inputs[-1]
    meta = unit["metadata"]
    if fault == "missing":
        inputs.pop()
    elif fault == "repeat":
        inputs.append(("copy", unit))
    elif fault == "file":
        inputs.append((path, unit))
    elif fault == "null":
        unit["alternative"] = None
    elif fault == "unknown":
        inputs.append(("eighth", deepcopy(dict(unit, alternative="other"))))
    elif fault == "study":
        unit["study"] = "ai_scenarios"
    elif fault == "no horizon":
        del unit["dataset_end_year"]
    elif fault == "absent":
        del unit["alternative"]
    elif fault == "dirty":
        for _, item in inputs:
            for record in (item, item["constants"]):
                record["metadata"]["code_commit"] = "b" * 40 + "-dirty"
        drivers.combine(inputs, committed=False)
    elif fault == "levels":
        unit["levels"][0]["shift_pct"] = 9
    elif fault == "base":
        inputs[0][1]["levels"].pop()
    elif fault == "missing field":
        del unit["levels"][0]["components"]["eitc"]
    elif fault == "sum":
        unit["levels"][0]["states"]["CA"]["snap"] += 1e7
    elif fault == "states":
        unit["groups"].pop()
    elif fault == "constants":
        unit["constants"]["totals"]["labor_income"][alt.WAGE] *= 1.001
    elif fault == "branch_arrays":
        meta["branch_arrays"] = {"shared_until_first_read": False}
    elif fault == "dataset_end_year":
        unit[fault] = unit["constants"][fault] = 2030
    elif fault in ("dataset_sha256", "code_commit", "policyengine_us_version"):
        meta[fault] = unit["constants"]["metadata"][fault] = {
            "code_commit": "d" * 40, "dataset_sha256": "c" * 64, "policyengine_us_version": "1"
        }[fault]
    elif fault in ("override", "other"):
        for _, item in inputs:
            item["metadata"]["policyengine_bundle"] = {
                "parameter_overrides": {PARAMETER if fault == "override" else "other.path": 1}
            }
    elif fault == "unlisted":
        unit["levels"][0]["distribution"] = {}
    else:
        del meta["run_date"]
    with pytest.raises(ValueError, match=message):
        drivers.combine(inputs)


def test_default_multiplier(inputs):
    for _, item in inputs:
        item["metadata"]["policyengine_bundle"] = {"parameter_overrides": {PARAMETER: 0.22}}
    assert drivers.combine(inputs)["shift_pct"] == 10


def test_missing_person_ids(tmp_path):
    pytest.importorskip("tables")
    import pandas as pd

    path = tmp_path / "missing.h5"
    pd.DataFrame({"age": np.arange(120)}).to_hdf(path, key="person", format="table")
    with pytest.raises((KeyError, ValueError)):
        alt.person_ids(people(), path)


@pytest.mark.parametrize("check", ["check_columns", "check_parts"])
def test_wide_checks_before_moving(check, monkeypatch):
    def refuse(sim):
        raise ValueError(check)

    monkeypatch.setattr(alt.income_columns, check, refuse)
    with pytest.raises(ValueError, match=check):
        alt.apply(people(), alt.WIDE, {"rate": .2})


@pytest.mark.parametrize("field", ["constants", "parameter_overrides", "rounding", "branch_arrays"])
def test_payroll_base_must_match(inputs, field, monkeypatch):
    base, shifted = inputs[0][1], inputs[-1][1]
    if field == "constants":
        shifted[field]["totals"]["labor_income"][alt.WAGE] *= 1.001
    elif field == "parameter_overrides":
        shifted["metadata"]["policyengine_bundle"] = {field: {PARAMETER: 0.22}}
    elif field == "rounding":
        for unit, price in ((base, 0.22), (shifted, 0.22 * (1 + 1e-12))):
            unit["metadata"]["policyengine_bundle"] = {"parameter_overrides": {PARAMETER: price}}
    else:
        shifted["metadata"][field] = {"shared_until_first_read": False}
    monkeypatch.setattr(run_unit, "_assemble_alternative", lambda *args: shifted)
    with pytest.raises(run_unit.AlternativeError, match="base-unit"):
        run_unit.run_alternative({"groups": []}, base["constants"], alt.WAGES, {}, base)


TAX = "employer_payroll_tax"


def test_each_row_holds_its_own_change(inputs):
    base = inputs[0][1]
    base["constants"]["totals"]["labor_income"][alt.WAGE] = 9e12
    before = base["levels"][0]["components"][TAX]
    base["levels"][1]["components"][TAX] = before - 50e9
    base["levels"][1]["components"]["employer_social_security_tax"] -= 50e9
    for i, (_, unit) in enumerate(inputs[1:], 1):
        unit["constants"] = deepcopy(base["constants"])
        unit["levels"][0]["components"][TAX] = before - i * 1e9
        unit.update(labor_income_change_b=-i, capital_income_change_b=2 * i)
        unit["metadata"]["run_date"] = f"2027-02-0{i}"
    result = drivers.combine(inputs)
    freed = 0.1 * nc.national_totals(base["constants"]["totals"]).labor / 1e9
    assert result["base_total_rev_change_b"] == pytest.approx(-50)
    assert result["base"]["labor_income_change_b"] == pytest.approx(-freed)
    assert result["base"]["capital_income_change_b"] == pytest.approx(freed)
    for i, name in enumerate(alt.NAMES, 1):
        row = result["alternatives"][name]
        assert row["total_rev_change_b"] == pytest.approx(-i)
        assert (row["labor_income_change_b"], row["capital_income_change_b"]) == (-i, 2 * i)
        assert result["metadata"]["run_dates"][name] == f"2027-02-0{i}"


def parts(unit):
    level = unit["levels"][0]
    codes = sorted(level["states"])
    made = []
    for own in (codes[:20], codes[20:]):
        part = deepcopy(level)
        part["states"] = {code: level["states"][code] for code in own}
        part["health_gaps"] = {k: {"residual": 0., "scale": 1.} for k in level["health_gaps"]}
        made.append(dict(metadata=dict(deepcopy(unit["metadata"]), dataset_uri="g", dataset_name="g"),
                         level=part, changes={"labor": -4e11, "capital": 6e11},
                         totals=half(unit["constants"]["totals"])))
    return made


def half(totals):
    return {k: {n: v / 2 for n, v in t.items()} for k, t in totals.items()}


PLAN = {"groups": [], "source": {"path": "p", "name": "n", "sha256": "a" * 64}}


def assemble(inputs, change=lambda made: None):
    unit = inputs[1][1]
    made = parts(unit)
    change(made)
    return run_unit._assemble_alternative(
        PLAN, unit["constants"], alt.HALF, {"labor": -8e11, "capital": 12e11}, made)


def test_assembly_adds_up_the_groups(inputs):
    level = inputs[1][1]["levels"][0]
    unit = assemble(inputs)
    assert (unit["labor_income_change_b"], unit["capital_income_change_b"]) == (-800, 1200)
    assert unit["levels"][0]["components"]["eitc"] == 2 * level["components"]["eitc"]


@pytest.mark.parametrize("fault,check", [
    ("labor", "labor and capital changes"), ("capital", "labor and capital changes"),
    ("gap", "check_national_gaps"), ("record", "record_problems"), ("totals", "total_problems")])
def test_assembly_refuses(inputs, fault, check):
    def change(made):
        if fault in ("labor", "capital"):
            made[0]["changes"][fault] *= 1.001
        elif fault == "gap":
            next(iter(made[0]["level"]["health_gaps"].values()))["residual"] = 1e12
        elif fault == "record":
            for part in made:
                part["metadata"]["policyengine_us_version"] = "1"
        else:
            made[0]["totals"]["labor_income"][alt.WAGE] *= 1.001
    with pytest.raises(run_unit.AlternativeError, match=check):
        assemble(inputs, change)


def test_payroll_base_is_checked(inputs, monkeypatch):
    base = deepcopy(inputs[0][1])
    base["levels"][1]["states"]["CA"]["snap"] += 1e7
    monkeypatch.setattr(run_unit, "_assemble_alternative", lambda *args: inputs[-1][1])
    with pytest.raises(run_unit.AlternativeError, match="record, levels and components"):
        run_unit.run_alternative({"groups": []}, inputs[0][1]["constants"], alt.WAGES, {}, base)


def test_group_checks_the_factor(monkeypatch):
    monkeypatch.setattr(run_unit, "check_engine_list", lambda: None)
    monkeypatch.setattr(run_unit.branch_arrays, "sharing_where_ported", nullcontext)
    monkeypatch.setattr(run_unit, "_simulation", lambda task: object())
    monkeypatch.setattr(alt, "apply", lambda *args: (object(), {}))
    monkeypatch.setattr(nc, "shift_totals", lambda sim: {})
    monkeypatch.setattr(nc, "positive_totals", lambda *args: {"x": 100.})
    task = dict(alternative=alt.JOBS, number=1, settings={}, national=(1000., 1000.))
    with pytest.raises(run_unit.AlternativeError, match="capital income factors"):
        run_unit._alternative_group(task)


def test_collect_reads_the_files_ids(monkeypatch):
    def refuse(sim, path):
        raise ValueError("ids")
    monkeypatch.setattr(alt, "workers", lambda sim: (0, 0))
    monkeypatch.setattr(alt, "person_ids", refuse)
    with pytest.raises(ValueError, match="ids"):
        alt.collect(None, alt.JOBS, None)


@pytest.mark.parametrize("name", alt.NAMES)
def test_each_income_takes_its_own_factor(name):
    national = nc.NationalTotals(1000., 500.)
    settings = {"rate": 0.1, "capital": 125.}
    common = {alt.WIDE: 0.1, alt.CAPITAL: 0.25}.get(name, 0.2)
    before = dict.fromkeys(alt.scaled(name), 100.)
    after = dict.fromkeys(before, 100 * (1 + common))
    if name == alt.HALF:
        after[alt.GAINS] = 110.
    if name == alt.WIDE:
        after[alt.PARTNERS] = 102.5
    alt.check_factors(name, national, settings, before, after)
    for key in before:
        with pytest.raises(ValueError, match=key):
            alt.check_factors(name, national, settings, before, {**after, key: after[key] * 1.00001})
