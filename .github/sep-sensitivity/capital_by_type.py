"""Weighted national totals of income by type in two public files, 2024 amounts at each file's own weights. Totals only."""
import json, sys
import pandas as pd
COLS = ["employment_income_before_lsr", "self_employment_income_before_lsr", "sstb_self_employment_income_before_lsr",
        "long_term_capital_gains_before_response", "short_term_capital_gains", "taxable_interest_income", "tax_exempt_interest_income",
        "qualified_dividend_income", "non_qualified_dividend_income", "rental_income", "partnership_income", "s_corp_income",
        "partnership_s_corp_income", "taxable_private_pension_income", "taxable_public_pension_income", "taxable_pension_income", "taxable_ira_distributions",
        "taxable_401k_distributions", "taxable_403b_distributions", "taxable_sep_distributions"]
out = {}
for name, path in (a.split("=", 1) for a in sys.argv[1:]):
    with pd.HDFStore(path, "r") as st:
        h, p = st["/household"], st["/person"]
    w = p["person_household_id"].map(h.set_index("household_id")["household_weight"]).astype(float)
    t = {"people_m": w.sum() / 1e6, "households_m": h["household_weight"].sum() / 1e6}
    for c in COLS:
        if c in p:
            x = p[c].astype(float).fillna(0)
            t[c] = {"positive_b": round(float((x.clip(lower=0) * w).sum() / 1e9), 1), "net_b": round(float((x * w).sum() / 1e9), 1)}
        else:
            t[c] = None
    out[name] = t
a, b = out.values()
print("%-46s %10s %10s %10s" % ("type ($B, 2024, positive amounts)", *out, "change"))
for c in COLS:
    if a[c] and b[c]:
        print("%-46s %10.1f %10.1f %+10.1f" % (c, a[c]["positive_b"], b[c]["positive_b"], b[c]["positive_b"] - a[c]["positive_b"]))
    else:
        print("%-46s missing: %s" % (c, [n for n in out if not out[n][c]]))
print({n: (round(t["people_m"], 2), round(t["households_m"], 2)) for n, t in out.items()})
json.dump(out, open("capital_by_type.json", "w"), indent=2)
