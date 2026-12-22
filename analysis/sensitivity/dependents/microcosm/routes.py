"""How did income reach dependents on the copied records of a Microcosm US build (microcosm#2105)? Tables only, no simulation, totals only.

    python -I -B routes.py BUILD.h5 [OUT.csv]
    python -I -B routes.py --selftest

A copied record (person_support_clone_index above 0) gets its income totals from a tax-return draw. The build splits each
total over the unit's people by the amounts they reported in the survey. This compares each dependent's amount with what
the same people hold on the survey record (clone 0) the copy came from:
  first row     nobody in the unit has a survey amount, so the first person listed took the whole total
  only holder   the dependent is the only one in the unit with a survey amount, so took the whole total
  shared        the dependent and somebody else both have one, so the dependent took a share
  mixed signs   the unit has both a gain and a loss in the survey, so a share can be far above 1
  no amount     others have a survey amount and the dependent has none: some other step wrote it
Caveat: the survey side is read from the finished file. Steps that ran after the split can have changed it, for example
the one that zeroes small survey interest, so a few "first row" cases in interest may really be shares.
"""
import sys
import numpy as np, pandas as pd

SIGNED = ["short_term_capital_gains", "non_sch_d_capital_gains", "rental_income", "estate_income", "farm_income", "farm_operations_income",
          "farm_rent_income", "miscellaneous_income", "partnership_income", "s_corp_income"]
FLOORED = ["employment_income_before_lsr", "self_employment_income_before_lsr", "taxable_interest_income", "qualified_dividend_income",
           "non_qualified_dividend_income", "long_term_capital_gains_before_response", "long_term_capital_gains_on_collectibles",
           "taxable_private_pension_income", "taxable_public_pension_income", "taxable_ira_distributions", "alimony_income", "salt_refund_income",
           "social_security_retirement", "social_security_disability", "social_security_survivors", "social_security_dependents"]
ROUTES = ["first row", "only holder", "shared", "mixed signs", "no amount"]


def route(unit, basis):
    """The route for each row, from the unit ids and the survey amounts the split used."""
    b = pd.Series(np.asarray(basis, float)); g = b.groupby(np.asarray(unit))
    total, low, high = (g.transform(f).to_numpy() for f in ("sum", "min", "max")); b = b.to_numpy()
    return np.select([(low == 0) & (high == 0), (low < 0) & (high > 0), b == 0, np.isclose(b, total, rtol=1e-9, atol=0)],
                     ["first row", "mixed signs", "no amount", "only holder"], "shared")


def table(p, columns):
    """p: one row per person on copied records, with unit, dep, w, clone, high, each column and its survey value survey_<column>."""
    rows = []
    for c in columns:
        s = p["survey_" + c].to_numpy(float); basis = s if c in SIGNED else np.clip(s, 0, None)
        r, a = route(p.unit, basis), p[c].to_numpy(float)
        for k in sorted(p.clone.unique()):
            for who, pick in (("all dependents", p.dep), ("dependents over $100,000", p.dep & p.high)):
                for name in ROUTES:
                    m = pick.to_numpy() & (p.clone == k).to_numpy() & (a != 0) & (r == name)
                    if m.any():
                        rows.append(dict(clone=int(k), who=who, column=c, route=name, records=int(m.sum()), people_k=(p.w[m]).sum() / 1e3, positive_b=(np.clip(a, 0, None) * p.w)[m].sum() / 1e9,
                                         negative_b=(np.clip(a, None, 0) * p.w)[m].sum() / 1e9, same_people_in_survey_b=(s * p.w)[m].sum() / 1e9))
    return pd.DataFrame(rows)


def load(path):
    with pd.HDFStore(path, "r") as s:
        have = list(s.select("person", start=0, stop=1).columns)
        columns = [c for c in FLOORED + SIGNED if c in have]; print("not in this file:", [c for c in FLOORED + SIGNED if c not in have])
        keys = ["person_household_id", "person_tax_unit_id", "person_source_id", "person_support_clone_index", "tax_unit_role_input"]
        assert set(keys) <= set(have), [k for k in keys if k not in have]
        p = s.select("person", columns=keys + columns)
        h = s.select("household", columns=["household_id", "household_source_id", "household_weight"]).set_index("household_id")
    role = p.tax_unit_role_input.map(lambda v: v.decode() if isinstance(v, bytes) else str(v)).str.upper()
    assert role.isin(["HEAD", "SPOUSE", "DEPENDENT"]).all(), role.unique()[:6]
    p[columns] = p[columns].apply(pd.to_numeric, errors="coerce").fillna(0.0).astype(float)
    p = p.assign(dep=role.eq("DEPENDENT").to_numpy(), w=p.person_household_id.map(h.household_weight).astype(float), hs=p.person_household_id.map(h.household_source_id),
                 unit=p.person_tax_unit_id, clone=p.person_support_clone_index.astype(int))
    survey = p[p.clone == 0].set_index(["hs", "person_source_id"])
    assert survey.index.is_unique, "a survey person appears twice"
    q = p[p.clone > 0].reset_index(drop=True)
    twin = survey[columns].reindex(pd.MultiIndex.from_frame(q[["hs", "person_source_id"]]))
    found = twin.notna().all(axis=1).to_numpy(); whole = pd.Series(found).groupby(q.unit).transform("all").to_numpy()
    for c in columns: q["survey_" + c] = twin[c].to_numpy()
    print(f"copied people {len(q)}; whole unit matched to its survey record {whole.mean():.4f} of them, {np.average(whole, weights=q.w):.4f} by weight")
    for k, g in p.groupby("clone"): print(f"clone {k}: dependents hold " + ", ".join(f"{c} {(g[c] * g.w)[g.dep].sum() / 1e9:.1f}" for c in columns if abs((g[c] * g.w)[g.dep].sum()) > 5e7) + " ($B, net)")
    q = q[whole].reset_index(drop=True); q["high"] = q[columns].sum(axis=1) > 100_000
    return q, columns


def selftest():
    assert list(route([1, 1, 2, 2, 3, 3, 4, 4, 5, 5], [0, 0, 0, 7, 2, 3, -5, 6, 0, 9])) == [
        "first row", "first row", "no amount", "only holder", "shared", "shared", "mixed signs", "mixed signs", "no amount", "only holder"]
    p = pd.DataFrame(dict(unit=[1, 1, 2, 2], dep=[True, False, False, True], w=[2.0] * 4, clone=[1] * 4, employment_income_before_lsr=[0.0, 50.0, 0.0, 2e5], survey_employment_income_before_lsr=[0.0, 40.0, 0.0, 3e3]))
    p["high"] = p.employment_income_before_lsr > 1e5
    t = table(p, ["employment_income_before_lsr"]); assert list(t.route) == ["only holder"] * 2 and np.allclose(t.positive_b, 4e5 / 1e9) and np.allclose(t.same_people_in_survey_b, 6e3 / 1e9), t
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]: selftest(); sys.exit()
    q, columns = load(sys.argv[1]); t = table(q, columns); pd.set_option("display.width", 220); pd.set_option("display.max_rows", 500)
    print("\nAll columns together, by route ($B)"); print(t.groupby(["clone", "who", "route"])[["records", "positive_b", "negative_b", "same_people_in_survey_b"]].sum().round(2).to_string())
    print("\nBy column"); print(t.round(3).to_string(index=False))
    if len(sys.argv) > 2: t.to_csv(sys.argv[2], index=False)
