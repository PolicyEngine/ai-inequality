import { countsHealthTanf } from "./sweepRevenue";

// What each US run counts as capital income and as net revenue, for the run
// lines. runBasis.test.js checks each phrase against the run's own record:
// the sweep's metadata.description and the scenarios' capitalIncomeVars.

// analysis/constants.py CAPITAL_INCOME_VARS: long- and short-term capital
// gains, taxable interest, qualified and non-qualified dividends, and rental
// income.
export const SWEEP_CAPITAL_US =
  "capital income: capital gains, interest, dividends and rent";

// analysis/ai_scenarios.py CAPITAL_INCOME_VARS adds taxable pensions, IRA
// distributions and partnership and S corporation income, of which
// PASSTHROUGH_CAPITAL_SHARE (a quarter) counts as capital.
export const SCENARIO_CAPITAL =
  "capital income: capital gains, interest, dividends, rent, taxable pensions, IRA distributions and a quarter of partnership and S corporation income";

export const SCENARIO_REVENUE = "net revenue leaves out health coverage";

// The scenarios take their GDP growth and 2030 labor shares from the Budget
// Lab's calibration of the Karger et al. (2026) survey (the labor shares in
// AIScenarios' SCENARIO_INPUTS). The Budget Lab revised those inputs on 9
// October 2026 (AI-Fiscal v1.0.1, CHANGELOG.md). A run on the revision records
// budgetLabVersion "v1.0.1" and the date it ran. The 26 September 2026 run on
// the July inputs (dd16fee) predates both fields.
export function scenarioInputsVintage(metadata) {
  if (metadata?.budgetLabVersion !== "v1.0.1") {
    return "inputs from the Budget Lab's July 2026 calibration, run in September 2026, before the Budget Lab revised those inputs on 9 October 2026";
  }
  const ran = longDate(metadata.runDate);
  return `inputs from the Budget Lab's October 2026 calibration${ran ? `, run on ${ran}` : ""}`;
}

// Each sweep's "as of" date. The run line beside it names the model version
// (Max, 18 December 2026: "yes as of, and cite the version of the pe
// software"). The UK sweep's figures come from export 1688248 (13 May 2026),
// on policyengine-uk 2.88.14.
export const UK_SWEEP_AS_OF = "May 2026";

// A US sweep dates itself when its metadata records `run_date` (an ISO date,
// "2026-12-20"). #97's sweep predates that field, so its date is keyed by the
// code commit its metadata records (it ran at 0d41e3a on 10 December 2026).
// runBasis.test.js fails when the live sweep has neither.
export const US_SWEEP_RUN_DATES = {
  "0d41e3a17491ab62b971c3e9462aaa75d199bbf1": "10 December 2026",
  // The 14 December rerun behind the income-shift paper (#104).
  "439fca4401c0c08be4c5cf42c7578fdf6ecfbf9b": "14 December 2026",
};

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

// "2026-12-20" -> "20 December 2026"; anything else -> null.
export function longDate(isoDate) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate ?? "");
  if (!match) return null;
  const month = MONTHS[Number(match[2]) - 1];
  return month ? `${Number(match[3])} ${month} ${match[1]}` : null;
}

export function sweepAsOf(sweepData) {
  const metadata = sweepData?.metadata;
  if (!metadata) return null;
  const date =
    metadata.country_id === "uk"
      ? UK_SWEEP_AS_OF
      : (longDate(metadata.run_date) ??
        US_SWEEP_RUN_DATES[metadata.code_commit]);
  return date ? `Results as of ${date}.` : null;
}

// The US sweep's metadata records no country_id; the UK sweep's does.
export function sweepCapitalBasis(sweepData) {
  return sweepData?.metadata?.country_id === "uk" ? null : SWEEP_CAPITAL_US;
}

export function sweepRevenueBasis(sweepData) {
  if (sweepData?.metadata?.country_id === "uk") return null;
  return countsHealthTanf(sweepData)
    ? "net revenue counts health coverage"
    : "net revenue leaves out health coverage";
}
