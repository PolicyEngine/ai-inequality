import React from "react";

const HERO_CONTENT = {
  us: {
    subtitle:
      "PolicyEngine provides open-source microsimulation infrastructure to analyze how tax and benefit policies mediate AI-driven economic change — from wage shifts to capital concentration to labor displacement.",
    stats: [
      {
        value: "11.7%",
        label: "of US wage value is in skills AI can technically perform",
        source: "MIT Iceberg Index",
        url: "https://arxiv.org/abs/2510.25137",
      },
      {
        value: "19%",
        label:
          "fewer 22–25-year-olds in AI-exposed jobs than if they had kept pace with less-exposed peers since late 2022",
        source: "Stanford DEL 2026",
        url: "https://digitaleconomy.stanford.edu/publication/canaries-in-the-coal-mine-six-facts-about-the-recent-employment-effects-of-artificial-intelligence/",
      },
      {
        value: "$1.2T",
        label: "in US wage value tied to skills AI can technically perform",
        source: "MIT Iceberg Index",
        url: "https://arxiv.org/abs/2510.25137",
      },
    ],
  },
  uk: {
    subtitle:
      "PolicyEngine provides open-source microsimulation infrastructure to analyse how UK tax and benefit policy mediates AI-driven economic change — from wage shifts to capital concentration to labour displacement.",
    stats: [
      {
        value: "59%",
        label: "of UK hours worked are on tasks exposed to more integrated AI",
        source: "IPPR",
        url: "https://www.ippr.org/articles/transformed-by-ai",
      },
      {
        value: "£144bn",
        label: "more GDP a year in IPPR's central integrated-AI scenario",
        source: "IPPR",
        url: "https://www.ippr.org/articles/transformed-by-ai",
      },
      {
        value: "3.9m",
        label:
          "UK jobs directly involving AI activities by 2035 in the experimental AI-adjusted projection for the Technological Opportunities scenario",
        source: "GOV.UK AI skills projections",
        url: "https://www.gov.uk/government/publications/ai-skills-for-life-and-work-labour-market-and-skills-projections/ai-skills-for-life-and-work-labour-market-and-skills-projections",
      },
    ],
  },
};

function Hero({ countryKey = "us" }) {
  const content = HERO_CONTENT[countryKey] ?? HERO_CONTENT.us;
  const stats = content.stats;

  return (
    <div className="hero">
      <div className="hero-content">
        <h1>
          How will policy shape{" "}
          <span className="highlight">AI's impact on inequality?</span>
        </h1>
        <p className="hero-subtitle">{content.subtitle}</p>
        <div className="hero-cta">
          <a href="#evidence" className="cta-button primary">
            Explore the research
          </a>
          <a href="#get-involved" className="cta-button outline">
            Get involved
          </a>
        </div>
      </div>

      <div className="hero-stats">
        {stats.map((stat, idx) => (
          <a
            key={idx}
            href={stat.url}
            target="_blank"
            rel="noopener noreferrer"
            className="stat-box"
          >
            <div className="stat-value">{stat.value}</div>
            <div className="stat-label">{stat.label}</div>
            <div className="stat-source">{stat.source} →</div>
          </a>
        ))}
      </div>
    </div>
  );
}

export default Hero;
