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
        "In payroll data for a panel of ADP client firms, from November 2022 to June 2026, full-time employment among workers aged 22–25 in the two most AI-exposed quintiles of occupations ended 19% below where it would be had it kept pace with full-time employment of same-age workers in the three least-exposed quintiles. Experienced workers show no comparable gap. The authors trace the divergence mainly to less hiring rather than more exits. From 2022 to 2024, the American Community Survey showed a smaller employment-growth gap between the highest and lowest AI-exposure quintiles than the ADP panel did.",
    },
    {
      ref: "Chopraetal2025",
      title: "AI can technically perform skills worth 11.7% of US wage value",
      detail:
        "The paper puts that at about $1.2 trillion in wage value. Its model represents 151 million workers across 3,000 counties and 32,000+ skills; the index measures technical exposure, not job loss.",
    },
    {
      ref: "Rockalletal2025",
      title: "AI may narrow wage gaps while widening wealth gaps",
      detail:
        "In a model calibrated to UK household data, AI could reduce wage inequality by displacing high-income workers, unlike earlier waves of automation. Wealth inequality rises in each AI scenario in its main results, most when firms choose how much AI to adopt.",
    },
    {
      ref: "AnthropicEconomicIndex2026",
      title:
        "Claude conversations have involved at least a quarter of the tasks in 49% of occupations",
      detail:
        "Pooling its samples through February 2026, Anthropic finds that Claude conversations have involved at least a quarter of the listed tasks for about 49% of occupations, little changed from its previous report. In February 2026, 53% of Claude.ai conversations followed augmentation patterns and 44% followed automation patterns.",
    },
    {
      ref: "PWBM2025",
      title: "PWBM projects generative AI will raise GDP 1.5% by 2035",
      detail:
        "PWBM estimates generative AI will raise the level of productivity and GDP by 1.5% by 2035 and nearly 3% by 2055, relative to a path without AI. It estimates generative AI could substantially affect 40% of current GDP; because only some exposed tasks will pay to automate, it expects AI to affect just under 10% of current GDP over time, rising to about 15% within two decades.",
    },
    {
      ref: "KorinekandLockwood2026",
      title: "AI threatens the labor taxes behind most federal tax revenue",
      detail:
        "Citing a congressional report's 2023 data, Korinek and Lockwood note that about three quarters of US federal tax revenue came from labor. They recommend shifting the main revenue base from labor to consumption, and find that some reforms make sense now, while others would be counterproductive until AI systems become far more autonomous.",
    },
  ],
  uk: [
    {
      ref: "JungandSrinivasaDesikan2024",
      title: "GenAI's effects on UK jobs depend heavily on policy choices",
      detail:
        "IPPR estimates existing generative AI exposes tasks that make up 11% of UK hours worked, rising to 59% if organisations integrate it more deeply. Its central integrated-AI scenario displaces 4.4 million jobs and raises GDP by £144bn (6.3%).",
    },
    {
      ref: "DfE2023",
      title:
        "Professional occupations, finance, education and London face more AI exposure",
      detail:
        "The Department for Education's AI exposure study finds professional occupations, finance and insurance, information and communication, public administration, education, London and the South East relatively more exposed to AI, with a very similar pattern for large language models.",
    },
    {
      ref: "WarwickIER2026",
      title: "UK jobs directly involving AI could reach 3.9 million by 2035",
      detail:
        "In projections that DSIT and DCMS supported, Warwick IER has jobs directly involving AI activities rising from 158,000 in 2024 to 3.9 million by 2035, in an experimental AI adjustment of the Technological Opportunities scenario, the one of four the report judges most plausible. The report states its findings do not represent government views.",
    },
    {
      ref: "PwCUK2026",
      title:
        "The UK wage premium for specialist AI skills tripled, while postings for the most exposed roles fell back to about their 2012 level",
      detail:
        "PwC's 2026 AI Jobs Barometer, which analyses job adverts, finds an average UK wage premium of 34.2% for specialist AI skills in 2025, up from 11% in 2024. By 2025, job postings for the least AI-exposed quarter of occupations had more than doubled from 2012, while postings for the most exposed quarter had returned to about their 2012 level.",
    },
    {
      ref: "DSIT2026",
      title: "The UK government set up a unit to study AI's labour-market effects",
      detail:
        "In January 2026 the government reported that it had set up a Future of Work Unit to provide evidence on AI's impact on the labour market, and that it had worked with industry to deliver more than one million AI courses toward its goal of upskilling 10 million workers by 2030.",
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
