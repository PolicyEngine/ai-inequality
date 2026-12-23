// The changelog page's text. Changelog.test.jsx checks each figure in the
// table against the memo's own revision table and comparison.
export const changelogMarkdown = `# Changelog

We list changes to this site's results here, starting on December 24, 2026.

## December 24, 2026: 2030 AI scenarios and Budget Lab memo

We replaced the 2030 estimates in the AI scenarios on the
[income shift page](/income-shift) and in the [Budget Lab memo](/budget-lab).
The table shows Rapid, our fastest-growth scenario, when income shifts toward capital and the
spread of wages stays the same.

| 2030 estimate, Rapid | Before | Now |
| --- | --- | --- |
| Government revenue, net of benefits | +$211B | +$273B |
| Poverty rate, percentage points | +0.11 | −0.17 |
| Revenue if households realized none of the new capital income | −$60B | +$27B |

Two conclusions about this scenario reverse. It now lowers poverty slightly, where
we had reported a small rise. It also raises revenue even if households realize
none of the new capital income, where we had reported a loss.

**Why they changed.** Most of the difference comes from the Budget Lab, which
corrected its inputs on October 9, 2026. We also fixed three errors in our own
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

**The income shift experiment.** Its results didn't change. We added a note that
the US run leaves out self-employment income from the same service businesses.

The memo sets more of the old and new estimates side by side under Revision.
`;
