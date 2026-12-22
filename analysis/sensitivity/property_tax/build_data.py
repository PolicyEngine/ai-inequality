"""Cut one slice of the paper's household file, with owners' missing property tax filled or not.

usage: build_data.py SOURCE.h5 HUS.zip OUT.h5 base|acs|survey 0..4|full

The Microcosm file behind the paper has no property tax for any survey-half owner household and for about half of the
tax-file half (PolicyEngine/microcosm#2242). ``base`` leaves the file as it is. ``acs`` gives every owner household at
zero the amount (zeros included) of a 2024 American Community Survey owner household in the same state, the same tenth
of owners' income in that state and the same senior status (anyone 65+), drawn with ACS weights and a fixed seed; one
national factor then brings owners' total to the ACS aggregate (table B25090, $370.0B). ``survey`` fills only the survey
half and scales nothing. Amounts the file already has stay as they are, and a new amount goes to the household head.

Both fills run on the whole file before it is cut, so the five slices together hold every household once, and a slice's
runs share the same households. Slice k keeps every fifth household from the k-th, at five times its weight.

This is a paired sensitivity test, not an imputation for release.
"""

import io
import json
import shutil
import sys
import zipfile

import numpy as np
import pandas as pd

ACS_TOTAL = 370_014_207_600  # 2024 ACS 1-year, table B25090, aggregate real estate taxes paid
SEED = 20261221
STEP = 5
INCOME = [
    "employment_income_before_lsr", "self_employment_income_before_lsr", "taxable_interest_income",
    "tax_exempt_interest_income", "qualified_dividend_income", "non_qualified_dividend_income", "rental_income",
    "taxable_private_pension_income", "tax_exempt_private_pension_income", "unemployment_compensation",
    "social_security_retirement", "social_security_disability", "social_security_survivors",
    "social_security_dependents", "farm_operations_income", "partnership_income", "s_corp_income",
]
GROUPS = ["tax_unit", "spm_unit", "family", "marital_unit"]


def tenths(income, weight):
    """Each row's tenth (0-9) of weighted income."""
    order = np.argsort(income, kind="stable")
    share = (np.cumsum(weight[order]) - weight[order] / 2) / weight.sum()
    result = np.empty(len(income), dtype=int)
    result[order] = np.minimum((share * 10).astype(int), 9)
    return result


def read_acs_owners(path):
    """2024 ACS public-use owner households: state, income, property tax, senior flag and weight."""
    columns = ["HINCP", "TAXAMT", "TEN", "R65", "WGTP"]
    parts = []
    with zipfile.ZipFile(path) as z:
        for name in sorted(n for n in z.namelist() if n.lower().endswith(".csv")):
            with z.open(name) as f:
                header = pd.read_csv(io.BytesIO(f.readline()), nrows=0).columns
            state = "STATE" if "STATE" in header else "ST"
            with z.open(name) as f:
                parts.append(pd.read_csv(f, usecols=[state, *columns]).rename(columns={state: "STATE"}))
    d = pd.concat(parts, ignore_index=True)
    d = d[d["TEN"].isin([1, 2]) & (d["WGTP"] > 0) & (d["TAXAMT"] >= 0)]
    total = float((d["TAXAMT"] * d["WGTP"]).sum())
    if d["STATE"].nunique() != 51 or not 0.9 < total / ACS_TOTAL < 1.1:
        raise SystemExit(f"ACS owners look wrong: {d['STATE'].nunique()} states, ${total / 1e9:.1f}B")
    # A fixed order, so the seeded draws don't depend on how the file is laid out.
    return d.sort_values(["STATE", *columns], kind="stable").reset_index(drop=True), total


def fill(household, person, donors, survey_only):
    """``person`` with property tax added for owner households at zero, and a summary."""
    rng = np.random.default_rng(SEED)
    h = household.set_index("household_id")
    by = person["person_household_id"]
    used = [c for c in INCOME if c in person.columns]
    hh = pd.DataFrame({
        "w": h["household_weight"],
        "state": h["state_fips"].astype(int),
        "owner": h["tenure_type"].astype(str).str.startswith("OWNED"),
        "survey": h["household_support_channel"].astype(str) == "asec",
        "tax": person.groupby(by)["real_estate_taxes"].sum().reindex(h.index).fillna(0),
        "income": person[used].sum(axis=1).groupby(by).sum().reindex(h.index).fillna(0),
        "senior": (person["age"] >= 65).groupby(by).any().reindex(h.index).fillna(False),
    })
    hh["amount"] = 0.0
    loose = 0
    for state, own in hh[hh["owner"]].groupby("state"):
        d = donors[donors["STATE"] == state].copy()
        d["tenth"] = tenths(d["HINCP"].to_numpy(), d["WGTP"].to_numpy())
        tenth = tenths(own["income"].to_numpy(), own["w"].to_numpy())
        senior = own["senior"].to_numpy()
        need = ((own["tax"] <= 0) & (own["survey"] | (not survey_only))).to_numpy()
        for t, s in sorted({(int(a), bool(b)) for a, b in zip(tenth[need], senior[need])}):
            mask = need & (tenth == t) & (senior == s)
            pool = d[(d["tenth"] == t) & ((d["R65"] > 0) == s)]
            if len(pool) < 5:
                loose += int(mask.sum())
                pool = d[d["tenth"] == t]
            hh.loc[own.index[mask], "amount"] = rng.choice(
                pool["TAXAMT"].to_numpy(), size=int(mask.sum()), p=(pool["WGTP"] / pool["WGTP"].sum()).to_numpy()
            )
    o = hh[hh["owner"]]
    have, drawn = (o["w"] * o["tax"]).sum(), (o["w"] * o["amount"]).sum()
    factor = 1.0 if survey_only else (ACS_TOTAL - have) / drawn
    hh["amount"] *= factor
    heads = person[person["is_household_head"].astype(bool)].drop_duplicates("person_household_id")
    head = pd.Series(heads.index, index=heads["person_household_id"]).reindex(hh.index)
    oldest = person.sort_values("age", ascending=False, kind="stable").drop_duplicates("person_household_id")
    head = head.fillna(pd.Series(oldest.index, index=oldest["person_household_id"]))
    give = hh["amount"] > 0
    person = person.copy()
    person["real_estate_taxes"] = person["real_estate_taxes"].astype(float)
    person.loc[head[give].astype(int), "real_estate_taxes"] += hh.loc[give, "amount"].to_numpy()
    new = person.groupby(by)["real_estate_taxes"].sum().reindex(hh.index).fillna(0)
    assert np.allclose(new, hh["tax"] + hh["amount"])
    assert (hh.loc[~hh["owner"], "amount"] == 0).all() and (hh.loc[hh["tax"] > 0, "amount"] == 0).all()
    return person, {"factor": factor, "drawn_b": drawn / 1e9, "households_without_senior_match": loose}


def cut(tables, k):
    """Every fifth household from the k-th, with its people and units, at five times its weight."""
    h = tables["household"].iloc[k::STEP].reset_index(drop=True)
    h["household_weight"] = h["household_weight"] * STEP
    p = tables["person"]
    p = p[p["person_household_id"].isin(h["household_id"])].reset_index(drop=True)
    result = {**tables, "household": h, "person": p}
    for g in GROUPS:
        t = tables[g]
        result[g] = t[t[f"{g}_id"].isin(p[f"person_{g}_id"])].reset_index(drop=True)
    return result


def owners_total(tables):
    h, p = tables["household"].set_index("household_id"), tables["person"]
    tax = p.groupby("person_household_id")["real_estate_taxes"].sum().reindex(h.index).fillna(0)
    own = h["tenure_type"].astype(str).str.startswith("OWNED")
    w = h["household_weight"]
    return {
        "owners_property_tax_b": float((w * tax)[own].sum() / 1e9),
        "owners_with_an_amount": float(w[own & (tax > 0)].sum() / w[own].sum()),
        "households": int(len(h)),
        "weighted_households_m": float(w.sum() / 1e6),
    }


def main(source, hus, out, variant, part):
    with pd.HDFStore(source, "r") as st:
        tables = {k.strip("/"): st[k] for k in st.keys()}
    note = {"variant": variant, "part": part, "file_as_published": owners_total(tables)}
    if variant != "base":
        donors, acs_total = read_acs_owners(hus)
        tables["person"], note["fill"] = fill(tables["household"], tables["person"], donors, variant == "survey")
        note["fill"]["acs_owners_total_b"] = acs_total / 1e9
        note["whole_file_filled"] = owners_total(tables)
        if variant == "acs" and abs(note["whole_file_filled"]["owners_property_tax_b"] - ACS_TOTAL / 1e9) > 0.01:
            raise SystemExit(f"the fill missed the ACS total: {note}")
    if part != "full":
        tables = cut(tables, int(part))
    note["this_part"] = owners_total(tables)
    shutil.copyfile(source, out)
    with pd.HDFStore(out, "a") as st:
        for k, t in tables.items():
            st.put(f"/{k}", t, format="table")
    with open(f"{out}.json", "w") as f:
        json.dump(note, f, indent=2)
    print(json.dumps(note, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:6])
