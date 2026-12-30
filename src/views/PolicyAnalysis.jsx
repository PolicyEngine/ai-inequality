import React from "react";
import { useSearchParams } from "react-router-dom";
import BaselineDistributionSummary from "../components/BaselineDistributionSummary";
import CaliforniaRevenue from "../components/CaliforniaRevenue";
import IncomeDistributionBreakdown from "../components/IncomeDistributionBreakdown";
import RevenueByGovernment from "../components/RevenueByGovernment";
import ResultsChangelog, { ResultsAsOf } from "../components/ResultsChangelog";
import ShiftSweep from "../components/ShiftSweep";
import { healthCoverageCopy } from "../components/healthCoverageCopy";
import revenueLines from "../data/revenueLines.json";
import shiftResultsChangelog from "../data/shiftResultsChangelog.json";
import {
  COUNTRIES,
  countryFromSearchParams,
  EXPERIMENT_LIMITS,
  incomeShiftUrl,
} from "../utils/countryConfig";
import {
  baselineYearLabel,
  dataLabel,
  policyEngineLabel,
} from "../utils/modelMetadata";
import { showsHealthCoverageFigures } from "../utils/sweepRevenue";

function formatTrillions(value, currencySymbol) {
  return value == null ? "—" : `${currencySymbol}${value.toFixed(1)}T`;
}

function formatShare(value) {
  return value == null ? "—" : `${Math.round(value * 100)}%`;
}

function HealthCoverageSection({ metadata, year }) {
  const copy = healthCoverageCopy(revenueLines).section;
  return (
    <section className="section health-coverage">
      <div className="analysis-header">
        <h2>{copy.heading}</h2>
        <p className="analysis-subtitle">{copy.intro}</p>
      </div>
      <RevenueByGovernment
        revenueLines={revenueLines}
        metadata={metadata}
        year={year}
      />
      <CaliforniaRevenue
        revenueLines={revenueLines}
        metadata={metadata}
        year={year}
      />
    </section>
  );
}

function PolicyAnalysis() {
  const [searchParams] = useSearchParams();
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
  const yearLabel = baselineYearLabel(
    metadata,
    metadata.year ?? sweepData.year,
  );

  return (
    <>
      <div className="section section-alt policy-analysis-hero">
        <div className="policy-analysis-hero-card">
          <div className="policy-analysis-kicker">Policy analysis</div>
          <h1>What if income shifts from {laborTerm} to capital?</h1>
          <p className="policy-analysis-subtitle">
            This page is a concrete example of the kind of work we want to do
            more of: define a plausible AI-driven economic shock, run it through
            PolicyEngine, and show who gains, who loses, and how the public
            budget responds under current law.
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
                {country.incomeDistributionData ? (
                  <>
                    The baseline facts, the health coverage figures and the
                    shift experiment come from <strong>{modelLabel}</strong>
                    {dataLabel(metadata) && <> on {dataLabel(metadata)}</>} for{" "}
                    <strong>{yearLabel}</strong>. The current income
                    distribution chart comes from an earlier run
                    {country.incomeDistributionData.source && (
                      <>
                        ,{" "}
                        {policyEngineLabel(
                          country.incomeDistributionData.source,
                        )}
                      </>
                    )}
                    .{" "}
                  </>
                ) : (
                  <>
                    Results shown here come from <strong>{modelLabel}</strong>{" "}
                    on a <strong>{yearLabel}</strong> baseline.{" "}
                  </>
                )}
                For the model structure and variable definitions, see the{" "}
                <a href={docsUrl} target="_blank" rel="noreferrer">
                  PolicyEngine model documentation
                </a>
                .
              </p>
            </div>
          </div>

          <div className="policy-analysis-actions">
            <a
              href={incomeShiftUrl(countryKey)}
              target="_top"
              className="policy-analysis-primary-link"
            >
              Open the income-shift experiment
            </a>
          </div>

          <BaselineDistributionSummary
            sweepData={sweepData}
            incomeDistributionData={country.incomeDistributionData}
          />
        </div>
      </div>

      {showsHealthCoverageFigures(countryKey, sweepData) && (
        <HealthCoverageSection
          metadata={metadata}
          year={metadata.year ?? sweepData.year}
        />
      )}
      {country.incomeDistributionData && <IncomeDistributionBreakdown />}
      <ShiftSweep sweepData={sweepData} />
      {countryKey === "us" && (
        <ResultsChangelog changelog={shiftResultsChangelog} />
      )}
    </>
  );
}

export default PolicyAnalysis;
