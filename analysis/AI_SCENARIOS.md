# AI scenarios: method

`ai_scenarios.py` defines the AI scenarios for 2030 and `compute_ai_scenarios.py`
runs them. This document covers how we build them, what we take from the Budget
Lab at Yale, what our model adds, and what it leaves out.

The committed results (`analysis/outputs/ai_scenarios.json`) come from a run on
22 December 2026 (UTC) with policyengine-us 1.764.6, policyengine 5.0.1 and
Microcosm's US 2024 build p (published as `populace-us`, commit `cae8640`).

## Two experiments

The income-shift sweep (`compute_shift_sweep.py`) moves 10%, 20% ... 100% of
positive `employment_income` and `self_employment_income` into capital income
and holds market income fixed. It leaves `sstb_self_employment_income`, the
self-employment income of specified service businesses, at its baseline level;
the scenarios change it. The sweep shows how current law responds to a change in
income type. No one forecasts a 40% shift, and forecasters expect AI to raise
output while it changes the mix of income, so the sweep is not a forecast.

The scenarios change output and its mix together. They use the calibration in
the Budget Lab's [How potential AI futures would play out in the current tax
system](https://budgetlab.yale.edu/research/how-potential-ai-futures-would-play-out-current-tax-system)
(Iselin and Nunn, 20 July 2026, corrected 9 October 2026), which draws on the
survey in Karger et al. (2026), [NBER
w35046](https://www.nber.org/papers/w35046). Because both use one calibration,
any difference that remains once we count the same taxes over the same period
comes from the models, their data and how each spreads the added income across
people.

## The three channels

| Channel | Parameter | Source |
| --- | --- | --- |
| Output | `g_Y = (1 + r_ai)^5 / G_CBO - 1` | Karger et al. GDP growth, economists' median |
| Factor shares | `g_K`, `g_L` implied by a 2030 labor share | Karger et al. labor share, economists' median |
| Wage inequality | `lambda = 1 +/- g_Y` on log labor income | The Budget Lab's stylized variants |

A target labor share `theta1_L` and starting shares `theta0_L` and `theta0_K`
give the factor growth rates:

```
g_K = (theta1_K (1 + g_Y) - theta0_K) / theta0_K
g_L = (theta1_L (1 + g_Y) - theta0_L) / theta0_L
```

The wage channel transforms log labor income, `ln Y1_i = mu1 + lambda (ln Y0_i -
mu0)`, with `mu1` set so that weighted positive labor income lands on `(1 +
g_L)` times baseline. In levels, `Y1_i = C Y0_i^lambda`, so `C` has a closed
form. The Budget Lab applies it to each tax unit's combined labor income, so
both spouses' wages change by the same percentage. We apply it to each person's
positive wages and nonfarm self-employment income, because the Social Security
taxable maximum applies per person. In our runs, the labor part of partnership
and S-corporation profits grows at the same rate for everyone. The Budget Lab
includes it in the labor income whose spread it changes.

### Inputs

| | Slow | Moderate | Rapid |
| --- | --- | --- | --- |
| Annual real GDP growth | 2.0% | 2.6% | 3.3% |
| 2030 labor share (nonfarm business) | 55.0% | 54.0% | 52.0% |

The Budget Lab's July release (AI-Fiscal v1.0.0) took the labor shares from all
survey respondents pooled: 53.8% in Moderate and 51.3% in Rapid. Its
[v1.0.1](https://github.com/Budget-Lab-Yale/AI-Fiscal/blob/main/CHANGELOG.md)
takes them from the economists, the group that already supplied the growth
rates. `analysis/outputs/ai_scenarios_v1_0_0_inputs.json` holds a run on the
July inputs with the same model, data and code, and
`compare_scenario_vintages.py` prints both runs side by side. That run keeps the
growth factor we used in July, 1.0976, which rounds CBO's path to four decimals.
The current run uses the unrounded path. The difference moves Rapid / shares
fixed by $0.04B.

Two more inputs come from the Budget Lab's configuration
(`config/scenario_params.yaml`):

- `CBO_CUMULATIVE_GROWTH_FACTOR` compounds CBO growth of 2.2% in 2026 and 1.8% a
  year after that, or 9.76% over five years.
- `BASELINE_LABOR_SHARE = 0.555` is the starting labor share, the nonfarm business
  figure from Karger et al. The report also cites the share measured in the first
  quarter of 2026, 53.7%, as context. That figure does not enter the calculation.

`tests/test_ai_scenarios.py` checks that these inputs reproduce the growth rates
and `lambda` in every cell of the Budget Lab's committed grids, for v1.0.0 and
v1.0.1.

## Where the shocks enter the model

PolicyEngine-US computes some of the variables we shock from other variables. We
traced each one through `gov.irs.gross_income.sources` and
`gov.household.market_income_sources` in policyengine-us 1.764.6 to check that
setting it changes taxable income:

| Shocked variable | Route into `irs_gross_income` | Route into `household_market_income` |
| --- | --- | --- |
| `employment_income` | `irs_employment_income`, net of pre-tax contributions | listed source |
| `self_employment_income`, `sstb_self_employment_income` | listed source | listed source |
| `long_term_capital_gains`, `short_term_capital_gains` | `capital_gains` | `capital_gains` |
| `qualified_dividend_income`, `non_qualified_dividend_income` | `ordinary_dividend_income`, `dividend_income` | same |
| `taxable_interest_income` | listed source | `interest_income` |
| `rental_income` | listed source | listed source |
| `partnership_s_corp_income` | listed source | listed source |
| `taxable_pension_income` | listed source | `pension_income` |
| `taxable_ira_distributions` | `taxable_retirement_distributions` | `retirement_distributions` |

Qualified and non-qualified dividends add up to ordinary dividends, and short-
and long-term gains to capital gains, so nothing counts twice.
`sstb_self_employment_income`, the self-employment income of specified service
businesses, takes the same labor shock as wages, including the change in spread.
We do not shock `tax_exempt_interest_income`. A quarter of positive
`partnership_s_corp_income` takes the capital growth rate and the rest takes the
labor growth rate. Losses in every variable stay at their baseline level.

Some benefit formulas read stored earnings instead of the variables above: the
default TANF earned-income list and SNAP's self-employment income read
`employment_income_before_lsr` or `self_employment_income_before_lsr`, as do
some state programs. `labor_inputs.py` sets those stored inputs to the shocked
earnings too. Runs before December 2026 set only the variables in the table, so
those formulas kept reading baseline earnings. Those runs also left
`sstb_self_employment_income` at its baseline level and counted Massachusetts's
TAFDC both as TANF and as a state benefit.

Every run reports the residual of the net-income identity in `fiscal.py`: the
change in market income, less the change in household net income, less the change
in household-side net revenue.

## What this model adds

**Benefits and poverty.** The Budget Lab models federal taxes and tax credits. We
also model SNAP, SSI, TANF, WIC and other transfer programs, and report the
Supplemental Poverty Measure (SPM) rate.

**States.** We report each state's change in taxes, refundable credits and
state-funded benefits. The Budget Lab's model has no state taxes.

**Realized share.** The Budget Lab assumes that households realize the added
capital income at today's rate, and names that as a limitation. Unrealized gains,
profits retained by corporations that
pay corporate tax, and growth inside retirement accounts do not reach the
individual tax base. `realization_rate` scales the growth in the capital income
that households report. At `1.0`, they realize capital income at today's rate, as
the Budget Lab assumes. At `0.0`, the capital income they report does not grow.

**Capital scope.** The Budget Lab counts taxable pension and IRA distributions as
capital income, and so do we. The income tax applies the same ordinary rates to
them as to wages, so we also run each scenario without them.

**Shares held fixed.** Growing labor and capital income both at `g_Y` shows what
the shift toward capital costs. The Budget Lab runs the same counterfactual, and
with a proportional wage spread its Rapid revenue gain is 2.01 times as large
with shares fixed over the full year, and 1.79 times in the fiscal-year receipts
it publishes.

## What net income leaves out

We value two sets of programs but keep them out of household net income, and so
out of benefits and net revenue.

- Health programs (Medicaid, CHIP, ACA premium tax credits), because
  `gov.simulation.include_health_benefits_in_net_income` defaults to false. The
  runner reports their cost to government in separate fields
  ([Health spending](#health-spending)).
- Head Start and Early Head Start. policyengine-us 1.764.6 lists both in
  `gov.household.household_benefits`; `policyengine_runtime.py` removes them
  (`NET_INCOME_EXCLUDED_BENEFITS`, `RUNTIME_REVISION` 3). Build p carries no
  take-up flag for Early Head Start, so the model enrolls every eligible person.
  Counting both programs would add $124B of Early Head Start and $5B of Head Start
  to 2030 baseline net income
  (`analysis/outputs/transfer_detail_buildp_published.json`). SPM resources
  include neither program, so poverty does not change.

Each run lists the programs it removed as `net_income_excluded_benefits` in its
metadata. A 1.764.6 run built without this runtime counts both programs and will
not match the committed results.

The sweep in `src/data/shiftSweepData.json` leaves both programs out too. It ran
on policyengine-us 2.201.4 and policyengine 6.25.0 with Microcosm's release of 15
September 2026 (`populace-us-2024-spm-20260915`). policyengine-us 2.x counts Head
Start only when `gov.simulation.include_head_start_benefits_in_net_income` is
set, and it defaults to false.

## Health spending

`total_rev_change_b` counts taxes less refundable credits and benefits. TANF is
one of those benefits, and health coverage isn't. `compute_ai_scenarios.py` also
reports what each scenario does to health spending, priced and split between
governments by `health_tanf.py`, as in the income-shift sweep. No earlier field
changes. The committed results come from before these fields, so they don't hold
them until the next run is in.

Each scenario row, in billions of dollars:

| Field | What it holds |
| --- | --- |
| `total_rev_change_with_health_b` | `total_rev_change_b` less `health_spending_change_b`: the change in net revenue of all governments, counting health |
| `health_spending_change_b` | Change in spending on Medicaid, CHIP, the Medicare Savings Programs, ACA premium tax credits, the Basic Health Program and state health programs |
| `federal_health_spending_change_b` | The federal government's part |
| `state_health_spending_change_b` | The states' part; the two add up to the change |
| `premium_tax_credit_change_b` | Premium tax credits, inside the federal part |

Each state in `state_deltas` carries the last four for its own residents, and:

| Field | What it holds |
| --- | --- |
| `tanf_change_b` | Change in the state's TANF |
| `state_net_change_with_health_and_tanf_b` | `state_net_change_b` less the state's TANF and its part of health spending |

Three fields have names or meanings to watch:

- `state_net_change_b` leaves out TANF for every state, and
  `total_rev_change_b` counts it. So only the state field that counts health
  subtracts TANF, and it charges the state for all of it.
- `health_benefits_change_b` stays at zero. It reads policyengine-us's
  `household_health_benefits`, which is zero while health sits outside net income.
- `net_gini_including_health_benefits` values Medicaid at the scenario's own cost
  per enrollee, as it always has, and the new fields use the baseline's.

The baseline row's `context` holds 2030 levels: `health_spending_b`,
`federal_health_spending_b`, `state_health_spending_b` and
`premium_tax_credit_b`. The metadata's `health_programs` lists the programs
counted and left out, and its `output_revision` gives the runner's
`OUTPUT_REVISION`, which goes up each time a run's output gains fields. Files from
before the health fields have no `output_revision`.

On later policyengine-us releases, the baseline and each scenario row also carry
two checks. Release 1.764.6 has nothing for them to check, so its rows leave them
out.

- `medicaid_relative_index_max_abs_diff`, from 2.180.1, is the largest gap between
  a person's relative Medicaid cost index in the scenario and in the baseline. The
  index has no unit, and a gap of zero means the model priced the scenario's
  enrollees at the baseline.
- `federal_match_flags`, where the model applies the federal immigration tests
  itself, holds the spending it books for people its own tests bar, in billions of
  dollars for each route. The `medicaid`, `chip_child` and `msp` routes should be
  zero. Federal law may match `chip_pregnant_standard`.

**What an enrollee costs.** Before release 2.180.1, policyengine-us divides each
state's fixed Medicaid spending among the people enrolled in the same simulation.
A scenario that enrolls more people would then leave the state's total alone and
cut everyone's cost. The new fields price each scenario's enrollees at the
baseline's cost per enrollee, so a new enrollee adds cost. The runner does this in
a branch of its own, because `net_gini_including_health_benefits` reads the
scenario's own price. It stops if a scenario enrolls people in a state where the
baseline enrolls nobody, since the baseline then has no cost to give them. From
2.180.1 the model prices enrollees at the baseline itself, and the runner changes
no price.

**New York and Vermont are an exception before 2.180.1.** They rate families by
tier, and the model splits a tier's premium equally among the tax unit's enrolled
members. When a scenario moves a parent into or out of Medicaid, the cost of a
child who stays enrolled changes too. The income-shift sweep treats the two states
the same way on those releases. We haven't measured how much of the change in
health spending this explains. From 2.180.1 the model keeps each person's baseline
cost index, so moving to a later release changes the method for these two states.

The baseline runs once, and a resumed run reads it from the checkpoint. The
checkpoint keeps the denominators that set the baseline's price as one number for
each state. `OUTPUT_REVISION` is part of each unit's key, so a run doesn't resume
units saved before these fields.

`health_tanf.py` lists what the split between governments gets wrong and the
coverage it leaves out.

## Limits

**No corporate tax.** PolicyEngine-US models households. The Budget Lab adds a
corporate tax estimate outside its microsimulation. To compare our
federal totals with its estimates, use the bridge below, which puts both on the
full year.

**No behavioral response.** Labor supply, saving, avoidance and enforcement do
not change. The Budget Lab's tax microsimulation makes the same assumption. We
change what workers earn and keep every worker employed, so the results leave out
job losses.

**Who receives the added capital income.** We distribute it in proportion to the
capital income that people already have. The Budget Lab distributes it by total
wealth imputed from the Survey of Consumer Finances, including retirement
balances and home values before mortgages, and says that "pinning to a narrower
base would push the distributional incidence further toward the top". We have
not tested how its allocation compares with ours at the top. The Budget Lab
gives the retirement part only to tax units that already draw taxable retirement
income, weighted by their retirement wealth.

**Pass-through income.** The Budget Lab assigns 75% of passive profits to capital,
and 25% of active profits up to a wage threshold at the 99.99th percentile, with
75% above it. PolicyEngine-US has no passive or active flag, so we assign 25% of
positive partnership and S-corporation income to capital. That is a
smaller share than the Budget Lab gives to passive profits and to active profits
above the threshold. The Budget Lab also subtracts losses from profits first, and we
leave losses unchanged.

**Forecast growth rates on household income.** The starting labor share of 55.5%
describes the nonfarm business sector. The microdata record $16.4T of labor
income and $5.3T of capital income in 2030, a much higher labor share. The two
measures cover different income. Business output includes profits retained by
corporations that pay corporate tax, for example, and households do not report those. We apply
the forecast growth rates to the income we observe, as the Budget Lab does with
tax returns, so growth in retained profits adds nothing to our revenue
estimates.

**Errors in the microdata.** The build we use, of 28 July 2026, holds almost no
tax returns with adjusted gross income above $10 million. The IRS counted about
30,400 for 2023, with $908B of income. The build also holds too many returns
between $200,000 and $2 million. Even so, its total adjusted
gross income comes within 0.3% of its target
([PolicyEngine/microcosm#958](https://github.com/PolicyEngine/microcosm/issues/958)).

The build also overstates withdrawals from simplified employee pensions (SEPs).
It holds $322B of taxable SEP withdrawals in 2024. Added to its IRA withdrawals,
they come to 1.84 times the IRS total for 2023, which covers both. Our 27
November 2026 build holds only $2.4B, and we have not checked that figure
against an outside source
([PolicyEngine/microcosm#2134](https://github.com/PolicyEngine/microcosm/issues/2134)).
We do not shock `taxable_sep_distributions`. `scale_sep_withdrawals.py` cuts
them to $2.4B and leaves the weights and every other amount unchanged. Rerunning
every scenario on that file moves net revenue estimates by less than $1.2B and
poverty changes by up to 0.12 points, and raises baseline SPM poverty from 12.1%
to 12.6%. `outputs/sep_sensitivity.json` records the results and the run.

The step that adds amounts from tax records, such as pensions, retirement
withdrawals and self-employment income, can give them to a dependent, because it
splits each tax unit's total among its members without checking who files
([PolicyEngine/microcosm#2105](https://github.com/PolicyEngine/microcosm/issues/2105)).
We cannot yet say how much is misplaced. Five approximate fixes, each run on five
of the twelve cases, move net revenue estimates by less than $2B and poverty
changes by less than 0.02 points. In the main one, we move any amount above a
dependent's survey answer, or all of it where the survey asks nothing, to the
head of the tax unit. We also move most deductions, such as mortgage interest,
property tax and donations. We leave wages alone, along with educator expenses,
tuition, casualty losses and traditional IRA contributions.

It holds [at least 75%
more](https://github.com/PolicyEngine/us-model-version-drift/actions/runs/51008880881)
self-employment income, net of losses, than the IRS reports, measured on our 15
September 2026 file, which has the same values.
[PolicyEngine/microcosm#1228](https://github.com/PolicyEngine/microcosm/issues/1228)
and [#1388](https://github.com/PolicyEngine/microcosm/issues/1388) describe
faults in how we match it to IRS totals. We shock it as labor income. We have
not measured how this excess, or the missing returns above $10 million, affects
the results.

The build holds no capital losses, long-term or short-term. The IRS counted
$29.4B of deductible net capital losses on 13.8 million returns for 2023
(Publication 1304, Table 1.4). A return can deduct at most $3,000 of net losses a
year, and we have not measured how leaving them out affects the results. We are
working to correct these errors.

**A later data build.** On our 16 December 2026 build, every scenario's revenue
and poverty change keeps its direction, and our net revenue estimate for Rapid /
proportional goes from $273B to $308B. Poverty changes across the twelve cases
move by less than 0.2 points. On the Budget Lab's accounting, Rapid / expansive
goes from $347B to $376B. The Budget Lab's own total, over the same full year,
is $290B. That build includes returns above $10 million and holds $2.6B of
taxable SEP withdrawals, but its tax-record step can still give amounts to
dependents, and it still overstates self-employment income.

Its net rental and royalty income is nearly three times the IRS total it should
match ([PolicyEngine/microcosm#2254](https://github.com/PolicyEngine/microcosm/issues/2254)).
The July build matches that total
([its calibration record](https://huggingface.co/datasets/policyengine/populace-us/blob/populace-us-2024-buildp-sparse-rmloss100-cae8640-20260728T011454Z/releases/populace-us-2024-buildp-sparse-rmloss100-cae8640-20260728T011454Z/calibration_diagnostics.json)).
Those totals come from the builds' calibration records: $96B in July's and $276B in
December's, against a target of $96B. July's also counts farm rent. This test
changes only the model's `rental_income`, which includes royalties. We multiplied
December's `rental_income`, gains and losses alike, by one factor so that it nets to
July's $92B, and reran five of the twelve cases. Rapid /
proportional falls to $284B, which closes about two-thirds of the gap between
the builds, and the cut closes more than half of the gap in each case. Rapid /
expansive on the Budget Lab's accounting falls to $356B. Before losses, rental
income in 2024 falls from $410B to $139B in that test, against $151B in the July build,
so the test may overstate how much of the gap comes from rental income. The December build also
holds more long-term capital gains in 2024 ($1,340B against $1,087B). Cutting
those to July's level as well brings Rapid / proportional to $270B.

**Sampling.** Resampling survey households, each with its copies, 4,000 times
gives a 95% interval of 0.06 to 0.30 points for the 0.17-point fall in poverty
in Rapid / proportional. People cross the poverty line in only 127 of the 47,277
groups. The interval covers sampling only. `outputs/data_sensitivity.json`
records the dependents, build and sampling tests with their runs.

**Uprating.** The scenarios define growth as growth above CBO's baseline path,
and we apply it on top of PolicyEngine's uprating of the 2024 microdata to 2030.
The match is not exact. policyengine-us 1.764.6 counts population growth twice:
it grows each person's income at the rate of CBO's national total, which already
includes population growth, and it also grows the household weights with
population. Total income in 2030 is therefore 3.5% higher than CBO's growth
rates would make it
([PolicyEngine/policyengine-us#9526](https://github.com/PolicyEngine/policyengine-us/pull/9526)
fixed this later). In a run with population counted once, every revenue and
poverty change in the 12 cases keeps its direction, revenue changes move by up
to $24B (Rapid / shares fixed), and poverty changes move by up to 0.26 points
(Rapid / compressive). `outputs/fix_sizes.json` records it. Rental income
follows CBO's AGI, and non-qualified dividends follow its qualified dividends.

**Gini.** `extract_results` computes the Gini of `household_net_income` across
households, without an equivalence scale. Compare changes with the same-year
baseline, and do not compare levels with published equivalized Ginis.

**Poverty line.** `spm_unit_spm_threshold` depends on each unit's composition,
tenure and location, and does not respond to incomes in the simulation. The
results leave out any rise in the poverty line as living standards grow.

## Comparing totals with the Budget Lab

The Budget Lab's total is federal individual income tax net of refundable
credits, plus payroll tax, plus a corporate tax estimate. Our net revenue covers
federal, state and local taxes on households and employers' payroll taxes, less
refundable credits and benefits. `reconcile_budget_lab.py` puts both on the
Budget Lab's basis. It takes our federal income tax net of refundable credits,
adds payroll tax, and adds the Budget Lab's own corporate estimate.

**Period.** Our estimates cover the full year 2030, and the Budget Lab reports
receipts for fiscal year 2030. Its Tax-Simulator takes three-quarters of the
fiscal year's payroll tax and withheld income tax from 2030 and a quarter from
2029. Its runs start AI's effects in 2030, so the 2029 quarter doesn't change,
and dividing its payroll change by 0.75 gives the full year. For income tax,
pre-tax income less after-tax income in its `income_deltas` sheet gives the
full-year change, net of credits. Those incomes leave out dependents who file
their own returns, and policyengine-us 1.764.6 does not tax them separately
either. Its corporate estimate needs no conversion, because it applies a full
year's growth in capital income. `reconcile_budget_lab.py` raises an error if a
comparison mixes the two periods.

That estimate multiplies the added capital income by the ratio of CBO's 2030
corporate tax to baseline capital income, `X * (R_CIT_CBO / Y0_K)`. Since
`X = Y0_K * g_K`, the base cancels and the estimate equals `g_K * R_CIT_CBO`, with
`R_CIT_CBO` at $477.3B in v1.0.1 ($486.1B in v1.0.0). Every cell in the committed
grid matches. PolicyEngine does not model corporate tax, so our bridged totals
carry the Budget Lab's assumption that the effective corporate rate stays
constant.

As wages spread, payroll tax falls by less in our estimates than in the Budget
Lab's. The largest full-year difference in the nine as-forecast cells is $14.3B.
The Budget Lab's payroll line includes the Additional Medicare Tax, and ours
leaves it out. Without the corporate estimate, our Rapid totals exceed the
Budget Lab's by 88% (compressive), 49% (proportional) and 26% (expansive), or by
84%, 49% and 28% with that tax added to ours. With factor shares fixed in Rapid,
our payroll gain exceeds the Budget Lab's by 10%, or by 14% with that tax added.

In Rapid/proportional, we estimate that nearly all of the gap in the totals
comes from the income tax on added capital income. The Budget Lab's workbook
splits results between labor and capital only for fiscal-year receipts. We fit
its full-year change in income tax on the eight distinct proportional cases in
v1.0.0 and v1.0.1 to `a g_L + b g_K + c g_L^2 + d g_K^2 + e g_L g_K`. The
largest error is $0.04B. The same fit to its receipts gives $10.73B from Rapid's
labor income alone, against $10.74B in its workbook. On that estimate, the
Budget Lab collects $133B on $703B of added capital income (19%), and we collect
$206B on $822B (25%). `reconcile_budget_lab.py` computes both.

Our baseline capital income is $5.27T before losses. The Budget Lab's is $4.51T
net of some losses (`y0_k_B` in its `cell_params` sheet), so ours is 17% larger.
Counting population growth once would cut ours to $5.09T, 13% more. We also
estimate a higher tax on each added dollar. Several differences could contribute
to that higher rate, and we have not separated them:

- who receives the added capital income, as [Limits](#limits) describes;
- how each model splits pass-through income between labor and capital;
- the microdata: the Budget Lab ages the 2015 IRS Public Use File to 2030, and we
  use Microcosm;
- tax-exempt interest, which receives part of the Budget Lab's flow and which we
  leave out of the shock.

Both models send about two fifths of the flow through retirement distributions,
so that share does not explain the gap. We cannot compare the tax that each model
collects on it, because the Budget Lab's workbook does not report that amount.

## Next steps

**Distribute capital income by assets.** Microcosm carries `stock_assets` and
`net_worth`, so we could distribute the added capital income by wealth, as the
Budget Lab does, and reach households that hold stocks or bonds and report no
income from them. We
would first have to decide which person and which type of income receives the flow
in a household that reports none.

**Measure the wage channel.** The Budget Lab found no survey evidence to set
`lambda`. `compute_occupation_shock.py` maps task-exposure scores to CPS
occupations. Distributing the labor shock by exposure would turn `lambda` into a
result. The Budget Lab's methodology lists the same extension as planned work.

**Spend the revenue.** `labor_capital_shift.py` returns the net fiscal gain as a
flat payment. Running it on the scenarios would show whether the added revenue
could offset the losses of the poorest households.

## Running it

```bash
python -m analysis.compute_ai_scenarios --max-new-units 1
```

Each call computes one simulation and saves it to a checkpoint. Exit status 3
means that work remains, so repeat the command until it returns 0. Add
`--inputs v1.0.0` for the July comparison. The scenarios run on policyengine 5.0.1,
policyengine-core 3.30.3 and policyengine-us 1.764.6 at commit 92e6052, not on the
versions in `requirements.txt`.

The run writes `analysis/outputs/ai_scenarios.json`, with revenue by source,
health spending by who pays for it, inequality and poverty measures, decile
shares, state changes, Social Security maximum diagnostics, and a check that
labor income landed on its target.
`python -m analysis.report_ai_scenarios` prints the tables, and
`python -m analysis.emit_paper_values` regenerates the paper's values.

A data file too large for one machine's memory runs in groups of whole states, on
an engine that prices Medicaid at the baseline itself (policyengine-us 2.180.1 or
later). A first pass adds up the national totals. The second command runs one
unit, so repeat it with another `--output` for each of the 20 scenarios (`--help`
lists their names) and for `baseline`, which goes to `OUT/units/baseline.json`.
The last command joins the 21 files:

```bash
python -m analysis.national_constants --study ai_scenarios \
  --dataset PATH.h5 --work-dir DIR --output OUT/constants.json
python -m analysis.run_scenario_unit --dataset PATH.h5 --constants OUT/constants.json \
  --unit "grid:Rapid / proportional" --work-dir DIR --output OUT/units/rapid-proportional.json
python -m analysis.join_scenario_units OUT/ai_scenarios.json OUT/units/*.json
```

To get sampling intervals, add `--intervals` to any scenario unit command.
The file must identify survey households by source year and household source ID.
Each group releases its scenario before it runs a fresh baseline. The summary
includes health and TANF in national and state changes. It covers sampling
alone. The draws stay in memory.

For transfer detail, include the baseline and all three Rapid spreads. To
produce both reports and state exposure from saved units on a machine without
the engine, use the following commands.

```bash
python -m analysis.join_scenario_units OUT/ai_scenarios.json OUT/units/*.json \
  --transfer-output OUT/transfer_detail.json --intervals-output OUT/ai_scenarios_intervals.json
python -m analysis.compute_state_exposure --scenarios OUT/ai_scenarios.json \
  --baseline-unit OUT/units/baseline.json --output OUT/state_exposure.json --website-output none
```

Omit `--intervals-output` if no unit has an interval. Keep the work directory
outside the output directory. The baseline unit replaces the dataset and cache
options for state exposure.

The joined file has what a whole run writes, and its metadata adds `state_groups`,
the record of the groups. `--units` joins a smaller set under another file name.
`python -m analysis.check_scenario_groups` compares the two routes on one file.
The July inputs run on the whole file only.

### Run your own scenarios in groups

Save a JSON list of 1 to 59 scenarios as `cases.json`. The baseline runs separately.

```json
[{"key": "fast growth", "scenario": {"name": "Fast growth", "annual_gdp_growth": 0.03,
                                     "target_labor_share": 0.5, "inequality": "explicit",
                                     "explicit_lambda": 1.1},
  "capital_income_vars": ["long_term_capital_gains", "taxable_interest_income"]}]
```

Each entry needs a unique key and a scenario with `name`, `annual_gdp_growth` and
`target_labor_share`. You can set any other field of `AIScenario`, such as
`baseline_labor_share`. A field you leave out takes its default.
Omit `capital_income_vars` for all of `CAPITAL_INCOME_VARS`, or list a nonempty
subset once each. The model uses its own variable order.

Keys and names take 1 to 80 letters, digits, spaces or `_ - . / : %`. Avoid
leading or trailing spaces and runs of five or more digits, decimals included. A key
can't be `baseline` or start with `realization:` or `capital_scope:`.

```bash
python -m analysis.national_constants --study ai_scenarios --scenarios cases.json \
    --dataset PATH.h5 --work-dir DIR --output OUT/constants.json
python -m analysis.run_scenario_unit --scenarios cases.json --unit baseline \
    --dataset PATH.h5 --work-dir DIR --constants OUT/constants.json --output OUT/base.json
python -m analysis.run_scenario_unit --scenarios cases.json --unit "fast growth" \
    --dataset PATH.h5 --work-dir DIR --constants OUT/constants.json --output OUT/fast.json
python -m analysis.join_scenario_units OUT/results.json OUT/base.json OUT/fast.json \
    --scenarios cases.json
```

Run one unit per key. The join keeps file order. To select a subset, pass
`--units` with the baseline and selected keys separated by commas. You can use
`--intervals` on scenario units and `--intervals-output` on the join. The join
reserves `ai_scenarios.json` and `--transfer-output` for the published study.

The joined file keeps the published study's description and Budget Lab version.
Describe the scenarios you ran in your own text. The website cannot read this
file. Don't pass it to `compute_state_exposure`, which picks the published rows by
label, such as `Rapid / proportional`, and doesn't check their inputs. Running on
this repository's GitHub publishes the file's keys and numbers.

The unit tests need no PolicyEngine install:

```bash
pytest analysis/tests/test_ai_scenarios.py -q
```
