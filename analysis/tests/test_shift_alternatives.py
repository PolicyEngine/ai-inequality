"""Compare each national shift with a person-by-person calculation."""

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


def test_invalid_workers(tmp_path):
    import pandas as pd

    sim = people()
    path = tmp_path / "people.h5"
    pd.DataFrame({"person_id": np.arange(120)}).to_hdf(path, key="person", format="table")
    with pytest.raises(ValueError, match="person_id"):
        alt.person_ids(sim, path)
    with pytest.raises(ValueError, match="share"):
        alt.national_settings(alt.HIGH, nc.shift_totals(sim), [(np.ones(3), np.ones(3), None)])
    with pytest.raises(ValueError, match="duplicate"):
        alt.national_settings(alt.JOBS, nc.shift_totals(sim), [(np.ones(3),) * 3])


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


@pytest.mark.parametrize("fault", ["missing", "repeat", "file", "unknown", "null", "absent",
                                   "dirty", "levels", "base", "missing field", "sum", "states",
                                   "constants", "branch_arrays", "dataset_end_year", "code_commit",
                                   "policyengine_us_version", "dataset_sha256", "override", "other",
                                   "unlisted", "record"])
def test_refusals(inputs, fault):
    path, unit = inputs[-1]
    meta = unit["metadata"]
    if fault == "missing":
        inputs.pop()
    elif fault == "repeat":
        inputs.append(("copy", unit))
    elif fault == "file":
        inputs.append((path, unit))
    elif fault in ("null", "unknown"):
        unit["alternative"] = None if fault == "null" else "other"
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
        unit["constants"]["totals"]["labor_income"][alt.WAGE] += 1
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
    with pytest.raises(ValueError):
        drivers.combine(inputs)


def test_default_multiplier(inputs):
    for _, item in inputs:
        item["metadata"]["policyengine_bundle"] = {"parameter_overrides": {PARAMETER: 0.22}}
    assert drivers.combine(inputs)["shift_pct"] == 10


def test_missing_person_ids(tmp_path):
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


@pytest.mark.parametrize("field", ["constants", "parameter_overrides", "branch_arrays"])
def test_payroll_base_must_match(inputs, field, monkeypatch):
    base, shifted = inputs[0][1], inputs[-1][1]
    if field == "constants":
        shifted[field]["totals"]["labor_income"][alt.WAGE] += 1
    elif field == "parameter_overrides":
        shifted["metadata"]["policyengine_bundle"] = {field: {PARAMETER: 0.22}}
    else:
        shifted["metadata"][field] = {"shared_until_first_read": False}
    monkeypatch.setattr(run_unit, "_assemble_alternative", lambda *args: shifted)
    with pytest.raises(run_unit.AlternativeError, match="base-unit"):
        run_unit.run_alternative({"groups": []}, base["constants"], alt.WAGES, {}, base)
