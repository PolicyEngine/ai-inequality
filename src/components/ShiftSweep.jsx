import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  DefaultLegendContent,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from "recharts";
import { Tooltip } from "../charts/Tooltip";
import { IconArrowsExchange, IconInfoCircle } from "@tabler/icons-react";
import defaultSweepData from "../data/shiftSweepData.json";
import {
  AXIS_LABEL_STYLE,
  AXIS_PROPS,
  AXIS_STYLE,
  BAND_EDGE,
  GAIN,
  GRID_STYLE,
  LEGEND_PROPS,
  LINE,
  LOSS,
  SERIES,
  TEXT,
  ZERO_LINE,
  fitTooltipProps,
} from "../charts/kitTheme";
import { billions } from "../charts/billions";
import BottomTitle from "../charts/BottomTitle";
import { niceTicks } from "../utils/chartTicks";
import {
  countsHealthTanf,
  federalRow,
  stateDeltaRow,
  stateRow,
} from "../utils/sweepRevenue";
import {
  baselineYearLabel,
  predatesHeadStartCorrection,
} from "../utils/modelMetadata";
import {
  sweepCapitalBasis,
  sweepRevenueBasis,
  sweepAsOf,
} from "../utils/runBasis";
import RunLine from "./RunLine";
import { useRovingRadioGroup } from "../utils/useRovingRadioGroup";

const FEDERAL_BUCKETS_US = [
  {
    key: "rev_fed_income_tax_net",
    label: "Net federal income tax (after refundable credits)",
  },
  {
    key: "rev_payroll_all",
    label: "Payroll tax (employee + employer + self-employment)",
  },
  {
    key: "rev_fed_benefits",
    label: "Federal benefits (negated)",
  },
];

const NATIONAL_BUCKETS_UK = [
  {
    key: "rev_fed_income_tax_net",
    label: "Income Tax and Capital Gains Tax",
  },
  {
    key: "rev_payroll_all",
    label: "National Insurance",
  },
  {
    key: "rev_fed_benefits",
    label: "Benefits (negated)",
  },
];

// Bands for runs that count health coverage and TANF (countsHealthTanf).
const FEDERAL_BUCKETS_US_HEALTH_TANF = [
  FEDERAL_BUCKETS_US[0],
  FEDERAL_BUCKETS_US[1],
  {
    key: "rev_fed_benefits",
    label: "Federal benefits other than TANF (negated)",
  },
  {
    key: "rev_fed_health",
    label: "Federal health coverage (negated)",
  },
];

// What the US federal decomposition holds. It adds up its own bands rather
// than taking the all-government total less the states, so some taxes that
// the total counts sit in no chart's bands.
const OUTSIDE_CHART_TAXES_NOTE =
  "We count some taxes, credits and benefits only in the net government revenue total: workers' state payroll taxes such as California's SDI, the Additional Medicare Tax, local taxes on income and occupations, among them New York City's and Maryland's county income taxes, local refundable credits, and Denver's property tax relief.";

const FEDERAL_LINE_NOTE_US = `The payroll band includes employers' state unemployment insurance and other state and local payroll taxes, and the benefits band includes TANF. ${OUTSIDE_CHART_TAXES_NOTE}`;

// Medicare Part D's low-income subsidy, which policyengine-us prices from
// 2.222.0 and analysis/health_tanf.py's FEDERAL_HEALTH counts where a run
// lists it in metadata.health_tanf_programs.federal.
const EXTRA_HELP = "part_d_lis";
const EXTRA_HELP_NAME = "Medicare's Extra Help with Part D drug costs";

// revenueDescriptionUsHealthTanf, above the chart, names the taxes outside the
// charts, so this note leaves them out.
export function federalLineNoteUsHealthTanf(programs) {
  const own = [
    "ACA premium tax credits",
    "the Basic Health Program",
    ...((programs?.federal ?? []).includes(EXTRA_HELP)
      ? [EXTRA_HELP_NAME]
      : []),
  ];
  return `The payroll band includes employers' state unemployment insurance and other state and local payroll taxes. The health band includes what the federal government spends on ${own.join(", ")}, and its matching share of Medicaid, CHIP and the Medicare Savings Programs. Congress sets each state's TANF block grant at a fixed amount, so we charge every change in TANF benefits to the states.`;
}

// Display names for the health programs a state runs on its own, and the state
// that runs each, keyed by the policyengine-us variable that the sweep's
// metadata.health_tanf_programs.state lists (analysis/health_tanf.py's
// STATE_HEALTH).
const OWN_HEALTH_PROGRAMS = {
  co_omnisalud: { name: "OmniSalud", state: "Colorado" },
  or_healthier_oregon_cost: { name: "Healthier Oregon", state: "Oregon" },
};

// Why we leave out each program that metadata.health_tanf_programs.excluded
// lists (analysis/health_tanf.py's EXCLUDED_HEALTH).
const EXCLUDED_HEALTH_PROGRAM_NOTES = {
  co_omnisalud:
    "We don't yet model Colorado's OmniSalud program for the people it covers, so we leave it out.",
};

function joinWithAnd(items) {
  if (items.length < 2) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

// The state a state health program belongs to: each variable starts with its
// state's code, after the "assigned_" that some later releases put in front.
export function healthProgramState(variable) {
  return variable
    .replace(/^assigned_/, "")
    .split("_", 1)[0]
    .toUpperCase();
}

export function stateLineNoteHealthTanf(stateCode, statePrograms = []) {
  const own = statePrograms.filter(
    (variable) => healthProgramState(variable) === stateCode,
  );
  const named = own
    .map((variable) => OWN_HEALTH_PROGRAMS[variable]?.name)
    .filter(Boolean);
  let ownClause = "";
  if (own.length > 0 && named.length === own.length) {
    ownClause = `, and on its own ${named.join(" and ")} ${named.length > 1 ? "programs" : "program"}`;
  } else if (named.length > 0) {
    ownClause = `, and on ${named.join(" and ")} and other health programs it runs on its own`;
  } else if (own.length > 0) {
    ownClause = ", and on health programs it runs on its own";
  }
  return `The health band includes what the state spends on its matching share of Medicaid, CHIP and the Medicare Savings Programs${ownClause}. Where the state covers people whose immigration status bars federal matching, PolicyEngine-US charges it the federal share as well. Congress sets each state's TANF block grant at a fixed amount, so we charge the state every change in its TANF benefits.`;
}

function federalBuckets(countryId, withHealthTanf = false) {
  if (countryId === "uk") return NATIONAL_BUCKETS_UK;
  return withHealthTanf ? FEDERAL_BUCKETS_US_HEALTH_TANF : FEDERAL_BUCKETS_US;
}

const STATE_BUCKETS = [
  {
    key: "rev_state_income_tax_net",
    label: "Net state income tax (after refundable credits)",
  },
  {
    key: "rev_state_benefits",
    label: "State benefits (negated)",
  },
];

// Bands take SERIES by position, so this order gives benefits other than TANF
// and health coverage the colours they have in the federal chart.
const STATE_BUCKETS_HEALTH_TANF = [
  STATE_BUCKETS[0],
  {
    key: "rev_state_tanf",
    label: "TANF (negated)",
  },
  {
    key: "rev_state_benefits",
    label: "State benefits other than TANF (negated)",
  },
  {
    key: "rev_state_health",
    label: "State health coverage (negated)",
  },
];

function stateBuckets(withHealthTanf = false) {
  return withHealthTanf ? STATE_BUCKETS_HEALTH_TANF : STATE_BUCKETS;
}

const FED_INCOME_TAX_BUCKETS = [
  {
    key: "rev_fed_main",
    label: "Main ordinary-rate tax",
  },
  {
    key: "rev_fed_capgains",
    label: "Preferential capital gains / qualified div tax",
  },
  {
    key: "rev_fed_amt",
    label: "Alternative minimum tax",
  },
  {
    key: "rev_fed_niit",
    label: "Net investment income tax (3.8%)",
  },
  {
    key: "rev_fed_nonref",
    label: "Nonrefundable credits reduction (−Δ)",
  },
  {
    key: "rev_fed_other",
    label: "Other (recapture, unreported payroll, retirement penalty)",
  },
];

// Legend names stay in ink; the swatch beside each carries the series colour.
// Recharts colours an area's legend swatch with its stroke, which for a band is
// BAND_EDGE, so a band's swatch takes its fill instead.
function BandLegend(props) {
  const payload = (props.payload ?? []).map((entry) =>
    entry.payload?.stroke === BAND_EDGE.stroke
      ? { ...entry, color: entry.payload.fill }
      : entry,
  );
  return <DefaultLegendContent {...props} payload={payload} />;
}

// Every signed amount in billions on the sweep's axes and tooltips: "-$172B",
// "+$5.3B", with the sign before the currency symbol as the health-coverage
// figures print it. Each chart keeps the decimals it has always printed, and
// amounts keep no thousands separator. A value that isn't a finite number,
// such as one a regenerated data file left out, prints as a dash: billions()
// throws on it, and a throw in a tooltip would empty the page.
export const signedBillions = (
  value,
  { precision = 0, currencySymbol = "$" } = {},
) =>
  Number.isFinite(value)
    ? billions(value, {
        sign: true,
        precision,
        currencySymbol,
        grouping: false,
      })
    : "—";
const axisPctFmt = (value) => {
  const pct = value * 100;
  if (Math.abs(pct) >= 10 || pct === 0) {
    return `${Math.round(pct)}%`;
  }
  return `${pct.toFixed(1)}%`;
};
const shareTooltipFmt = (value) => `${(value * 100).toFixed(1)}%`;
const shareFmt = (value) => {
  const pct = value * 100;
  if (Math.abs(pct) >= 10) {
    return `${pct.toFixed(0)}%`;
  }
  if (Math.abs(pct) >= 1) {
    return `${pct.toFixed(1)}%`;
  }
  return `${pct.toFixed(2)}%`;
};

const PROPORTION_FALLBACK_TICKS = [0, 0.2, 0.4, 0.6, 0.8, 1];

const CONCEPTS = {
  market: {
    label: "Market income",
    description: "pre-tax, pre-transfer household market income",
  },
  net: {
    label: "Net income",
    description: "household net income after taxes and transfers",
  },
};

const REVENUE_DESCRIPTION_US =
  "Net government revenue change = taxes (household tax before refundable credits + employer payroll) minus transfers (refundable credits + benefits), across federal, state and local governments. We leave out health coverage such as Medicaid, CHIP and ACA premium tax credits.";

// The US revenue callout's last sentence: its totals leave out the corporate
// channel. A payload with its own revenue_summary_note (the UK's) skips it.
const CORPORATE_TAX_NOTE_US =
  "PolicyEngine-US doesn't model corporate income tax, so these estimates leave out any change in corporate tax revenue.";

// analysis/uk_shift_sweep.py's net_fiscal_impact totals these and nothing else.
const CORPORATION_TAX_NOTE_UK =
  "These estimates count Income Tax, Capital Gains Tax, National Insurance and household benefits, so they leave out any change in Corporation Tax revenue.";

const REVENUE_DESCRIPTION_US_HEALTH_TANF_REST =
  "PolicyEngine-US prices each Medicaid enrollee from MACPAC's spending per enrollee in their state and cost group, such as children or adults under 65 who aren't disabled. It prices enrollees whose Medicare or employer coverage pays first at less, and scales most enrollees' price by their ACA benchmark premium against others in their state and group, so each new enrollee adds cost. The federal and state charts add up to the total, apart from some taxes, credits and benefits. We count workers' state payroll taxes such as California's SDI, the Additional Medicare Tax, local taxes on income and occupations, among them New York City's and Maryland's county income taxes, local refundable credits, and Denver's property tax relief only in the total.";

// The revenue description once health coverage and TANF count, naming the
// state health programs the run's metadata.health_tanf_programs counts and
// leaves out.
export function revenueDescriptionUsHealthTanf(programs) {
  const { state = [], excluded = [], federal = [] } = programs ?? {};
  const own = state.map((variable) => OWN_HEALTH_PROGRAMS[variable]);
  const counted = [
    "Medicaid",
    "CHIP",
    "the Medicare Savings Programs",
    ...(federal.includes(EXTRA_HELP) ? [EXTRA_HELP_NAME] : []),
    "ACA premium tax credits",
    "the Basic Health Program",
    ...own
      .filter(Boolean)
      .map(({ name, state }) => `${state}'s ${name} program`),
  ];
  if (own.some((program) => !program)) {
    counted.push("other health programs that states run on their own");
  }
  const notes = excluded
    .map((variable) => EXCLUDED_HEALTH_PROGRAM_NOTES[variable])
    .filter(Boolean);
  if (notes.length < excluded.length) {
    notes.push(
      `We leave out ${notes.length ? "other " : ""}state health programs that we don't yet model.`,
    );
  }
  return [
    "Net government revenue change = taxes (household tax before refundable credits + employer payroll) minus transfers (refundable credits + benefits + health coverage), across federal, state and local governments.",
    `We count what governments spend on ${joinWithAnd(counted)}.`,
    ...notes,
    REVENUE_DESCRIPTION_US_HEALTH_TANF_REST,
  ].join(" ");
}

function measuresForMetadata(metadata, withHealthTanf = false) {
  const currencySymbol = metadata.currency_symbol ?? "$";
  return {
    gini: {
      label: "Gini coefficient",
      field: "Gini",
      axisLabel: "Gini coefficient",
      valueFormatter: (value) => value.toFixed(4),
      tooltipFormatter: (value) => value.toFixed(4),
      description:
        "Inequality on a 0-1 scale, where higher values mean income is more concentrated.",
    },
    top10: {
      label: "Top 10% share",
      field: "Top10",
      axisLabel: "Share of income",
      valueFormatter: shareFmt,
      tooltipFormatter: shareTooltipFmt,
      description:
        "Share of household income received by the top 10% of households.",
    },
    top1: {
      label: "Top 1% share",
      field: "Top1",
      axisLabel: "Share of income",
      valueFormatter: shareFmt,
      tooltipFormatter: shareTooltipFmt,
      description:
        "Share of household income received by the top 1% of households.",
    },
    top0_1: {
      label: "Top 0.1% share",
      field: "Top0_1",
      axisLabel: "Share of income",
      valueFormatter: shareFmt,
      tooltipFormatter: shareTooltipFmt,
      description:
        "Share of household income received by the top 0.1% of households.",
    },
    poverty: {
      label:
        metadata.country_id === "uk"
          ? "Poverty rate (AHC)"
          : "SPM poverty rate",
      field: "Poverty",
      dataKey: "poverty",
      axisLabel: "Share of people in poverty",
      valueFormatter: shareFmt,
      tooltipFormatter: shareTooltipFmt,
      description:
        metadata.country_id === "uk"
          ? "Share of people below the UK absolute poverty line, after housing costs."
          : "Share of people with household resources below the Supplemental Poverty Measure threshold.",
    },
    revenue: {
      label: metadata.revenue_label ?? "Net government revenue change",
      field: "Revenue",
      dataKey: "revenue",
      axisLabel:
        metadata.revenue_axis_label ??
        `Change vs baseline (${currencySymbol}B)`,
      valueFormatter: (value) => signedBillions(value, { currencySymbol }),
      tooltipFormatter: (value) =>
        signedBillions(value, { precision: 1, currencySymbol }),
      description:
        metadata.revenue_description ??
        (withHealthTanf
          ? revenueDescriptionUsHealthTanf(metadata.health_tanf_programs)
          : REVENUE_DESCRIPTION_US),
    },
  };
}

const MEASURE_OPTIONS = [
  "gini",
  "top10",
  "top1",
  "top0_1",
  "poverty",
  "revenue",
];
const CONCEPT_OPTIONS = ["market", "net"];

function dataForChart(sweepData) {
  return sweepData.scenarios.map((scenario) => ({
    shift: scenario.shift_pct,
    label: scenario.label,
    marketGini: scenario.market_gini,
    netGini: scenario.net_gini,
    marketTop10: scenario.market_top_10_share,
    marketTop1: scenario.market_top_1_share,
    marketTop0_1: scenario.market_top_0_1_share,
    netTop10: scenario.net_top_10_share,
    netTop1: scenario.net_top_1_share,
    netTop0_1: scenario.net_top_0_1_share,
    // revenue here is fed+state overall — other charts use it; the
    // decomposition chart recomputes the total for the selected
    // jurisdiction.
    revenue: scenario.revenue_change_b,
    poverty: scenario.spm_poverty_rate,
    state_deltas: scenario.state_deltas ?? {},
    // Federal income-tax attribution (signed; nonref is flipped so positive
    // means more tax collected because fewer credits were applied).
    rev_fed_main: scenario.fed_main_rates_change_b ?? 0,
    rev_fed_capgains: scenario.fed_capital_gains_tax_change_b ?? 0,
    rev_fed_amt: scenario.fed_amt_change_b ?? 0,
    rev_fed_niit: scenario.fed_niit_change_b ?? 0,
    rev_fed_nonref: -(scenario.fed_nonrefundable_credits_change_b ?? 0),
    rev_fed_other: scenario.fed_other_income_tax_items_change_b ?? 0,
    _scenario: scenario,
  }));
}

function decompositionDataForJurisdiction(
  chartData,
  jurisdiction,
  withHealthTanf = false,
) {
  return chartData.map((row) => {
    const extras =
      jurisdiction === "federal"
        ? federalRow(row._scenario, withHealthTanf)
        : stateRow(row._scenario, jurisdiction, withHealthTanf);
    return { ...row, ...extras };
  });
}

// Every revenue decomposition chart the page can draw from a sweep file, as
// the page builds it: its bands in stacking order and the rows it reads.
// Tests use it to find the bands the data draws next to each other.
export function decompositionCharts(sweepData) {
  const countryId = sweepData.metadata?.country_id;
  const withHealthTanf = countsHealthTanf(sweepData);
  const chartData = dataForChart(sweepData);
  const charts = [
    {
      name: "federal",
      buckets: federalBuckets(countryId, withHealthTanf),
      rows: decompositionDataForJurisdiction(
        chartData,
        "federal",
        withHealthTanf,
      ),
    },
  ];
  if (countryId === "uk") return charts;
  charts.push({
    name: "federal income tax",
    buckets: FED_INCOME_TAX_BUCKETS,
    rows: chartData,
  });
  const last = sweepData.scenarios[sweepData.scenarios.length - 1];
  for (const code of Object.keys(last?.state_deltas ?? {}).sort()) {
    charts.push({
      name: code,
      buckets: stateBuckets(withHealthTanf),
      rows: decompositionDataForJurisdiction(chartData, code, withHealthTanf),
    });
  }
  return charts;
}

function metricConfig(measures, measureKey, conceptKey) {
  const measure = measures[measureKey];
  if (measureKey === "revenue" || measureKey === "poverty") {
    return measure;
  }

  const concept = CONCEPTS[conceptKey];
  return {
    ...measure,
    label: `${concept.label} ${measure.label}`,
    dataKey: `${conceptKey}${measure.field}`,
    description: `${measure.description} Uses ${concept.description}.`,
  };
}

function yTicksForConfig(config, chartData) {
  const values = chartData
    .map((point) => point[config.dataKey])
    .filter((value) => Number.isFinite(value));

  if (values.length === 0) {
    return config.dataKey === "revenue" ? [0] : PROPORTION_FALLBACK_TICKS;
  }

  const dataMin = Math.min(...values);
  const dataMax = Math.max(...values);

  if (config.dataKey === "revenue") {
    return niceTicks(Math.min(0, dataMin), Math.max(0, dataMax), 6);
  }

  // Proportion measure (Gini, income shares): tighten the Y-axis to the
  // observed range so small sweep-level differences are visible, rather
  // than always spanning the full [0, 1] domain. Pad ~15% on each side
  // and clamp within [0, 1].
  const range = Math.max(dataMax - dataMin, 1e-6);
  const pad = range * 0.15;
  const low = Math.max(0, dataMin - pad);
  const high = Math.min(1, dataMax + pad);
  return niceTicks(low, high, 6);
}

// The size prose prints for an amount in billions: whole billions from $10B
// up, tenths below. It rounds before it picks, so $9.96B prints "$10B".
function proseSize(value) {
  const size = Math.abs(value);
  const tenths = Math.round(size * 10) / 10;
  return tenths >= 10 ? Math.round(size) : tenths;
}

// The amount prose states, with its sign: the words that compare amounts
// ("rises", "its low point") compare what a reader sees, so an amount that
// prints as $0.0B counts as no change.
function proseValue(value) {
  return Math.sign(value) * proseSize(value) || 0;
}

// Billions for prose: "$1,322B", or "$5.3B" under $10B.
function proseBillions(value, currencySymbol = "$") {
  const size = proseSize(value);
  const digits = size >= 10 ? 0 : 1;
  return `${currencySymbol}${size.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}B`;
}

// "at a 50% shift", or "at an 80% shift": "an" before 8, 11, 18 and 80 to 89,
// decimals included, which a reader says with a vowel sound first.
function atShift(shift) {
  const article = /^(8|11|18|8\d)(\.\d+)?$/.test(String(shift)) ? "an" : "a";
  return `at ${article} ${shift}% shift`;
}

// "falls by $969B at a 50% shift and by $2,011B at a 100% shift": each point's
// change from baseline, in order, without repeating a verb. A point that
// prints as $0.0B stays at the baseline, or returns to it after a change.
// Three points take commas: "falls by $195B at a 10% shift, by $969B at a 50%
// shift and by $2,011B at a 100% shift". revenuePath passes three only when
// all three fall, so a dropped verb never comes before a new one.
function revenueChanges(points, currencySymbol) {
  let previous = null;
  const clauses = points.map(({ value, shift }) => {
    const shown = proseValue(value);
    if (shown === 0) {
      const lead =
        previous === "stays"
          ? ""
          : `${previous === null ? "stays at" : "returns to"} its baseline `;
      previous = "stays";
      return `${lead}${atShift(shift)}`;
    }
    const verb = shown > 0 ? "rises" : "falls";
    const lead = verb === previous ? "" : `${verb} `;
    previous = verb;
    return `${lead}by ${proseBillions(value, currencySymbol)} ${atShift(shift)}`;
  });
  const last = clauses.pop();
  return clauses.length ? `${clauses.join(", ")} and ${last}` : last;
}

// The revenue callout's first sentence, worded from the amounts as it prints
// them: "We estimate net government revenue falls by $195B at a 10% shift, by
// $969B at a 50% shift and by $2,011B at a 100% shift." Every form names the
// sweep's last shift last.
// An end clause states something else at that shift. It joins the sentence
// that opens on the last shift after a low point, and otherwise follows "At
// that shift," so no two sentences open on the same shift.
export function revenuePath(
  chartData,
  label,
  currencySymbol = "$",
  endClause = "",
) {
  const rows = chartData.map((row) => ({
    shift: row.shift,
    value: proseValue(row.revenue ?? 0),
  }));
  if (rows.length === 0) return "";
  // The label names the change ("Net government revenue change"); the path
  // names what changes.
  const measure = label.replace(/ change$/i, "");
  const subject = measure.charAt(0).toLowerCase() + measure.slice(1);
  const end = rows[rows.length - 1];
  // The last row at the lowest amount, so a flat bottom runs to its end and
  // the path never claims a recovery the amounts don't show.
  const low = rows.reduce((found, row) =>
    row.value <= found.value ? row : found,
  );
  // The 50% point, when the sweep has one short of its last shift.
  const midway = rows.find((row) => row.shift === 50 && row !== end) ?? null;
  // The 10% point, when the sweep has one short of its last shift.
  const opening = rows.find((row) => row.shift === 10 && row !== end) ?? null;
  const changes = (...points) =>
    revenueChanges(points.filter(Boolean), currencySymbol);
  const close = (sentence) =>
    endClause ? `${sentence} At that shift, ${endClause}.` : sentence;
  if (low.value >= 0) {
    if (rows.every((row) => row.value === 0)) {
      return close(
        `We estimate ${subject} stays at its baseline ${atShift(end.shift).replace(/^at /, "through ")}.`,
      );
    }
    return close(
      end.value > 0
        ? `We estimate ${subject} never falls below its baseline and ${changes(end)}.`
        : `We estimate ${subject} never falls below its baseline and returns to it ${atShift(end.shift)}.`,
    );
  }
  if (low === end) {
    // The 10% point joins the list only when every point it names falls, so
    // one verb carries it.
    const fallsThroughout = [opening, midway, end]
      .filter(Boolean)
      .every((row) => row.value < 0);
    return close(
      `We estimate ${subject} ${changes(fallsThroughout ? opening : null, midway, end)}.`,
    );
  }
  const toLow = low.shift > 50 && midway ? changes(midway, low) : changes(low);
  const atEnd = atShift(end.shift);
  const atEndStart = `${atEnd.charAt(0).toUpperCase()}${atEnd.slice(1)}`;
  let afterLow;
  if (end.value < 0) {
    afterLow = `${atEndStart}, the fall narrows to ${proseBillions(end.value, currencySymbol)}`;
  } else if (end.value === 0) {
    afterLow = `${atEndStart}, it returns to its baseline`;
  } else {
    afterLow = `${atEndStart}, it exceeds its baseline by ${proseBillions(end.value, currencySymbol)}`;
  }
  const joined = endClause ? `, and ${endClause}` : "";
  return `We estimate ${subject} ${toLow}, its low point. ${afterLow}${joined}.`;
}

// The revenue path's end clause for a run that counts health coverage and
// TANF. It says how much more each level of government spends on health
// coverage at the sweep's last shift, and every form of the path names that
// shift last.
function healthSpendingClause(endPoint, currencySymbol) {
  const scenario = endPoint?._scenario ?? {};
  const federal = scenario.federal_health_change_b ?? 0;
  const states = scenario.state_health_change_b ?? 0;
  const amount = (value) => {
    const shown = proseValue(value);
    if (shown === 0) return "the same";
    return `${proseBillions(value, currencySymbol)} ${shown > 0 ? "more" : "less"}`;
  };
  return `the federal government spends ${amount(federal)} on health coverage and the states ${amount(states)}`;
}

function summaryForMetric(
  measureKey,
  conceptKey,
  config,
  chartData,
  metadata,
  withHealthTanf = false,
) {
  const basePoint = chartData[0];
  const endPoint = chartData[chartData.length - 1];
  const startValue = basePoint?.[config.dataKey];
  const endValue = endPoint?.[config.dataKey];
  const laborTerm = metadata.labor_label ?? "labor";

  if (measureKey === "gini") {
    // Taxes and benefits dampen the shock only if net-income inequality rises
    // less than market-income inequality. In the UK sweep it rises more.
    const marketRise = endPoint?.marketGini - basePoint?.marketGini;
    const dampens = endValue - startValue < marketRise;
    return (
      <>
        {config.label} rises from {startValue.toFixed(3)} at baseline to{" "}
        {endValue.toFixed(3)} at a 100% shift.
        {conceptKey === "net"
          ? dampens &&
            " Current law dampens the shock, but it does not come close to offsetting it."
          : ` We move ${laborTerm} income to people in proportion to the capital income they already receive.`}
      </>
    );
  }

  if (measureKey === "poverty") {
    return (
      <>
        The SPM poverty rate rises from {shareTooltipFmt(startValue)} at
        baseline to {shareTooltipFmt(endValue)} at a 100% shift. Refundable
        credits and benefits cushion the very bottom, but as wages disappear an
        increasing share of households fall below the SPM threshold.
      </>
    );
  }

  if (measureKey !== "revenue") {
    const direction = endValue >= startValue ? "rises" : "falls";
    return (
      <>
        {config.label} {direction} from {config.valueFormatter(startValue)} at
        baseline to {config.valueFormatter(endValue)} at a 100% shift. We move{" "}
        {laborTerm} income to people in proportion to the capital income they
        already receive.
      </>
    );
  }

  const currencySymbol = metadata.currency_symbol ?? "$";
  const corporate =
    metadata.country_id === "uk"
      ? ` ${CORPORATION_TAX_NOTE_UK}`
      : metadata.revenue_summary_note == null
        ? ` ${CORPORATE_TAX_NOTE_US}`
        : "";
  if (metadata.revenue_summary_note == null && withHealthTanf) {
    const path = revenuePath(
      chartData,
      config.label,
      currencySymbol,
      healthSpendingClause(endPoint, currencySymbol),
    );
    return `${path}${corporate}`;
  }
  const path = revenuePath(chartData, config.label, currencySymbol);
  const note =
    metadata.revenue_summary_note ??
    "Capital-gains tax and NIIT accelerate at the top of the sweep, while EITC and refundable CTC collapse once labor income approaches zero.";
  return (
    <>
      {path} {note}
      {corporate}
    </>
  );
}

// The chart's margin, which its tooltip's cap reads too. The y-axis keeps
// Recharts' default width, which fitTooltipProps assumes when given none.
const DECOMPOSITION_MARGIN = { left: 20, right: 30, top: 10, bottom: 40 };

function RevenueDecompositionChart({
  id,
  chartData,
  currencySymbol,
  buckets,
  title,
  axisLabel,
  showTotalLine = true,
  unit = "dollars",
  denominatorB = null, // denominator in $B, used when unit === "share"
  laborTerm = "labor",
  note = null,
}) {
  // A legend drawn inside the chart takes its height from the plot. On a
  // phone it wraps onto many lines and left the axis too short for its
  // title, so the legend draws in an element below the chart instead.
  const [legendTarget, setLegendTarget] = useState(null);
  // Share mode scales each bucket value by 100 / denominatorB.
  const scale = unit === "share" && denominatorB ? 100 / denominatorB : 1;
  const scaledData = chartData.map((row) => {
    const next = { ...row };
    for (const bucket of buckets) {
      if (row[bucket.key] != null) {
        next[bucket.key] = row[bucket.key] * scale;
      }
    }
    if (row.revenue != null) next.revenue = row.revenue * scale;
    return next;
  });

  const values = scaledData.flatMap((row) => {
    const pos = buckets
      .map((b) => Math.max(0, row[b.key] ?? 0))
      .reduce((a, b) => a + b, 0);
    const neg = buckets
      .map((b) => Math.min(0, row[b.key] ?? 0))
      .reduce((a, b) => a + b, 0);
    return [pos, neg, showTotalLine ? row.revenue : 0];
  });
  const absMax =
    Math.max(
      Math.abs(Math.min(0, ...values)),
      Math.abs(Math.max(0, ...values)),
    ) || 1;
  const ticks = niceTicks(-absMax, absMax, 7);

  const tickFormatter = (v) =>
    unit === "share"
      ? `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`
      : signedBillions(v, { currencySymbol });
  const tooltipFormatter = (v) =>
    unit === "share"
      ? `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`
      : signedBillions(v, { precision: 1, currencySymbol });
  // The units toggle names the taxes in full. The axis keeps a short title,
  // centred on the axis, so it fits the chart in either country.
  const resolvedAxisLabel =
    unit === "share" ? "Change vs baseline (% of tax revenue)" : axisLabel;

  return (
    <>
      <h3 className="analysis-chart-title">{title}</h3>
      <ResponsiveContainer id={id} width="100%" height={420}>
        <ComposedChart
          data={scaledData}
          margin={DECOMPOSITION_MARGIN}
          stackOffset="sign"
        >
          <CartesianGrid {...GRID_STYLE} />
          <XAxis
            {...AXIS_PROPS}
            dataKey="shift"
            tickFormatter={(value) => `${value}%`}
            label={{
              value: `Share of ${laborTerm} income shifted to capital`,
              position: "bottom",
              offset: 0,
              style: AXIS_LABEL_STYLE,
              content: BottomTitle,
            }}
          />
          <YAxis
            {...AXIS_PROPS}
            ticks={ticks}
            domain={[ticks[0], ticks[ticks.length - 1]]}
            tickFormatter={tickFormatter}
            label={{
              value: resolvedAxisLabel,
              angle: -90,
              position: "insideLeft",
              offset: -10,
              textAnchor: "middle",
              style: AXIS_LABEL_STYLE,
            }}
          />
          <ReferenceLine y={0} {...ZERO_LINE} />
          <Tooltip
            {...fitTooltipProps(DECOMPOSITION_MARGIN)}
            formatter={(value, name) => [tooltipFormatter(value), name]}
            labelFormatter={(value) =>
              scaledData.find((row) => row.shift === value)?.label ??
              `${value}% shift`
            }
          />
          {legendTarget && (
            <Legend
              {...LEGEND_PROPS}
              content={BandLegend}
              portal={legendTarget}
            />
          )}
          {/* Band i fills with SERIES[i]; no bucket list holds more than six.
              Each band draws BAND_EDGE along its outer edge, because a band
              near zero lets two bands that are not list neighbours touch. */}
          {buckets.map((bucket, i) => (
            <Area
              key={bucket.key}
              type="linear"
              dataKey={bucket.key}
              stackId="decomposition"
              {...BAND_EDGE}
              fill={SERIES[i]}
              fillOpacity={0.75}
              activeDot={{ fill: SERIES[i], stroke: BAND_EDGE.stroke }}
              name={bucket.label}
              isAnimationActive={false}
            />
          ))}
          {showTotalLine && (
            <Line
              type="monotone"
              dataKey="revenue"
              stroke={TEXT.primary}
              strokeWidth={3}
              strokeDasharray="4 2"
              dot={{ r: 3, fill: TEXT.primary }}
              activeDot={{ r: 5 }}
              name="Net (sum of components)"
              isAnimationActive={false}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
      <div className="chart-legend" ref={setLegendTarget} />
      {note && <p className="shift-sweep-description">{note}</p>}
    </>
  );
}

// The chart's margin, which its tooltip's cap reads too. The y-axis keeps
// Recharts' default width, which fitTooltipProps assumes when given none.
const DECILE_MARGIN = { left: 20, right: 30, top: 10, bottom: 40 };

function DecileImpactChart({
  sweepData,
  unit = "dollars",
  currencySymbol = "$",
}) {
  // Opens at 10%, the shift the paper leads with, which the buttons offer.
  const [selectedShift, setSelectedShift] = useState(10);
  const decileImpacts =
    sweepData?.metadata?.baseline_facts?.decile_impacts ?? null;
  const availableShifts = useMemo(
    () =>
      (decileImpacts?.scenarios ?? [])
        .map((s) => s.shift_pct)
        .filter((pct) => pct > 0),
    [decileImpacts],
  );
  const scenario = useMemo(() => {
    if (!decileImpacts) return null;
    return (
      decileImpacts.scenarios.find((s) => s.shift_pct === selectedShift) ??
      decileImpacts.scenarios[decileImpacts.scenarios.length - 1] ??
      null
    );
  }, [decileImpacts, selectedShift]);
  const rows = useMemo(
    () =>
      (scenario?.deciles ?? [])
        .filter((d) => Number.isFinite(d.pct_change))
        .map((d) => ({
          decile: `D${d.decile}`,
          pct: d.pct_change,
          dollars_b: (d.delta_mean_net * d.weight) / 1e9,
          delta_mean: d.delta_mean_net,
          baseline_mean: d.baseline_mean_net,
        })),
    [scenario],
  );
  // compute_decile_impacts gives no percentage change for a decile whose
  // baseline mean net income is zero or less, and the chart drops it.
  const omitted = (scenario?.deciles ?? [])
    .filter((d) => !Number.isFinite(d.pct_change))
    .map((d) => `D${d.decile}`);

  if (!decileImpacts || rows.length === 0) {
    return null;
  }

  const field = unit === "share" ? "pct" : "dollars_b";
  const values = rows.map((r) => r[field]);
  const absMax =
    Math.max(
      Math.abs(Math.min(0, ...values)),
      Math.abs(Math.max(0, ...values)),
    ) || 1;
  const ticks = niceTicks(-absMax, absMax, 7);

  return (
    <div className="shift-sweep-state-exposure">
      <div className="shift-sweep-state-header">
        <h3 className="analysis-chart-title">
          Household net-income change by market-income decile, at{" "}
          {selectedShift}% shift
        </h3>
        <div
          className="analysis-tabs shift-sweep-tabs"
          role="radiogroup"
          aria-label="Shift percentage"
        >
          {availableShifts
            .filter((pct) => pct === 10 || (pct % 20 === 0 && pct > 0))
            .map((pct) => (
              <button
                key={pct}
                type="button"
                role="radio"
                aria-checked={selectedShift === pct}
                tabIndex={selectedShift === pct ? 0 : -1}
                className={`analysis-tab ${selectedShift === pct ? "active" : ""}`}
                onClick={() => setSelectedShift(pct)}
              >
                {pct}%
              </button>
            ))}
        </div>
      </div>
      <p className="shift-sweep-description">
        We sort households into deciles by weighted baseline market income and
        keep each household in its baseline decile in every scenario.
        {unit === "share"
          ? " Bars show the change in each decile's mean household net income, as a percentage of its baseline mean."
          : ` Bars show the total change in each decile's net income (${currencySymbol}B).`}
        {omitted.length > 0 &&
          ` We leave out ${omitted.slice(0, -1).join(", ")}${omitted.length > 1 ? " and " : ""}${omitted[omitted.length - 1]}, whose baseline mean net ${omitted.length > 1 ? "incomes don't" : "income doesn't"} exceed zero.`}
      </p>
      <ResponsiveContainer id="chart-decile-impact" width="100%" height={360}>
        <BarChart data={rows} margin={DECILE_MARGIN}>
          <CartesianGrid {...GRID_STYLE} />
          <XAxis
            {...AXIS_PROPS}
            dataKey="decile"
            tick={{ ...AXIS_STYLE, fontWeight: 600 }}
            label={{
              value: "Baseline market-income decile",
              position: "bottom",
              offset: 0,
              style: AXIS_LABEL_STYLE,
              content: BottomTitle,
            }}
          />
          <YAxis
            {...AXIS_PROPS}
            ticks={ticks}
            domain={[ticks[0], ticks[ticks.length - 1]]}
            tickFormatter={(v) =>
              unit === "share"
                ? `${v >= 0 ? "+" : ""}${v.toFixed(0)}%`
                : signedBillions(v, { currencySymbol })
            }
            label={{
              value:
                unit === "share"
                  ? "Change in mean household net income (%)"
                  : `Change in decile-total net income (${currencySymbol}B)`,
              angle: -90,
              position: "insideLeft",
              offset: -10,
              textAnchor: "middle",
              style: AXIS_LABEL_STYLE,
            }}
          />
          <ReferenceLine y={0} {...ZERO_LINE} />
          <Tooltip
            {...fitTooltipProps(DECILE_MARGIN)}
            formatter={(value, name) => [
              unit === "share"
                ? `${value >= 0 ? "+" : ""}${value.toFixed(1)}%`
                : signedBillions(value, { precision: 1, currencySymbol }),
              name,
            ]}
            labelFormatter={(label) => label}
          />
          <Bar
            dataKey={field}
            name="Net income change"
            isAnimationActive={false}
          >
            {rows.map((row, i) => (
              <Cell key={`cell-${i}`} fill={row[field] >= 0 ? GAIN : LOSS} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// The chart's margin and the width of its state-code axis, which its
// tooltip's cap reads too.
const STATE_EXPOSURE_MARGIN = { left: 10, right: 30, top: 10, bottom: 30 };
const STATE_AXIS_WIDTH = 40;

function StateExposureChart({ sweepData, currencySymbol, unit = "dollars" }) {
  // Opens at 10%, the shift the paper leads with, which the buttons offer.
  const [selectedShift, setSelectedShift] = useState(10);
  const baselineTotals = sweepData?.metadata?.baseline_facts?.totals;
  const withHealthTanf = countsHealthTanf(sweepData);

  const { ranked, availableShifts } = useMemo(() => {
    const withDeltas = sweepData.scenarios.filter(
      (s) => s.state_deltas && Object.keys(s.state_deltas).length > 0,
    );
    const shifts = withDeltas.map((s) => s.shift_pct);
    const scenario =
      withDeltas.find((s) => s.shift_pct === selectedShift) ?? withDeltas[0];
    if (!scenario) {
      return { ranked: [], availableShifts: shifts };
    }
    const rows = Object.entries(scenario.state_deltas).map(([code, d]) => {
      const stateTax = d.state_tax_before_refundable_credits_change_b ?? 0;
      const stateRef = d.state_refundable_credits_change_b ?? 0;
      const stateBen = d.state_benefits_change_b ?? 0;
      const netDollarsB = stateDeltaRow(d, withHealthTanf).revenue;
      // Denominator in $B for share mode: the state's own baseline net state
      // revenue (tax − refundable credits − state benefits), when positive.
      const baseline = stateBaseDenominator(baselineTotals, code);
      const denominatorB = baseline ? baseline / 1e9 : null;
      const shareValue =
        unit === "share" && denominatorB
          ? (netDollarsB / denominatorB) * 100
          : null;
      return {
        state: code,
        stateTax,
        stateRef,
        stateBen,
        stateNet:
          unit === "share" && shareValue != null ? shareValue : netDollarsB,
        stateNetDollarsB: netDollarsB,
        stateNetShare: shareValue,
        denominatorB,
      };
    });
    // Drop states with no meaningful denominator in share mode.
    const valid = rows.filter(
      (r) => unit !== "share" || Number.isFinite(r.stateNetShare),
    );
    valid.sort((a, b) => b.stateNet - a.stateNet);
    return { ranked: valid, availableShifts: shifts };
  }, [sweepData, selectedShift, baselineTotals, unit, withHealthTanf]);

  if (ranked.length === 0) {
    return null;
  }

  const display = ranked;
  const values = display.map((r) => r.stateNet);
  const absMax =
    Math.max(
      Math.abs(Math.min(0, ...values)),
      Math.abs(Math.max(0, ...values)),
    ) || 1;
  const ticks = niceTicks(-absMax, absMax, 7);

  return (
    <div className="shift-sweep-state-exposure">
      <div className="shift-sweep-state-header">
        <h3 className="analysis-chart-title">
          State revenue exposure at {selectedShift}% shift
        </h3>
        <div
          className="analysis-tabs shift-sweep-tabs"
          role="radiogroup"
          aria-label="Shift percentage"
        >
          {availableShifts
            .filter((pct) => pct === 10 || (pct % 20 === 0 && pct > 0))
            .map((pct) => (
              <button
                key={pct}
                type="button"
                role="radio"
                aria-checked={selectedShift === pct}
                tabIndex={selectedShift === pct ? 0 : -1}
                className={`analysis-tab ${selectedShift === pct ? "active" : ""}`}
                onClick={() => setSelectedShift(pct)}
              >
                {pct}%
              </button>
            ))}
        </div>
      </div>
      <p className="shift-sweep-description">
        The chart ranks every state and DC by its net change in state revenue at
        the selected shift level, largest first.{" "}
        {withHealthTanf ? (
          <>
            Net = state income and use tax before refundable credits −
            refundable state credits − other state-paid benefits − TANF − state
            health coverage spending. We count state SSI supplements, child care
            subsidies and other programs, such as New Jersey&apos;s property tax
            relief, as state-paid. For health coverage, we count the programs
            the state runs on its own and its matching share of Medicaid, CHIP
            and the Medicare Savings Programs. Where a state covers people whose
            immigration status bars federal matching, PolicyEngine-US charges it
            the federal share as well. The federal government still matches
            their emergency care, so we likely overstate the state&apos;s cost.
            In states that cover unborn children through CHIP, the federal
            government also matches a pregnant woman&apos;s prenatal care
            whatever her immigration status, so PolicyEngine-US keeps that
            federal share. For
            children a state covers through Medicaid with CHIP funds, the
            federal government pays CHIP&apos;s higher rate, and we use
            Medicaid&apos;s regular rate. That overstates the state&apos;s share
            of their cost, and the error in the state&apos;s change can run
            either way.
          </>
        ) : (
          <>
            Net = state income and use tax before refundable credits −
            refundable state credits − state-paid benefits. We count state SSI
            supplements, child care subsidies and other programs, such as New
            Jersey&apos;s property tax relief, as state-paid. We leave Medicaid,
            CHIP and TANF out of these figures, apart from Massachusetts&apos;s
            TAFDC.
          </>
        )}{" "}
        No state&apos;s figures include local income taxes or refundable
        credits, such as New York City&apos;s income tax, Maryland&apos;s county
        income taxes and Montgomery County&apos;s earned income credit. Teal
        gains, gray loses.
        {unit === "share"
          ? " In share mode, we divide each state's change by its own baseline net state revenue and leave out states whose baseline doesn't exceed zero."
          : ""}
      </p>
      <ResponsiveContainer
        id="chart-state-exposure"
        width="100%"
        height={Math.max(320, display.length * 22)}
      >
        <BarChart
          data={display}
          layout="vertical"
          margin={STATE_EXPOSURE_MARGIN}
        >
          <CartesianGrid {...GRID_STYLE} />
          <XAxis
            {...AXIS_PROPS}
            type="number"
            ticks={ticks}
            domain={[ticks[0], ticks[ticks.length - 1]]}
            tickFormatter={(v) =>
              unit === "share"
                ? `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`
                : signedBillions(v, { currencySymbol })
            }
            label={{
              value:
                unit === "share"
                  ? "Change in state net revenue vs baseline (% of own baseline)"
                  : `Change in state net revenue vs baseline (${currencySymbol}B)`,
              position: "bottom",
              offset: 0,
              style: AXIS_LABEL_STYLE,
              content: BottomTitle,
            }}
          />
          <YAxis
            {...AXIS_PROPS}
            type="category"
            dataKey="state"
            width={STATE_AXIS_WIDTH}
            interval={0}
            tick={{ ...AXIS_STYLE, fontSize: 11, fontWeight: 600 }}
          />
          <ReferenceLine x={0} {...ZERO_LINE} />
          <Tooltip
            {...fitTooltipProps(STATE_EXPOSURE_MARGIN, STATE_AXIS_WIDTH)}
            formatter={(value, name) => [
              unit === "share"
                ? `${value >= 0 ? "+" : ""}${value.toFixed(1)}%`
                : signedBillions(value, { precision: 2, currencySymbol }),
              name,
            ]}
            labelFormatter={(label) => `State: ${label}`}
          />
          <Bar
            dataKey="stateNet"
            name="Net state revenue change"
            isAnimationActive={false}
          >
            {display.map((row, i) => (
              <Cell key={`cell-${i}`} fill={row.stateNet >= 0 ? GAIN : LOSS} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// The unit toggle's options, in the run's currency and its country's tax names.
// The UK file keeps Income Tax with Capital Gains Tax under fed_income_tax and
// National Insurance under the payroll keys federalBaseDenominator adds.
function shareTaxes(metadata) {
  return metadata.country_id === "uk"
    ? "Income Tax, Capital Gains Tax and National Insurance revenue"
    : "income + payroll tax revenue";
}

function unitOptions(metadata) {
  return [
    { key: "dollars", label: `${metadata.currency_symbol ?? "$"} billions` },
    { key: "share", label: `% of ${shareTaxes(metadata)}` },
  ];
}

function federalBaseDenominator(totals) {
  if (!totals?.national) return null;
  const n = totals.national;
  return (
    (n.fed_income_tax ?? 0) +
    (n.employer_payroll_tax ?? 0) +
    (n.employee_social_security_tax ?? 0) +
    (n.employee_medicare_tax ?? 0) +
    (n.self_employment_tax ?? 0)
  );
}

function stateBaseDenominator(totals, code) {
  const state = totals?.per_state?.[code];
  if (!state) return null;
  const own =
    (state.household_state_tax_before_refundable_credits ?? 0) -
    (state.household_refundable_state_tax_credits ?? 0) -
    (state.household_state_benefits ?? 0);
  // Null when the state's baseline net revenue doesn't exceed zero, so share
  // mode leaves the state out.
  return own > 0 ? own : null;
}

// The sweep chart's margin, which its tooltip's cap reads too. The y-axis
// keeps Recharts' default width, which fitTooltipProps assumes when given none.
const SWEEP_MARGIN = { left: 20, right: 30, top: 10, bottom: 35 };

// Why the forecast cards' revenue and this sweep's don't compare dollar for
// dollar, in the cards' own numbers: the sliver matches the labor side only.
function TiltComparison({ tilt }) {
  const dollars = (value) => `$${Math.abs(value).toFixed(0)}B`;
  return (
    <>
      {" "}
      The match covers labor income only. The forecast scenarios above also add
      growth, and they raise households&apos; capital income at the economy-wide
      capital rate rather than by the labor income households lose. Take{" "}
      {tilt.name}{" "}
      with proportional wage changes and all new capital income realized, the
      cards&apos; default. Against the same growth with factor
      shares held fixed, the tilt lowers household market income by{" "}
      {dollars(tilt.marketIncomeCostB)}{" "}
      and net revenue by {dollars(tilt.revenueCostB)} in {tilt.year}, leaving
      revenue {tilt.tiltedRevenueB >= 0 ? "up" : "down"}{" "}
      {dollars(tilt.tiltedRevenueB)}{" "}
      on a basis that leaves out health coverage. This sweep holds household
      market income fixed, so its dollar figures
      don&apos;t compare with the scenarios&apos;.
    </>
  );
}

function ShiftSweep({ sweepData = defaultSweepData, forecastBand = null }) {
  const [selectedMeasure, setSelectedMeasure] = useState("gini");
  const [selectedConcept, setSelectedConcept] = useState("net");
  const [selectedJurisdiction, setSelectedJurisdiction] = useState("federal");
  const [selectedUnit, setSelectedUnit] = useState("dollars");
  const metadata = useMemo(() => sweepData.metadata ?? {}, [sweepData]);
  const docsUrl =
    metadata.model_url ?? "https://policyengine.github.io/policyengine-us/";
  const laborTerm = metadata.labor_label ?? "labor";
  const laborTitle = metadata.labor_title ?? "Labor";
  const withHealthTanf = useMemo(
    () => countsHealthTanf(sweepData),
    [sweepData],
  );
  const measures = useMemo(
    () => measuresForMetadata(metadata, withHealthTanf),
    [metadata, withHealthTanf],
  );
  const chartData = useMemo(() => dataForChart(sweepData), [sweepData]);
  const stateOptions = useMemo(() => {
    const last = sweepData.scenarios[sweepData.scenarios.length - 1];
    const deltas = last?.state_deltas ?? {};
    return Object.keys(deltas).sort();
  }, [sweepData]);
  const hasPovertyData = useMemo(
    () =>
      chartData.some((row) => Number.isFinite(row.poverty) && row.poverty > 0),
    [chartData],
  );
  const measureOptions = useMemo(
    () =>
      hasPovertyData
        ? MEASURE_OPTIONS
        : MEASURE_OPTIONS.filter((k) => k !== "poverty"),
    [hasPovertyData],
  );
  const measureNav = useRovingRadioGroup(measureOptions, selectedMeasure);
  const conceptNav = useRovingRadioGroup(CONCEPT_OPTIONS, selectedConcept);
  // Reset jurisdiction + measure when the sweep data swaps (e.g. country
  // change) so a "CA" pick on US doesn't linger on UK, or a "poverty" pick
  // on US doesn't linger on UK where poverty data isn't populated.
  useEffect(() => {
    if (
      selectedJurisdiction !== "federal" &&
      !stateOptions.includes(selectedJurisdiction)
    ) {
      setSelectedJurisdiction("federal");
    }
    if (!measureOptions.includes(selectedMeasure)) {
      setSelectedMeasure("gini");
    }
  }, [stateOptions, measureOptions, selectedJurisdiction, selectedMeasure]);
  const jurisdictionData = useMemo(
    () =>
      decompositionDataForJurisdiction(
        chartData,
        selectedJurisdiction,
        withHealthTanf,
      ),
    [chartData, selectedJurisdiction, withHealthTanf],
  );
  const config = useMemo(
    () => metricConfig(measures, selectedMeasure, selectedConcept),
    [measures, selectedMeasure, selectedConcept],
  );
  const yTicks = useMemo(
    () => yTicksForConfig(config, chartData),
    [config, chartData],
  );
  const shiftTicks = useMemo(
    () =>
      niceTicks(chartData[0].shift, chartData[chartData.length - 1].shift, 11),
    [chartData],
  );
  const isRevenue = selectedMeasure === "revenue";
  const revenueFormatter = measures.revenue.valueFormatter;
  const currencySymbol = metadata.currency_symbol ?? "$";
  const hasStateDeltas = useMemo(
    () =>
      sweepData.scenarios.some(
        (s) => s.state_deltas && Object.keys(s.state_deltas).length > 0,
      ),
    [sweepData],
  );
  const baselineTotals = metadata?.baseline_facts?.totals;
  // Share mode divides by baseline revenue that counts no health coverage or
  // TANF charge, so runs that count them keep to dollars.
  const shareModeAvailable =
    Boolean(baselineTotals?.national) && !withHealthTanf;
  const unit = shareModeAvailable ? selectedUnit : "dollars";
  const decompositionDenominatorB = useMemo(() => {
    const dollars =
      selectedJurisdiction === "federal"
        ? federalBaseDenominator(baselineTotals)
        : stateBaseDenominator(baselineTotals, selectedJurisdiction);
    return dollars ? dollars / 1e9 : null;
  }, [baselineTotals, selectedJurisdiction]);

  return (
    <div id="shift-sweep" className="analysis-section">
      <div className="analysis-header">
        <div className="analysis-icon-wrapper">
          <IconArrowsExchange size={28} stroke={1.5} />
        </div>
        <h2>{laborTitle}-to-capital shift experiment</h2>
        <p className="analysis-subtitle">
          Sweep the shock from 0% to 100% of positive {laborTerm} income shifted
          into positive capital income, and switch the chart between inequality,
          top shares, and fiscal outcomes.
        </p>
      </div>

      <div className="analysis-card">
        <div className="analysis-controls">
          <div className="shift-sweep-controls">
            <div className="shift-sweep-control-group">
              <div className="shift-sweep-label">Measure</div>
              <div
                className="analysis-tabs shift-sweep-tabs shift-sweep-measure-tabs"
                role="radiogroup"
                aria-label="Measure"
              >
                {measureOptions.map((key) => (
                  <button
                    key={key}
                    ref={measureNav.getRef(key)}
                    type="button"
                    role="radio"
                    aria-checked={selectedMeasure === key}
                    tabIndex={selectedMeasure === key ? 0 : -1}
                    className={`analysis-tab ${selectedMeasure === key ? "active" : ""}`}
                    onClick={() => setSelectedMeasure(key)}
                    onKeyDown={measureNav.keyDownHandler(setSelectedMeasure)}
                  >
                    {measures[key].label}
                  </button>
                ))}
              </div>
            </div>
            {!isRevenue && selectedMeasure !== "poverty" && (
              <div className="shift-sweep-control-group">
                <div className="shift-sweep-label">Income concept</div>
                <div
                  className="analysis-tabs shift-sweep-tabs"
                  role="radiogroup"
                  aria-label="Income concept"
                >
                  {CONCEPT_OPTIONS.map((key) => (
                    <button
                      key={key}
                      ref={conceptNav.getRef(key)}
                      type="button"
                      role="radio"
                      aria-checked={selectedConcept === key}
                      tabIndex={selectedConcept === key ? 0 : -1}
                      className={`analysis-tab ${selectedConcept === key ? "active" : ""}`}
                      onClick={() => setSelectedConcept(key)}
                      onKeyDown={conceptNav.keyDownHandler(setSelectedConcept)}
                    >
                      {CONCEPTS[key].label}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {isRevenue && stateOptions.length > 0 && (
              <div className="shift-sweep-control-group">
                <label
                  htmlFor="jurisdiction-select"
                  className="shift-sweep-label"
                >
                  Jurisdiction
                </label>
                <select
                  id="jurisdiction-select"
                  className="shift-sweep-select"
                  value={selectedJurisdiction}
                  onChange={(event) =>
                    setSelectedJurisdiction(event.target.value)
                  }
                >
                  <option value="federal">
                    {metadata.country_id === "uk" ? "UK" : "Federal"}
                  </option>
                  {stateOptions.map((code) => (
                    <option key={code} value={code}>
                      {code}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {isRevenue && shareModeAvailable && (
              <div className="shift-sweep-control-group">
                <div className="shift-sweep-label">Units</div>
                <div
                  className="analysis-tabs shift-sweep-tabs"
                  role="radiogroup"
                  aria-label="Units"
                >
                  {unitOptions(metadata).map((option) => (
                    <button
                      key={option.key}
                      type="button"
                      role="radio"
                      aria-checked={selectedUnit === option.key}
                      className={`analysis-tab ${selectedUnit === option.key ? "active" : ""}`}
                      onClick={() => setSelectedUnit(option.key)}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
          <p className="shift-sweep-description">{config.description}</p>
          {forecastBand && (
            <p className="shift-sweep-description">
              For scale: compared with the same growth at fixed factor shares,
              the tilt forecasters expect by 2030 lowers labor income by the
              same share as shifting{" "}
              {forecastBand.markers
                .map(
                  (marker) => `${marker.shiftPct.toFixed(1)}% (${marker.name})`,
                )
                .join(", ")}{" "}
              of it here{isRevenue ? "" : " — the shaded sliver at the left edge"}.
              Everything beyond it is stress test, not forecast.
              {forecastBand.tilt && <TiltComparison tilt={forecastBand.tilt} />}
            </p>
          )}
        </div>

        {isRevenue ? (
          <RevenueDecompositionChart
            id="chart-revenue-decomposition"
            chartData={jurisdictionData}
            currencySymbol={currencySymbol}
            buckets={
              selectedJurisdiction === "federal"
                ? federalBuckets(metadata.country_id, withHealthTanf)
                : stateBuckets(withHealthTanf)
            }
            title={
              selectedJurisdiction === "federal"
                ? metadata.country_id === "uk"
                  ? "UK revenue decomposition"
                  : "Federal revenue decomposition"
                : `${selectedJurisdiction} state revenue decomposition`
            }
            axisLabel={config.axisLabel}
            unit={unit}
            denominatorB={decompositionDenominatorB}
            laborTerm={laborTerm}
            note={
              selectedJurisdiction !== "federal"
                ? withHealthTanf
                  ? stateLineNoteHealthTanf(
                      selectedJurisdiction,
                      metadata.health_tanf_programs?.state,
                    )
                  : null
                : metadata.country_id === "uk"
                  ? null
                  : withHealthTanf
                    ? federalLineNoteUsHealthTanf(metadata.health_tanf_programs)
                    : FEDERAL_LINE_NOTE_US
            }
          />
        ) : (
          <>
            <h3 className="analysis-chart-title">
              {config.label} by shift level
            </h3>
            <ResponsiveContainer
              id="chart-shift-sweep"
              width="100%"
              height={400}
            >
              <LineChart data={chartData} margin={SWEEP_MARGIN}>
                <CartesianGrid {...GRID_STYLE} />
                <XAxis
                  {...AXIS_PROPS}
                  type="number"
                  dataKey="shift"
                  domain={[shiftTicks[0], shiftTicks[shiftTicks.length - 1]]}
                  ticks={shiftTicks}
                  tickFormatter={(value) => `${value}%`}
                  label={{
                    value: `Share of ${laborTerm} income shifted to capital`,
                    position: "bottom",
                    offset: 0,
                    style: AXIS_LABEL_STYLE,
                    content: BottomTitle,
                  }}
                />
                <YAxis
                  {...AXIS_PROPS}
                  ticks={yTicks}
                  domain={[yTicks[0], yTicks[yTicks.length - 1]]}
                  tickFormatter={isRevenue ? revenueFormatter : axisPctFmt}
                  label={{
                    value: config.axisLabel,
                    angle: -90,
                    position: "insideLeft",
                    offset: -10,
                    textAnchor: "middle",
                    style: AXIS_LABEL_STYLE,
                  }}
                />
                {isRevenue && <ReferenceLine y={0} {...ZERO_LINE} />}
                {forecastBand && (
                  <ReferenceArea
                    x1={0}
                    x2={forecastBand.maxPct}
                    fill={SERIES[0]}
                    fillOpacity={0.14}
                    label={{
                      value: "Forecast range",
                      position: "insideTopLeft",
                      fontSize: 11,
                      fill: TEXT.muted,
                    }}
                  />
                )}
                <Tooltip
                  {...fitTooltipProps(SWEEP_MARGIN)}
                  formatter={(value) => [
                    config.tooltipFormatter(value),
                    config.label,
                  ]}
                  labelFormatter={(value) =>
                    chartData.find((row) => row.shift === value)?.label ??
                    `${value}% shift`
                  }
                />
                <Line
                  type="monotone"
                  dataKey={config.dataKey}
                  name={config.label}
                  stroke={LINE.main}
                  strokeWidth={3}
                  dot={{ r: 4 }}
                  activeDot={{ r: 6 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </>
        )}

        {isRevenue &&
          selectedJurisdiction === "federal" &&
          metadata.country_id !== "uk" && (
            <RevenueDecompositionChart
              id="chart-income-tax-decomposition"
              chartData={chartData}
              currencySymbol={currencySymbol}
              buckets={FED_INCOME_TAX_BUCKETS}
              title="Federal income tax decomposition"
              axisLabel={`Change vs baseline (${currencySymbol}B)`}
              showTotalLine={false}
              unit={unit}
              denominatorB={
                unit === "share" && baselineTotals
                  ? federalBaseDenominator(baselineTotals) / 1e9
                  : null
              }
              laborTerm={laborTerm}
            />
          )}

        {isRevenue && (
          <DecileImpactChart
            sweepData={sweepData}
            unit={unit}
            currencySymbol={currencySymbol}
          />
        )}

        {isRevenue && hasStateDeltas && (
          <StateExposureChart
            sweepData={sweepData}
            currencySymbol={currencySymbol}
            unit={unit}
          />
        )}

        <div className="analysis-callout">
          <IconInfoCircle size={20} stroke={1.5} />
          <div>
            {summaryForMetric(
              selectedMeasure,
              selectedConcept,
              config,
              chartData,
              metadata,
              withHealthTanf,
            )}
          </div>
        </div>

        <RunLine
          yearLabel={baselineYearLabel(
            metadata,
            metadata.year ?? sweepData.year,
          )}
          metadata={metadata}
          capital={sweepCapitalBasis(sweepData)}
          revenue={sweepRevenueBasis(sweepData)}
        >
          {sweepAsOf(sweepData) && <> {sweepAsOf(sweepData)}</>}{" "}
          <a
            className="shift-sweep-link"
            href={docsUrl}
            target="_blank"
            rel="noreferrer"
          >
            Learn more about the model
          </a>
          .
          {predatesHeadStartCorrection(metadata) && (
            <>
              {" "}
              These results predate the{" "}
              <Link to="/budget-lab">
                September 2026 Head Start correction
              </Link>{" "}
              to the AI scenarios: benefit outlays and net income here still
              include Head Start and Early Head Start.
            </>
          )}
        </RunLine>
      </div>
    </div>
  );
}

export default ShiftSweep;
