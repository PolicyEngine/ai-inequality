import React, { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from "recharts";
import { Tooltip } from "../charts/Tooltip";
import { IconChartBar, IconInfoCircle } from "@tabler/icons-react";
import incomeDistributionData from "../data/incomeDistributionData.json";
import {
  AXIS_LABEL_STYLE,
  AXIS_PROPS,
  BAND_EDGE,
  GAIN,
  GRID_STYLE,
  LEGEND_PROPS,
  LOSS,
  SERIES,
  ZERO_LINE,
  fitTooltipProps,
} from "../charts/kitTheme";
import { billions, moneyAxis } from "../charts/billions";
import BottomTitle from "../charts/BottomTitle";
import RunLine from "./RunLine";
import { niceTicks, percentTick } from "../utils/chartTicks";

const CONCEPTS = {
  market: {
    label: "Market income",
    summary:
      "Market income is pre-tax, pre-transfer household income from private sources. Here it is split into labor income, measured capital income, and the remaining market-income sources.",
  },
  net: {
    label: "Net income",
    summary:
      "Net income starts with market income, adds benefits and refundable credits, then subtracts taxes before refundable credits. This is the household income concept used for after-tax distributional comparisons.",
  },
};

const VIEWS = {
  composition: {
    label: "Composition",
    axisLabel: "Percent of group total",
    valueFor: (componentValue, group) =>
      group.total_b === 0 ? 0 : componentValue / group.total_b,
    formatter: (value) => `${(value * 100).toFixed(0)}%`,
    note: "Components are divided by that group's total income. Groups with losses can show negative or above-100% contributions.",
  },
  absolute: {
    label: "Absolute",
    axisLabel: "Aggregate dollars ($B)",
    valueFor: (componentValue) => componentValue,
    formatter: (value) =>
      billions(value, { sign: value < 0, precision: 0, grouping: false }),
    note: "Shows aggregate dollars in each percentile group.",
  },
  shareOfTotal: {
    label: "Share of total",
    axisLabel: "Percent of national total",
    valueFor: (componentValue, group, concept) =>
      concept.total_b === 0 ? 0 : componentValue / concept.total_b,
    formatter: (value) => `${(value * 100).toFixed(1)}%`,
    note: "Shows each component's contribution as a percent of national total income for the selected concept.",
  },
};

// Each segment's colour, by key, from the UI kit. The data file's own colours
// are ignored. Market income's segments take the first three series colours
// in order. In net income, taxes take the kit's loss gray and benefits its
// gain teal. Market income sits on benefits in most groups and on taxes in
// the bottom 10%, so it takes blue-700 (ΔE 14.8 from the teal, 10.2 from the
// gray); teal-700 would clear the teal but sit 4.8 from the gray. Refundable
// credits take sky, 26.5 from the gray. No four kit colours clear a ΔE of 15
// against each other, so every segment also draws BAND_EDGE.
export const SEGMENT_COLOURS = {
  labor: SERIES[0],
  capital: SERIES[1],
  otherMarket: SERIES[2],
  market: SERIES[3],
  refundableCredits: SERIES[2],
  benefits: GAIN,
  taxes: LOSS,
};

// As on the rest of the US page, the smallest top group is the top 10%
// (showsTopOnePercent in utils/topShares.js). The data split it in three.
const TOP_SHARE_KEYS = ["top10"];

export function groupsShown(groups) {
  const top = groups.filter((group) => group.lower_percentile >= 0.9);
  const sum = (valueOf) =>
    top.reduce((total, group) => total + valueOf(group), 0);
  return [
    ...groups.filter((group) => group.lower_percentile < 0.9),
    {
      label: "Top 10%",
      total_b: sum((group) => group.total_b),
      components_b: Object.fromEntries(
        Object.keys(top[0].components_b).map((key) => [
          key,
          sum((group) => group.components_b[key]),
        ]),
      ),
    },
  ];
}

function formatBenchmarkPercent(value) {
  return `${(value * 100).toFixed(1)}%`;
}

export function chartRows(conceptKey, viewKey) {
  const concept = incomeDistributionData[conceptKey];
  const view = VIEWS[viewKey];
  return groupsShown(concept.groups).map((group) => {
    const row = {
      group: group.label,
      total: view.valueFor(group.total_b, group, concept),
    };
    concept.components.forEach((component) => {
      row[component.key] = view.valueFor(
        group.components_b[component.key],
        group,
        concept,
      );
    });
    return row;
  });
}

function ticksForRows(rows, components) {
  const stackExtents = rows.flatMap((row) => {
    const positiveTotal = components.reduce(
      (total, component) => total + Math.max(0, row[component.key] ?? 0),
      0,
    );
    const negativeTotal = components.reduce(
      (total, component) => total + Math.min(0, row[component.key] ?? 0),
      0,
    );
    return [negativeTotal, positiveTotal];
  });
  const min = Math.min(0, ...stackExtents);
  const max = Math.max(0, ...stackExtents);
  return niceTicks(min, max, 6);
}

function CapitalBenchmarkDisclosure() {
  const benchmark = incomeDistributionData.capitalBenchmarks;

  if (!benchmark) {
    return null;
  }

  return (
    <details className="income-benchmark-disclosure">
      <summary>
        <span>Benchmark capital-income concentration</span>
        <small>IRS, CBO, and Federal Reserve comparisons</small>
      </summary>

      <div className="income-benchmark-content">
        <p>{benchmark.summary}</p>

        <div className="income-benchmark-table-wrap">
          <table className="income-benchmark-table">
            <thead>
              <tr>
                <th>PolicyEngine baseline</th>
                {TOP_SHARE_KEYS.map((key) => (
                  <th key={key}>{benchmark.local[0].shares[key].label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {benchmark.local.map((row) => (
                <tr key={row.label}>
                  <td>
                    <strong>{row.label}</strong>
                    <span>{row.description}</span>
                  </td>
                  {TOP_SHARE_KEYS.map((key) => (
                    <td key={key}>
                      {formatBenchmarkPercent(row.shares[key].share)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="income-benchmark-sources">
          {benchmark.external.map((item) => (
            <article key={item.source}>
              <h4>
                <a href={item.url} target="_blank" rel="noreferrer">
                  {item.source}
                </a>
              </h4>
              <p>{item.benchmark}</p>
              <span>{item.comparison}</span>
            </article>
          ))}
        </div>
      </div>
    </details>
  );
}

// The chart's margin and the width of its group-name axis, which its
// tooltip's cap reads too.
const CHART_MARGIN = { left: 28, right: 30, top: 20, bottom: 30 };
const GROUP_AXIS_WIDTH = 92;

function IncomeDistributionBreakdown() {
  const [conceptKey, setConceptKey] = useState("market");
  const [viewKey, setViewKey] = useState("composition");
  // The legend draws in an element below the chart. Drawn inside it, the
  // legend began where the x-axis ended, so the axis title ran into it.
  const [legendTarget, setLegendTarget] = useState(null);
  const concept = incomeDistributionData[conceptKey];
  const view = VIEWS[viewKey];
  const rows = chartRows(conceptKey, viewKey);
  const ticks = ticksForRows(rows, concept.components);

  return (
    <section className="section income-background">
      <div className="analysis-section income-background-inner">
        <div className="analysis-header">
          <div className="analysis-icon-wrapper">
            <IconChartBar size={28} stroke={1.5} />
          </div>
          <h2>Current income distribution</h2>
          <p className="analysis-subtitle">
            The baseline distribution matters before any experiment: who has
            labor income, who has capital income, who receives transfers, and
            where taxes are paid. Households are shown for{" "}
            {incomeDistributionData.year}, in ten groups of equal size.
          </p>
        </div>

        <div className="analysis-card income-breakdown-card">
          <div className="income-breakdown-controls">
            <div>
              <div className="income-breakdown-label">Income concept</div>
              <div
                className="analysis-tabs"
                role="tablist"
                aria-label="Income concept"
              >
                {Object.entries(CONCEPTS).map(([key, option]) => (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    aria-selected={conceptKey === key}
                    className={`analysis-tab ${conceptKey === key ? "active" : ""}`}
                    onClick={() => setConceptKey(key)}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <div className="income-breakdown-label">View</div>
              <div className="analysis-tabs" role="tablist" aria-label="View">
                {Object.entries(VIEWS).map(([key, option]) => (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    aria-selected={viewKey === key}
                    className={`analysis-tab ${viewKey === key ? "active" : ""}`}
                    onClick={() => setViewKey(key)}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="income-definition-grid">
            <div>
              <h3>{concept.title}</h3>
              <p>{CONCEPTS[conceptKey].summary}</p>
            </div>
            <div>
              <h3>Components</h3>
              <div className="income-component-list">
                {concept.components.map((component) => (
                  <div key={component.key} className="income-component-item">
                    <span
                      className="income-component-swatch"
                      style={{ background: SEGMENT_COLOURS[component.key] }}
                    />
                    <div>
                      <strong>{component.label}</strong>
                      <span>{component.description}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <ResponsiveContainer
            id="chart-income-distribution"
            width="100%"
            height={520}
          >
            <BarChart
              data={rows}
              layout="vertical"
              margin={CHART_MARGIN}
              stackOffset="sign"
            >
              <CartesianGrid {...GRID_STYLE} />
              <XAxis
                {...AXIS_PROPS}
                type="number"
                ticks={ticks}
                domain={[ticks[0], ticks[ticks.length - 1]]}
                tickFormatter={
                  viewKey === "absolute"
                    ? moneyAxis(ticks, { plus: false })
                    : percentTick
                }
                label={{
                  value: view.axisLabel,
                  position: "bottom",
                  offset: 0,
                  style: AXIS_LABEL_STYLE,
                  content: BottomTitle,
                }}
              />
              <YAxis
                {...AXIS_PROPS}
                type="category"
                dataKey="group"
                width={GROUP_AXIS_WIDTH}
              />
              <ReferenceLine x={0} {...ZERO_LINE} />
              <Tooltip
                {...fitTooltipProps(CHART_MARGIN, GROUP_AXIS_WIDTH)}
                formatter={(value, name) => {
                  const component = concept.components.find(
                    (item) => item.key === name,
                  );
                  return [view.formatter(value), component?.label ?? name];
                }}
              />
              {/* The legend keeps the stacking order, which is the order of
                  the Components list, instead of sorting by key. */}
              {legendTarget && (
                <Legend
                  {...LEGEND_PROPS}
                  portal={legendTarget}
                  itemSorter={null}
                  formatter={(value) =>
                    concept.components.find(
                      (component) => component.key === value,
                    )?.label ?? value
                  }
                />
              )}
              {concept.components.map((component) => (
                <Bar
                  key={component.key}
                  dataKey={component.key}
                  stackId="income"
                  {...BAND_EDGE}
                  fill={SEGMENT_COLOURS[component.key]}
                  radius={[4, 4, 4, 4]}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
          <div className="chart-legend" ref={setLegendTarget} />

          <div className="analysis-callout income-breakdown-note">
            <IconInfoCircle size={20} stroke={1.5} />
            <div>
              {view.note} {incomeDistributionData.grouping}
            </div>
          </div>

          <CapitalBenchmarkDisclosure />
          {incomeDistributionData.source && (
            <RunLine
              yearLabel={incomeDistributionData.year}
              metadata={incomeDistributionData.source}
            />
          )}
        </div>
      </div>
    </section>
  );
}

export default IncomeDistributionBreakdown;
