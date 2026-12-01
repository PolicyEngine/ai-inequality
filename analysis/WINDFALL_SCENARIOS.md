# Windfall Trust's 2030 AI scenarios in the AI scenario model

Windfall Trust and Partnership on AI's [AI Economic Scenarios for
2030](https://scenarios-2030.windfalltrust.org/scenariosreport5/compare) sets
out three main scenarios. They vary how fast businesses adopt AI and how
concentrated the market for AI models becomes: Slow Uptake (slow adoption, a
concentrated model market), Few Winners (rapid adoption, a concentrated market)
and Open Competition (rapid adoption, a competitive market). For each, the
report gives illustrative US ranges for 2030. Its [methodology
page](https://scenarios-2030.windfalltrust.org/scenariosreport5/methodology)
says those indicators were "chosen to fit each scenario's logic rather than
produced by an economic model".

This note runs those three scenarios through this study's scenario machinery
(`analysis/ai_scenarios.py`, method in `AI_SCENARIOS.md`), on the runtime and
data behind the published Slow, Moderate and Rapid results. Windfall's figures
come from the compare page as of 1 December 2026. The note changes nothing on
the site.

## Findings

FINDINGS

<!-- windfall:BEGIN findings -->
<!-- windfall:END findings -->

## Mapping Windfall's figures onto the model

The model takes two inputs per scenario: average annual real GDP growth under
AI and the 2030 labor share of factor income. Windfall's key-indicators table
gives a range for each.

<!-- windfall:BEGIN inputs -->
<!-- windfall:END inputs -->

The table shows each Windfall scenario at the midpoint of both ranges. g_Y is
2030 output in excess of CBO's baseline path; g_L and g_K are the growth of
labor and capital income in excess of that path, which the model applies to
the 2030 microdata.

**Growth window.** The study defines `g_Y = (1 + r)^5 / G_CBO - 1`: five years
of growth at rate r from 2025, over CBO's five-year growth factor of 1.0976.
Windfall's table caption says its totals "cover 2026–2030", and its table note
says they compound the annual rate over four years; its GDP chart is labelled
"Change from Q2 2026". So 1.04⁴ and 1.06⁴ give the 17% and 26% it prints for
the fast-adoption scenarios. Putting Windfall's 6% straight into the study's
formula would compound five years (34% from 2025) where Windfall compounds four
(26% from 2026). So the mapping leaves 2025 to 2026 on CBO's path and matches
Windfall's four-year total against CBO's growth over the same four years:
`g_Y = (1 + r)^4 / (G_CBO / 1.022) - 1`. CBO's February 2026 economic
projections ([10-year economic projections](https://www.cbo.gov/data/budget-economic-data))
put real GDP growth at 2.2% in 2026, fourth quarter to fourth quarter, and
about 1.8% a year after that, and 1.022 × 1.018⁴ = 1.0976. The runner passes the result to the model as the
equivalent five-year annual rate, so no constant in `ai_scenarios.py` changes.
The sensitivity table below also runs each centre with Windfall's rate put
straight into the study's formula.

**Labor share.** Windfall measures wages and benefits as a share of nonfarm
business income, 53.0% in the third quarter of 2026 (BLS). The study's
measure is labor's share of national factor income, 55.5% before the shock
(`BASELINE_LABOR_SHARE`). The two series have different denominators, so the
mapping applies Windfall's change in points to the study's base: Few Winners'
42–46% becomes a fall of 7 to 11 points, from 55.5% to 44.5–48.5%. Scaling
the change by the ratio of the two bases (55.5 / 53.0) would make each fall
about 5% larger; confining the shift to the business sector would make it
smaller. The change runs from Windfall's latest quarter, as its table does, so
the study's pre-shock share holds through 2026. Windfall's own series averaged
54.6% over 2025 and fell to 53.0% by the third quarter of 2026; measuring each
change from 2025 instead would add about 1.6 points to every fall.

**Slow Uptake is not the study's Slow.** Its growth range, 1.5–2.5% a year,
straddles CBO's path of about 1.8% a year after 2026, so its low end puts
output below CBO's path by 2030. Its labor share falls 1 to 3 points, against
0.5 points in the study's Slow and 1.7 in Moderate.

**Runs.** Each Windfall scenario runs at the low end, midpoint and high end of
both ranges, nine cells each, with labor income moving proportionally
(`inequality="proportional"`, the site's default view). Three sensitivities
run at the centres. The first puts Windfall's growth rate straight into the
study's formula. The second, for Few Winners and Open Competition, applies the
study's compressive and expansive wage spreads; Slow Uptake's centre leaves
`g_Y` near zero, so its spread parameter, `lambda = 1 ± g_Y`, would barely
move. The third drops taxable pension and IRA distributions from the capital
income that grows at `g_K`. The study counts them as capital income but
reports its results both ways, since they are taxed at ordinary rates
(`AI_SCENARIOS.md`, "Capital scope sensitivity"); the same holds here, where
Few Winners' `g_K` is about twice Rapid's.

The same run recomputes the study's Slow, Moderate and Rapid scenarios, and
Rapid without pension and IRA distributions, twice. The first pass applies the
labor shock the way the study does, so it can reproduce the published figures.
The runner stops unless its runtime fingerprint, and the dataset checksum that
Microcosm's release manifest declares, match those of the committed
`analysis/outputs/ai_scenarios.json`. The check on the loaded data itself is
that these four reruns and the baseline reproduce the committed figures; the
checks table below reports the gaps. The second pass applies the shock the way
the site's income-shift sweep does, as every Windfall cell does, and gives the
study's scenarios on the same footing as Windfall's ("Two ways to apply the
labor shock" below).

## Results

<!-- windfall:BEGIN baseline -->
<!-- windfall:END baseline -->

Changes against the 2030 current-law baseline, $B unless noted. The study's
scenarios here are the second pass, run the same way as Windfall's. Revenue is
government net revenue as the site's income-shift sweep counts it: taxes,
employer payroll tax included, less refundable credits, benefits (cash and
in-kind, such as SNAP, WIC, school meals, housing subsidies and some
states' child care subsidies) and government spending on health coverage, with TANF counted once
(`fiscal.net_fiscal_impact`'s `total_change_with_health_tanf`). As in the
study, benefits leave out Head Start and Early Head Start. Federal, State
and Other taxes split it as the sweep's federal and state lines do
(`src/utils/sweepRevenue.js`), and the three add up to Revenue before the
tables round them, apart from the float32 rounding the checks table reports. Federal is
federal income tax, workers' Social Security and Medicare tax, self-employment
tax and every employer payroll tax (federal unemployment tax and the small
state and local employer taxes included), less federal refundable credits, the
federal benefits other than TANF, and the federal share of health spending.
State is state income and use tax, New York City and Maryland county income
taxes included, less state refundable credits (New York City's included), state
benefits, TANF and the states' share of health spending. Other taxes are those
no chart line holds: the Additional Medicare Tax, workers' state payroll taxes,
the local income, wage and earnings taxes of Philadelphia, Kansas City,
St. Louis, Yonkers and Wilmington, local occupational taxes, and the flat tax. Federal income tax
is before refundable credits. Social Security and Medicare is the tax on
wages, worker and employer shares, plus self-employment tax; it leaves out the
federal unemployment tax and employer state and local taxes, which Federal
counts, and the Additional Medicare Tax and workers' state payroll taxes,
which Other counts. Transfers is the change in refundable credits and
benefits together, cash and in-kind, TANF counted once. Health coverage is the change in
government spending on Medicaid, CHIP, the Medicare Savings Programs, ACA
premium tax credits, the Basic Health Program and Healthier Oregon, as
`analysis/health_tanf.py` prices and splits it between the federal government
and the states. Poverty is
the SPM rate, in percentage points. Net Gini is of household net income, which
leaves out health coverage, as the site's other charts do; Net Gini with health
counts its value (`household_net_income_including_health_benefits`). The top 1%
share is of household market income.

<!-- windfall:BEGIN headline -->
<!-- windfall:END headline -->

### Across Windfall's ranges

The centre of each scenario, and the lowest and highest values across its nine
cells.

<!-- windfall:BEGIN ranges -->
<!-- windfall:END ranges -->

### By decile

Change in household net income, as a percentage of baseline net income, by
decile of baseline household market income. Deciles follow
`compute_decile_impacts.baseline_deciles`, as the site's decile chart does.

<!-- windfall:BEGIN deciles -->
<!-- windfall:END deciles -->

The same, counting the value of health coverage in net income before and after
(`household_net_income_including_health_benefits`).

<!-- windfall:BEGIN deciles_health -->
<!-- windfall:END deciles_health -->

### Two ways to apply the labor shock

In policyengine-us 1.764.6, `employment_income` is
`employment_income_before_lsr` plus a labor-supply response, and the response
is zero here; self-employment income is built the same way. `apply_ai_scenario`
sets the built totals. Among the formulas that feed these results, a few read
the stored `_before_lsr` inputs instead and so never see the shock: the default TANF earned-income list,
Massachusetts's cash-assistance list (TAFDC and EAEDC), Montana's and South
Carolina's TANF lists, the self-employment
income SNAP counts (`snap_self_employment_income_after_expense_deduction`), and
Massachusetts's child care assistance. The site's income-shift sweep also sets the stored
inputs (`analysis/labor_inputs.py`), so those formulas see the shocked pay.
Every Windfall cell runs that way. The table gives the study's revenue three
ways: as published; with the shock reaching the stored inputs; and, run that
second way, counting health coverage spending and TANF once, as Revenue does
above. It gives TANF and SNAP the first two ways.

<!-- windfall:BEGIN method -->
<!-- windfall:END method -->

### Sensitivities

<!-- windfall:BEGIN sensitivities -->
<!-- windfall:END sensitivities -->

## Where the model can't follow Windfall

**No one loses a job.** `apply_ai_scenario` moves labor income by rescaling
each person's positive wages and self-employment income; it leaves zero
earnings at zero and never sets positive earnings to zero. Under the
proportional variant every earner's pay moves by the same factor, `1 + g_L`
(other than income from specified service businesses; see below).
So the model turns Windfall's shift away from labor into a change in every
earner's pay: pay grows more slowly than output in every Windfall cell, since
every range lowers the labor share, and falls against the baseline wherever
`g_L` is negative. Windfall instead puts part of the shift on people who lose
work. Its unemployment rate reaches 8–10% by 2030 in Few Winners, 5.5–7.5% in
Open Competition and 4–5% in Slow Uptake, against 4.1% in October 2026, and
the share of adults aged 25–54 with a job falls from 80.7% to 75–77% in Few
Winners; its pay measure is hourly so that fewer hours don't pull it down. The
model also leaves hours unchanged, so no fall in hours appears here. The table below shows that the weighted number of people with earnings does not
change at the centres; the checks table confirms it for every run.

**Transfers hold unemployment insurance at its baseline.** Unemployment compensation is a
stored input in policyengine-us 1.764.6, with no formula, so no scenario
changes it; the checks table confirms a zero change in every run. Windfall's
unemployment rises at the centre of all three scenarios, most in Few Winners,
so the transfer figures here understate the unemployment insurance that rise
would pay, by an amount this note does not estimate. SNAP, Medicaid and other
means-tested programs respond only to the income changes the model produces
(pay, and the capital income that grows at `g_K`), and
a worker who loses a job in Windfall's Few Winners, and claims SNAP and
Medicaid, appears here as an earner whose pay moved with everyone else's. Job
losses would likely add to those programs' costs too, but that is inference,
not a model result: putting the same loss of labor income on fewer people also
leaves more pay with those who keep their jobs, and this note does not
estimate the net effect, or even its sign.

**Health coverage counts in Revenue, not in net income.** Medicaid, CHIP and
ACA premium tax credits stay out of household net income
(`gov.simulation.include_health_benefits_in_net_income` is false) and out of
SPM resources, whose benefit list leaves them out, as in the study. Revenue above counts their spending, as the site's income-shift sweep
does; the study's published revenue does not (the method table shows both).
Each scenario prices Medicaid enrollees at the baseline's cost per enrollee, as
the sweep does, so Medicaid spending moves with enrollment; without that, the
model spreads each state's fixed spending over whoever is enrolled and the
Medicaid total cannot change. Gini and deciles are given both with and without
the value of coverage. That value is policyengine-us's
`healthcare_benefit_value`, so it also counts coverage the spending figure
leaves out: Colorado's OmniSalud, the Healthier Oregon cost policyengine-us
also books for people it prices in Medicaid or CHIP or who don't take Medicaid
up, and CHIP and Medicare Savings Program coverage that no
government funds for people whose immigration status rules them out. The two
need not move together.

**Pay and the top 1% are measured differently.** Windfall's typical-pay range
is the change in the median real hourly wage from 2026 to 2030 (its footnote
h). The model's figure is the change in each earner's annual earnings in 2030
against the same person's earnings in the 2030 baseline, a path that already
grows from 2026. Neither the sign nor the size of one says what the other
would be without a baseline path for wages, which this note does not build.
Windfall's top 1% share is of pre-tax national income among adults (World
Inequality Database, 20.7% in 2024); the model's is of household market income
(TOP1_BASELINE in the 2030 baseline), and its change runs against the 2030
baseline rather than from 2024. The table sets the figures side by side for
reference, not as a test of one against the other.

<!-- windfall:BEGIN jobs -->
<!-- windfall:END jobs -->

**What the study already leaves out.** The model has no corporate income tax,
so a scenario that shifts income toward capital raises corporate profits whose
tax this note does not count. It is static: no labor-supply, avoidance or
realization response. With the realization rate at 1.0, the realized share of
capital income stays at its baseline level: `g_K` scales the capital income
the microdata records, all of it in the individual tax base. New capital
income goes to households in proportion to their existing positive capital
income. The SPM poverty line is anchored: it does not move with incomes inside
the simulation. A relative line, set from the spending of typical families
with children, would follow their incomes, not output. So, by inference rather
than a model result: where pay rises, as in Open Competition, such a line would
rise and poverty would be higher than reported here; in Few Winners, where pay
falls while capital income grows, the direction is unclear. `AI_SCENARIOS.md`
discusses each of these.

The capital shock stops at the built totals. It sets the capital income
totals, but some formulas read the components beneath them, including the
pension subtractions of Arizona, Idaho, Michigan, Minnesota, Missouri,
Nebraska and Oklahoma; nothing here sets those components. Separately, neither
the study nor these runs grow income from specified service businesses
(`sstb_self_employment_income`, which `LABOR_INCOME_VARS` leaves out). It stays
at its baseline level everywhere it is read, including income and
self-employment tax, the EITC, SNAP, TANF, SSI, school meals, housing
assistance, child care subsidies, the SPM child care cap, Social Security and
market income.

**Windfall's figures are illustrative.** Its authors chose them to fit each
scenario's story, not from a model, so these runs show what the study's
machinery does with Windfall's numbers, not a forecast. Windfall also
describes public finances in words: in Few Winners, revenue from wages shrinks
while social spending rises and governments lean more on corporate profits and
capital gains; in Open Competition, a broader tax base supports revenue but
benefit costs strain budgets. The results above test the household-sector part
of that story; the corporate and unemployment parts lie outside this model.

## Every cell

<!-- windfall:BEGIN grid -->
<!-- windfall:END grid -->

## Checks

<!-- windfall:BEGIN checks -->
<!-- windfall:END checks -->

## Reproducing

From the repository root, with the interpreter of an environment that has
policyengine.py 5.0.1, policyengine-us 1.764.6, policyengine-core 3.30.3 and
spm-calculator 0.3.1 (the committed run's runtime fingerprint), and Microcosm's
US 2024 build p in the Hugging Face cache. Each stage runs in its own process,
one simulation per process, 45 scenario stages after the baseline; a stage's
footprint peaked at about 17 GB for the baseline and SCENARIO_PEAK for a
scenario. `HOUSEHOLDS` must be a path outside
the repository: the baseline stage writes record-level household arrays there,
and the runner refuses a path inside it.

```bash
export HF_HUB_OFFLINE=1 HOUSEHOLDS=~/windfall/baseline_households.npz
python -m analysis.compute_windfall_scenarios --stage baseline --households "$HOUSEHOLDS"
for unit in $(python -m analysis.compute_windfall_scenarios --list-units); do
  python -m analysis.compute_windfall_scenarios --stage unit --unit "$unit" --households "$HOUSEHOLDS"
done
python -m analysis.compute_windfall_scenarios --merge
python -m analysis.report_windfall_scenarios --write
```

A stopped loop resumes: each unit already in the checkpoint is skipped. A unit
stage refuses household arrays whose checksum differs from the one the
baseline stage recorded. `--merge` refuses to write
`analysis/outputs/windfall_scenarios.json` unless every unit ran with the
inputs and labor-shock method the current code gives, the first-pass reruns of
Slow, Moderate and Rapid reproduce the committed run, and every row's federal,
state and outside-chart lines add up to its revenue. `analysis/tests/test_windfall_report.py` fails if
any table here disagrees with that file, and
`analysis/tests/test_windfall_scenarios.py` tests the mapping. Neither test
needs PolicyEngine.
