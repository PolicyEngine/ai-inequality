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
`g_Y = (1 + r)^4 / (G_CBO / 1.022) - 1`. CBO's February 2026 projections put
real GDP growth at 2.2% in 2026 and about 1.8% a year after that, and
1.022 × 1.018⁴ = 1.0976. The runner passes the result to the model as the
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
Rapid without pension and IRA distributions. The runner stops unless its
runtime fingerprint, and the dataset checksum that Microcosm's release
manifest declares, match those of the committed
`analysis/outputs/ai_scenarios.json`. The check on the loaded data itself is
that the four reruns and the baseline reproduce the committed figures; the
checks table below reports the gaps.

## Results

<!-- windfall:BEGIN baseline -->
<!-- windfall:END baseline -->

Changes against the 2030 current-law baseline, $B unless noted. Revenue is
government net revenue: taxes, employer payroll tax included, less refundable
credits and benefits. Federal, State and Other taxes split it the way the
site's federal and state charts do, except that they leave out health programs,
as the totals do, and count TANF as State where `household_state_benefits` holds
it and as Federal otherwise, rather than moving it as the charts do. The three add up to Revenue. Federal is federal income tax, workers' Social
Security and Medicare tax, self-employment tax and every employer payroll tax
(federal unemployment tax and the small state and local employer taxes
included), less federal refundable credits and the benefits outside state
benefits. State is state income and use tax less state refundable credits and
state benefits. Other taxes are those no chart band holds: the Additional
Medicare Tax, workers' state payroll taxes, and local and flat taxes. Transfers
is the change in refundable credits and benefits together. Poverty is the SPM
rate, in percentage points. The top 1% share is of household market income.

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

### Sensitivities

<!-- windfall:BEGIN sensitivities -->
<!-- windfall:END sensitivities -->

## Where the model can't follow Windfall

**No one loses a job.** `apply_ai_scenario` moves labor income by rescaling
each person's positive wages and self-employment income; it leaves zero
earnings at zero and never sets positive earnings to zero. Under the
proportional variant every earner's pay moves by the same factor, `1 + g_L`.
So the model turns Windfall's shift away from labor into a change in every
earner's pay: pay grows more slowly than output in every Windfall cell, since
every range lowers the labor share, and falls against the baseline wherever
`g_L` is negative. Windfall instead puts part of the shift on people who lose
work. Its unemployment rate reaches 8–10% by 2030 in Few Winners, 5.5–7.5% in
Open Competition and 4–5% in Slow Uptake, against 4.1% in October 2026. The
table below shows that the weighted number of people with earnings does not
change at the centres; the checks table confirms it for every run.

**Transfers are a lower bound on what unemployment would cost.** Unemployment
compensation is a stored input in policyengine-us 1.764.6, with no formula,
so no scenario changes it; the checks table confirms a zero change in every
run. Windfall's unemployment rises in all three scenarios, most in Few
Winners, so the transfer figures here leave out the unemployment insurance
that rise would pay, by an amount this note does not estimate. SNAP and other
means-tested programs respond only to the pay changes the model produces (TANF
and SNAP's self-employment deduction not even to those; see "What the study
already leaves out"), and a worker who loses a job in Windfall's Few Winners, and claims SNAP and
Medicaid, appears here as an earner whose pay moved with everyone else's. Job
losses would likely add to those programs' costs too, but that is inference,
not a model result: putting the same loss of labor income on fewer people also
leaves more pay with those who keep their jobs, and this note does not
estimate the net effect. Medicaid's change sits outside the totals in any case
(next paragraph).

**Health programs sit outside the totals.** As in the study, Medicaid, CHIP
and ACA premium tax credits are valued but kept out of household net income,
and so out of the revenue and transfer figures above
(`gov.simulation.include_health_benefits_in_net_income` is false). The table
below reports the change in their value, `healthcare_benefit_value`,
separately. Each scenario prices Medicaid enrollees at the baseline's cost per
enrollee, as the site's shift sweep does, so Medicaid spending moves with
enrollment; without that, the model spreads each state's fixed spending over
whoever is enrolled and the Medicaid total cannot change.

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
income. `AI_SCENARIOS.md` discusses each of these.

The study's shock also misses a few formulas. `apply_ai_scenario` sets wages,
self-employment income and the capital income totals, but some formulas read
the stored inputs beneath them and so see pre-shock values: the default TANF
earned-income list and Massachusetts's, Montana's and South Carolina's TANF
lists, SNAP's self-employment deduction, and the pension subtractions of
Arizona, Michigan, Minnesota, Missouri and Oklahoma, and possibly others.
`analysis/labor_inputs.py` fixes the labor part for the site's shift sweep.
Applying it here would stop the reruns reproducing the committed study, so
these runs keep the study's behavior, and their TANF and SNAP changes leave out
part of the response.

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
one simulation per process; a stage's footprint peaked at about 17 GB for the
baseline and SCENARIO_PEAK for a scenario. `HOUSEHOLDS` must be a path outside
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
inputs the current code gives and the reruns of Slow, Moderate and Rapid
reproduce the committed run. `analysis/tests/test_windfall_report.py` fails if
any table here disagrees with that file, and
`analysis/tests/test_windfall_scenarios.py` tests the mapping. Neither test
needs PolicyEngine.
