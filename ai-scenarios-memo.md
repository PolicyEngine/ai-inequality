# AI, the tax system, and the bottom of the distribution

*Draft — HELD, not sent.*

*PolicyEngine · prepared with the AV Tax Policy Roundtable of 30 July 2026 in mind*

If AI speeds real GDP growth to 3.3% a year, the fastest of the three scenarios we
run, and shifts income toward capital as economists forecast, we estimate that
governments would collect $272B more in 2030 than on the Congressional Budget
Office's (CBO) growth path of about 1.9% a year. That total counts household and
payroll taxes net of benefits and refundable credits, and leaves out corporate
tax. Poverty would fall 0.17 percentage points. If AI also widens the spread of
wages, poverty would instead rise 1.55 points, and if AI narrows it, poverty would
fall 1.58 points.

On a later version of our microdata, every scenario's revenue and poverty change
keeps its direction, and the $272B rises to $307B. The later version overstates
rental income. When we cut it to the level in the version we use, we remove about
two-thirds of that increase. Both versions contain other errors, which we list
under Limits.

The Budget Lab at Yale estimates how AI-driven growth would change federal
revenue in 2030, in [How potential AI futures would play out in the current tax
system](https://budgetlab.yale.edu/research/how-potential-ai-futures-would-play-out-current-tax-system)
(Iselin and Nunn, 20 July 2026, updated 9 October 2026). Its Slow, Moderate and
Rapid scenarios come from economists' forecasts in [Karger et al.
(2026)](https://www.nber.org/papers/w35046). We run the same scenarios through
PolicyEngine, which adds state taxes, benefit programs and the Supplemental
Poverty Measure (SPM).

Each scenario has four cases. One raises labor and capital income equally
("shares fixed"). The other three shift income toward capital as the economists
forecast, and leave the spread of wages unchanged ("proportional"), narrow it
("compressive") or widen it ("expansive").

**1. The shift toward capital takes back about half of Rapid growth's revenue
gain and most of its poverty reduction.** If Rapid growth raised labor and
capital income equally, we estimate that governments would collect $577B more in
2030, net of benefits and refundable credits, and poverty would fall 1.09
percentage points. With the shift the economists forecast, and no change in the
spread of wages, we estimate that governments collect $272B more and poverty
falls 0.17 points. That keeps 47% of the revenue gain and 16% of the poverty
reduction.

**2. In Rapid, poverty falls if AI narrows the wage distribution and rises if AI
widens it.** The Budget Lab finds no compelling evidence on which will happen,
so it models both. We estimate that revenue rises $235B if wages compress and
$311B if they spread, a 33% difference. Poverty falls 1.58 points in the first
case and rises 1.55 points in the second.

**3. If households realized none of AI's new capital income and the spread of
wages held, governments would collect $26B more in Rapid, not $272B.** Our $272B
estimate assumes that households realize new capital income at today's rate.
Lowering that rate to zero cuts the estimate by about $245B. By comparison,
$265B separates the Slow and Rapid estimates, which differ in both growth and
the shift toward capital.

## Revision, 22 December 2026

On 9 October 2026 the Budget Lab corrected its inputs ([AI-Fiscal
v1.0.1](https://github.com/Budget-Lab-Yale/AI-Fiscal/releases/tag/v1.0.1)). It
had taken GDP growth from the economists in the survey but the labor share from
all respondents, and it now takes both from the economists. The 2030 labor share
rises from 53.8% to 54.0% in Moderate and from 51.3% to 52.0% in Rapid. We reran
every scenario on the corrected inputs, with the same model and microdata, and
the table sets our new estimates beside those in the memo's [earlier
version](https://github.com/PolicyEngine/ai-inequality/commits/main/ai-scenarios-memo.md).
Rows that name no wage case keep the spread of wages unchanged.

| Estimate | Earlier version | Now |
| --- | --- | --- |
| Rapid / proportional: revenue | +$211B | +$272B |
| Rapid / proportional: poverty, points | +0.11 | −0.17 |
| Rapid: aggregate labor income | −0.94% | +0.41% |
| Rapid: share of shares-fixed revenue kept | 37% | 47% |
| Rapid / compressive: revenue | +$173B | +$235B |
| Rapid / expansive: revenue | +$252B | +$311B |
| Rapid / compressive: poverty, points | −1.54 | −1.58 |
| Rapid / expansive: poverty, points | +1.72 | +1.55 |
| Rapid, no new capital income realized: revenue | −$60B | +$26B |
| Rapid, excluding retirement income: revenue | +$106B | +$177B |
| Moderate / proportional: revenue | +$144B | +$161B |
| Rapid / expansive, Budget Lab accounting: ours | +$301B | +$344B |
| Rapid / expansive, Budget Lab accounting: theirs | +$216B | +$246B |

In Rapid, the revenue gain with wider wages now exceeds the gain with compressed
wages by 33%, down from 46%.

Four conclusions changed, all for Rapid with the spread of wages unchanged:

- The shift toward capital now leaves a small poverty reduction in Rapid. We had
  reported a small increase.
- Rapid raises revenue at every realized share. We had reported a loss below a
  22.5% share.
- The realized share no longer moves revenue more than the choice between Slow
  and Rapid.
- Excluding retirement income cuts the Rapid estimate by 35%. We had reported
  half.

Slow and the shares-fixed counterfactuals move by less than $0.1B on the new
inputs. We also now pass wage changes to a few benefit rules, such as TANF's
earned-income test, that had read unchanged earnings. On the July inputs, that
fix alone moves revenue by up to $2.1B and poverty changes by up to 0.05 points.
We also correct two statements that didn't depend on the inputs: we had compared
average tax rates on different definitions of revenue, and we had credited all
of Washington State's added revenue to its capital gains tax.

On 26 September 2026 we took Head Start and Early Head Start out of household
net income, because the model had counted everyone eligible for Early Head Start
as enrolled and so added $124B to 2030 baseline income. That correction moved
six of the twelve revenue estimates by $2B to $8B and no poverty estimate.

## Scenario results

Slow, Moderate and Rapid assume annual real GDP growth of 2.0%, 2.6% and 3.3%
through 2030 and labor shares of 55.0%, 54.0% and 52.0% in 2030, down from
55.5%. With Rapid's forecast shares, labor income ends 0.41% above the baseline
path and capital income 15.60% above it.

The table shows changes in 2030, in $B, from a baseline that grows our 2024
microdata to 2030 with CBO's projections of each type of income. Each scenario adds
the growth it forecasts beyond CBO's real GDP path of 2.2% in 2026 and 1.8% a year
after that. Current law applies in the baseline and in every scenario. Revenue counts
household taxes and employer payroll taxes, less refundable credits and
benefits. The income tax column covers federal tax, and it and the state column
come before refundable credits. In the baseline, we estimate SPM poverty of
12.13% and a net Gini of 0.4678.

| Scenario | Revenue | Income tax | Payroll | State | Poverty | Δ pp | Net Gini |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Slow / shares fixed | +47 | +29 | +10 | +6 | 12.01% | −0.12 | 0.4680 |
| Slow / compressive | +3 | +3 | −1 | +1 | 12.01% | −0.12 | 0.4675 |
| Slow / proportional | +6 | +11 | −5 | +2 | 12.17% | +0.04 | 0.4685 |
| Slow / expansive | +10 | +19 | −10 | +3 | 12.33% | +0.20 | 0.4695 |
| Moderate / shares fixed | +287 | +178 | +61 | +35 | 11.48% | −0.65 | 0.4691 |
| Moderate / compressive | +142 | +72 | +39 | +17 | 11.13% | −1.00 | 0.4644 |
| Moderate / proportional | +161 | +121 | +13 | +22 | 11.89% | −0.24 | 0.4706 |
| Moderate / expansive | +180 | +172 | −13 | +29 | 12.76% | +0.63 | 0.4769 |
| Rapid / shares fixed | +577 | +358 | +121 | +71 | 11.04% | −1.09 | 0.4703 |
| Rapid / compressive | +235 | +124 | +58 | +30 | 10.55% | −1.58 | 0.4621 |
| Rapid / proportional | +272 | +220 | +7 | +42 | 11.96% | −0.17 | 0.4742 |
| Rapid / expansive | +311 | +322 | −47 | +54 | 13.68% | +1.55 | 0.4866 |

As wages spread, income tax revenue rises because more income falls in higher
brackets, and payroll tax revenue falls because more wages exceed the Social
Security cap ($214,200 in 2030). In the baseline, 5.7% of workers earn more than
the cap, and 15.8% of wages fall above it. Aggregate labor income grows by the
same 0.41% in Rapid whichever way the spread moves, yet payroll receipts rise
$58B when wages compress, rise $7B when the spread holds and fall $47B when
wages spread.

## The cost of the shift toward capital

| Scenario | Shares fixed | As forecast | Share kept |
| --- | --- | --- | --- |
| Slow | +$47B | +$6B | 14% |
| Moderate | +$287B | +$161B | 56% |
| Rapid | +$577B | +$272B | 47% |

Most of Rapid's loss arises because household income grows less. The scenarios
set growth rates for a national economy in which labor earns 55.5% of income. In
our microdata labor earns 75%, three times what capital does, so faster growth
in capital income doesn't make up for slower growth in labor income. We estimate
that households' market income rises $887B with the forecast shift and $1,519B
with shares fixed, although GDP grows by the same amount in both. Surveys and tax
returns miss unrealized gains, retained earnings and imputed returns, so part of
the forecast growth in capital income never enters our model and adds nothing to
our revenue estimate.

Governments also collect less of each added dollar, 31% against 38%, mainly
because added capital income pays no payroll tax. Federal income tax takes slightly
more of each added dollar with the shift, 25% against 24%.

The Budget Lab reports that Rapid's revenue gain would be nearly twice as large
with factor shares fixed. Its total covers federal individual income tax,
payroll tax and corporate tax. On that basis, holding shares fixed multiplies
the gain by 3.16 in Slow, 1.53 in Moderate and 1.72 in Rapid in our estimates,
against 3.68, 1.58 and 1.79 in theirs. In Slow with compressed wages, where the
shift takes the largest share of the gain, the gain falls 76% below the
shares-fixed case in our estimates and 84% in theirs. (Their report prints 82%,
measured against a shares-fixed case that also compresses wages.)

Our own total includes state taxes and benefits, which barely change the ratio.
It leaves out corporate tax, which PolicyEngine doesn't model and which grows
with capital income and so offsets part of the loss. Without it, holding shares
fixed multiplies our Rapid gain by 2.12.

The Budget Lab puts the average tax rate on Rapid's added income between 21% and
32%. Dividing added federal income, payroll and corporate tax by the income each
model adds, we estimate 30% when wages compress, 34% when the spread holds and
39% when wages spread, against their 21%, 26% and 32%.

## Two choices about the tax base

**Realization.** The Budget Lab assumes that AI doesn't change the share of
capital income that households realize, and names that as a limitation.
Unrealized gains, retained earnings and growth inside retirement accounts don't
appear on individual tax returns. We keep Rapid's growth and shift toward
capital and today's spread of wages, and scale the increase in the capital
income that households report. At 100%, households realize capital income at
today's rate. At 0%, the capital income they report doesn't grow.

| Realized share | Revenue |
| --- | --- |
| 0% | +$26B |
| 25% | +$87B |
| 50% | +$148B |
| 75% | +$209B |
| 100% (today's rate, their assumption) | +$272B |

Each additional quarter adds $61B to $62B. Corporations pay their tax before
households realize anything, so the Budget Lab's corporate estimate would add
about $74B at any realized share and bring the total at 0% to about $101B.
Poverty stays between 11.96% and 12.03% throughout.

**Retirement income.** The Budget Lab counts retirement accounts as capital, and
we follow it by including taxable pensions and IRA withdrawals, which face
ordinary income tax rates. With the spread of wages unchanged, leaving them out
lowers every estimate:

| Scenario | Full capital set | Excl. retirement | Difference |
| --- | --- | --- | --- |
| Slow | +$6B | −$4B | −$10B, sign flips |
| Moderate | +$161B | +$118B | −$43B |
| Rapid | +$272B | +$177B | −$95B |

## Which workers gain

In the compressive and expansive cases, we raise each worker's labor income to
the power λ and rescale the results to the scenario's total. One income level,
the crossover, stays unchanged.

| Rapid variant | λ | Crossover | Workers below it |
| --- | --- | --- | --- |
| Compressive | 0.928 | $142,922 | gain |
| Expansive | 1.072 | $139,212 | lose |

## Benefits and refundable credits

Between the compressive and expansive Rapid cases, gross tax collections rise by
$123B. Benefits and refundable credits also rise, by $47B, and absorb 38% of
that difference.

Benefit programs account for $32B of the $47B. Their spending falls $17B when
wages compress, which raises low earners' incomes, and rises $15B when wages
spread, which lowers them. SNAP accounts for $21B of that range (−$11B to +$10B)
and SSI for $3B. In Moderate, benefit spending ranges from −$9B to +$7B.
Refundable credits account for the other $15B. The Budget Lab also models
federal refundable credits, but not benefit programs.

## States

We estimate that states collect $42B more in Rapid when the spread of wages
holds. Their gain nearly doubles from $30B when wages compress to $54B when
wages spread, because many states tax higher incomes at higher rates.

Five states collect 55% of the net state gain when the spread holds: California
($11.6B), New York ($6.4B), New Jersey ($2.0B), Massachusetts ($1.5B) and
Maryland ($1.4B). Seven states levy no personal income tax in 2030 and collect
nothing more: Florida, Nevada, New Hampshire, South Dakota, Tennessee, Texas and
Wyoming. Alaska, which levies none either, gains an amount that rounds to zero.

Washington has no broad income tax. The model applies its tax on capital gains
and its tax on household income above about $1 million, which is due to start in
2028 and which opponents have [challenged in
court](https://www.opb.org/article/2026/04/09/washington-new-income-tax-court/).
We estimate that Washington collects $1.1B more from the two.

## Comparison with the Budget Lab's estimates

The Budget Lab publishes its code and results
([AI-Fiscal](https://github.com/Budget-Lab-Yale/AI-Fiscal)), so we can compare
each case on its accounting: federal individual income tax net of refundable
credits, plus payroll tax, plus its estimate of corporate tax. It multiplies
growth in capital income by the $477.3B of corporate tax that CBO projects for
2030, and we add the same amount to our total.

| Rapid + expansive | Fed income tax (net) | Payroll | + their corporate tax | Total |
| --- | --- | --- | --- | --- |
| ours | +$316B | −$47B | +$74B | **+$344B** |
| theirs | +$220B | −$48B | +$74B | +$246B |

Our total exceeds theirs by 39%, and equals 5.2% of CBO's projected 2030 revenue
against their 3.7%. On the December build of our microdata, described in the
limits below, our total rises to $375B and exceeds theirs by 52%. With that build's
rental income cut to July's level, our total comes to $355B and exceeds theirs by
44%.

The payroll estimates agree within about $5B in all nine cases that use the
forecast labor shares. In Rapid, we estimate that payroll tax rises $58B when
wages compress, rises $7B when the spread holds and falls $47B when wages
spread. The Budget Lab estimates a $54B rise, a $5B rise and a $48B fall. The
estimates diverge when labor income grows faster: with shares fixed, our $121B
Rapid payroll gain exceeds their $84B by 44%.

Income tax explains nearly all of the gap between our totals. Our Rapid income
tax estimates exceed theirs by $98B when wages compress, $100B when the spread
holds and $96B when wages spread. When the spread holds, ours exceeds theirs by
82%. The gap holds steady as the spread of wages changes, which points to the
capital income that all three cases add. We start from $5.27T of taxable capital
income, 17% more than their $4.51T. We also add new capital income in proportion
to what each household already realizes, while they allocate it by total assets,
and their method splits pass-through income between labor and capital in more
detail. At the tax the Budget Lab estimates on each added dollar, our larger
starting base explains about a fifth of the gap. We haven't measured how much each
of the other differences explains.

## Limits

### Our microdata

We reran the scenarios, with the same model, on a later build of our microdata
and on edited copies of both builds. Every revenue and poverty change kept its
direction, but some moved in size. Both builds contain errors that we are working
to correct, so no row below gives a corrected estimate.

| Rapid / proportional | Revenue | Poverty, points | Baseline poverty |
| --- | --- | --- | --- |
| This memo: 28 July 2026 build | +$272B | −0.17 | 12.1% |
| July build, simplified employee pension (SEP) withdrawals cut | +$271B | −0.18 | 12.6% |
| July build, dependents' tax-record income above their survey answers moved to the filer | +$273B | −0.18 | 12.1% |
| 16 December 2026 build | +$307B | −0.17 | 12.2% |
| December build, rental income cut to July's level | +$283B | −0.16 | 12.0% |

- **The December build.** On this build, our revenue estimates for Rapid with the
  forecast shift rise by 13% to 14%, and poverty changes across the twelve cases
  move by less than 0.2 points. On the Budget Lab's accounting, our total for
  Rapid with wider wages goes from $344B to $375B.
- **Rental income.** The December build holds nearly three times as much rental
  and royalty income, net of losses, as the IRS total it should match, while the
  July build matches it
  ([PolicyEngine/microcosm#2254](https://github.com/PolicyEngine/microcosm/issues/2254)).
  Cutting December's rental income to July's level closes about two-thirds of the
  $35B gap between the builds in the table, and more than half of the gap in each
  of the five cases we reran.
- **Long-term capital gains.** The December build also holds more long-term capital
  gains in 2024, $1,340B against $1,087B in July's. Cutting those to July's level as
  well as rental income brings the $307B down to $269B, just below July's $272B. In
  both builds, net capital gains come within 5% of CBO's 2024 figure, but we haven't
  checked how either build splits them between long-term and short-term.
- **Top incomes.** The July build holds almost no tax returns with adjusted gross
  income above $10 million. The IRS counted about 30,400 for 2023, with $908B of
  income. The build also holds too many returns between $200,000 and $2 million, so
  its total income still lands within 0.3% of its target
  ([PolicyEngine/microcosm#958](https://github.com/PolicyEngine/microcosm/issues/958)).
  The December build includes returns above $10 million, but we haven't measured how
  their absence affects the July estimates.
- **Retirement withdrawals.** The July build overstates withdrawals from
  simplified employee pensions (SEPs). It holds $322B of taxable withdrawals in
  2024. Added to its IRA withdrawals, they come to 1.84 times the IRS total for
  2023, which covers both. Our 27 November build holds only $2.4B, and we haven't
  checked that figure against an outside source
  ([PolicyEngine/microcosm#2134](https://github.com/PolicyEngine/microcosm/issues/2134)).
  No scenario raises these withdrawals. When we cut them to $2.4B and reran every
  scenario, net revenue estimates moved by less than $1.2B and poverty changes by
  up to 0.11 points. Baseline poverty rises to 12.6% in that test, which
  removes income and leaves the survey weights unchanged. The December build, which
  has its own weights and holds $2.6B of these withdrawals, gives 12.2%.
- **Dependents' income.** In both builds, we place some income from tax records,
  including pensions, retirement withdrawals and self-employment income, on
  dependents instead of the filers who claim them
  ([PolicyEngine/microcosm#2105](https://github.com/PolicyEngine/microcosm/issues/2105)).
  We don't know how much. We tried five approximate fixes to the July build on
  five of the twelve cases. Net revenue estimates moved by less than $2B and
  poverty changes by less than 0.02 points.
- **Self-employment income.** Both builds hold [at least 75%
  more](https://github.com/PolicyEngine/us-model-version-drift/actions/runs/51008880881)
  of it than the IRS reports.
  [PolicyEngine/microcosm#1228](https://github.com/PolicyEngine/microcosm/issues/1228)
  and [#1388](https://github.com/PolicyEngine/microcosm/issues/1388) describe faults
  in how we match it to IRS totals. Our scenarios raise or lower ordinary
  self-employment income with other labor income. They leave income from specified
  service businesses, such as law and medical practices, at its baseline level, and
  those businesses earn more than 40% of the self-employment income in both builds.
  We haven't measured how the excess affects our estimates.
- **Sampling.** The 0.17-point fall in poverty in Rapid has a 95% interval of
  0.06 to 0.30 points. Our microdata pair survey households with copies that carry
  amounts from tax records, so we resampled each household together with its
  copies. People cross the poverty line in only 127 of the 47,277 groups. The
  interval covers sampling and leaves out errors in the data and the model. We
  haven't estimated one for revenue.
- **States.** State estimates can move by a larger share than national ones. On
  the Budget Lab's July inputs, changing from the 22 July build of our microdata
  to the 28 July build, along with a newer version of the policyengine package,
  raised New York's gain in Rapid with the spread of wages unchanged from $3.8B to
  $5.8B.

### What we leave out

- Neither model includes changes in work, saving, tax avoidance or enforcement.
- We change what workers earn and keep every worker employed, so our poverty
  estimates leave out job losses.
- We allocate new capital income only to households that already realize some.
  That concentrates it more than the Budget Lab's method, which also reaches
  households that hold assets but realize no income from them.
- We hold SPM thresholds at their baseline values. If thresholds rose with
  incomes, poverty would fall by less or rise by more than we show.
- We measure the Gini index across households without adjusting for household
  size, so its levels don't compare with published series that make that
  adjustment.
- Our revenue totals leave out corporate tax, which PolicyEngine doesn't model. The
  Budget Lab's estimate would add about $74B in Rapid.
- Benefits exclude Medicaid, CHIP, Affordable Care Act subsidies, Head Start and
  Early Head Start.

## Reproducibility

We ran these scenarios on 22 December 2026 (UTC) with policyengine-us
[1.764.6](https://github.com/PolicyEngine/policyengine-us/commit/92e6052d3e057c4e03b955d01a7ee4e3c2fb3131),
policyengine 5.0.1 and Microcosm's US 2024 build p (commit `cae8640`, 28 July
2026). The code and the microdata are public, so anyone can rerun the scenarios
or score a reform against them. The Budget Lab publishes its code but can't
release its tax microdata.

Our [interactive
version](https://policyengine.org/us/ai-inequality/income-shift) shows these
scenarios beside an experiment that moves 0% to 100% of labor income into
capital income. The repository holds [the code and
results](https://github.com/PolicyEngine/ai-inequality) and [notes on the
method](https://github.com/PolicyEngine/ai-inequality/blob/main/analysis/AI_SCENARIOS.md).
