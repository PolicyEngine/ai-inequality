# AI, the tax system, and the bottom of the distribution

*July 30, 2026 · Updated December 24, 2026 · Max Ghenis*

If AI speeds real GDP growth to 3.3% a year and raises labor and capital income
at the same rate, we estimate that governments' net revenue in 2030 would exceed
its level on the Congressional Budget Office's (CBO's) growth path, about 1.9% a
year, by $590B. If income also shifts toward capital, as economists expect under
rapid AI progress, the gain falls to $273B. On CBO's path, we estimate a poverty
rate of 12.1% by the Supplemental Poverty Measure (SPM). It falls 1.11
percentage points in the first case and 0.17 points in the second. The spread of
wages can matter more for poverty. The Budget Lab at Yale assumes how far AI
might widen or narrow that spread, and notes how little evidence bears on the
size. With those assumed changes and the shift toward capital, poverty rises
1.63 points if AI widens the spread and falls 1.60 points if AI narrows it.

CBO's path already includes a small effect from AI. Growth of 3.3% is the
fastest of the three scenarios we run, which we call Rapid. Net revenue counts
income and payroll taxes, less refundable credits and benefits. It leaves out
corporate, sales and property taxes, and health programs such as Medicaid. We
keep every worker employed and hold poverty thresholds at their baseline values,
so our poverty estimates leave out job losses and any rise in the poverty line.

We run the scenarios on Microcosm, PolicyEngine's household records, which
combine survey answers with amounts from tax records. We use the build of 28
July 2026 (the July build). On the build of 16 December 2026 (the December
build), the $273B rises to $308B. We run four cases in each of the three
scenarios, and the revenue and poverty changes in all twelve keep their
direction. The December build overstates rental income. When we cut its rental
income, net of losses, to the July build's level, about two-thirds of the
increase goes away. The July build holds almost no tax returns with income above
$10 million, and we haven't measured how that affects our estimates. The model
version we use also counts population growth twice, which later versions fix.
When we count it once, the $590B falls to $567B and the $273B to $260B, baseline
poverty rises from 12.1% to 12.8%, and the 1.60-point fall in poverty deepens to
1.86 points. We describe these and other errors under Limits.

The Budget Lab estimates how AI-driven growth would change federal revenue in
2030, in [How potential AI futures would play out in the current tax
system](https://budgetlab.yale.edu/research/how-potential-ai-futures-would-play-out-current-tax-system)
(Iselin and Nunn, 20 July 2026, updated 9 October 2026). Its Slow, Moderate and
Rapid scenarios come from a survey by [Karger et al.
(2026)](https://www.nber.org/papers/w35046), which asked economists and other
groups what output growth and what labor share of business output they would
expect if AI advanced slowly, moderately or rapidly. The scenarios use the
economists' median answers. We run the same scenarios through PolicyEngine's
open-source model of US taxes and benefits, which adds state taxes, benefit
programs and poverty.

Each scenario has four cases. In one, labor and capital income grow at the same
rate ("shares fixed"). In the other three, income shifts toward capital as the
economists forecast, and the spread of wages stays unchanged ("proportional"),
narrows ("compressive") or widens ("expansive").

To compare the two models, we count federal income and payroll tax over the same
twelve months. In Rapid with the shift toward capital, our totals exceed the
Budget Lab's by 88% when wages compress, 49% when the spread holds and 26% when
wages spread. The Budget Lab's payroll tax includes the Additional Medicare Tax,
which ours leaves out here. If we added it to ours, the gaps would be 84%, 49%
and 28%. The Budget Lab also estimates corporate tax, which our model leaves
out. When we add its $74B to both totals, the 88%, 49% and 26% narrow to 50%,
33% and 20%. When the spread holds, we estimate that nearly all of the gap comes
from income tax on added capital income.

**1. The shift toward capital takes back about half of Rapid growth's revenue
gain and most of its poverty reduction.** With the spread of wages unchanged,
46% of the revenue gain remains. Poverty falls 0.17 points instead of 1.11, or
15% as much. The 0.17 has a 95% sampling interval of 0.06 to 0.30 points, so
that 15% is approximate. Most of the lost revenue reflects slower growth in the
income that households report, which rises $889B with the shift and $1,552B
without it.

**2. In Rapid, poverty falls if AI narrows the wage distribution and rises if AI
widens it.** The Budget Lab finds no compelling evidence on which will happen,
so it models both. We estimate that net revenue rises $233B if the spread of
wages narrows and $315B if it widens. The second gain exceeds the first by 35%.
Poverty falls 1.60 points in the first case and rises 1.63 points in the second.

**3. If households realized none of AI's new capital income and the spread of
wages held, governments' net revenue would rise $27B in Rapid, not $273B.** Our
$273B estimate assumes that households realize the same share of new capital
income as they do of capital income today. When we lower that share to zero, the
estimate falls by about $245B. We don't expect a share that low, because owners
owe tax on pass-through profits whether or not the business pays them out, and
retirees generally owe tax on what they withdraw from pensions and traditional
retirement accounts. The $245B nearly matches the $267B between our Rapid and
Slow estimates, which differ in both growth and the shift toward capital.

This version replaces our earlier estimates. The Budget Lab corrected its inputs
on 9 October 2026, and we fixed three errors in our code. The revision note near
the end lists the estimates and conclusions that changed.

## Scenario results

Slow, Moderate and Rapid assume annual real GDP growth of 2.0%, 2.6% and 3.3%
through 2030 and labor shares of 55.0%, 54.0% and 52.0% in 2030, down from
55.5%. With Rapid's forecast shares, labor income ends 0.41% above the baseline
path and capital income 15.60% above it. We apply these rates to positive
amounts only. Labor income means wages, nonfarm self-employment income and
three-quarters of partnership and S-corporation profits. Capital income means
the other quarter, capital gains, taxable interest, dividends, rent, taxable
pensions and taxable IRA withdrawals. Losses, farm income, tax-exempt interest
and other retirement withdrawals stay at their baseline amounts.

The table shows changes in 2030, in $B. For the baseline, we project our 2024
microdata to 2030, mostly at growth rates from CBO. Each scenario then adds its
growth beyond CBO's real GDP path of 2.2% in 2026 and 1.8% a year after that.
Current law applies in the baseline and in every scenario. Revenue counts
household taxes and employer payroll taxes, less refundable credits and
benefits. The income tax column covers federal income tax. We show it and the
state column before refundable credits. The payroll column covers Social
Security, Medicare and self-employment taxes. Revenue also includes the
Additional Medicare Tax, unemployment taxes and state payroll taxes, and it
subtracts refundable credits and benefits, so the three tax columns don't add up
to it. In the baseline, we estimate SPM poverty of 12.13% and a Gini index of
0.4678 for household net income, the "net Gini" in the table. We round each
figure on its own, so a sum or difference in this memo can look off by one.

| Scenario | Revenue | Income tax | Payroll | State | Poverty | Δ pp | Net Gini |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Slow / shares fixed | +48 | +30 | +10 | +6 | 12.01% | −0.12 | 0.4680 |
| Slow / compressive | +3 | +2 | −1 | +1 | 12.01% | −0.12 | 0.4674 |
| Slow / proportional | +6 | +11 | −6 | +2 | 12.19% | +0.06 | 0.4685 |
| Slow / expansive | +9 | +19 | −10 | +3 | 12.34% | +0.21 | 0.4696 |
| Moderate / shares fixed | +294 | +182 | +62 | +36 | 11.47% | −0.66 | 0.4692 |
| Moderate / compressive | +142 | +71 | +41 | +17 | 11.12% | −1.01 | 0.4642 |
| Moderate / proportional | +162 | +122 | +14 | +23 | 11.89% | −0.24 | 0.4707 |
| Moderate / expansive | +184 | +175 | −14 | +30 | 12.79% | +0.66 | 0.4772 |
| Rapid / shares fixed | +590 | +367 | +124 | +73 | 11.02% | −1.11 | 0.4705 |
| Rapid / compressive | +233 | +119 | +61 | +29 | 10.53% | −1.60 | 0.4617 |
| Rapid / proportional | +273 | +221 | +7 | +42 | 11.96% | −0.17 | 0.4742 |
| Rapid / expansive | +315 | +328 | −50 | +55 | 13.76% | +1.63 | 0.4872 |

As wages spread, income tax revenue rises because more income falls in higher
brackets, and payroll tax revenue falls because more wages exceed the Social
Security cap ($214,200 in 2030). In the baseline, 5.7% of people with wages have
wages above the cap, and 15.8% of wages fall above it. Aggregate labor income
grows by the same 0.41% in all three Rapid cases that follow the forecast shift,
so the move in payroll tax from +$61B to −$50B comes from the spread of wages
alone.

## The cost of the shift toward capital

| Scenario | Shares fixed | As forecast | Share kept |
| --- | --- | --- | --- |
| Slow | +$48B | +$6B | 12% |
| Moderate | +$294B | +$162B | 55% |
| Rapid | +$590B | +$273B | 46% |

The shift costs revenue in Rapid mostly because household income grows less. The
forecasts start from a labor share of 55.5%, measured in the nonfarm business
sector. In our microdata, labor earns 76% of the income that the scenarios
change, about three times what capital earns, so faster growth in capital income
doesn't make up for slower growth in labor income. We estimate that households'
market income rises $889B with the forecast shift and $1,552B with shares fixed,
although GDP grows by the same amount in both. The two labor shares cover
different kinds of income. Business output includes profits kept by corporations
that pay corporate tax, for example, and households don't report those. Growth
in those profits adds nothing to our revenue estimate. The Budget Lab's income
tax estimates share this limit, because it too applies the forecast growth rates
to the income on tax returns.

Governments also collect less of each added dollar. Net revenue rises by 31% of
households' added market income with the shift and 38% with shares fixed, mainly
because households owe no payroll tax on capital income. Federal income tax
rises by 25% of that added income with the shift and 24% with shares fixed.

The Budget Lab reports that Rapid's revenue gain would be nearly twice as large
with factor shares fixed. Its total covers federal individual income tax,
payroll tax and corporate tax, as receipts for fiscal year 2030. We convert its
estimates to the full year, as the comparison below explains. The table shows
what share of the gain remains after the shift, with the spread of wages
unchanged. Less of it remains in the Budget Lab's estimates in every scenario.

| Share of the shares-fixed gain that remains | PolicyEngine | Budget Lab |
| --- | --- | --- |
| Slow | 30% | 17% |
| Moderate | 64% | 58% |
| Rapid | 57% | 50% |

On the Budget Lab's accounting over the full year, the gain shrinks most in Slow
when income shifts toward capital and the spread of wages also narrows. It falls
short of the gain with shares and the spread unchanged by 78% in our estimates
and 95% in the Budget Lab's. The Budget Lab's report gives 82%, based on
fiscal-year receipts. From the same receipts in its workbook, we calculate 84%
against the case with shares and the spread unchanged, and 82% against a
shares-fixed case in which the spread narrows too.

On our own measure of net revenue, 46% of the Rapid gain remains, against 57% in
the table. Our measure leaves out corporate tax, which grows with capital income
and so offsets part of what the shift costs. It adds state taxes and benefits,
which barely change that share.

We also compare average tax rates in Rapid: the federal tax that each model adds
over the full year, corporate tax included, as a share of the income it adds. We
estimate 30% when wages compress, 34% when the spread holds and 39% when wages
spread. The Budget Lab's results give 23%, 30% and 38%. Its report gives a range
of 21% to 32%, because it counts fiscal-year receipts.

## Two choices about the tax base

**Realization.** The Budget Lab assumes that AI doesn't change the share of
capital income that households realize, and names that as a limitation.
Unrealized gains, profits retained by corporations that pay corporate tax, and
growth inside retirement accounts don't appear on individual tax returns. In the
table below, we use Rapid with today's spread of wages and scale the increase in
the capital income that households report. At 100%, households realize capital
income at today's rate. At 0%, the capital income they report doesn't grow.

| Realization, as a percentage of today's rate | Revenue |
| --- | --- |
| 0% | +$27B |
| 25% | +$88B |
| 50% | +$149B |
| 75% | +$210B |
| 100% (the Budget Lab's assumption) | +$273B |

Revenue rises almost in a straight line with the realized share. Corporations
pay their tax before households realize anything, so the Budget Lab's corporate
estimate would add about $74B at any realized share and bring the total at 0% to
about $102B. Poverty stays between 11.96% and 12.03% at every share, so the
added capital income does little to reduce it.

**Retirement income.** The Budget Lab counts retirement accounts as capital, and
we follow it by including taxable pensions and IRA withdrawals, which face
ordinary income tax rates. With the spread of wages unchanged, every estimate
falls when we leave them out:

| Scenario | Counting retirement income as capital | Leaving it out | Difference |
| --- | --- | --- | --- |
| Slow | +$6B | −$5B | −$10B |
| Moderate | +$162B | +$120B | −$43B |
| Rapid | +$273B | +$178B | −$95B |

## Whose earnings rise

In the compressive and expansive cases, we raise each worker's earnings to the
power λ and rescale the results to the scenario's total. We count a worker's
wages and nonfarm self-employment income as earnings, positive amounts only. The
Budget Lab uses the same λ on each tax unit's combined labor income, so both
spouses' wages change by the same percentage in its runs. In our runs, the labor
part of partnership and S-corporation profits grows at the same rate for
everyone. The Budget Lab includes it in the labor income whose spread it
changes. In the compressive case, λ is one minus the scenario's added GDP growth
through 2030, and in the expansive case it is one plus that growth, which is
7.2% in Rapid. A λ below one raises low earnings and lowers high ones, and a λ
above one does the reverse. At one level, the crossover, a worker's earnings
don't change. The Budget Lab chose the size of λ as a stylized assumption and
notes how little evidence bears on it, so AI could move wages by more or less
than these two cases do.

| Rapid variant | λ | Crossover | Earnings below it, in our runs |
| --- | --- | --- | --- |
| Compressive | 0.928 | $146,169 | rise |
| Expansive | 1.072 | $142,660 | fall |

## Benefits and refundable credits

Between the compressive and expansive Rapid cases, gross tax collections rise by
$131B. Benefits and refundable credits also rise, by $49B, and absorb 37% of
that difference.

Benefit programs, which the Budget Lab doesn't model, account for $33B of the
$49B. Governments spend $18B less on them when wages compress, because low
earners earn more, and $15B more when wages spread, because low earners earn
less. SNAP accounts for $22B of that range (−$12B to +$10B) and SSI for $3B. In
Moderate, benefit spending ranges from −$10B to +$7B. Refundable credits, which
the Budget Lab models at the federal level, account for the other $16B.

## States

We estimate that states collect $42B more in Rapid when the spread of wages
holds, counting income and use taxes and Washington's tax on capital gains. We
count no sales, property, corporate or severance taxes, so we leave out any
change in what states collect through them. Our net revenue also counts state
payroll taxes, which this state total leaves out. The states' gain nearly
doubles from $29B when wages compress to $55B when wages spread. California, New
York and New Jersey account for 95% of the difference. Two things could explain
it: those states tax higher incomes at higher rates, and a wider spread of wages
changes how much people earn in each state. We haven't measured how much of the
difference comes from each explanation.

Five states collect 55% of the net state gain when the spread holds: California
($11.6B), New York ($6.4B), New Jersey ($2.0B), Massachusetts ($1.5B) and
Maryland ($1.4B). New York's figure includes New York City's income tax, and
Maryland's includes its counties' income taxes. Eight states levy no personal
income tax in 2030. In the taxes this state total counts, we estimate no change
for Alaska, Florida, Nevada, New Hampshire, South Dakota, Tennessee, Texas and
Wyoming.

Washington has no broad income tax. The model applies its tax on capital gains
and its 9.9% tax on income above about $1 million per individual or couple,
which is due to start in 2028 and which opponents have [challenged in
court](https://www.opb.org/article/2026/04/09/washington-new-income-tax-court/).
We estimate that Washington collects $1.1B more from the two.

## Comparison with the Budget Lab's estimates

The Budget Lab publishes its code and results
([AI-Fiscal](https://github.com/Budget-Lab-Yale/AI-Fiscal)), so we can compare
each case on its accounting: federal individual income tax net of refundable
credits, plus payroll tax, plus its estimate of corporate tax.

The Budget Lab reports receipts for fiscal year 2030, which ends on 30
September, and we estimate taxes on all of 2030. [Its tax
model](https://github.com/Budget-Lab-Yale/Tax-Simulator/blob/3108703/src/data/post_processing/revenue.R#L83-L95)
takes a quarter of the fiscal year's payroll tax and withheld income tax from
2029. The Budget Lab's runs change incomes only in 2030, so its receipts count
three-quarters of the change in those taxes. We convert its estimates to the
full year. We divide its payroll tax change by 0.75, and we take its full-year
change in income tax from the pre-tax and after-tax incomes in its results
workbook. Those incomes leave out dependents who file their own returns, and the
model version we use doesn't tax them separately either.

Its corporate estimate needs no conversion, because it applies a full year's
growth in capital income to the $477.3B of corporate tax that CBO projects for
2030. That gives $74B in the three Rapid cases with the shift toward capital and
$34B in Rapid with shares fixed. We add the same amounts to our own totals.

| Rapid, full year 2030 | Fed income tax (net) | Payroll | Corporate tax (Budget Lab) | Total |
| --- | --- | --- | --- | --- |
| Compressive, PolicyEngine | +$127B | +$61B | +$74B | **+$262B** |
| Compressive, Budget Lab | +$29B | +$71B | +$74B | **+$174B** |
| Proportional, PolicyEngine | +$222B | +$7B | +$74B | **+$303B** |
| Proportional, Budget Lab | +$147B | +$6B | +$74B | **+$228B** |
| Expansive, PolicyEngine | +$322B | −$50B | +$74B | **+$347B** |
| Expansive, Budget Lab | +$279B | −$64B | +$74B | **+$290B** |

Rows may not add because of rounding. Our total exceeds the Budget Lab's by 50%
when wages compress, 33% when the spread holds and 20% when wages spread.
Without the corporate estimate that both totals share, the gaps are 88%, 49% and
26%. With shares fixed, our total, corporate estimate included, is $532B against
the Budget Lab's $459B, 16% more. The Budget Lab's own report gives $161B, $201B
and $246B for the three cases with the shift, as fiscal-year receipts. On the
December build of our microdata, described under Limits, the gaps in those three
cases are wider: 121%, 69% and 40% without the corporate estimate, and 69%, 46%
and 30% with it. Once we cut that build's rental income, net of losses, to
July's level, they are 101%, 56% and 31% without it and 58%, 37% and 23% with
it.

**Payroll tax.** Payroll tax falls as the spread of wages widens, and it falls
by less in our estimates than in the Budget Lab's. We haven't established why.
The Budget Lab's payroll figures include the Additional Medicare Tax. Our
payroll figures and totals in this section leave it out, though our net revenue
estimates, such as the $273B for Rapid, include it. We measured it separately,
for the Rapid cases only. With it, our payroll figures would be +$57B with
compressed wages and −$45B with wider wages, slightly further from the Budget
Lab's. Our totals, corporate estimate included, would then exceed the Budget
Lab's by 48%, 33% and 21%, instead of 50%, 33% and 20%. With shares fixed, where
labor income grows faster, our $124B exceeds the Budget Lab's $113B by 10%, or
by 14% with that tax added.

**Income tax.** Our estimates exceed the Budget Lab's by $99B when wages
compress, $75B when the spread holds and $43B when wages spread. The gap narrows
because the Budget Lab's estimate rises by more as wages spread: by $251B from
compressed to wider wages, against $195B in ours. The two models also widen and
narrow wages differently. The Budget Lab changes each tax unit's labor income,
including the labor part of partnership and S-corporation profits. We change each
person's wages and self-employment income, and we grow that part of profits at
one rate for everyone. We haven't measured how much these differences matter.

When the spread holds, we estimate that tax on added capital income makes up
nearly all of the gap in our totals. The Budget Lab splits its results between
labor and capital only for fiscal-year receipts. We estimated the full-year
split from the eight distinct cases with proportional wages in its two releases,
which combine different growth rates for labor and capital income. By that
split, the Budget Lab's model puts $133B of tax on $703B of added capital income,
or 19%. We estimate $206B of tax on $822B, or 25%.

We start from more capital income, and we estimate more tax on each added dollar
of it. Our baseline holds $5.27T of capital income before losses, 17% more than
the Budget Lab's $4.51T, which nets out some losses. Part of that difference
comes from an error in our baseline, which counts population growth twice, as we
describe under Limits. Without it, our base falls to $5.09T, 13% more than the
Budget Lab's, and our Rapid totals exceed its totals by 79%, 43% and 22% without
the corporate estimate, instead of 88%, 49% and 26%. With that estimate they
exceed its totals by 45%, 29% and 16%, instead of 50%, 33% and 20%.

Differences in method could explain the higher tax on each dollar. We give added
capital income to people in proportion to the capital income they already
report, and the Budget Lab gives most of it out by wealth. The Budget Lab also
splits pass-through income between labor and capital in more detail. We haven't
measured how much each difference explains.

## Limits

### Our microdata

We reran the scenarios, with the same model, on the December build and on edited
copies of both builds. We ran all twelve cases on the December build and on the
copy with SEP withdrawals cut, and five cases on each of the others. In every
run, each revenue and poverty change kept its direction, though some moved in
size. Both builds contain errors that we are working to correct, so no row below
gives a corrected estimate.

| Rapid / proportional | Revenue | Poverty, points | Baseline poverty |
| --- | --- | --- | --- |
| This memo: 28 July 2026 build | +$273B | −0.17 | 12.1% |
| July build, simplified employee pension (SEP) withdrawals cut | +$272B | −0.18 | 12.6% |
| July build, some of dependents' income and deductions moved to the head of the tax unit | +$274B | −0.18 | 12.1% |
| 16 December 2026 build | +$308B | −0.17 | 12.2% |
| December build, net rental income cut to July's level | +$284B | −0.16 | 12.0% |

- **The December build.** On this build, our revenue estimates with the forecast
  shift rise by 12% to 15% in Rapid and by 10% to 11% in Moderate. In Slow they
  rise by $3B to $4B from a small base, so the estimate with the spread of wages
  unchanged goes from $6B to $10B. Poverty changes across the twelve cases move
  by less than 0.2 points. On the Budget Lab's accounting, our total for Rapid
  with wider wages goes from $347B to $376B, or to $356B with net rental income
  cut to July's level.
- **Rental income.** The December build holds nearly three times as much rental
  and royalty income, net of losses, as the IRS total it should match
  ([PolicyEngine/microcosm#2254](https://github.com/PolicyEngine/microcosm/issues/2254)).
  The July build matches that total ([notes on the
  method](https://github.com/PolicyEngine/ai-inequality/blob/main/analysis/AI_SCENARIOS.md)).
  When we cut December's net rental income to July's level, about two-thirds of
  the $35B gap between the builds in the table closes, and so does more than
  half of the gap in each of the five cases we reran. We scaled gains and losses
  by the same factor. That leaves $139B of rental gains in 2024, against $151B
  in the July build. Our scenarios raise gains and leave losses unchanged, so
  the test may overstate how much of the gap comes from rental income.
- **Long-term capital gains.** The December build also holds more long-term
  capital gains in 2024, $1,340B against $1,087B in July's. When we cut those to
  July's level as well as net rental income, the $308B falls to $270B, just
  below July's $273B. The builds also differ in top incomes, retirement
  withdrawals and survey weights, and those differences could offset one
  another. In both builds, net capital gains come within 5% of CBO's 2024
  figure, but we haven't checked how either build splits them between long-term
  and short-term.
- **Top incomes.** The July build holds almost no tax returns with adjusted
  gross income above $10 million. The IRS counted about 30,400 for 2023, with
  $908B of income. The build also holds too many returns between $200,000 and $2
  million. Even so, its total adjusted gross income comes within 0.3% of its target
  ([PolicyEngine/microcosm#958](https://github.com/PolicyEngine/microcosm/issues/958)).
  The December build includes returns above $10 million, but we haven't measured
  how their absence affects the July estimates.
- **Retirement withdrawals.** The July build overstates withdrawals from
  simplified employee pensions (SEPs). It holds $322B of them in 2024. Together
  with IRA withdrawals, they come to 1.84 times the IRS total for 2023, which
  covers both
  ([PolicyEngine/microcosm#2134](https://github.com/PolicyEngine/microcosm/issues/2134)).
  No scenario raises SEP withdrawals. As a test, we cut them to $2.4B, the
  amount in a build of 27 November, and reran every scenario. We haven't checked
  that amount against an outside source. Net revenue estimates moved by less
  than $1.2B and poverty changes by up to 0.12 points. Baseline poverty rises to
  12.6% in that test, because the cut removes income and leaves the survey
  weights unchanged. The December build holds $2.6B of these withdrawals. The
  scenarios do raise IRA withdrawals. The July build holds $485B of taxable IRA
  withdrawals in 2024, 11% more than the IRS total for taxable withdrawals from
  IRAs and SEPs together in 2023, and we haven't measured how that affects our
  estimates.
- **Dependents' income.** In both builds, the step that adds amounts from tax
  records can give them to a dependent, because it splits each tax unit's total
  among its members without checking who files
  ([PolicyEngine/microcosm#2105](https://github.com/PolicyEngine/microcosm/issues/2105)).
  The amounts include pensions, retirement withdrawals and self-employment
  income. We can't yet say how much is misplaced. We tried five approximate
  fixes to the July build on five of the twelve cases. In the one that the table
  shows, each dependent keeps no more than they reported in the survey, and the
  rest moves to the head of the tax unit. We moved most deductions too, and left
  wages alone. Net revenue estimates moved by less than $2B and poverty changes
  by less than 0.02 points.
- **Self-employment income.** Both builds hold [at least 75%
  more](https://github.com/PolicyEngine/us-model-version-drift/actions/runs/51008880881)
  self-employment income, net of losses, than the IRS reports.
  [PolicyEngine/microcosm#1228](https://github.com/PolicyEngine/microcosm/issues/1228)
  and [#1388](https://github.com/PolicyEngine/microcosm/issues/1388) describe
  faults in how we match it to IRS totals. Our scenarios change self-employment
  income along with other labor income, and we haven't measured how the excess
  affects our estimates.
- **Capital losses.** The July build holds no capital losses. In 2023 the IRS
  counted $29.4B of deductible net capital losses on 13.8 million returns.
  A return can deduct at most $3,000 of net losses a year, and we haven't
  measured how leaving them out affects our estimates.
- **Baseline growth.** The model version we use counts population growth twice.
  It grows each person's income at the rate CBO projects for the national total,
  which already includes population growth, and it also grows the number of
  people. Total income in the 2030 baseline therefore exceeds the level that
  CBO's growth rates would give by 3.5%. Later versions [count population growth
  once](https://github.com/PolicyEngine/policyengine-us/pull/9526), after a fix
  on 18 September 2026. When we counted it once here, every revenue and poverty
  change in our 12 cases kept its direction, and baseline poverty rose from
  12.1% to 12.8%. Rapid with the spread of wages unchanged raised $260B, against
  $273B in this memo, and cut poverty by 0.16 points, against 0.17. Other Rapid
  cases moved more. With shares fixed, revenue rose $567B, against $590B. With
  compressed wages, poverty fell 1.86 points, against 1.60.
- **Sampling.** The 0.17-point fall in poverty in Rapid has a 95% interval of
  0.06 to 0.30 points. Our microdata pair survey households with copies that
  carry amounts from tax records, so we resampled each household and its copies
  as one group. The estimate rests on few of them: people cross the poverty line
  in only 127 of the 47,277 groups. The interval covers sampling and leaves out
  errors in the data and the model. We haven't estimated one for revenue.
- **States.** State estimates can move by a larger share than national ones. For
  example, moving from our 22 July build to the 28 July build, with a software
  update, raised New York's gain in Rapid from $3.8B to $5.8B. Both runs held
  the spread of wages unchanged and used the Budget Lab's inputs before its
  correction.

### What we leave out

- Neither our runs nor the Budget Lab's include changes in work, saving, tax
  avoidance or enforcement.
- We change what workers earn and keep every worker employed, so our poverty
  estimates leave out job losses.
- We allocate new capital income only to people who already report some. The
  Budget Lab's method also reaches people who hold stocks or bonds and report no
  income from them.
- We hold SPM thresholds at their baseline values. If thresholds rose with
  incomes, poverty would fall by less or rise by more than we show.
- We measure the Gini index across households without adjusting for household
  size, so its levels don't compare with published series that make that
  adjustment.
- Our revenue totals leave out corporate tax, which PolicyEngine doesn't model,
  and sales, property and severance taxes.
- Benefits exclude Medicaid, CHIP, Affordable Care Act subsidies, Head Start and
  Early Head Start.

## Revision, 22 December 2026

On 9 October 2026 the Budget Lab corrected its inputs ([AI-Fiscal
v1.0.1](https://github.com/Budget-Lab-Yale/AI-Fiscal/releases/tag/v1.0.1)). It
had taken GDP growth from the economists in the survey but the labor share from
all respondents, and it now takes both from the economists. It had also rounded
CBO's ratio of corporate tax to GDP, and the exact ratio lowers 2030 corporate
tax from $486.1B to $477.3B. The 2030 labor share rises from 53.8% to 54.0% in
Moderate and from 51.3% to 52.0% in Rapid. We reran every scenario on the
corrected inputs. We kept the same model version and microdata, and we fixed
three errors in our scenario code, which we list below the table. The table sets
our new estimates beside those in the memo's [earlier
version](https://github.com/PolicyEngine/ai-inequality/commits/main/ai-scenarios-memo.md).
Rows that name no wage case keep the spread of wages unchanged.

| Estimate | Earlier version | Now |
| --- | --- | --- |
| Rapid / proportional: revenue | +$211B | +$273B |
| Rapid / proportional: poverty, points | +0.11 | −0.17 |
| Rapid: aggregate labor income | −0.94% | +0.41% |
| Rapid / proportional: revenue as a percentage of the shares-fixed case | 37% | 46% |
| Rapid / compressive: revenue | +$173B | +$233B |
| Rapid / expansive: revenue | +$252B | +$315B |
| Rapid / compressive: poverty, points | −1.54 | −1.60 |
| Rapid / expansive: poverty, points | +1.72 | +1.63 |
| Rapid, no new capital income realized: revenue | −$60B | +$27B |
| Rapid, excluding retirement income: revenue | +$106B | +$178B |
| Moderate / proportional: revenue | +$144B | +$162B |
| Rapid / expansive, Budget Lab accounting: our total | +$301B | +$347B |
| Rapid / expansive, Budget Lab accounting: the Budget Lab's total | +$216B (fiscal-year receipts) | +$290B (full year) |

In Rapid, the revenue gain with wider wages now exceeds the gain with compressed
wages by 35%, down from 46%.

Four conclusions changed, all with the spread of wages unchanged:

- The shift toward capital now leaves a small poverty reduction in Rapid. We had
  reported a small increase.
- Rapid raises revenue even if households realize none of the new capital
  income. We had reported a loss if they realized less than 22.5% of today's
  share.
- The choice between Slow and Rapid now moves revenue more than the choice
  between full and zero realization. We had reported the reverse.
- When we leave taxable pensions and IRA withdrawals out of capital income, the
  Rapid estimate falls by 35%. We had reported half.

These are the three errors we fixed in our scenario code. We had calculated a
few benefits, such as TANF, from workers' earnings before the scenario changed
them. We had held self-employment income from specified service businesses, such
as law and medical practices, at its baseline level, and we now change it with
other labor income. We had counted Massachusetts's cash assistance twice, once
as TANF and once as a state benefit. On the Budget Lab's inputs before its
correction, the three fixes together move revenue estimates by up to $14B with
shares fixed and up to $2.6B in the other cases, and poverty changes by up to
0.10 points.

We also correct three errors in how we described the results:

- We had compared our full-year estimates with the Budget Lab's fiscal-year
  receipts. We put our total for Rapid with wider wages, corporate estimate
  included, 40% above theirs. On the same inputs, a full-year comparison gives
  23%, and on the corrected inputs it gives 20%. Because of the same mismatch,
  we said that the two models nearly matched on payroll tax, agreed on what the
  shift toward capital costs, and differed on income tax by a nearly constant
  amount. Full-year figures support none of those findings.
- We had compared average tax rates on different definitions of revenue.
- We had credited all of Washington State's added revenue to its capital gains
  tax.

On 26 September 2026 we took Head Start and Early Head Start out of household
net income, because the model had counted everyone eligible for Early Head Start
as enrolled and so added $124B to 2030 baseline income. That correction moved
six of the twelve revenue estimates by $2B to $8B and no poverty estimate.

## Reproducibility

We ran these scenarios on 22 December 2026 (UTC) with policyengine-us
[1.764.6](https://github.com/PolicyEngine/policyengine-us/commit/92e6052d3e057c4e03b955d01a7ee4e3c2fb3131),
policyengine 5.0.1 and Microcosm's US 2024 build p (commit `cae8640`, 28 July
2026). The code and the microdata are public, so anyone can rerun the scenarios
or score a reform against them. PyPI no longer lists this version of
policyengine-us, so a rerun needs the code at the linked commit.

Our [interactive
version](https://policyengine.org/us/ai-inequality/income-shift) shows these
scenarios beside an experiment that moves 0% to 100% of labor income into
capital income. That experiment leaves out self-employment income from specified
service businesses. The repository holds [the code and
results](https://github.com/PolicyEngine/ai-inequality) and [notes on the
method](https://github.com/PolicyEngine/ai-inequality/blob/main/analysis/AI_SCENARIOS.md).
