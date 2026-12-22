# Does tax-record income placed on dependents move the paper?

A sensitivity test for the income-shift working paper (#104) at `43841e7`. The branch isn't meant to merge.

The Microcosm file behind the paper (`populace-us-2024-spm-20260915`) adds copies of survey households with predicted
tax-record amounts. Where nobody in a tax unit reported a kind of income, the unit's first person gets the whole
predicted amount, even if that person is a dependent
([PolicyEngine/microcosm#2105](https://github.com/PolicyEngine/microcosm/issues/2105)). `build_data.py` moves such
amounts to the unit's head in two ways that bracket the effect:

- **narrow:** only where the fallback shows, on a dependent listed first who holds the unit's whole amount;
- **wide:** every amount the step wrote on a copied dependent, wages and Social Security aside. It overcorrects, since
  some of those people reported the income themselves.

The branch `data-gaps-sensitivity` adds:

- **survey:** each copied dependent goes back to what they reported in the survey, read from the raw survey columns every
  copy carries, and gives up every amount of a kind the survey doesn't ask about. This is the closest to a correction.
- **survey-acs** and **wide-acs:** the same, after owners' missing property tax is filled to the ACS total
  (`../property_tax/build_data.py`, the `acs` fill at `df312d9`), so both known gaps are closed at once.

The branch `data-gaps-sensitivity-2` adds:

- **drop:** as `survey`, but the difference is removed instead of moved, in case it doesn't belong in that home.
- **filers_all_wide:** Microcosm's own rule for this file, run from its code in `microcosm/` (copied unchanged on
  2026-12-22; `tax_effect.py` 0096962281937cbf, `routes.py` c593f30e9c76bea1). Its `filers_all` arm is the rule
  `survey` applies to every copied dependent; the build step records how far the two are apart where both can run.
- **filers_all_wide-acs:** the same, with owners' property tax filled to the ACS total first.

The branch `data-gaps-sensitivity-3` adds **drop-acs:** `drop`, with owners' property tax filled to the ACS total first.

The branch `data-gaps-sensitivity-4` adds three corrected versions, each with and without the property tax fill:

- **survey_cap:** copied dependents keep no more than they reported, for every kind. `survey` also raises 37 dependents'
  rent and 8 dependents' farm income to what they reported, $2.0B taken from heads who mostly hold none.
- **drop_income:** `survey_cap` with the excess removed instead of moved, and every deduction left alone. `drop` also
  removed $4.5B of mortgage interest, $2.0B of property tax and $1.2B of donations, which the model counts on the
  parents' return, and it created the $2.0B above.
- **survey_back:** `survey_cap`, plus what copied dependents hold short of their survey answers: $12.1B of Social
  Security, $2.0B of rent and farm income, and under $0.4B of any other kind. Wages match.

None is a rebuilt file. A rebuilt file is refitted, so it need not land between these versions. `run.py` then runs the paper's own sweep on the whole file, at 0, 10, 50 and 100%.

## Limits set before the first run

1. `base` must match the paper's published federal revenue and change in all governments' revenue within $0.01B at
   every level. If it doesn't, no other result here counts.
2. The move leaves each tax unit's totals, the weights and the survey half unchanged (`check` in `build_data.py`).
3. The paper's claims stand if, under every version, the paper generator's wording checks pass, no state changes sign
   at 10%, and the change in all governments' revenue at 10% moves by less than $1B. Otherwise the result goes to the
   paper's owner as a reason to hold it.
