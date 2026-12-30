import React from "react";
import growth from "../data/aiScenariosData.json";
import shifts from "../data/ukShiftSweepData.json";

const growthCount = new Set(growth.scenarios.map((row) => row.name)).size;
const shiftCount = new Set(shifts.scenarios.map((row) => row.shift_pct)).size;

const Source = ({ href, children }) => (
  <a
    href={href}
    target="_blank"
    rel="noopener noreferrer"
    className="inline-source"
  >
    {children}
  </a>
);

function Approach({ countryKey = "us" }) {
  const isUK = countryKey === "uk";
  const pipeline = [
    {
      step: 1,
      title: "AI economic scenarios",
      description: "Inputs from researchers, forecasters, economic models",
    },
    {
      step: 2,
      title: "PolicyEngine microsimulation",
      description: isUK
        ? "Open-source UK tax-benefit model and data-processing code"
        : "Open-source tax-benefit models for US, UK, Canada",
    },
    {
      step: 3,
      title: "Distributional outcomes",
      description: isUK
        ? "Inequality metrics, fiscal impacts, winners/losers analysis"
        : "Inequality metrics, poverty rates, winners/losers analysis",
    },
    {
      step: 4,
      title: "Policy comparison",
      description:
        "Current law vs. UBI, expanded safety nets, capital taxation, hybrid approaches",
    },
  ];

  const capabilities = [
    {
      title: "Open source",
      description: (
        <>
          We publish our tax-benefit models and data-processing code as open
          source, with the models under{" "}
          <Source href="https://github.com/PolicyEngine/policyengine-core/blob/master/LICENSE">
            AGPL-3.0
          </Source>
          . 10,000+ policy parameters encoded across country tax-benefit
          systems, including the UK.
        </>
      ),
    },
    {
      title: "Proven infrastructure",
      description: (
        <>
          <Source href={`https://www.policyengine.org/${countryKey}/users`}>
            Government teams, research groups and benefit services
          </Source>{" "}
          use PolicyEngine.{" "}
          <Source href={`https://www.policyengine.org/${countryKey}/citations`}>
            Legislators and academic researchers
          </Source>{" "}
          cite its work.
        </>
      ),
    },
    {
      title: "AI-native",
      description: (
        <>
          PolicyEngine uses{" "}
          <Source href="https://policyengine.org/us/research/multi-agent-workflows-policy-research">
            multi-agent AI
          </Source>{" "}
          to encode policy rules at scale, enabling rapid model expansion for
          new scenarios.
        </>
      ),
    },
  ];

  return (
    <div className="approach-section">
      <div className="section-header">
        <span className="eyebrow">PolicyEngine's role</span>
        <h2>Our approach</h2>
      </div>

      <div className="approach-pipeline">
        {pipeline.map((item, idx) => (
          <React.Fragment key={idx}>
            <div className="pipeline-step">
              <div className="pipeline-number">{item.step}</div>
              <h3>{item.title}</h3>
              <p>{item.description}</p>
            </div>
            {idx < pipeline.length - 1 && (
              <div className="pipeline-arrow">{"\u2192"}</div>
            )}
          </React.Fragment>
        ))}
      </div>

      <div className="approach-description">
        <p>
          We don't forecast AI's trajectory or prescribe optimal policies. We
          provide the infrastructure to translate any AI economic scenario into
          household-level distributional outcomes under different policy regimes{" "}
          {"\u2014"} enabling researchers, policymakers, and funders to evaluate
          policy responses rigorously.
        </p>
      </div>

      <div className="capability-grid">
        {capabilities.map((item, idx) => (
          <div key={idx} className="capability-card">
            <h3>{item.title}</h3>
            <p>{item.description}</p>
          </div>
        ))}
      </div>

      <div className="uncertainty-box">
        <h3>Quantifying uncertainty</h3>
        <p>
          {isUK ? "The OBR" : "CBO"} builds its budget projections on one
          central economic forecast. AI could take the economy down very
          different paths, so we run a range of scenarios and show how policy
          impacts vary across them.
        </p>
        <div className="uncertainty-stats">
          <div className="uncertainty-stat">
            <div className="uncertainty-value">
              {isUK ? shiftCount : growthCount}
            </div>
            <div className="uncertainty-label">
              {isUK
                ? "Income-shift levels, including today's baseline"
                : "Growth scenarios"}
            </div>
          </div>
          <div className="uncertainty-stat">
            <div className="uncertainty-value">10,000+</div>
            <div className="uncertainty-label">Policy parameters encoded</div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default Approach;
