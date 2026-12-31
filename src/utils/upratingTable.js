import Papa from "papaparse";

import formulaLines from "../data/upratingFormulaLines.json";
import { POLICYENGINE_US_SNAPSHOT } from "./policyengineUsSource";

// scripts/generate_uprating_table.py writes this table from the pinned
// PolicyEngine-US release: a row for each parameter file whose values grow
// over time and for each variable whose uprating is set.
export const UPRATING_TABLE_PATH = "/data/uprating_analysis.csv";
// The page asks for the table under the commit its bundle pins, so a browser
// or CDN cache that still holds another release's table misses.
export const UPRATING_TABLE_QUERY = `?commit=${POLICYENGINE_US_SNAPSHOT.commit}`;

// The generator's COLUMNS and row types. A parameter file may have no
// description; every row has a value in each other column.
export const UPRATING_COLUMNS = [
  "type",
  "uprating_category",
  "path",
  "file_path",
  "uprating",
  "description",
];
const ROW_TYPES = ["parameter", "variable"];
const REQUIRED_VALUES = UPRATING_COLUMNS.filter(
  (column) => column !== "description",
);

// The table's rows, or an error that names what the page can't read: the
// page counts and groups every row by these columns, so a table that lacks
// one shows an error instead of wrong counts.
export function parseUpratingTable(text) {
  const { data, errors, meta } = Papa.parse(text, {
    header: true,
    skipEmptyLines: true,
  });
  if (errors.length) {
    const [{ row, message }] = errors;
    throw new Error(
      row === undefined
        ? `Uprating table: ${message}`
        : `Uprating table row ${row}: ${message}`,
    );
  }
  const repeated = Object.values(meta.renamedHeaders ?? {}).filter((column) =>
    UPRATING_COLUMNS.includes(column),
  );
  if (repeated.length) {
    throw new Error(`Uprating table repeats columns: ${repeated.join(", ")}`);
  }
  const missing = UPRATING_COLUMNS.filter(
    (column) => !meta.fields.includes(column),
  );
  if (missing.length) {
    throw new Error(`Uprating table lacks columns: ${missing.join(", ")}`);
  }
  if (!data.length) throw new Error("Uprating table has no rows");
  data.forEach((row, index) => {
    if (!ROW_TYPES.includes(row.type)) {
      throw new Error(
        `Uprating table row ${index}: unknown type "${row.type}"`,
      );
    }
    const empty = REQUIRED_VALUES.filter((column) => !row[column]?.trim());
    if (empty.length) {
      throw new Error(`Uprating table row ${index}: no ${empty.join(", ")}`);
    }
  });
  return data;
}

// The generator joins a file's uprating specs with SPEC_SEPARATOR and writes
// a value that a formula in PolicyEngine-US grows as "<series> via <function>",
// naming a function in FORMULA_MODULE. The series names the index that grows
// the value or, for a step that copies another parameter, that parameter. Its
// SPEC_SEPARATOR, FORMULA_SEPARATOR and EXTENSIONS_MODULE must match these.
export const FORMULA_MODULE =
  "policyengine_us/parameters/uprating_extensions.py";
const SPEC_SEPARATOR = "; ";
const FORMULA_SPEC = /^(\S+) via ([A-Za-z_]\w*)$/;

// The formulas that grow a row's values, as [{ series, step }].
export function formulaSteps(row) {
  return (row?.uprating ?? "")
    .split(SPEC_SEPARATOR)
    .map((spec) => FORMULA_SPEC.exec(spec))
    .filter(Boolean)
    .map(([, series, step]) => ({ series, step }));
}

// The generator also writes, for each formula row, the lines of FORMULA_MODULE
// whose call grows it, as a GitHub line anchor such as "L120-L131".
export const FORMULA_LINES = formulaLines;

// A formula row's link to the lines that grow it, at the pinned commit, or
// null for a row no formula grows. Only the paths FORMULA_LINES lists count,
// so a path such as "constructor" gets no anchor from Object.prototype.
export function formulaSourceUrl(row) {
  if (!formulaSteps(row).length) return null;
  const { repository, commit } = POLICYENGINE_US_SNAPSHOT;
  const lines = Object.prototype.hasOwnProperty.call(
    FORMULA_LINES.lines,
    row.path,
  )
    ? FORMULA_LINES.lines[row.path]
    : null;
  const anchor = lines ? `#${lines}` : "";
  return `https://github.com/${repository}/blob/${commit}/${FORMULA_MODULE}${anchor}`;
}

const among =
  (...categories) =>
  (category) =>
    categories.includes(category);

// The cards on /research group the generator's categories by the index
// family that drives them. A category no card claims falls to OTHER_CARD,
// which lists it by name, so a new release's categories still show.
export const UPRATING_CARDS = [
  {
    id: "chained-cpi-u",
    title: "Chained CPI-U",
    includes: among("IRS chained CPI-U", "Chained CPI-U"),
    description:
      "The IRS adjusts federal income tax brackets and many deductions and credits for inflation each year with chained CPI-U. PolicyEngine-US grows them, and many state tax amounts, with the same index.",
    examples: [
      { label: "Federal income tax brackets", path: "gov.irs.income.bracket" },
      {
        label: "Standard deduction",
        path: "gov.irs.deductions.standard.amount",
      },
      { label: "Maximum EITC", path: "gov.irs.credits.eitc.max" },
      {
        label: "HSA contribution limit for family coverage",
        path: "gov.irs.gross_income.health_savings_account_contributions.limit.family",
      },
    ],
  },
  {
    id: "income-by-source",
    title: "CBO income projections",
    includes: (category) => category.startsWith("CBO "),
    description:
      "PolicyEngine-US grows wages, self-employment, farm and rental income, capital gains, dividends, interest, pensions, alimony, Social Security benefits and unemployment compensation in its microdata with the IRS's total for each, per person. It extends those totals with CBO's projections. The default for other dollar inputs is CBO's projection of adjusted gross income per person.",
    examples: [
      { label: "Employment income", path: "employment_income_before_lsr" },
      {
        label: "Long-term capital gains",
        path: "long_term_capital_gains_before_response",
      },
      { label: "Qualified dividends", path: "qualified_dividend_income" },
      {
        label: "Social Security retirement benefits",
        path: "social_security_retirement_reported",
      },
      { label: "Unemployment compensation", path: "unemployment_compensation" },
    ],
  },
  {
    id: "cpi-u",
    title: "CPI-U",
    includes: among(
      "CPI-U",
      "CPI-U less food and energy",
      "SNAP (CPI-U)",
      "Head Start spending (CPI-U)",
      "Prior-year CPI-U (poverty guidelines and state amounts)",
    ),
    description:
      "PolicyEngine-US grows the federal poverty guidelines, SNAP, WIC and school meal amounts, the federal Medicaid long-term care limits on home equity and on what a spouse at home keeps, and several state and city tax amounts with CPI-U. It grows many other household expenses, assets and debts, such as electricity, mortgage interest, auto loans and bank balances, with the same index. It grows rent before housing assistance, child care, tuition, and water and phone bills with CPI-U excluding food and energy.",
    examples: [
      { label: "Federal poverty guidelines", path: "gov.hhs.fpg" },
      {
        label: "Medicaid minimum home equity limit",
        path: "gov.hhs.medicaid.eligibility.long_term_care.home_equity.minimum_limit",
      },
      {
        label: "SNAP standard deduction",
        path: "gov.usda.snap.income.deductions.standard",
      },
      { label: "WIC benefit values", path: "gov.usda.wic.value" },
      {
        label: "Arkansas standard deduction",
        path: "gov.states.ar.tax.income.deductions.standard",
      },
      { label: "Home mortgage interest", path: "home_mortgage_interest" },
    ],
  },
  {
    id: "california-cpi",
    title: "California CPI",
    includes: among("California CPI"),
    description:
      "PolicyEngine-US grows California's income tax brackets, standard deduction, exemptions and credits with the California CPI, which it projects with chained CPI-U.",
    examples: [
      {
        label: "California income tax brackets for single filers",
        path: "gov.states.ca.tax.income.rates.single",
      },
      {
        label: "California standard deduction",
        path: "gov.states.ca.tax.income.deductions.standard.amount",
      },
    ],
  },
  {
    id: "cpi-w-and-wages",
    title: "CPI-W and wages",
    includes: among(
      "Social Security (CPI-W)",
      "CPI-W",
      "National average wage index",
    ),
    description:
      "Each year, under the Social Security Act, the Commissioner of Social Security compares consumer prices from July through September with those in the July-to-September quarter that set the last cost-of-living raise. If a law's raise of all benefits took effect between those two quarters, in a quarter outside July through September, the Commissioner compares prices with the latest such quarter instead. When Social Security's trust funds start the year holding less than a fifth of that year's payouts, the Commissioner uses the rise in average wages instead if wages rose less. If the chosen rise, rounded to a tenth of a percent, comes to more than zero, the Commissioner raises the amounts that benefits are figured from by that percentage from December. The Commissioner rounds each raised amount down to a multiple of 10 cents, then rounds each monthly benefit figured from those amounts down to a whole dollar. When wages held down or blocked a raise, the Commissioner adds catch-up raises to later cost-of-living raises in years when the trust funds start out holding more than 32 percent of that year's payouts. The Commissioner cuts a catch-up as far as needed to keep the trust funds holding at least 32 percent of payouts through the next year. In the year after Congress enacts a law raising all benefits, and in the year after such a raise takes effect, the Commissioner makes no cost-of-living raise. With each cost-of-living raise, the federal payment rates of Supplemental Security Income (SSI) first get back what earlier rounding cut from them. They then rise by the same percentage or, when wages set that percentage, by the price rise if it is greater. Each rate rounds down to a whole dollar a month. PolicyEngine-US measures prices with CPI-W, which it projects past the latest data with CBO's forecast of CPI-U, and grows SSI's federal payment rates, state supplements and veterans benefits with that index. It grows the Social Security benefits in its microdata with the IRS's total of those benefits per person instead, which it extends with CBO's projections. It grows the payroll tax cap, the bend points in Social Security's benefit formula and other wage-indexed amounts with the national average wage index.",
    examples: [
      {
        label: "Maximum federal SSI payment",
        path: "gov.ssa.ssi.amount.individual",
      },
      { label: "Veterans benefits", path: "veterans_benefits" },
      {
        label: "Social Security payroll tax cap",
        path: "gov.irs.payroll.social_security.cap",
      },
      {
        label: "Bend points in Social Security's benefit formula",
        path: "gov.ssa.social_security.pia.formula_factors",
      },
    ],
  },
  {
    id: "health-costs",
    title: "Health costs",
    includes: among(
      "CMS health spending",
      "ACA benchmark premium",
      "CPI-U medical care",
      "Medical care chained CPI-U",
      "Medicare surcharges (CPI-U and premiums)",
    ),
    description:
      "PolicyEngine-US grows medical expenses, such as prescriptions and emergency room visits, with the out-of-pocket health spending per person that the Centers for Medicare & Medicaid Services (CMS) reports and projects through 2034. It grows most health insurance premiums with the premium per enrollee that CMS reports and projects for employer plans or, for one input, for plans bought outside an employer. From 2035, it moves the growth of these three series toward the Medicare Trustees' long-range rates for health spending per person. Reported Medicare Part B premiums follow the standard premium through the Trustees' 2035 projection, then growth moves toward their long-run rate for Part B spending per enrollee. After 2035, Medicare Part D premiums per enrollee grow at their 2034-2035 rate. For Medicare spending per enrollee, growth moves from the 2031-2032 rate toward the Trustees' long-run Medicare rate after 2034. For Medicare Parts B and D, CPI-U sets the income thresholds for surcharges. The Part B surcharges grow with the standard premium. PolicyEngine-US works out the Part D surcharges from the base beneficiary premium and the percentages in the law. Medicaid cost benchmarks use national health spending per person through 2025 and Medicaid spending per enrollee from 2026. PolicyEngine-US builds ACA benchmark premiums by rating area from KFF premium data, then grows them with KFF's national average benchmark premium, which it extends past 2027 at the average's 2024-2025 growth rate. Long-term care insurance premiums follow medical care CPI-U. The deduction limits use chained medical care CPI-U for August, with projected medical care CPI-U growth after the last observation.",
    examples: [
      { label: "Health insurance premiums", path: "health_insurance_premiums" },
      { label: "Emergency room visit expenses", path: "er_visit_expense" },
      {
        label: "Medicare Part D premiums per enrollee",
        path: "calibration.gov.hhs.medicare.part_d.premiums_per_enrollee",
      },
      {
        label: "ACA benchmark premiums by rating area",
        path: "gov.aca.state_rating_area_cost",
      },
      {
        label: "Cap on deducting long-term care premiums",
        path: "gov.irs.deductions.itemized.medical.long_term_care_premium_limit",
      },
    ],
  },
  {
    id: "population",
    title: "Population",
    includes: among("Population"),
    description:
      "PolicyEngine-US uses CBO's population projections to grow household and family weights, tax return counts, participation in Social Security, SSI and SNAP, and combined Medicaid and CHIP enrollment.",
    examples: [
      { label: "Household weights", path: "household_weight" },
      {
        label: "Tax returns by filing status",
        path: "calibration.gov.irs.soi.returns_by_filing_status",
      },
      {
        label: "SNAP participants",
        path: "calibration.gov.usda.snap.participation",
      },
    ],
  },
];

export const OTHER_CARD = {
  id: "other",
  title: "Other indexes",
  includes: () => true,
  description: "",
  examples: [],
};

// The card each row's category falls in.
export function cardForCategory(category) {
  return UPRATING_CARDS.find((card) => card.includes(category)) ?? OTHER_CARD;
}

// Totals for the table and for each card that holds a row, largest first,
// with OTHER_CARD last. A card's share counts its rows against all rows.
export function summarizeUprating(rows) {
  const tally = new Map(
    [...UPRATING_CARDS, OTHER_CARD].map((card) => [
      card.id,
      { card, parameters: 0, variables: 0, categories: new Map() },
    ]),
  );
  let parameters = 0;
  let variables = 0;
  for (const row of rows) {
    const entry = tally.get(cardForCategory(row.uprating_category).id);
    const isParameter = row.type === "parameter";
    entry[isParameter ? "parameters" : "variables"] += 1;
    if (isParameter) parameters += 1;
    else variables += 1;
    entry.categories.set(
      row.uprating_category,
      (entry.categories.get(row.uprating_category) ?? 0) + 1,
    );
  }
  const total = rows.length;
  const pathsInCard = (card) =>
    new Set(
      rows
        .filter((row) => cardForCategory(row.uprating_category) === card)
        .map((row) => row.path),
    );
  const cards = [...tally.values()]
    .map(({ card, categories, ...counts }) => {
      const count = counts.parameters + counts.variables;
      const present = pathsInCard(card);
      return {
        ...card,
        ...counts,
        count,
        share: total ? count / total : 0,
        categories: [...categories]
          .map(([name, rowsInCategory]) => ({ name, count: rowsInCategory }))
          .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)),
        examples: card.examples.filter((example) => present.has(example.path)),
      };
    })
    .filter((card) => card.count > 0)
    .sort(
      (a, b) =>
        (a.id === OTHER_CARD.id) - (b.id === OTHER_CARD.id) ||
        b.count - a.count,
    );
  return { total, parameters, variables, cards };
}

// "52%", or "<1%" for a share that rounds to zero.
export function formatShare(share) {
  const percent = Math.round(share * 100);
  return percent === 0 && share > 0 ? "<1%" : `${percent}%`;
}

// "1 parameter", "0 parameters" or "2 parameters".
export function counted(count, noun) {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}
