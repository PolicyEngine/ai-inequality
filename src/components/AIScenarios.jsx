import React, { useId, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from "recharts";
import { Tooltip } from "../charts/Tooltip";
import { IconInfoCircle, IconTimeline } from "@tabler/icons-react";
import defaultScenariosData from "../data/aiScenariosData.json";
import {
  AXIS_LABEL_STYLE,
  AXIS_PROPS,
  AXIS_STYLE,
  FALL_IS_GOOD,
  GRID_STYLE,
  LEGEND_PROPS,
  LINE,
  SERIES,
  TEXT,
  ZERO_LINE,
  fitTooltipProps,
} from "../charts/kitTheme";
import BottomTitle from "../charts/BottomTitle";
import {
  SCENARIO_CAPITAL,
  scenarioInputsVintage,
  SCENARIO_REVENUE,
} from "../utils/runBasis";
import RunLine from "./RunLine";
import { useRovingRadioGroup } from "../utils/useRovingRadioGroup";

const SCENARIO_NAMES = ["Slow", "Moderate", "Rapid"];

const VARIANTS = [
  { key: "compressive", label: "Wages compress" },
  { key: "proportional", label: "Proportional" },
  { key: "expansive", label: "Wages spread" },
];
const VARIANT_KEYS = VARIANTS.map((v) => v.key);
// How each variant moves wages, as the state tax note says it.
const VARIANT_PHRASES = {
  compressive: "wages compressing",
  proportional: "proportional wage changes",
  expansive: "wages spreading",
};

// Colours from the UI kit (src/charts/kitTheme.js). The shares-fixed bars are
// the blue bars and the forecast tilt the teal bars that the text below the
// chart names. Poverty takes the kit's fall-is-good pair: teal when it falls,
// gray when it rises. The breakeven line is a reference mark, not a loss.
const COLOR_FIXED = SERIES[3];
const COLOR_FORECAST = SERIES[0];
const COLOR_GRID = GRID_STYLE.stroke;
// The variant names run long, so their ticks drop a size.
const SMALL_TICK = { ...AXIS_STYLE, fontSize: 11 };
const COLOR_GOOD = FALL_IS_GOOD.fall;
const COLOR_BAD = FALL_IS_GOOD.rise;
const COLOR_BREAKEVEN = LINE.comparison;

// Each chart's margin, which its tooltip's cap reads too. The y-axes keep
// Recharts' default width, which fitTooltipProps assumes when given none.
const TILT_COST_MARGIN = { left: 20, right: 30, top: 10 };
const VARIANT_MARGIN = { left: 12, right: 12, top: 10 };
const REALIZATION_MARGIN = { left: 20, right: 30, top: 10, bottom: 30 };

const fmtBillions = (value) =>
  `${value >= 0 ? "+" : "−"}$${Math.abs(value).toFixed(0)}B`;
const fmtPp = (value) =>
  `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}pp`;
const fmtPct1 = (value) => `${(value * 100).toFixed(1)}%`;

function findRow(scenarios, name, variant) {
  return scenarios.find(
    (row) =>
      row.name === name && row.inequality === variant && !row.holdSharesFixed,
  );
}

function findSharesFixed(scenarios, name) {
  return scenarios.find((row) => row.name === name && row.holdSharesFixed);
}

/** Linear interpolation of the realization rate at which revenue crosses 0. */
export function realizationBreakeven(rows) {
  const sorted = [...(rows ?? [])].sort(
    (a, b) => (a.realizationRate ?? 0) - (b.realizationRate ?? 0),
  );
  for (let i = 1; i < sorted.length; i += 1) {
    const prev = sorted[i - 1];
    const next = sorted[i];
    const a = prev.revenueChange;
    const b = next.revenueChange;
    if (a == null || b == null || a === b) continue;
    if (a <= 0 && b >= 0) {
      const t = -a / (b - a);
      return (
        prev.realizationRate + t * (next.realizationRate - prev.realizationRate)
      );
    }
  }
  return null;
}

function StatTile({ label, value, delta, valueColor }) {
  return (
    <div className="ai-scenarios-stat">
      <div className="ai-scenarios-stat-label">{label}</div>
      <div
        className="ai-scenarios-stat-value"
        style={valueColor ? { color: valueColor } : undefined}
      >
        {value}
      </div>
      {delta != null && <div className="ai-scenarios-stat-delta">{delta}</div>}
    </div>
  );
}

function TiltCostChart({ scenarios }) {
  const data = SCENARIO_NAMES.map((name) => ({
    name,
    fixed: findSharesFixed(scenarios, name)?.revenueChange ?? null,
    forecast: findRow(scenarios, name, "proportional")?.revenueChange ?? null,
  })).filter((row) => row.fixed != null && row.forecast != null);
  if (data.length === 0) return null;

  return (
    <>
      <h3 className="analysis-chart-title">
        Revenue gain, with and without the tilt toward capital
      </h3>
      <ResponsiveContainer id="chart-tilt-cost" width="100%" height={320}>
        <BarChart data={data} margin={TILT_COST_MARGIN}>
          <CartesianGrid stroke={COLOR_GRID} strokeDasharray="3 3" />
          <XAxis {...AXIS_PROPS} dataKey="name" />
          <YAxis
            {...AXIS_PROPS}
            tickFormatter={(v) => `$${v}B`}
            label={{
              value: "Revenue change ($B)",
              angle: -90,
              position: "insideLeft",
              offset: -8,
              textAnchor: "middle",
              style: AXIS_LABEL_STYLE,
            }}
          />
          <Tooltip
            {...fitTooltipProps(TILT_COST_MARGIN)}
            formatter={(value, seriesName) => [fmtBillions(value), seriesName]}
          />
          <Legend {...LEGEND_PROPS} />
          <Bar
            dataKey="fixed"
            name="Shares held at today's split"
            fill={COLOR_FIXED}
            isAnimationActive={false}
          />
          <Bar
            dataKey="forecast"
            name="Tilted to capital, as forecast"
            fill={COLOR_FORECAST}
            isAnimationActive={false}
          />
        </BarChart>
      </ResponsiveContainer>
    </>
  );
}

function VariantPairCharts({ scenarios, scenarioName }) {
  const rows = VARIANTS.map((variant) => {
    const row = findRow(scenarios, scenarioName, variant.key);
    if (!row) return null;
    return {
      variant: variant.label,
      revenue: row.revenueChange,
      povertyPp: (row.povertyRateChange ?? 0) * 100,
    };
  }).filter(Boolean);
  if (rows.length === 0) return null;

  return (
    <div className="analysis-charts-grid ai-scenarios-pair">
      <div>
        <h3 className="analysis-chart-title">Revenue stays positive…</h3>
        <ResponsiveContainer
          id="chart-variant-revenue"
          width="100%"
          height={260}
        >
          <BarChart data={rows} margin={VARIANT_MARGIN}>
            <CartesianGrid stroke={COLOR_GRID} strokeDasharray="3 3" />
            <XAxis {...AXIS_PROPS} dataKey="variant" tick={SMALL_TICK} />
            <YAxis {...AXIS_PROPS} tickFormatter={(v) => `$${v}B`} />
            <Tooltip
              {...fitTooltipProps(VARIANT_MARGIN)}
              formatter={(value) => [fmtBillions(value), "Revenue change"]}
            />
            <Bar
              dataKey="revenue"
              fill={COLOR_FORECAST}
              isAnimationActive={false}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div>
        <h3 className="analysis-chart-title">…while poverty flips sign</h3>
        <ResponsiveContainer
          id="chart-variant-poverty"
          width="100%"
          height={260}
        >
          <BarChart data={rows} margin={VARIANT_MARGIN}>
            <CartesianGrid stroke={COLOR_GRID} strokeDasharray="3 3" />
            <XAxis {...AXIS_PROPS} dataKey="variant" tick={SMALL_TICK} />
            <YAxis
              {...AXIS_PROPS}
              tickFormatter={(v) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}pp`}
            />
            <ReferenceLine y={0} {...ZERO_LINE} />
            <Tooltip
              {...fitTooltipProps(VARIANT_MARGIN)}
              formatter={(value) => [fmtPp(value), "Poverty change"]}
            />
            <Bar dataKey="povertyPp" isAnimationActive={false}>
              {rows.map((row) => (
                <Cell
                  key={row.variant}
                  fill={row.povertyPp > 0 ? COLOR_BAD : COLOR_GOOD}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function RealizationChart({ rows, breakeven }) {
  const data = [...(rows ?? [])]
    .sort((a, b) => (a.realizationRate ?? 0) - (b.realizationRate ?? 0))
    .map((row) => ({
      rate: (row.realizationRate ?? 0) * 100,
      revenue: row.revenueChange,
    }));
  if (data.length === 0) return null;

  return (
    <>
      <h3 className="analysis-chart-title">
        Rapid-scenario revenue vs the share of new capital income that is
        realized
      </h3>
      <ResponsiveContainer id="chart-realization" width="100%" height={300}>
        <LineChart data={data} margin={REALIZATION_MARGIN}>
          <CartesianGrid stroke={COLOR_GRID} strokeDasharray="3 3" />
          <XAxis
            {...AXIS_PROPS}
            type="number"
            dataKey="rate"
            domain={[0, 100]}
            ticks={[0, 25, 50, 75, 100]}
            tickFormatter={(v) => `${v}%`}
            label={{
              value: "Share of the AI capital flow reaching tax returns",
              position: "bottom",
              offset: 0,
              style: AXIS_LABEL_STYLE,
              content: BottomTitle,
            }}
          />
          <YAxis
            {...AXIS_PROPS}
            tickFormatter={(v) => `$${v}B`}
            label={{
              value: "Revenue change ($B)",
              angle: -90,
              position: "insideLeft",
              offset: -8,
              textAnchor: "middle",
              style: AXIS_LABEL_STYLE,
            }}
          />
          <ReferenceLine y={0} {...ZERO_LINE} />
          {breakeven != null && (
            <ReferenceLine
              x={breakeven * 100}
              stroke={COLOR_BREAKEVEN}
              strokeDasharray="4 4"
              label={{
                value: `Breakeven ≈ ${(breakeven * 100).toFixed(0)}%`,
                position: "insideTopLeft",
                fontSize: 12,
                fill: TEXT.muted,
              }}
            />
          )}
          <Tooltip
            {...fitTooltipProps(REALIZATION_MARGIN)}
            formatter={(value) => [fmtBillions(value), "Revenue change"]}
            labelFormatter={(value) => `${value}% realized`}
          />
          <Line
            type="monotone"
            dataKey="revenue"
            stroke={COLOR_FORECAST}
            strokeWidth={3}
            dot={{ r: 4 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </>
  );
}

function CapitalScopeTable({ scenarios, scopeRows }) {
  const headingId = useId();
  const rows = (scopeRows ?? [])
    .map((row) => {
      const full = findRow(scenarios, row.name, "proportional");
      if (!full) return null;
      return {
        name: row.name,
        full: full.revenueChange,
        excl: row.revenueChange,
      };
    })
    .filter(Boolean);
  if (rows.length === 0) return null;
  const rapid = rows.find((row) => row.name === "Rapid");
  const slow = rows.find((row) => row.name === "Slow");
  const rapidCutPct =
    rapid && rapid.full
      ? Math.round((100 * (rapid.full - rapid.excl)) / rapid.full)
      : null;

  return (
    <div className="ai-scenarios-scope">
      <h3 className="analysis-chart-title" id={headingId}>
        What counts as capital: revenue with and without retirement
        distributions
      </h3>
      {/* On a phone the table scrolls inside this box instead of widening the
          page. The box takes focus so a keyboard can scroll it too. */}
      <div
        className="ai-scenarios-scope-table-wrap"
        role="region"
        aria-labelledby={headingId}
        tabIndex={0}
      >
        <table className="ai-scenarios-scope-table">
          <thead>
            <tr>
              <th scope="col">Scenario</th>
              <th scope="col">Full capital set</th>
              <th scope="col">Excl. pensions and IRAs</th>
              <th scope="col">Difference</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.name}>
                <th scope="row">{row.name}</th>
                <td>{fmtBillions(row.full)}</td>
                <td>{fmtBillions(row.excl)}</td>
                <td>{fmtBillions(row.excl - row.full)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="shift-sweep-description">
        Taxable pension and IRA distributions are taxed at ordinary rates, so
        counting them as capital raises the measured revenue gain.
        {rapidCutPct != null &&
          ` Excluding them cuts the Rapid estimate by ${rapidCutPct}%${
            slow && slow.full > 0 && slow.excl < 0
              ? " and turns Slow negative"
              : ""
          }.`}
      </p>
    </div>
  );
}

// How the state tax note words a change in $B, so a change that rounds to $0B
// doesn't read "rise by $0B".
export function stateTaxMove(changeB) {
  if (Math.abs(changeB) < 0.5) return "change by less than $0.5B";
  return `${changeB >= 0 ? "rise" : "fall"} by $${Math.abs(changeB).toFixed(0)}B`;
}

function AIScenarios({ scenariosData = defaultScenariosData }) {
  const [scenarioName, setScenarioName] = useState("Rapid");
  const [variantKey, setVariantKey] = useState("proportional");
  const scenarioNav = useRovingRadioGroup(SCENARIO_NAMES, scenarioName);
  const variantNav = useRovingRadioGroup(VARIANT_KEYS, variantKey);

  const scenarios = scenariosData?.scenarios ?? [];
  const baseline = scenariosData?.baseline ?? {};
  const metadata = scenariosData?.metadata ?? {};
  const realizationRows = scenariosData?.sensitivities?.realization ?? [];
  const scopeRows =
    scenariosData?.sensitivities?.capital_scope_excluding_retirement ?? [];

  const selected = findRow(scenarios, scenarioName, variantKey);
  const breakeven = useMemo(
    () => realizationBreakeven(realizationRows),
    [realizationRows],
  );

  if (scenarios.length === 0 || !selected) return null;

  const hasInputs =
    Number.isFinite(selected.annualGdpGrowth) &&
    Number.isFinite(selected.targetLaborShare);
  const unrealizedRevenue = realizationRows.find(
    (row) => row.realizationRate === 0,
  )?.revenueChange;
  const povertyPp = (selected.povertyRateChange ?? 0) * 100;
  // The wage the variant's transform, C * Y ** lambda, leaves unchanged from
  // the CBO baseline (analysis/ai_scenarios.py, labor_crossover_income). The
  // /budget-lab memo measures it the same way.
  const crossover = selected.laborCrossoverIncome;

  // Share of the shares-fixed revenue gain the forecast tilt keeps, on the
  // all-government basis these cards use. The matched-federal figure the
  // reconciliation reports is different, so the copy names both bases.
  const rapidFixed = findSharesFixed(scenarios, "Rapid")?.revenueChange;
  const rapidForecast = findRow(scenarios, "Rapid", "proportional")?.revenueChange;
  const tiltKeptPct =
    rapidFixed && rapidForecast
      ? Math.round((100 * rapidForecast) / rapidFixed)
      : null;

  return (
    <div id="ai-scenarios" className="analysis-section">
      <div className="analysis-header">
        <div className="analysis-icon-wrapper">
          <IconTimeline size={28} stroke={1.5} />
        </div>
        <h2>What forecasters expect, under current law</h2>
        <p className="analysis-subtitle">
          Three AI futures from the Karger et al. (2026) forecaster survey, as
          calibrated by Yale&apos;s Budget Lab, run through PolicyEngine&apos;s
          full tax and benefit model for {scenariosData.year}.
        </p>
        {metadata.budgetLabVersion === "v1.0.1" && (
          <p className="analysis-subtitle">
            The Budget Lab&apos;s 9 October 2026 revision raised the Moderate and
            Rapid labor shares. See <Link to="/budget-lab">the write-up</Link>.
          </p>
        )}
      </div>

      <div className="analysis-card">
        <div className="analysis-controls">
          <div className="shift-sweep-controls">
            <div className="shift-sweep-control-group">
              <div className="shift-sweep-label">AI adoption</div>
              <div
                className="analysis-tabs shift-sweep-tabs"
                role="radiogroup"
                aria-label="AI adoption scenario"
              >
                {SCENARIO_NAMES.map((name) => (
                  <button
                    key={name}
                    ref={scenarioNav.getRef(name)}
                    type="button"
                    role="radio"
                    aria-checked={scenarioName === name}
                    tabIndex={scenarioName === name ? 0 : -1}
                    className={`analysis-tab ${scenarioName === name ? "active" : ""}`}
                    onClick={() => setScenarioName(name)}
                    onKeyDown={scenarioNav.keyDownHandler(setScenarioName)}
                  >
                    {name}
                  </button>
                ))}
              </div>
            </div>
            <div className="shift-sweep-control-group">
              <div className="shift-sweep-label">Wage inequality</div>
              <div
                className="analysis-tabs shift-sweep-tabs"
                role="radiogroup"
                aria-label="Wage inequality variant"
              >
                {VARIANTS.map((variant) => (
                  <button
                    key={variant.key}
                    ref={variantNav.getRef(variant.key)}
                    type="button"
                    role="radio"
                    aria-checked={variantKey === variant.key}
                    tabIndex={variantKey === variant.key ? 0 : -1}
                    className={`analysis-tab ${variantKey === variant.key ? "active" : ""}`}
                    onClick={() => setVariantKey(variant.key)}
                    onKeyDown={variantNav.keyDownHandler(setVariantKey)}
                  >
                    {variant.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <p className="shift-sweep-description">
            {hasInputs && (
              <>
                {scenarioName} adoption assumes{" "}
                {fmtPct1(selected.annualGdpGrowth)} annual real GDP growth with
                the labor share falling to {fmtPct1(selected.targetLaborShare)}{" "}
                by 2030 (survey inputs).{" "}
              </>
            )}
            Against the CBO baseline, that means capital income{" "}
            {fmtPct1(selected.capitalGrowth)} higher and labor income{" "}
            {fmtPct1(Math.abs(selected.laborGrowth))}{" "}
            {selected.laborGrowth >= 0 ? "higher" : "lower"}.
          </p>
        </div>

        <div className="ai-scenarios-stats">
          <StatTile
            label="Net government revenue"
            value={fmtBillions(selected.revenueChange)}
            delta="income, payroll and use taxes, net of transfers"
          />
          <StatTile
            label="SPM poverty"
            value={fmtPp(povertyPp)}
            delta={`${fmtPct1(baseline.povertyRate)} at baseline`}
            valueColor={povertyPp > 0 ? COLOR_BAD : COLOR_GOOD}
          />
          <StatTile
            label="Payroll receipts"
            value={fmtBillions(selected.payrollChange)}
            delta="Social Security cap effect"
          />
          <StatTile
            label="Net income Gini"
            value={`${selected.netGiniChange >= 0 ? "+" : "−"}${Math.abs(
              selected.netGiniChange ?? 0,
            ).toFixed(4)}`}
            delta={`${(baseline.netGini ?? 0).toFixed(4)} at baseline`}
          />
        </div>

        <p className="ai-scenarios-stat-note">
          Net government revenue = federal, state and local income and payroll
          taxes + state use taxes − refundable credits such as the EITC and
          refundable CTC − benefits such as SNAP, SSI, TANF, WIC and school
          meals. We count no sales, property or excise taxes, and we leave out
          health coverage such as Medicaid, CHIP and ACA premium tax credits.
          Under {scenarioName.toLowerCase()} adoption with{" "}
          {VARIANT_PHRASES[variantKey]}, we estimate that state income and use
          taxes before refundable credits{" "}
          {stateTaxMove(selected.stateTaxChange)}. Those state taxes include New
          York City&apos;s income tax and Maryland&apos;s county income taxes.
        </p>

        {crossover != null && (
          <p className="ai-scenarios-crossover">
            Under this variant, workers earning below{" "}
            <strong>${Math.round(crossover).toLocaleString("en-US")}</strong>{" "}
            {variantKey === "expansive" ? "lose" : "gain"} wage income against
            the CBO baseline.
          </p>
        )}

        <TiltCostChart scenarios={scenarios} />
        <p className="shift-sweep-description">
          The blue bars grow both factors at the scenario&apos;s GDP rate; the
          teal bars tilt the same growth toward capital as forecasters expect.
          {tiltKeptPct != null && (
            <>
              {" "}
              Under Rapid the tilt keeps {tiltKeptPct}% of the revenue gain on
              this all-government basis.
              {Number.isFinite(metadata.rapidFederalKeptPct) && (
                <>
                  {" "}
                  On the narrower federal basis, which adds the Budget
                  Lab&apos;s corporate-tax estimate, it keeps{" "}
                  {metadata.rapidFederalKeptPct}%. The corporate estimate rises
                  with capital income, cushioning the as-forecast case.
                </>
              )}
            </>
          )}
        </p>

        <VariantPairCharts scenarios={scenarios} scenarioName={scenarioName} />
        <p className="shift-sweep-description">
          Whether AI compresses or spreads the wage distribution is the
          assumption forecasters flag as least evidenced. Revenue stays
          positive across the whole range; the poverty outcome flips sign.
        </p>

        <RealizationChart rows={realizationRows} breakeven={breakeven} />
        <p className="shift-sweep-description">
          The Budget Lab assumes the realized share of capital income is
          unchanged by AI (the 100% point). If less of the new capital income
          reaches tax returns — accruing instead as unrealized gains or inside
          retirement accounts — the revenue gain shrinks linearly
          {breakeven != null
            ? " and turns negative below the breakeven."
            : unrealizedRevenue != null
              ? `, to ${fmtBillions(unrealizedRevenue)} if none of it does.`
              : "."}
        </p>

        <CapitalScopeTable scenarios={scenarios} scopeRows={scopeRows} />

        <div className="analysis-callout">
          <IconInfoCircle size={20} stroke={1.75} />
          <span>
            {metadata.corporateTaxScopeNote ??
              "PolicyEngine-US models the household sector; totals exclude corporate income tax."}
          </span>
        </div>

        <RunLine
          yearLabel={scenariosData.year}
          metadata={metadata}
          capital={SCENARIO_CAPITAL}
          revenue={`${SCENARIO_REVENUE} · ${scenarioInputsVintage(metadata)}`}
        >
          {" "}
          <Link to="/budget-lab">Read the full write-up</Link>.
        </RunLine>
      </div>
    </div>
  );
}

export default AIScenarios;
