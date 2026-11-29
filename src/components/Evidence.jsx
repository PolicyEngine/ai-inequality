import React from "react";

import { cite } from "../data/references";

// Each finding names its record in src/data/references.js; the card's source
// label, year and link come from that record.
const FINDINGS = {
  us: [
    {
      ref: "BrynjolfssonChandarandChen2026",
      title: "19% employment gap for young workers in AI-exposed jobs",
      detail:
        "In ADP payroll data from November 2022 to June 2026, employment of workers aged 22–25 in AI-exposed occupations fell 19% behind where it would be had it kept pace with same-age workers in less-exposed ones. Experienced workers show no comparable gap, and the shortfall comes from less hiring rather than more exits.",
    },
    {
      ref: "Chopraetal2025",
      title: "AI can technically perform skills worth 11.7% of US wage value",
      detail:
        "The paper puts that at about $1.2 trillion in wage value. Its model represents 151 million workers across 3,000 counties, covering 32,000+ skills, and measures technical exposure, not job loss.",
    },
    {
      ref: "Rockalletal2025",
      title: "AI may narrow wage gaps while widening wealth gaps",
      detail:
        "In a model calibrated to UK household data, AI could reduce wage inequality by displacing high-income workers, unlike earlier waves of automation. Wealth inequality rises in every AI scenario the paper reports, most when firms choose how much AI to adopt.",
    },
    {
      ref: "AnthropicEconomicIndex2026",
      title: "Claude use covers at least a quarter of tasks in 49% of occupations",
      detail:
        "Pooling its samples of Claude conversations through February 2026, Anthropic finds about 49% of occupations have seen at least a quarter of their tasks performed using Claude, little changed from its previous report. On Claude.ai, 53% of conversations augmented work and 44% automated it.",
    },
    {
      ref: "PWBM2025",
      title: "Generative AI projected to raise GDP 1.5% by 2035",
      detail:
        "PWBM estimates generative AI will raise the level of productivity and GDP by 1.5% by 2035 and nearly 3% by 2055, relative to a path without AI. It estimates generative AI could substantially affect 40% of current GDP, and expects it to affect just under 10% over time.",
    },
    {
      ref: "KorinekandLockwood2026",
      title: "AI threatens the labor taxes behind most federal revenue",
      detail:
        "About three quarters of US federal tax revenue comes from labor. Korinek and Lockwood recommend shifting the main revenue base from labor to consumption; some reforms make sense now, while others would be counterproductive until AI systems become far more autonomous.",
    },
  ],
  uk: [
    {
      ref: "JungandSrinivasaDesikan2024",
      title: "GenAI's effects on UK jobs depend heavily on policy choices",
      detail:
        "IPPR estimates existing generative AI exposes tasks that make up 11% of UK hours worked, rising to 59% if organisations integrate it more deeply. Its central integrated-AI scenario displaces 4.4 million jobs and adds £144bn (6.3%) to GDP a year.",
    },
    {
      ref: "DfE2023",
      title:
        "Professional occupations, finance, education and London face more AI exposure",
      detail:
        "The Department for Education's AI exposure study finds professional occupations, finance and insurance, information and communication, public administration, education, London and the South East relatively more exposed, both to AI in general and to large language models.",
    },
    {
      ref: "WarwickIER2026",
      title: "UK jobs directly involving AI could reach 3.9 million by 2035",
      detail:
        "Warwick IER's projections for DSIT and DCMS have jobs directly involving AI activities rising from 158,000 in 2024 to 3.9 million by 2035 in the adjusted Technological Opportunities scenario, one of several the report models. The authors note the findings do not represent government views.",
    },
    {
      ref: "PwCUK2026",
      title: "UK AI skills earn a wage premium as exposed roles' postings stay flat",
      detail:
        "PwC's 2026 AI Jobs Barometer puts the UK wage premium for workers with AI skills at 34.2% in 2025, up from 11% in 2024. Since 2012, job postings for the least AI-exposed roles have more than doubled, while postings for the most exposed have stayed broadly flat.",
    },
    {
      ref: "DSIT2026",
      title: "UK policy is starting to build the evidence pipeline",
      detail:
        "The government has created a Future of Work Unit to provide evidence on AI's impact on the economy and labour market, and reports more than one million AI courses delivered toward a 10 million worker upskilling goal by 2030.",
    },
  ],
};

function Evidence({ countryKey = "us" }) {
  const findings = FINDINGS[countryKey] ?? FINDINGS.us;
  const eyebrow =
    countryKey === "uk"
      ? "UK evidence and transferable research"
      : "Key findings (2025-2026)";

  return (
    <div id="evidence" className="evidence-section">
      <div className="section-header">
        <span className="eyebrow">{eyebrow}</span>
        <h2>What the research shows</h2>
      </div>

      <div className="evidence-grid">
        {findings.map((finding) => {
          const { ref, label, url } = cite(finding.ref);
          return (
            <div key={finding.ref} className="evidence-card">
              <span className="evidence-source">{`${label} (${ref.year})`}</span>
              <h3>{finding.title}</h3>
              <p className="evidence-detail">{finding.detail}</p>
              <a
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                className="evidence-link"
              >
                Read source{" "}
                <span className="evidence-link-arrow">{"\u2192"}</span>
              </a>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default Evidence;
