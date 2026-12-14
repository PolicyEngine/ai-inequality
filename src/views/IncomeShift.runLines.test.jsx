import { render } from "@testing-library/react";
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
import IncomeShift from "./IncomeShift";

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
  return `${value >= 0 ? "+" : "-"}$${Math.abs(value).toFixed(0)}B`;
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
    )} · ${dataLabel(scenarioMeta)} · capital income: capital gains, interest, dividends, rent, taxable pensions, IRA distributions and a quarter of partnership and S corporation income · net revenue leaves out health coverage · inputs from the Budget Lab's July 2026 calibration.`,
    `Run: ${usShiftSweepData.metadata.year} · ${policyEngineLabel(
      sweepMeta,
    )} · ${dataLabel(sweepMeta)} · capital income: capital gains, interest, dividends and rent · net revenue counts health coverage.`,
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
  expect(text).toContain(
    `Under ${tilt.name}, against the same growth with factor shares held fixed, the tilt lowers household market income by ${dollars(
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
    )} on ${dataLabel(incomeDistributionData.source)}.`,
  );
});
