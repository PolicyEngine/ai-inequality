import React from "react";
import { Link, useSearchParams } from "react-router-dom";
import AIScenarios from "../components/AIScenarios";
import BaselineDistributionSummary from "../components/BaselineDistributionSummary";
import ResultsChangelog, { ResultsAsOf } from "../components/ResultsChangelog";
import ShiftSweep from "../components/ShiftSweep";
import aiScenariosData from "../data/aiScenariosData.json";
import shiftResultsChangelog from "../data/shiftResultsChangelog.json";
import {
  aiInequalityUrl,
  COUNTRIES,
  countryFromSearchParams,
  countrySearchParams,
  EXPERIMENT_LIMITS,
} from "../utils/countryConfig";
import { forecastBand } from "../utils/forecastEquivalence";
import {
  baselineYearLabel,
  dataLabel,
  policyEngineLabel,
  predatesHeadStartCorrection,
} from "../utils/modelMetadata";
import { countsHealthTanf } from "../utils/sweepRevenue";
import { useRovingRadioGroup } from "../utils/useRovingRadioGroup";

// The scenario calibration is US-specific (Karger et al. survey via The
// Budget Lab), so the scenarios section and the forecast band on the sweep
// render for the US view only.
const US_FORECAST_BAND = forecastBand(aiScenariosData);

const COUNTRY_KEYS = Object.keys(COUNTRIES);

function formatTrillions(value, currencySymbol) {
  return value == null ? "-" : `${currencySymbol}${value.toFixed(1)}T`;
}

function formatShare(value) {
  return value == null ? "-" : `${Math.round(value * 100)}%`;
}

function formatBillionsChange(value, currencySymbol) {
  if (value == null) return "-";
  // A true minus sign and thousands separators, as the rest of the page prints.
  const sign = value >= 0 ? "+" : "\u2212";
  const whole = Math.round(Math.abs(value)).toLocaleString("en-US");
  return `${sign}${currencySymbol}${whole}B`;
}

function formatPct1(value) {
  return value == null ? "-" : `${(value * 100).toFixed(1)}%`;
}

function troughOf(scenarios, field) {
  const rows = scenarios.filter((row) => Number.isFinite(row[field]));
  if (rows.length === 0) return null;
  const row = rows.reduce((min, r) => (r[field] < min[field] ? r : min));
  return { revenueB: row[field], shift: row.shift_pct };
}

function headlineFindings(sweepData) {
  const scenarios = sweepData?.scenarios ?? [];
  const baseline = scenarios.find((s) => s.shift_pct === 0);
  const hundred = scenarios.find((s) => s.shift_pct === 100);
  if (!baseline || !hundred) return null;
  const trough = scenarios.reduce(
    (min, row) =>
      (row.total_rev_change_b ?? row.revenue_change_b ?? 0) <
      (min.total_rev_change_b ?? min.revenue_change_b ?? 0)
        ? row
        : min,
    baseline,
  );
  const deciles =
    sweepData?.metadata?.baseline_facts?.decile_impacts?.scenarios ?? [];
  const lastDecileScen = deciles.find((s) => s.shift_pct === 100);
  const topDecilePct =
    lastDecileScen?.deciles?.find((d) => d.decile === 10)?.pct_change ?? null;
  // The US sweep's fifth and sixth deciles lose nearly the same share, and
  // known errors in the data can swap their order, so the page names both.
  const middlePcts = [5, 6].map(
    (n) => lastDecileScen?.deciles?.find((d) => d.decile === n)?.pct_change,
  );
  const middleLosesHalf = middlePcts.every((pct) => pct > -55 && pct < -45);
  let worstDecile = null;
  let worstPct = null;
  for (const d of lastDecileScen?.deciles ?? []) {
    if (
      Number.isFinite(d.pct_change) &&
      d.decile !== 10 &&
      (worstPct == null || d.pct_change < worstPct)
    ) {
      worstPct = d.pct_change;
      worstDecile = d.decile;
    }
  }
  return {
    baselineGini: baseline.net_gini,
    hundredGini: hundred.net_gini,
    baselinePoverty: baseline.spm_poverty_rate,
    hundredPoverty: hundred.spm_poverty_rate,
    troughRevenueB:
      trough.total_rev_change_b ?? trough.revenue_change_b ?? null,
    troughShift: trough.shift_pct,
    // The same trough on the basis the forecast scenarios use, which leaves
    // health coverage out. Null for runs that don't count health coverage.
    troughExcludingHealth: countsHealthTanf(sweepData)
      ? troughOf(scenarios, "total_rev_change_excluding_health_b")
      : null,
    topDecilePct,
    middleLosesHalf,
    worstDecile,
    worstPct: worstPct != null ? worstPct / 100 : null,
  };
}

function IncomeShift() {
  const [searchParams, setSearchParams] = useSearchParams();
  const countryKey = countryFromSearchParams(searchParams);
  const country = COUNTRIES[countryKey];
  const sweepData = country.sweepData;
  const metadata = sweepData.metadata ?? {};
  const baselineFacts = metadata.baseline_facts ?? {};
  const docsUrl =
    metadata.model_url ?? "https://policyengine.github.io/policyengine-us/";
  const modelLabel = policyEngineLabel(metadata);
  const currencySymbol = metadata.currency_symbol ?? "$";
  const laborTerm = metadata.labor_label ?? "labor";
  const overviewUrl = aiInequalityUrl(countryKey);
  const yearLabel = baselineYearLabel(
    metadata,
    metadata.year ?? sweepData.year,
  );
  const countryNav = useRovingRadioGroup(COUNTRY_KEYS, countryKey);
  const findings = headlineFindings(sweepData);
  const scenariosMetadata = aiScenariosData.metadata ?? {};

  const selectCountry = (key) => {
    setSearchParams(countrySearchParams(key));
  };

  return (
    <>
      <div className="section section-alt policy-analysis-hero">
        <div className="policy-analysis-hero-card">
          <a
            href={overviewUrl}
            target="_top"
            className="policy-analysis-back-link"
          >
            Back to AI inequality overview
          </a>
          <div className="policy-analysis-kicker">Income-shift experiment</div>
          <h1>What if income shifts from {laborTerm} to capital?</h1>
          <div
            className="policy-analysis-country-tabs"
            role="radiogroup"
            aria-label="Country"
          >
            {Object.entries(COUNTRIES).map(([key, option]) => (
              <button
                key={key}
                ref={countryNav.getRef(key)}
                type="button"
                role="radio"
                aria-checked={countryKey === key}
                tabIndex={countryKey === key ? 0 : -1}
                className={`analysis-tab ${countryKey === key ? "active" : ""}`}
                onClick={() => selectCountry(key)}
                onKeyDown={countryNav.keyDownHandler(selectCountry)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <p className="policy-analysis-subtitle">
            {countryKey === "us" ? (
              <>
                First, we score three AI futures, built from economists&apos;
                forecasts for slow, moderate and rapid AI adoption, through the
                full tax and benefit system. Then we shift 0–100% of{" "}
                {laborTerm} income into capital and show how current law
                responds.
              </>
            ) : (
              <>
                A direct view of the experiment: remove positive{" "}
                {laborTerm} income, route the same amount through existing
                positive capital income, and measure distributional and fiscal
                effects under current law.
              </>
            )}
          </p>
          {countryKey === "us" && (
            <ResultsAsOf
              subject="Shift experiment results"
              changelog={shiftResultsChangelog}
            />
          )}

          <div className="policy-analysis-brief">
            <div className="policy-analysis-brief-card">
              <h2>Baseline facts</h2>
              <p>
                The {yearLabel} {country.label} baseline contains{" "}
                <strong>
                  {formatTrillions(
                    baselineFacts.labor_income_t,
                    currencySymbol,
                  )}
                </strong>{" "}
                in the positive {laborTerm} income we shift and{" "}
                <strong>
                  {formatTrillions(
                    baselineFacts.positive_capital_income_t,
                    currencySymbol,
                  )}
                </strong>{" "}
                in positive capital income. About{" "}
                <strong>
                  {formatShare(
                    baselineFacts.households_with_positive_capital_income_share,
                  )}
                </strong>{" "}
                of households receive any positive capital income.
              </p>
            </div>
            <div className="policy-analysis-brief-card">
              <h2>The experiment</h2>
              <p>
                We reduce positive employment and self-employment income by 0%
                to 100% in 10-point steps, then add the same weighted total to
                positive capital income. We scale every positive amount by one
                common factor, so each person gains in proportion to the capital
                income they already receive. {EXPERIMENT_LIMITS[countryKey]}
              </p>
            </div>
            <div className="policy-analysis-brief-card">
              <h2>Model</h2>
              <p>
                {countryKey === "us" ? (
                  <>
                    The forecast scenarios and the shift experiment come from
                    separate runs, and each section names its own. The scenarios
                    run <strong>{policyEngineLabel(scenariosMetadata)}</strong>{" "}
                    on {dataLabel(scenariosMetadata)} for{" "}
                    <strong>{aiScenariosData.year}</strong>. The shift
                    experiment runs <strong>{modelLabel}</strong> on{" "}
                    {dataLabel(metadata)} for <strong>{yearLabel}</strong>.
                    Their baselines differ too: SPM poverty is{" "}
                    {formatPct1(aiScenariosData.baseline?.povertyRate)} in the{" "}
                    {aiScenariosData.year} run and{" "}
                    {formatPct1(findings?.baselinePoverty)} in the {yearLabel}{" "}
                    run.
                  </>
                ) : (
                  <>
                    Results shown here come from <strong>{modelLabel}</strong>{" "}
                    on a <strong>{yearLabel}</strong> baseline.
                  </>
                )}{" "}
                See the{" "}
                <a href={docsUrl} target="_blank" rel="noreferrer">
                  PolicyEngine model documentation
                </a>
                .
                {predatesHeadStartCorrection(metadata) && (
                  <>
                    {" "}
                    The shift experiment predates the{" "}
                    <Link to="/budget-lab">
                      September 2026 Head Start correction
                    </Link>
                    : its benefits and net income still include Head Start and
                    Early Head Start, which the AI scenarios leave out.
                  </>
                )}
              </p>
            </div>
          </div>

          <BaselineDistributionSummary
            sweepData={sweepData}
            incomeDistributionData={country.incomeDistributionData}
          />
        </div>
      </div>

      {countryKey === "us" && (
        <div className="section">
          <AIScenarios />
        </div>
      )}

      {findings && (
        <div className="section section-alt">
          <div className="policy-analysis-kicker">
            Shift experiment results, {yearLabel}
          </div>
          <div className="policy-analysis-brief">
            <div className="policy-analysis-brief-card">
              <h2>Inequality</h2>
              <p>
                Net-income Gini rises from{" "}
                <strong>{findings.baselineGini?.toFixed(3)}</strong> at baseline
                to <strong>{findings.hundredGini?.toFixed(3)}</strong> at a 100%
                shift.
              </p>
            </div>
            {findings.hundredPoverty > 0 && (
              <div className="policy-analysis-brief-card">
                <h2>Poverty</h2>
                <p>
                  SPM poverty rises from{" "}
                  <strong>{formatPct1(findings.baselinePoverty)}</strong> to{" "}
                  <strong>{formatPct1(findings.hundredPoverty)}</strong>.
                </p>
              </div>
            )}
            <div className="policy-analysis-brief-card">
              <h2>Government revenue</h2>
              <p>
                {findings.troughExcludingHealth
                  ? "Counting the rise in health coverage spending, the"
                  : "The"}{" "}
                change in net revenue bottoms out at{" "}
                <strong>
                  {formatBillionsChange(
                    findings.troughRevenueB,
                    currencySymbol,
                  )}
                </strong>{" "}
                at a {findings.troughShift}% shift under current law.
                {findings.troughExcludingHealth && (
                  <>
                    {" "}
                    Leaving health coverage out, as the forecast scenarios do,
                    it bottoms out at{" "}
                    <strong>
                      {formatBillionsChange(
                        findings.troughExcludingHealth.revenueB,
                        currencySymbol,
                      )}
                    </strong>{" "}
                    at a {findings.troughExcludingHealth.shift}% shift.
                  </>
                )}
              </p>
            </div>
            {findings.topDecilePct != null && (
              <div className="policy-analysis-brief-card">
                <h2>Winners and losers</h2>
                <p>
                  At a 100% shift, the top decile&apos;s mean net income{" "}
                  {findings.topDecilePct >= 0 ? "rises" : "falls"}{" "}
                  <strong>
                    {`${Math.abs(findings.topDecilePct).toFixed(0)}%`}
                  </strong>
                  {findings.middleLosesHalf ? (
                    ", while the fifth and sixth deciles each lose about half of theirs."
                  ) : findings.worstPct != null && findings.worstDecile ? (
                    <>
                      {" "}
                      while decile {findings.worstDecile}&apos;s{" "}
                      {findings.worstPct < 0 ? "falls" : "rises"}{" "}
                      <strong>{formatPct1(Math.abs(findings.worstPct))}</strong>
                      .
                    </>
                  ) : (
                    "."
                  )}
                </p>
              </div>
            )}
          </div>
        </div>
      )}

      <ShiftSweep
        sweepData={sweepData}
        forecastBand={countryKey === "us" ? US_FORECAST_BAND : null}
      />
      {countryKey === "us" && (
        <ResultsChangelog changelog={shiftResultsChangelog} />
      )}
    </>
  );
}

export default IncomeShift;
