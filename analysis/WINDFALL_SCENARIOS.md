# Windfall Trust and Partnership on AI's 2030 scenarios in the AI scenario model

*As of 18 December 2026: run on 3 December 2026 on policyengine-us 1.764.6 and
policyengine.py 5.0.1 (provenance below). The study rows it compares against
use the Budget Lab's July 2026 inputs (AI-Fiscal v1.0.0). The Budget Lab
revised those inputs on 9 October 2026 (v1.0.1); this comparison keeps the July
inputs.*

Windfall Trust and Partnership on AI's [AI Economic Scenarios for
2030](https://scenarios-2030.windfalltrust.org/scenariosreport5/compare) sets
out three main scenarios. They vary how fast businesses adopt AI and how
concentrated the market for AI models becomes: Slow Uptake (slow adoption, a
concentrated model market), Few Winners (rapid adoption, a concentrated market)
and Open Competition (rapid adoption, a competitive market). For each, the
report gives illustrative US ranges for 2030. Its [methodology
page](https://scenarios-2030.windfalltrust.org/scenariosreport5/methodology)
says those indicators were "chosen to fit each scenario's logic rather than
produced by an economic model". This note calls the report and its authors
"Windfall" for short.

This note runs those three scenarios through this study's scenario machinery
(`analysis/ai_scenarios.py`, method in `AI_SCENARIOS.md`), on the runtime and
data behind the published Slow, Moderate and Rapid results. Windfall's figures
come from the compare page as of 1 December 2026. The note changes nothing on
the study's website,
[policyengine.org/us/ai-inequality](https://policyengine.org/us/ai-inequality).

## Findings

Run through the model, Windfall's scenarios move revenue in different
directions. At the centres of their ranges, Slow Uptake lowers revenue and the
two fast-growth scenarios raise it. Slow Uptake's output barely outpaces CBO's
path while its labor share falls 2 points, so labor income falls, payroll and
income taxes fall with it, and revenue falls. Few Winners and Open Competition
both put 2030 output 13% above CBO's path, and revenue rises under both. The
labor share moves the size and the mix: at each growth rate in every scenario, a
lower labor share means less revenue. Few Winners lowers it by 9 points. Capital
income grows by over a third while labor income falls, so federal income tax
rises while Social Security and Medicare taxes fall. Open Competition lowers it
by 3.5 points and raises labor and capital income together, and revenue rises
most: nearly four times as much as under the study's Rapid scenario.

The net Gini rises in all three, most under Few Winners, by more than twice
as much as under the study's Rapid scenario. Under Few Winners, the top
decile's net income grows several times as fast, in percentage terms, as the
bottom two deciles'. The Supplemental Poverty Measure (SPM) poverty rate rises
under Slow Uptake and Few Winners and falls under Open Competition.

Each scenario also runs at nine cells: the low, middle and high ends of its
growth range crossed with those of its labor-share range. Revenue changes sign
across the cells of Slow Uptake and of Few Winners; only Open Competition raises
revenue in every cell. Poverty changes sign across the cells of all three.

Two assumptions can reverse a centre's direction. Few Winners' revenue gain
rests on retirement income: with pension and IRA distributions left out of the
capital income that grows, the new capital income shrinks by about two-fifths
and revenue falls instead, and most deciles below the top lose net income. The
distributional results also rest on how the change in pay spreads across
earners. With pay moving in proportion, as at the centres, Few Winners raises
poverty and the net Gini. With the study's compressive wage spread both fall,
and with its expansive spread both rise by more than twice as much. Under Open
Competition, the compressive spread turns the rise in the net Gini into a fall,
and the expansive spread turns the fall in poverty into a rise.
Putting Windfall's growth rate straight into the study's formula moves Few
Winners' and Open Competition's revenue further than either assumption, but
reverses none of the four headline directions (revenue, poverty, the net Gini
and the net Gini with health coverage). One mapping choice did not run:
measuring Windfall's labor-share change from its 2025 average rather than its
latest quarter would lower every labor share by 1.6 points more, which we infer
from the sampled grid would mean less revenue.

None of these figures includes job loss. The model holds hours and employment
fixed, so Windfall's higher unemployment, 8–10% in 2030 under Few Winners
(compared with 4.1% in October 2026), never reaches it, and unemployment
compensation stays at its 2030 baseline. Unemployment compensation could rise if
payable claims increase, though higher unemployment from longer first-job
searches need not add eligible claims, and this note leaves the direction and
amount of any UI change relative to the 2030 baseline unestimated.
How job loss would move SNAP, Medicaid and other means-tested programs, and
poverty, depends on who loses work, which this note does not model. The figures
also carry the study's own limits ("What the study already leaves out", below):
no corporate income tax, all new capital income taxed as realized income, new
capital income shared in proportion to the capital income households already
report, and a poverty line that does not move with incomes.

<!-- windfall:BEGIN findings -->
- At the centre of each Windfall range, net government revenue in 2030, after the change in health coverage spending, falls by $122 billion under Slow Uptake, rises by $203 billion under Few Winners and rises by $809 billion under Open Competition. The study's Slow, Moderate and Rapid scenarios, counted the same way, give +6, +153 and +212 $B.
- Across each scenario's nine cells, the revenue change runs: Slow Uptake −410 to +150, Few Winners −370 to +788 and Open Competition +280 to +1,352 $B. At each growth rate in every scenario, revenue rises with the labor share.
- Slow Uptake: Social Security and Medicare tax falls by $49 billion and federal income tax falls by $34 billion; federal net revenue falls by $105 billion and state net revenue falls by $14 billion. Transfers rise by $7 billion and health coverage spending rises by $21 billion. The SPM poverty rate moves +0.42 points, the net Gini +0.0024 and the net Gini with health coverage +0.0015.
- Few Winners: Social Security and Medicare tax falls by $89 billion and federal income tax rises by $290 billion; federal net revenue rises by $165 billion and state net revenue rises by $42 billion. Transfers rise by $10 billion and health coverage spending rises by $34 billion. The SPM poverty rate moves +0.73 points, the net Gini +0.0161 and the net Gini with health coverage +0.0155.
- Open Competition: Social Security and Medicare tax rises by $103 billion and federal income tax rises by $515 billion; federal net revenue rises by $684 billion and state net revenue rises by $120 billion. Transfers fall by $17 billion and health coverage spending falls by $70 billion. The SPM poverty rate moves −1.02 points, the net Gini +0.0085 and the net Gini with health coverage +0.0118.
- Putting Windfall's annual growth rate straight into the study's five-year formula gives revenue changes of Slow Uptake −141 (−20 from the centre), Few Winners +460 (+258 from the centre) and Open Competition +1,077 (+267 from the centre) $B.
- Leaving pension and IRA distributions out of the capital income that grows, with g_K unchanged, cuts the new capital income by 41% at every centre and changes the centres' revenue to Slow Uptake −155 (from −122), Few Winners −30 (from +203) and Open Competition +670 (from +809) $B. By decile, the change in household net income then runs from −1.6% (decile 6) to −0.1% (decile 1) under Slow Uptake, from −2.0% (decile 5) to +5.1% (decile 10) under Few Winners and from +1.0% (decile 1) to +7.8% (decile 10) under Open Competition; the deciles that lose net income number 10 under Slow Uptake, 8 under Few Winners and 0 under Open Competition.
- Against the centres' directions of revenue, poverty, the net Gini and the net Gini with health coverage: putting the rate straight into the formula reverses none; leaving pension and IRA distributions out reverses Few Winners' revenue; the compressive wage spread reverses Few Winners' poverty and net Gini, and Open Competition's net Gini and net Gini with health coverage; the expansive wage spread reverses Open Competition's poverty.
- Letting the labor shock reach the stored labor inputs changes the study's own revenue figures, not counting health coverage spending, by Slow −0.04, Moderate +0.05 and Rapid −0.14 $B; TANF and SNAP each move by at most $0.11 billion.
- By decile of baseline market income, the change in household net income runs from −1.2% (decile 6) to 0.0% (decile 10) under Slow Uptake, from +0.7% (decile 5) to +7.2% (decile 10) under Few Winners and from +1.5% (decile 1) to +9.1% (decile 10) under Open Competition.
<!-- windfall:END findings -->

## Mapping Windfall's figures onto the model

The model takes two inputs per scenario: average annual real GDP growth under
AI and the 2030 labor share of factor income. Windfall's key-indicators table
gives a range for each.

<!-- windfall:BEGIN inputs -->
| Scenario | GDP growth, %/yr | Total 2026–2030 | Excess over CBO by 2030 (g_Y) | Labor share, 2030 | Change, points | Model labor share | Labor income vs baseline (g_L) | Capital income vs baseline (g_K) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow Uptake (Windfall) | 1.5–2.5 | 6–10% | +0.8% | 50–52% | −2.0 | 53.5% | −2.8% | +5.3% |
| Few Winners (Windfall) | 4–6 | 17–26% | +13.2% | 42–46% | −9.0 | 46.5% | −5.2% | +36.1% |
| Open Competition (Windfall) | 4–6 | 17–26% | +13.2% | 48–51% | −3.5 | 52.0% | +6.0% | +22.1% |
| Slow (study) | 2 |  | +0.6% |  | −0.5 | 55.0% | −0.3% | +1.7% |
| Moderate (study) | 2.6 |  | +3.6% |  | −1.7 | 53.8% | +0.4% | +7.5% |
| Rapid (study) | 3.3 |  | +7.2% |  | −4.2 | 51.3% | −0.9% | +17.3% |
<!-- windfall:END inputs -->

The table shows each Windfall scenario at the midpoint of both ranges. g_Y
measures how far 2030 output exceeds CBO's baseline path; g_L and g_K measure
how far labor and capital income grow beyond that path, and the model applies
them to the 2030 microdata.

**Growth window.** The study defines `g_Y = (1 + r)^5 / G_CBO - 1`: five years
of growth at rate r from 2025, over CBO's five-year growth factor of 1.0976.
Windfall's table caption says its totals "cover 2026–2030", and its table note
says they compound the annual rate over four years; its GDP chart is labelled
"Change from Q2 2026". So 1.04⁴ and 1.06⁴ give the 17% and 26% it prints for the
fast-adoption scenarios. Putting Windfall's 6% straight into the study's formula
would compound five years (34% from 2025) where Windfall compounds four (26%
from 2026). So the mapping leaves 2025 to 2026 on CBO's path and matches
Windfall's four-year total against CBO's growth over the same four years: `g_Y =
(1 + r)^4 / (G_CBO / 1.022) - 1`. CBO's February 2026 economic projections
([10-year economic projections](https://www.cbo.gov/data/budget-economic-data))
put real GDP growth at 2.2% in 2026, fourth quarter to fourth quarter, and about
1.8% a year after that; 1.022 × 1.018⁴ = 1.0976. The runner passes the result to
the model as the equivalent five-year annual rate, so no constant in
`ai_scenarios.py` changes. The sensitivity table below also runs each centre
with Windfall's rate put straight into the study's formula.

**Labor share.** Windfall measures wages and benefits as a share of nonfarm
business income, 53.0% in the third quarter of 2026 (BLS). The study's
measure is labor's share of national factor income, 55.5% before the shock
(`BASELINE_LABOR_SHARE`). The two series have different denominators, so the
mapping applies Windfall's change in points to the study's base: Few Winners'
42–46% becomes a fall of 7 to 11 points, from 55.5% to 44.5–48.5%. Scaling
the change by the ratio of the two bases (55.5 / 53.0) would make each fall
about 5% larger; confining the shift to the business sector would make it
smaller. The mapping measures each change from Windfall's latest quarter, as
Windfall's table does, and treats the study's pre-shock 55.5% as the share in
that quarter. Windfall's own series averaged 54.6% over 2025 and fell to 53.0%
by the third quarter of 2026; measuring each change from 2025 instead would add
about 1.6 points to every fall.

**Slow Uptake can fall below CBO's path and cuts the labor share more than the
study's Slow.** Its growth range, 1.5–2.5% a year, straddles CBO's path of about
1.8% a year after 2026, so its low end puts output below CBO's path by 2030. Its
labor share falls 1 to 3 points, against 0.5 points in the study's Slow and 1.7
in Moderate.

**Runs.** Each Windfall scenario runs at the low end, midpoint and high end of
both ranges, nine cells each, with labor income moving proportionally
(`inequality="proportional"`, the website's default view). Three sensitivities
run at the centres. The first puts Windfall's growth rate straight into the
study's formula. The second, for Few Winners and Open Competition, applies the
study's wage spreads: each earner's pay becomes `C × pay^lambda`, with `C` set
so total pay still grows at `g_L`. The compressive spread (`lambda = 1 − g_Y`)
narrows the gap between high and low earners, and the expansive spread
(`lambda = 1 + g_Y`) widens it. Slow Uptake's centre leaves `g_Y` near zero, so
its `lambda` would barely move. The third drops taxable pension and IRA
distributions from the capital income that grows at `g_K`. `g_K` stays the
same, so this run adds about two-fifths less new capital income than the
centre. The study counts these distributions as capital income but reports
results both ways, because they are taxed at ordinary rates and so raise
measured revenue (`AI_SCENARIOS.md`, "Capital scope sensitivity"). The choice
matters more here: Few Winners' `g_K` is about twice Rapid's.

The same run recomputes four of the study's runs twice: Slow, Moderate, Rapid,
and Rapid without pension and IRA distributions. The first pass applies the
labor shock the way the study does, so it can reproduce the published figures.
The runner stops unless its runtime fingerprint, and the dataset checksum that
Microcosm's release manifest declares, match those of the committed
`analysis/outputs/ai_scenarios.json`. The check on the loaded data itself is
that the baseline reproduces the committed baseline's 16 summary measures
(poverty, Ginis, income shares, mean incomes and revenue), and the four reruns
reproduce the committed revenue, federal income tax, payroll tax, state
tax, benefits, SPM poverty rate, net Gini and market Gini. Pricing Medicaid at
the baseline's cost per enrollee, as the website's income-shift sweep does,
moves the reruns' net Gini with health coverage slightly off the committed
run's. The checks table below reports both gaps. The second pass applies the
shock the way the income-shift sweep does, as every Windfall cell does, and
gives the study's scenarios on the same footing as Windfall's ("Two ways to
apply the labor shock" below).

## Results

<!-- windfall:BEGIN baseline -->
Baseline 2030: SPM poverty 12.13%, net Gini 0.4678, top 1% share of household market income 11.95%, 189.1 million people with positive wages or ordinary self-employment income, health coverage worth $978B. Run on policyengine-us 1.764.6, policyengine.py 5.0.1 and Microcosm's US 2024 build p (commit `cae8640`).
<!-- windfall:END baseline -->

Changes against the 2030 current-law baseline, $B unless noted. The study's
scenarios here are the second pass, run the same way as Windfall's. Revenue is
government net revenue as the website's income-shift sweep counts it: taxes,
employer payroll tax included, less refundable credits, benefits (cash and
in-kind, such as SNAP, WIC, school meals, housing subsidies and some states'
child care subsidies) and government spending on health coverage, with TANF
counted once (`fiscal.net_fiscal_impact`'s `total_change_with_health_tanf`). As
in the study, benefits leave out Head Start and Early Head Start. Federal, State
and Other taxes split it as the sweep's federal and state lines do
(`src/utils/sweepRevenue.js`), and the three add up to Revenue before the tables
round them, apart from tiny rounding gaps inside policyengine-us that the checks
table reports. Federal is federal income tax, workers' Social Security and
Medicare tax, self-employment tax and every employer payroll tax (federal
unemployment tax and the small state and local employer taxes included), less
federal refundable credits, the federal benefits other than TANF, and the
federal share of health spending. State is state income and use tax, New York
City and Maryland county income taxes included, less state refundable credits
(New York City's included), state benefits, TANF and the states' share of health
spending. Other taxes are those no chart line holds: the Additional Medicare
Tax, workers' state payroll taxes, the local income, wage and earnings taxes of
Philadelphia, Kansas City, St. Louis, Yonkers and Wilmington, local occupational
taxes, and the flat tax. In these runs the city taxes and the flat tax show zero
aggregate change, so Other moves with the Additional Medicare Tax, workers'
state payroll taxes and local occupational taxes. In policyengine-us 1.764.6,
Philadelphia, Kansas City and St. Louis read fixed taxable-earnings inputs, as
do the nonresident formulas for Wilmington and Yonkers; Wilmington's resident
formula reads shocked wages and self-employment income and Yonkers's resident
surcharge reads New York net income tax, so a dataset with those resident flags
set could move them, though the combined five-city local-income-tax aggregate
shows zero change on this dataset. Federal income tax is before
refundable credits. Social
Security and Medicare is the tax on wages, worker and employer shares, plus
self-employment tax; it leaves out the federal unemployment tax and employer
state and local taxes, which Federal counts, and the Additional Medicare Tax and
workers' state payroll taxes, which Other counts. Transfers is the change in
refundable credits and benefits together, cash and in-kind, TANF counted once.
Health coverage is the change in government spending on Medicaid, CHIP, the
Medicare Savings Programs, ACA premium tax credits, the Basic Health Program and
Healthier Oregon, as `analysis/health_tanf.py` prices and splits it between the
federal government and the states. Poverty is the SPM rate, in percentage
points. Net Gini is of household net income, which leaves out health coverage,
as the website's other charts do; Net Gini with health counts its value
(`household_net_income_including_health_benefits`). The top 1% share is of
household market income.

<!-- windfall:BEGIN headline -->
| Scenario | Revenue | Federal | State | Other taxes | Federal income tax | Social Security and Medicare | Transfers | Health coverage | Poverty, pp | Net Gini | Net Gini with health | Top 1% market share, pp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow Uptake (Windfall centre) | −122 | −105 | −14 | −3 | −34 | −49 | +7 | +21 | +0.42 | +0.0024 | +0.0015 | +0.13 |
| Few Winners (Windfall centre) | +203 | +165 | +42 | −5 | +290 | −89 | +10 | +34 | +0.73 | +0.0161 | +0.0155 | +0.81 |
| Open Competition (Windfall centre) | +809 | +684 | +120 | +6 | +515 | +103 | −17 | −70 | −1.02 | +0.0085 | +0.0118 | +0.27 |
| Slow (study) | +6 | +5 | +2 | 0 | +11 | −5 | +1 | +1 | +0.04 | +0.0007 | +0.0007 | +0.03 |
| Moderate (study) | +153 | +129 | +24 | 0 | +114 | +7 | −2 | −9 | −0.13 | +0.0031 | +0.0036 | +0.12 |
| Rapid (study) | +212 | +176 | +37 | −1 | +193 | −16 | +1 | −1 | +0.11 | +0.0073 | +0.0075 | +0.32 |
<!-- windfall:END headline -->

### Across Windfall's ranges

The centre of each scenario, and the lowest and highest values across its nine
cells.

<!-- windfall:BEGIN ranges -->
| Measure | Slow Uptake centre | Slow Uptake range | Few Winners centre | Few Winners range | Open Competition centre | Open Competition range |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Revenue, $B | −122 | −410 to +150 | +203 | −370 to +788 | +809 | +280 to +1,352 |
| Federal, $B | −105 | −351 to +127 | +165 | −323 to +664 | +684 | +233 to +1,144 |
| State, $B | −14 | −53 to +23 | +42 | −36 to +121 | +120 | +48 to +196 |
| Other taxes, $B | −3 | −6 to +1 | −5 | −11 to +3 | +6 | −1 to +13 |
| Federal income tax, $B | −34 | −163 to +100 | +290 | +21 to +579 | +515 | +247 to +799 |
| Social Security and Medicare, $B | −49 | −112 to +16 | −89 | −220 to +46 | +103 | −15 to +224 |
| Transfers, $B | +7 | −3 to +17 | +10 | −10 to +32 | −17 | −33 to 0 |
| Health coverage, $B | +21 | −11 to +76 | +34 | −39 to +122 | −70 | −127 to −4 |
| Poverty, pp | +0.42 | −0.27 to +1.04 | +0.73 | −0.58 to +2.13 | −1.02 | −1.74 to +0.08 |
| Net Gini | +0.0024 | +0.0006 to +0.0043 | +0.0161 | +0.0116 to +0.0208 | +0.0085 | +0.0053 to +0.0119 |
| Net Gini with health | +0.0015 | −0.0005 to +0.0036 | +0.0155 | +0.0109 to +0.0203 | +0.0118 | +0.0078 to +0.0158 |
<!-- windfall:END ranges -->

### By decile

Change in household net income, as a percentage of baseline net income, by
decile of baseline household market income. Deciles follow
`compute_decile_impacts.baseline_deciles`, as the website's decile chart does.

<!-- windfall:BEGIN deciles -->
| Scenario | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow Uptake (Windfall centre) | 0.0% | −0.3% | −0.3% | −0.8% | −1.1% | −1.2% | −0.9% | −0.8% | −0.6% | 0.0% |
| Few Winners (Windfall centre) | +1.2% | +1.0% | +1.8% | +1.2% | +0.7% | +0.9% | +2.1% | +2.7% | +3.8% | +7.2% |
| Open Competition (Windfall centre) | +1.5% | +2.9% | +3.8% | +4.8% | +5.9% | +6.4% | +6.5% | +6.9% | +7.6% | +9.1% |
| Slow (study) | +0.1% | 0.0% | +0.1% | 0.0% | 0.0% | 0.0% | +0.1% | +0.1% | +0.1% | +0.3% |
| Moderate (study) | +0.4% | +0.6% | +0.8% | +0.9% | +1.0% | +1.1% | +1.3% | +1.4% | +1.7% | +2.3% |
| Rapid (study) | +0.7% | +0.9% | +1.3% | +1.2% | +1.2% | +1.4% | +1.9% | +2.2% | +2.7% | +4.2% |
<!-- windfall:END deciles -->

The same, counting the value of health coverage in net income before and after
(`household_net_income_including_health_benefits`).

<!-- windfall:BEGIN deciles_health -->
| Scenario | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow Uptake (Windfall centre) | 0.0% | 0.0% | +0.1% | −0.2% | −0.7% | −1.0% | −0.8% | −0.8% | −0.6% | 0.0% |
| Few Winners (Windfall centre) | +1.0% | +0.8% | +2.3% | +1.8% | +1.2% | +1.2% | +2.2% | +2.7% | +3.8% | +7.2% |
| Open Competition (Windfall centre) | +1.2% | +1.0% | +1.5% | +3.2% | +4.4% | +5.6% | +6.0% | +6.8% | +7.5% | +9.1% |
| Slow (study) | 0.0% | 0.0% | +0.1% | 0.0% | 0.0% | 0.0% | +0.1% | +0.1% | +0.1% | +0.3% |
| Moderate (study) | +0.3% | +0.4% | +0.5% | +0.7% | +0.7% | +1.0% | +1.2% | +1.4% | +1.6% | +2.3% |
| Rapid (study) | +0.6% | +0.7% | +1.2% | +1.1% | +1.0% | +1.4% | +1.8% | +2.2% | +2.7% | +4.2% |
<!-- windfall:END deciles_health -->

### Two ways to apply the labor shock

In policyengine-us 1.764.6, `employment_income` is
`employment_income_before_lsr` plus a labor-supply response, and the response is
zero here; self-employment income is built the same way. `apply_ai_scenario`
sets those computed totals, `employment_income` and `self_employment_income`.
Among the formulas that feed these results, a few read the stored `_before_lsr`
inputs instead and so never see the shock: the default TANF earned-income list,
Massachusetts's cash-assistance list (TAFDC and EAEDC), Montana's and South
Carolina's TANF lists, SNAP's self-employment income and expense-deduction
formulas (`snap_self_employment_income_after_expense_deduction` and
`snap_self_employment_expense_deduction`), and Massachusetts's
child care assistance. The website's income-shift sweep also sets the stored
inputs (`analysis/labor_inputs.py`), so those formulas see the shocked pay.
Every Windfall cell runs that way. The table gives the study's revenue three
ways: as published; with the shock reaching the stored inputs; and, run that
second way, counting health coverage spending and TANF once, as Revenue does
above. It gives TANF and SNAP the first two ways.

<!-- windfall:BEGIN method -->
| Scenario | Revenue as published (study's accounting) | Labor shock reaches stored inputs | Also counting health coverage, TANF once | TANF, published | TANF, stored inputs | SNAP, published | SNAP, stored inputs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow | +6.5 | +6.4 | +5.9 | 0.00 | +0.01 | +0.16 | +0.19 |
| Moderate | +143.9 | +143.9 | +153.0 | −0.01 | −0.02 | −0.65 | −0.68 |
| Rapid | +211.4 | +211.3 | +212.0 | 0.00 | +0.03 | +0.19 | +0.30 |
<!-- windfall:END method -->

### Sensitivities

<!-- windfall:BEGIN sensitivities -->
| Scenario | Run | g_Y | Revenue | Federal | State | Other taxes | Federal income tax | Social Security and Medicare | Transfers | Health coverage | Poverty, pp | Net Gini | Net Gini with health | Top 1% market share, pp |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow Uptake | Centre (four-year total) | +0.8% | −122 | −105 | −14 | −3 | −34 | −49 | +7 | +21 | +0.42 | +0.0024 | +0.0015 | +0.13 |
| Slow Uptake | Rate put straight into the formula | +0.6% | −141 | −122 | −17 | −3 | −43 | −52 | +7 | +26 | +0.48 | +0.0023 | +0.0013 | +0.13 |
| Slow Uptake | Without pension and IRA distributions | +0.8% | −155 | −134 | −19 | −3 | −61 | −49 | +7 | +23 | +0.43 | +0.0020 | +0.0011 | +0.17 |
| Few Winners | Centre (four-year total) | +13.2% | +203 | +165 | +42 | −5 | +290 | −89 | +10 | +34 | +0.73 | +0.0161 | +0.0155 | +0.81 |
| Few Winners | Rate put straight into the formula | +16.3% | +460 | +383 | +80 | −2 | +435 | −44 | +3 | +5 | +0.26 | +0.0171 | +0.0176 | +0.82 |
| Few Winners | Compressive wages (λ 0.868) | +13.2% | +297 | +239 | +69 | −11 | +126 | −5 | −32 | −123 | −2.02 | −0.0045 | +0.0008 | +0.08 |
| Few Winners | Expansive wages (λ 1.132) | +13.2% | +135 | +108 | +25 | +2 | +472 | −184 | +51 | +175 | +4.05 | +0.0382 | +0.0320 | +1.93 |
| Few Winners | Without pension and IRA distributions | +13.2% | −30 | −34 | +8 | −5 | +100 | −89 | +12 | +43 | +0.80 | +0.0135 | +0.0121 | +1.10 |
| Open Competition | Centre (four-year total) | +13.2% | +809 | +684 | +120 | +6 | +515 | +103 | −17 | −70 | −1.02 | +0.0085 | +0.0118 | +0.27 |
| Open Competition | Rate put straight into the formula | +16.3% | +1,077 | +910 | +158 | +8 | +668 | +151 | −24 | −95 | −1.30 | +0.0096 | +0.0140 | +0.28 |
| Open Competition | Compressive wages (λ 0.868) | +13.2% | +871 | +733 | +140 | −2 | +333 | +200 | −60 | −200 | −3.13 | −0.0135 | −0.0054 | −0.62 |
| Open Competition | Expansive wages (λ 1.132) | +13.2% | +715 | +605 | +97 | +14 | +713 | −6 | +26 | +103 | +2.01 | +0.0320 | +0.0288 | +1.72 |
| Open Competition | Without pension and IRA distributions | +13.2% | +670 | +565 | +99 | +6 | +399 | +103 | −16 | −66 | −0.94 | +0.0073 | +0.0102 | +0.44 |
| Rapid (study) | Study's Rapid | +7.2% | +212 | +176 | +37 | −1 | +193 | −16 | +1 | −1 | +0.11 | +0.0073 | +0.0075 | +0.32 |
| Rapid (study) | Study's Rapid without pension and IRA | +7.2% | +102 | +83 | +20 | −1 | +103 | −16 | +1 | +4 | +0.15 | +0.0061 | +0.0061 | +0.45 |
<!-- windfall:END sensitivities -->

## Where the model can't follow Windfall

**In the model, no one loses a job.** `apply_ai_scenario` moves labor income by
rescaling each person's positive wages and positive ordinary self-employment
income; it leaves zero earnings, self-employment losses and income from
specified service trades or businesses (SSTBs; see below) fixed, and never sets
positive earnings to zero. Under the proportional variant each person's positive
wages and positive ordinary self-employment income move by the same factor,
`1 + g_L`; an earner with positive wages and a fixed self-employment loss
therefore has a different percentage change in combined earnings. So the model turns Windfall's shift away from labor into a
change in positive modeled wages and ordinary self-employment income: those
earnings grow more slowly than output in every
Windfall cell, since every range lowers the labor share, and fall against the
baseline wherever `g_L` is negative. Windfall instead puts part of the shift on
people who lose work. Its unemployment rate reaches 8–10% by 2030 in Few
Winners, 5.5–7.5% in Open Competition and 4–5% in Slow Uptake, against 4.1% in
October 2026, and the share of adults aged 25–54 with a job falls from 80.7% to
75–77% in Few Winners. Windfall measures pay per hour so that fewer hours don't
pull it down (its footnote h). The model also leaves hours unchanged, so no fall
in hours appears here. The table below shows that the weighted number of people
with positive wages or ordinary self-employment income (which excludes SSTB-only
earners) does not change at the centres; the checks table confirms it for
every run.

**The model holds unemployment compensation at its baseline.** Unemployment
compensation is a stored input in policyengine-us 1.764.6, with no formula, so
no scenario changes it; the checks table confirms a zero change in every run.
Windfall's unemployment rate exceeds its October 2026 level of 4.1% at the
centre of all three scenarios, most in Few Winners, whereas the model holds
unemployment compensation at its 2030 baseline. Unemployment compensation could
rise if higher unemployment produces more payable claims, though longer
first-job searches (as in Windfall's Slow Uptake) can add unemployed people
without adding payable claims; this note leaves both the direction and amount of
any unemployment-compensation change unestimated.
SNAP, Medicaid and other means-tested programs respond only to the income
changes the model produces (pay, and the capital income that grows at `g_K`),
and a worker who loses a job in Windfall's Few Winners, and claims SNAP and
Medicaid, appears here as an earner whose pay moved with everyone else's. Job
losses could raise or lower those programs' costs: they push people who lose
work toward eligibility, but putting the same loss of labor income on fewer
people also leaves more pay with those who keep their jobs. This note does not
estimate the net effect, or even its sign.

**Health coverage counts in Revenue, not in net income.** Medicaid, CHIP and ACA
premium tax credits stay out of household net income
(`gov.simulation.include_health_benefits_in_net_income` is false) and out of SPM
resources, whose benefit list leaves them out, as in the study. Revenue above
counts their spending, as the website's income-shift sweep does; the study's
published revenue does not (the method table shows both). Each scenario prices
Medicaid enrollees at the baseline's cost per enrollee, as the sweep does, so
Medicaid spending moves with enrollment; without that, the model spreads each
state's fixed spending over whoever is enrolled and the Medicaid total cannot
change. Gini and deciles are given both with and without the value of coverage.
That value is policyengine-us's `healthcare_benefit_value`, so it also counts
coverage the spending figure leaves out: Colorado's OmniSalud, the Healthier
Oregon cost policyengine-us also books for people it prices in Medicaid or CHIP
or who don't take Medicaid up, and CHIP and Medicare Savings Program coverage
that no government funds for people whose immigration status rules them out. The
two need not move together.

**Windfall and the model measure pay and the top 1% differently.** Windfall's
typical-pay range is the change in the median real hourly wage from 2026 to 2030
(its footnote h). The model's figure is `g_L`, the proportional factor applied
to positive wages and positive ordinary self-employment income in 2030 against
the 2030 baseline, a path that already grows from 2026 (while self-employment
losses and SSTB income stay fixed). Neither the sign nor the size of one says what the
other would be without a baseline path for wages, which this note does not
build. Windfall's top 1% share is of pre-tax national income among adults (World
Inequality Database, 20.7% in 2024); the model's is of household market income
(11.95% in the 2030 baseline), and its change runs against the 2030 baseline
rather than from 2024. The table sets the figures side by side for reference,
not as a test of one against the other.

<!-- windfall:BEGIN jobs -->
| Scenario | Windfall unemployment, 2030 | Windfall median real hourly wage, change 2026–2030 | Model: positive wages and ordinary self-employment vs 2030 baseline (g_L) | People with positive wages or ordinary self-employment income, change (millions) | Unemployment compensation, $B | SNAP, $B | Health coverage value (outside net income), $B | Windfall top 1% share of pre-tax national income, 2030 | Model top 1% share of household market income, pp vs 2030 baseline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow Uptake | 4–5% (latest 4.1%) | +1% to +3% | −2.8% | 0.00 | 0 | +3 | +21 | 21–23% (latest 20.7%) | +0.13 |
| Few Winners | 8–10% (latest 4.1%) | −3% to +1% | −5.2% | 0.00 | 0 | +4 | +34 | 25–27% (latest 20.7%) | +0.81 |
| Open Competition | 5.5–7.5% (latest 4.1%) | +3% to +8% | +6.0% | 0.00 | 0 | −6 | −70 | 20–22% (latest 20.7%) | +0.27 |
<!-- windfall:END jobs -->

**What the study already leaves out.** The model has no corporate income tax, so
any corporate profit and corporate income tax channel lies outside this note's
scope (within the household simulation, scaling capital income includes items
such as pension and IRA distributions that can rise without higher corporate
profits). It holds behavior fixed: no labor-supply, avoidance or
realization response. The model routes all new capital income into the
individual tax base (the study's realization rate of 1.0), so the realized share
of capital income stays at its baseline level: `g_K` scales the capital income
the microdata records. The study says this assumption carries weight in its
revenue estimate, and Few Winners' capital growth gives it more. New capital
income goes to households in proportion to their existing positive capital
income. The SPM poverty line is anchored: it does not move with incomes or
spending inside the simulation. BLS sets a relative SPM threshold from the
qualifying expenditures (food, clothing, shelter, utilities, and telephone and
internet) of families with children, and higher pay can go into savings or
non-qualifying spending without moving those expenditures. Conditional on
qualifying expenditures moving in the same direction as household incomes, by
inference rather than a model result: where pay rises, as in Open Competition,
such a line could rise and poverty would be higher than reported here; in Slow
Uptake, where pay falls and capital income grows little, such a line could fall,
so poverty would rise by less than reported; in Few Winners, where pay falls
while capital income grows, the direction is unclear. `AI_SCENARIOS.md` discusses each of these.

**Some components stay at baseline.** The capital shock stops at the computed
capital income totals. It sets those totals, but some formulas read the
components beneath them, including the pension subtractions of Arizona, Idaho,
Michigan, Minnesota, Missouri, Nebraska and Oklahoma; nothing here sets those
components. Separately, these runs do not grow income from specified
service businesses (`sstb_self_employment_income`, which
`WINDFALL_LABOR_INCOME_VARS` leaves out). The study's own scenarios have grown it with
other labor income since December 2026. In these runs it stays at its baseline level everywhere it is
read, including income and self-employment tax, the EITC, SNAP, TANF, SSI,
school meals, housing assistance, child care subsidies, the SPM child care cap,
Social Security and market income.

**Windfall's figures are illustrative.** Its authors chose them to fit each
scenario's story rather than taking them from a model, so these runs show what
the study's machinery does with Windfall's numbers, not a forecast. Windfall also describes US public finances in words relative to 2026: in Slow
Uptake, slower hiring and wage growth weaken tax revenues; in Few Winners,
payroll-tax revenue growth stalls as total wages barely increase while spending
needs rise, and taxes on corporate profits, top earners and capital gains fill
much of the gap; in Open Competition, a broader tax base supports revenue but
benefit costs strain budgets. With employment held fixed, the model's household
sector compares against the 2030 current-law baseline (rather than 2026) this
way at the centres: revenue falls under Slow Uptake; under Few Winners, Social
Security and Medicare tax falls while transfers and health coverage spending
rise; under Open Competition, transfers and health coverage spending fall rather
than rise. The corporate side, and the benefit costs that Windfall's layoffs
would bring, lie outside this model.

## Every cell

<!-- windfall:BEGIN grid -->
| Scenario | GDP %/yr | Labor share | Revenue | Federal | State | Other taxes | Federal income tax | Social Security and Medicare | Transfers | Health coverage | Poverty, pp | Net Gini | Net Gini with health | Top 1% market share, pp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Slow Uptake | 1.5 | 50% | −410 | −351 | −53 | −6 | −163 | −112 | +17 | +76 | +1.04 | +0.0028 | +0.0001 | +0.20 |
| Slow Uptake | 1.5 | 51% | −298 | −255 | −39 | −4 | −128 | −81 | +12 | +44 | +0.78 | +0.0017 | 0.0000 | +0.13 |
| Slow Uptake | 1.5 | 52% | −200 | −171 | −27 | −3 | −93 | −51 | +8 | +26 | +0.49 | +0.0006 | −0.0005 | +0.06 |
| Slow Uptake | 2 | 50% | −224 | −192 | −27 | −4 | −69 | −80 | +12 | +42 | +0.74 | +0.0036 | +0.0020 | +0.21 |
| Slow Uptake | 2 | 51% | −122 | −105 | −14 | −3 | −34 | −49 | +7 | +21 | +0.42 | +0.0024 | +0.0015 | +0.13 |
| Slow Uptake | 2 | 52% | −26 | −23 | −2 | −1 | +3 | −18 | +2 | +7 | +0.13 | +0.0013 | +0.0011 | +0.06 |
| Slow Uptake | 2.5 | 50% | −46 | −42 | −2 | −3 | +26 | −48 | +6 | +19 | +0.37 | +0.0043 | +0.0036 | +0.21 |
| Slow Uptake | 2.5 | 51% | +53 | +43 | +11 | −1 | +63 | −16 | +1 | +3 | +0.11 | +0.0031 | +0.0031 | +0.14 |
| Slow Uptake | 2.5 | 52% | +150 | +127 | +23 | +1 | +100 | +16 | −3 | −11 | −0.27 | +0.0021 | +0.0026 | +0.07 |
| Few Winners | 4 | 42% | −370 | −323 | −36 | −11 | +21 | −220 | +32 | +122 | +2.13 | +0.0179 | +0.0137 | +1.04 |
| Few Winners | 4 | 44% | −161 | −144 | −9 | −8 | +94 | −151 | +21 | +88 | +1.29 | +0.0147 | +0.0119 | +0.80 |
| Few Winners | 4 | 46% | +68 | +52 | +20 | −4 | +170 | −83 | +10 | +32 | +0.67 | +0.0116 | +0.0109 | +0.58 |
| Few Winners | 5 | 42% | −32 | −36 | +12 | −8 | +213 | −160 | +21 | +89 | +1.40 | +0.0194 | +0.0168 | +1.05 |
| Few Winners | 5 | 44% | +203 | +165 | +42 | −5 | +290 | −89 | +10 | +34 | +0.73 | +0.0161 | +0.0155 | +0.81 |
| Few Winners | 5 | 46% | +425 | +355 | +71 | −1 | +370 | −19 | 0 | −6 | +0.10 | +0.0131 | +0.0139 | +0.59 |
| Few Winners | 6 | 42% | +334 | +275 | +65 | −5 | +413 | −99 | +11 | +37 | +0.85 | +0.0208 | +0.0203 | +1.06 |
| Few Winners | 6 | 44% | +564 | +471 | +95 | −1 | +495 | −26 | 0 | −5 | +0.15 | +0.0176 | +0.0185 | +0.82 |
| Few Winners | 6 | 46% | +788 | +664 | +121 | +3 | +579 | +46 | −10 | −39 | −0.58 | +0.0146 | +0.0169 | +0.60 |
| Open Competition | 4 | 48% | +280 | +233 | +48 | −1 | +247 | −15 | 0 | −4 | +0.08 | +0.0089 | +0.0094 | +0.39 |
| Open Competition | 4 | 49.5% | +435 | +367 | +66 | +2 | +306 | +35 | −7 | −26 | −0.47 | +0.0070 | +0.0084 | +0.26 |
| Open Competition | 4 | 51% | +598 | +505 | +88 | +5 | +366 | +85 | −14 | −56 | −0.83 | +0.0053 | +0.0078 | +0.15 |
| Open Competition | 5 | 48% | +639 | +540 | +96 | +3 | +452 | +51 | −10 | −37 | −0.60 | +0.0104 | +0.0124 | +0.40 |
| Open Competition | 5 | 49.5% | +809 | +684 | +120 | +6 | +515 | +103 | −17 | −70 | −1.02 | +0.0085 | +0.0118 | +0.27 |
| Open Competition | 5 | 51% | +971 | +821 | +142 | +9 | +578 | +154 | −23 | −94 | −1.29 | +0.0068 | +0.0110 | +0.16 |
| Open Competition | 6 | 48% | +1,018 | +861 | +151 | +7 | +665 | +118 | −20 | −80 | −1.14 | +0.0119 | +0.0158 | +0.40 |
| Open Competition | 6 | 49.5% | +1,185 | +1,002 | +173 | +10 | +732 | +171 | −27 | −104 | −1.38 | +0.0100 | +0.0148 | +0.28 |
| Open Competition | 6 | 51% | +1,352 | +1,144 | +196 | +13 | +799 | +224 | −33 | −127 | −1.74 | +0.0082 | +0.0139 | +0.17 |
<!-- windfall:END grid -->

## Checks

<!-- windfall:BEGIN checks -->
| Check | Value |
| --- | ---: |
| Slow vs the committed run, largest gap in the 8 checked fields | 0.0e+00 |
| Moderate vs the committed run, largest gap in the 8 checked fields | 0.0e+00 |
| Rapid vs the committed run, largest gap in the 8 checked fields | 0.0e+00 |
| Rapid without pension and IRA vs the committed run, largest gap in the 8 checked fields | 0.0e+00 |
| Baseline vs the committed run, largest gap in the 16 baseline summary measures | 0.0e+00 |
| Reruns vs the committed run, largest gap in the net Gini with health coverage (not checked: Medicaid priced per enrollee) | 2.0e-04 |
| Largest net-income identity residual, $B | 3.9e-05 |
| Largest federal + state + other taxes minus revenue, $B | 9.2e-06 |
| Largest gap between the states' own rows added up and State, $B | 2.3e-13 |
| Largest labor-growth miss | 3.1e-16 |
| Largest change in people with positive wages or ordinary self-employment income, any run | 0 |
| Largest change in unemployment compensation, any run, $B | 0.0e+00 |
| Stored labor inputs the sweep runs set | employment_income_before_lsr, self_employment_income_before_lsr |
| Runs | 45 |
<!-- windfall:END checks -->

## Reproducing

Run these commands from the repository root, in an environment with
policyengine.py 5.0.1, policyengine-us 1.764.6, policyengine-core 3.30.3 and
spm-calculator 0.3.1 (the committed run's runtime fingerprint) and Microcosm's
US 2024 build p in the Hugging Face cache. Each stage runs in its own process,
one simulation per process, 45 scenario stages after the baseline. Sampled
every 10 seconds, no stage's memory footprint passed about 17 GB, the
baseline's included. `HOUSEHOLDS` must be a path outside
the repository: the baseline stage writes record-level household arrays there,
and the runner refuses a path inside it.

```bash
set -euo pipefail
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
`analysis/outputs/windfall_scenarios.json` unless every row comes from one
code version and ran with the inputs and labor-shock method the current code
gives, the baseline and the first-pass reruns (Slow, Moderate, Rapid, and Rapid
without pension and IRA) reproduce the committed run's checked figures, and
every row's Federal, State and Other taxes add up to its Revenue.
`analysis/tests/test_windfall_report.py` fails if any table here, or a
direction or ratio the prose states, disagrees with that file, and
`analysis/tests/test_windfall_scenarios.py` tests the mapping and the merge's
refusals. Neither test needs PolicyEngine.
