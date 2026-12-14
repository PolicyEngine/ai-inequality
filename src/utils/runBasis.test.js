import aiScenariosData from "../data/aiScenariosData.json";
import usShiftSweepData from "../data/shiftSweepData.json";
import ukShiftSweepData from "../data/ukShiftSweepData.json";
import {
  SCENARIO_CAPITAL,
  SCENARIO_REVENUE,
  SWEEP_CAPITAL_US,
  sweepCapitalBasis,
  sweepRevenueBasis,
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
