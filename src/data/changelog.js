// The changelog page's text. Changelog.test.jsx checks each figure in the
// table against the memo's own revision table and comparison.
export const changelogMarkdown = `# Changelog

We list changes to this site's results here, starting on December 23, 2026.

## December 26, 2026: US income shift results by version

The [income shift](/income-shift) and [policy analysis](/policy-analysis) pages
now list the main US results of each published version of the experiment, with
its model and data. The table replaces the note about the data, and no result
changed.

The table starts with the version of November 17, 2026, the first to count
health coverage in net revenue. Between that version and the one of December 10,
the loss of net revenue at a 10% shift fell from $195B to $158B. Health coverage
spending, which rises less in the newer version, accounts for $34B of the $37B
difference. Both the model and the data changed between the two, and we haven't
measured how much each contributes.

## December 23, 2026: 2030 AI scenarios and Budget Lab memo

We replaced the 2030 estimates in the AI scenarios on the
[income shift page](/income-shift) and in the [Budget Lab memo](/budget-lab).
The table shows Rapid, our fastest-growth scenario, when income shifts toward capital and the
spread of wages stays the same.

| 2030 estimate, Rapid | Before | Now |
| --- | --- | --- |
| Government revenue, net of benefits | +$211B | +$273B |
| Poverty rate, percentage points | +0.11 | −0.17 |
| Revenue if households realized none of the new capital income | −$60B | +$27B |

Three conclusions reverse:

- Rapid now lowers poverty slightly, where we had reported a small rise.
- Rapid now raises revenue even if households realize none of the new capital
  income, where we had reported a loss.
- The choice between Rapid and Slow, our slowest-growth scenario, now moves
  revenue more than whether households realize all or none of the new capital
  income. We had reported the reverse.

**Why they changed.** Most of the difference comes from the Budget Lab, which
corrected its inputs on October 9, 2026. In Rapid, the labor share it
gives for 2030 rises from 51.3% to 52.0% of business output, still below the
55.5% that the scenario starts from. We now estimate that total labor
income ends 0.41% above the Congressional Budget Office's path, where we had
reported 0.94% below. We also fixed three errors in our own
code:

- We had calculated a few benefits, such as TANF, from workers' earnings before
  the scenario changed them.
- We had left self-employment income from some service businesses, such as law
  and medical practices, unchanged.
- We had counted Massachusetts's cash assistance twice.

**Comparison with the Budget Lab.** We had set our full-year totals beside the
Budget Lab's fiscal-year receipts. We now compare full years. When wages spread
out, our total exceeds theirs by 20%, where we had reported 40%. Both figures
add the Budget Lab's corporate tax estimate to each side.

**Data and model.** We ran the new scenarios on December 22, 2026, with
policyengine-us 1.764.6 and Microcosm's US data build of July 28, 2026. The
earlier estimates used the same model version and data. Both contain errors that
we haven't fixed in these results. The memo describes them under Limits, and we
plan to rerun the scenarios on corrected data.

**The income shift experiment.** We haven't rerun it, and its figures didn't
change. We changed what the [income shift](/income-shift) and
[policy analysis](/policy-analysis) pages say about the US results:

- A note beside the results names errors in the data behind them.
- Both pages say that the US run leaves out self-employment income from the same
  service businesses.
- We removed a sentence that said current law dampens the rise in inequality. At
  a 100% shift, the Gini index rises 0.302 with taxes and benefits and 0.303
  without them. Neither figure counts the value of health coverage such as
  Medicaid. That gap is too small to support the sentence. In [a
  test](https://github.com/PolicyEngine/ai-inequality/blob/main/analysis/outputs/shift_sep_test.json)
  on policyengine-us 2.238.11, we cut withdrawals from simplified employee
  pensions, which our data overstate, and the order reversed at a 100% shift. At a
  10% or 50% shift, taxes and benefits still dampened the rise. When we count
  health coverage, they dampen it at every shift, in our results and in the test.
- The income shift page now says that the fifth and sixth deciles each lose about
  half of their net income at a 100% shift. It had named only the fifth, which
  loses more in our results. In the same test, the sixth loses more.

The memo sets more of the old and new estimates side by side under Revision.
`;
