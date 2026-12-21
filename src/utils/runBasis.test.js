import { readFileSync } from "node:fs";
import { join } from "node:path";

import aiScenariosData from "../data/aiScenariosData.json";
import usShiftSweepData from "../data/shiftSweepData.json";
import ukShiftSweepData from "../data/ukShiftSweepData.json";
import {
  SCENARIO_CAPITAL,
  SCENARIO_REVENUE,
  SWEEP_CAPITAL_US,
  sweepCapitalBasis,
  sweepRevenueBasis,
  scenarioInputsVintage,
  sweepAsOf,
  longDate,
  US_SWEEP_RUN_DATES,
} from "./runBasis";

// The run lines' phrases are claims about each run. These tests check them
// against the run's own record, so a rerun that changes what a run counts
// fails here until the phrase changes too.

test("the sweep's capital phrase matches the capital income its run moves", () => {
  const description = usShiftSweepData.metadata.description;
  for (const item of [
    "long- and short-term capital gains",
    "taxable interest",
    "qualified and non-qualified dividends",
    "rental income",
  ]) {
    expect(description).toContain(item);
  }
  for (const item of ["partnership", "pension", "IRA"]) {
    expect(description).not.toContain(item);
  }
  expect(sweepCapitalBasis(usShiftSweepData)).toBe(SWEEP_CAPITAL_US);
});

test("the scenarios' capital phrase matches their capital income variables", () => {
  expect([...aiScenariosData.metadata.capitalIncomeVars].sort()).toEqual(
    [
      "long_term_capital_gains",
      "short_term_capital_gains",
      "taxable_interest_income",
      "qualified_dividend_income",
      "non_qualified_dividend_income",
      "rental_income",
      "partnership_s_corp_income",
      "taxable_pension_income",
      "taxable_ira_distributions",
    ].sort(),
  );
  expect(SCENARIO_CAPITAL).toContain("taxable pensions, IRA distributions");
  expect(SCENARIO_CAPITAL).toContain(
    "a quarter of partnership and S corporation income",
  );
});

test("the scenarios' revenue leaves out health coverage, as their phrase says", () => {
  expect(SCENARIO_REVENUE).toBe("net revenue leaves out health coverage");
  for (const row of aiScenariosData.scenarios) {
    expect(Object.keys(row).filter((key) => /health/i.test(key))).toEqual([]);
  }
});

// The cards export one revenue total, so the test checks it against the run's
// own record: the run computed no change in health coverage, and each card's
// total is that run's total.
test("the scenario run counts no health coverage change in its revenue", () => {
  const outputs = JSON.parse(
    readFileSync(
      join(process.cwd(), "analysis/outputs/ai_scenarios.json"),
      "utf8",
    ),
  );
  const rows = [
    ...outputs.scenarios,
    ...Object.values(outputs.sensitivities).flat(),
  ];
  expect(rows.length).toBeGreaterThan(12);
  expect(rows.every((row) => row.health_benefits_change_b === 0)).toBe(true);
  for (const card of aiScenariosData.scenarios) {
    const matches = outputs.scenarios.filter(
      ({ scenario }) =>
        scenario.name === card.name &&
        scenario.inequality === card.inequality &&
        Boolean(scenario.hold_shares_fixed) === Boolean(card.holdSharesFixed) &&
        scenario.realization_rate === card.realizationRate,
    );
    expect(matches.map((row) => row.total_rev_change_b)).toEqual([
      card.revenueChange,
    ]);
  }
  // A zero health diagnostic alone can't show health stayed out of the
  // totals. Rebuild each total as analysis/fiscal.py does (household taxes
  // plus employer payroll, less refundable credits and benefits), and check
  // that taxes less transfers equal the fall in market income net of net
  // income, which leaves health coverage out in these runs.
  for (const row of rows) {
    const transfers = row.refundable_credits_change_b + row.benefits_change_b;
    expect(
      row.household_tax_change_b + row.employer_payroll_change_b - transfers,
    ).toBeCloseTo(row.total_rev_change_b, 6);
    expect(row.household_tax_change_b - transfers).toBeCloseTo(
      row.market_income_change_b - row.net_income_change_b,
      3,
    );
  }
});

test("the US sweep counts health coverage and says so; the UK line names neither basis", () => {
  expect(
    usShiftSweepData.scenarios.every(
      (row) => row.federal_health_change_b != null,
    ),
  ).toBe(true);
  expect(sweepRevenueBasis(usShiftSweepData)).toBe(
    "net revenue counts health coverage",
  );
  expect(sweepCapitalBasis(ukShiftSweepData)).toBeNull();
  expect(sweepRevenueBasis(ukShiftSweepData)).toBeNull();
});

test("the live US sweep's run line dates its run", () => {
  // A rerun writes metadata.run_date, as the 19 December sweep does; the
  // 14 December sweep was dated by its commit.
  const metadata = usShiftSweepData.metadata;
  expect(
    longDate(metadata.run_date) ?? US_SWEEP_RUN_DATES[metadata.code_commit],
  ).toBeTruthy();
  expect(sweepAsOf(usShiftSweepData)).toBe("Results as of 19 December 2026.");
  expect(sweepAsOf(ukShiftSweepData)).toBe("Results as of May 2026.");
});

test("a sweep that records its run date dates itself", () => {
  expect(longDate("2026-12-20")).toBe("20 December 2026");
  expect(longDate("2026-02-05")).toBe("5 February 2026");
  expect(longDate("2026-13-01")).toBeNull();
  expect(longDate(undefined)).toBeNull();
  expect(
    sweepAsOf({ metadata: { code_commit: "unknown", run_date: "2026-12-20" } }),
  ).toBe("Results as of 20 December 2026.");
  expect(sweepAsOf({ metadata: { code_commit: "unknown" } })).toBeNull();
});

test("the scenarios' inputs phrase names the calibration and the run's date", () => {
  expect(scenarioInputsVintage({})).toBe(
    "inputs from the Budget Lab's July 2026 calibration, run in September 2026, before the Budget Lab revised those inputs on 9 October 2026",
  );
  expect(
    scenarioInputsVintage({
      budgetLabVersion: "v1.0.1",
      runDate: "2026-12-22",
    }),
  ).toBe(
    "inputs from the Budget Lab's October 2026 calibration, run on 22 December 2026",
  );
  expect(scenarioInputsVintage({ budgetLabVersion: "v1.0.1" })).toBe(
    "inputs from the Budget Lab's October 2026 calibration",
  );
});
