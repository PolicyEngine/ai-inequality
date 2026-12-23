import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import aiScenariosData from "../data/aiScenariosData.json";
import incomeDistributionData from "../data/incomeDistributionData.json";
import usShiftSweepData from "../data/shiftSweepData.json";
import { forecastBand } from "../utils/forecastEquivalence";
import {
  dataLabel,
  microcosmBuildLabel,
  policyEngineLabel,
} from "../utils/modelMetadata";
import { longDate } from "../utils/runBasis";
import IncomeShift from "./IncomeShift";
import PolicyAnalysis from "./PolicyAnalysis";
import { otherRunNote } from "../components/BaselineDistributionSummary";

// The US income-shift page shows results from separate runs: the forecast
// scenarios (2030), the shift sweep (2026) and, for one column of the
// baseline distribution table, an earlier distribution export. Each section
// names its run, and every number these tests expect comes from the data
// files, so a rerun changes the page and the tests together.

function renderUs() {
  render(
    <MemoryRouter initialEntries={["/income-shift"]}>
      <IncomeShift />
    </MemoryRouter>,
  );
  return document.body.textContent;
}

const sweepMeta = usShiftSweepData.metadata;
const scenarioMeta = aiScenariosData.metadata;

function billions(value) {
  const whole = Math.round(Math.abs(value)).toLocaleString("en-US");
  return `${value >= 0 ? "+" : "\u2212"}$${whole}B`;
}

function trough(field) {
  return usShiftSweepData.scenarios.reduce((min, row) =>
    row[field] < min[field] ? row : min,
  );
}

test("names models by their country package, never the policyengine.py wrapper", () => {
  const text = renderUs();
  expect(text).not.toContain(`PolicyEngine ${sweepMeta.policyengine_version}`);
  expect(text).not.toContain(
    `PolicyEngine ${scenarioMeta.policyengineVersion}`,
  );
  expect(policyEngineLabel(sweepMeta)).toBe(
    `policyengine-us ${sweepMeta.country_model_version}`,
  );
  expect(policyEngineLabel(scenarioMeta)).toBe(
    `policyengine-us ${scenarioMeta.countryModelVersion}`,
  );
});

test("the Model card names both runs and both baselines", () => {
  const text = renderUs();
  const baseline = usShiftSweepData.scenarios.find((s) => s.shift_pct === 0);
  expect(text).toContain(
    `The scenarios run ${policyEngineLabel(scenarioMeta)} on ${microcosmBuildLabel(
      scenarioMeta.certifiedDataBuildId,
    )} for ${aiScenariosData.year}.`,
  );
  expect(text).toContain(
    `The shift experiment runs ${policyEngineLabel(sweepMeta)} on ${dataLabel(
      sweepMeta,
    )} for ${usShiftSweepData.metadata.year}.`,
  );
  expect(text).toContain(
    `SPM poverty is ${(aiScenariosData.baseline.povertyRate * 100).toFixed(
      1,
    )}% in the ${aiScenariosData.year} run and ${(
      baseline.spm_poverty_rate * 100
    ).toFixed(1)}% in the ${usShiftSweepData.metadata.year} run.`,
  );
});

test("each run section carries one run line with its year, model, data and bases", () => {
  renderUs();
  const lines = [...document.querySelectorAll(".run-line")].map(
    (line) => line.textContent,
  );
  expect(lines).toEqual([
    `Run: ${aiScenariosData.year} · ${policyEngineLabel(
      scenarioMeta,
    )} · ${dataLabel(scenarioMeta)} · capital income: capital gains, taxable interest, dividends, rent, taxable pensions, taxable IRA distributions and a quarter of positive partnership and S corporation income · net revenue leaves out health coverage · inputs from the Budget Lab's October 2026 calibration, run on ${longDate(scenarioMeta.runDate)}.`,
    `Run: ${usShiftSweepData.metadata.year} · ${policyEngineLabel(
      sweepMeta,
    )} · ${dataLabel(sweepMeta)} · capital income: capital gains, taxable interest, dividends and rent · net revenue counts health coverage.`,
  ]);
});

test("the sweep's data label hides the release id", () => {
  expect(dataLabel(sweepMeta)).toBe("Microcosm US 2024 (national release)");
  expect(renderUs()).not.toMatch(/populace/i);
});

test("the revenue tile gives the trough with and without health coverage", () => {
  const text = renderUs();
  const withHealth = trough("total_rev_change_b");
  const withoutHealth = trough("total_rev_change_excluding_health_b");
  expect(text).toContain(
    `Counting the rise in health coverage spending, the change in net revenue bottoms out at ${billions(
      withHealth.total_rev_change_b,
    )} at a ${withHealth.shift_pct}% shift under current law. Leaving health coverage out, as the forecast scenarios do, it bottoms out at ${billions(
      withoutHealth.total_rev_change_excluding_health_b,
    )} at a ${withoutHealth.shift_pct}% shift.`,
  );
  expect(text).toContain(
    `Shift experiment results, ${usShiftSweepData.metadata.year}`,
  );
});

test("the sweep's scale note ties the largest forecast to the sliver in the scenarios' own numbers", () => {
  const text = renderUs();
  const { tilt } = forecastBand(aiScenariosData);
  const dollars = (value) => `$${Math.abs(value).toFixed(0)}B`;
  expect(text).toContain("The match covers labor income only.");
  // Rapid labor income rises against the CBO baseline, so the note compares it
  // with fixed shares and never says households lose it.
  expect(text).not.toContain("labor income households lose");
  expect(text).toContain(
    "at the economy-wide capital rate rather than by the amount the tilt takes from labor income.",
  );
  expect(text).toContain(
    `Take ${tilt.name} with proportional wage changes and new capital income realized at today's rate, the cards' default. Against the same growth with factor shares held fixed, the tilt lowers household market income by ${dollars(
      tilt.marketIncomeCostB,
    )} and net revenue by ${dollars(tilt.revenueCostB)} in ${
      tilt.year
    }, leaving revenue up ${dollars(
      tilt.tiltedRevenueB,
    )} on a basis that leaves out health coverage.`,
  );
  // The card for the same scenario shows the same revenue figure.
  const card = aiScenariosData.scenarios.find(
    (row) =>
      row.name === tilt.name &&
      row.inequality === "proportional" &&
      !row.holdSharesFixed,
  );
  expect(card.revenueChange).toBe(tilt.tiltedRevenueB);
  expect(card.realizationRate).toBe(1);
});

test("the scale note measures labor income against fixed shares and points at shading only where a chart draws it", () => {
  const text = renderUs();
  expect(text).toContain(
    "For scale: compared with the same growth at fixed factor shares, the tilt economists forecast for 2030 in each scenario lowers labor income by the same share as shifting",
  );
  // The economists' forecasts assume each pace of AI adoption, so no copy says
  // anyone expects all three.
  expect(text).toContain(
    "First, we score three AI futures, built from economists' forecasts for slow, moderate and rapid AI adoption, through the full tax and benefit system. Then we shift 0–100% of",
  );
  expect(text).not.toMatch(/forecasters (actually )?expect/);
  expect(text).toContain("the shaded sliver at the left edge.");
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body.textContent).toContain("For scale:");
  expect(document.body.textContent).not.toContain("shaded sliver");
});

test("the baseline distribution table names the run its capital column comes from", () => {
  const text = renderUs();
  if (sweepMeta.baseline_facts?.positive_capital_top_10_share != null) {
    expect(text).not.toContain("comes from an earlier run");
    return;
  }
  expect(text).toContain(
    `The positive capital income column comes from an earlier run, ${policyEngineLabel(
      incomeDistributionData.source,
    )} on PolicyEngine's earlier US microdata.`,
  );
});

test("the table still flags the earlier run when that run records no source", () => {
  if (sweepMeta.baseline_facts?.positive_capital_top_10_share != null) return;
  const { source: _source, ...withoutSource } = incomeDistributionData;
  expect(otherRunNote(usShiftSweepData, withoutSource)).toBe(
    "The positive capital income column comes from an earlier run than the market and net income columns.",
  );
});

test("the policy-analysis page names the run behind each part", () => {
  render(
    <MemoryRouter initialEntries={["/policy-analysis"]}>
      <PolicyAnalysis />
    </MemoryRouter>,
  );
  const text = document.body.textContent;
  const earlier = policyEngineLabel(incomeDistributionData.source);
  expect(text).toContain(
    `The baseline facts, the health coverage figures and the shift experiment come from ${policyEngineLabel(
      sweepMeta,
    )} on ${dataLabel(sweepMeta)} for 2026.`,
  );
  expect(text).toContain(
    `The current income distribution chart comes from an earlier run, ${earlier}.`,
  );
  expect(
    [...document.querySelectorAll(".run-line")].map((node) => node.textContent),
  ).toContain(`Run: ${incomeDistributionData.year} · ${earlier}.`);
  expect(text).not.toContain("Results shown here come from");
});

test("both pages render and still flag the earlier run when the distribution export records no source", () => {
  const saved = incomeDistributionData.source;
  delete incomeDistributionData.source;
  try {
    const { unmount } = render(
      <MemoryRouter initialEntries={["/policy-analysis"]}>
        <PolicyAnalysis />
      </MemoryRouter>,
    );
    const text = document.body.textContent;
    expect(text).toContain(
      "The current income distribution chart comes from an earlier run.",
    );
    expect(text).not.toContain("version unavailable");
    unmount();
    const income = renderUs();
    if (sweepMeta.baseline_facts?.positive_capital_top_10_share == null) {
      expect(income).toContain(
        "The positive capital income column comes from an earlier run than the market and net income columns.",
      );
    }
  } finally {
    incomeDistributionData.source = saved;
  }
});

test("the US sweep's run line dates its run on both pages", () => {
  expect(renderUs()).toContain(
    "Results as of 10 December 2026.",
  );
  document.body.innerHTML = "";
  render(
    <MemoryRouter initialEntries={["/policy-analysis"]}>
      <PolicyAnalysis />
    </MemoryRouter>,
  );
  expect(document.body.textContent).toContain(
    "Results as of 10 December 2026.",
  );
});
