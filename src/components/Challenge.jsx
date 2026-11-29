import React from "react";
import {
  IconTrendingUp,
  IconBuildingBank,
  IconUsers,
} from "@tabler/icons-react";

import { cite } from "../data/references";

// An inline link to a record in src/data/references.js, so the page and the
// references list always open the same document.
const Source = ({ id, children }) => (
  <a
    href={cite(id).url}
    target="_blank"
    rel="noopener noreferrer"
    className="inline-source"
  >
    {children}
  </a>
);

function Challenge({ countryKey = "us" }) {
  const isUK = countryKey === "uk";
  const mechanisms = isUK
    ? [
        {
          icon: <IconTrendingUp size={28} stroke={1.5} />,
          title: "Wage inequality",
          description: (
            <>
              UK evidence is still emerging, but{" "}
              <Source id="PwCUK2026">PwC's 2026 AI Jobs Barometer</Source> finds
              a 34.2% UK wage premium for workers with AI skills in 2025, up
              from 11% in 2024, while job postings for the most AI-exposed roles
              have stayed broadly flat since 2012 and postings for the least
              exposed have more than doubled.
            </>
          ),
        },
        {
          icon: <IconBuildingBank size={28} stroke={1.5} />,
          title: "Capital-labour shift",
          description: (
            <>
              We do not yet have a strong UK-specific forecast for AI shifting
              income from labour to capital. The prototype therefore
              stress-tests that mechanism directly in the UK tax-benefit system,
              while <Source id="Rockalletal2025">IMF research</Source>{" "}
              calibrated to UK household data suggests AI can widen wealth gaps
              even where it narrows wage gaps.
            </>
          ),
        },
        {
          icon: <IconUsers size={28} stroke={1.5} />,
          title: "Labour displacement",
          description: (
            <>
              <Source id="JungandSrinivasaDesikan2024">IPPR</Source> estimates
              existing generative AI exposes tasks that make up 11% of UK hours
              worked, rising to 59% if organisations integrate it more deeply.
              With integrated AI, its illustrative full-displacement scenario
              displaces 7.9 million jobs; its full-augmentation scenario
              displaces none.
            </>
          ),
        },
      ]
    : [
        {
          icon: <IconTrendingUp size={28} stroke={1.5} />,
          title: "Wage inequality",
          description: (
            <>
              AI may widen or narrow wage gaps depending on which tasks it
              complements and which it automates.{" "}
              <Source id="BrynjolfssonChandarandChen2026">
                Stanford DEL (2026)
              </Source>{" "}
              finds a 19% employment gap for workers aged 22–25 in AI-exposed
              jobs, compared with same-age workers in less-exposed ones, and no
              comparable gap for experienced workers; base pay trends differ
              little by age or exposure.
            </>
          ),
        },
        {
          icon: <IconBuildingBank size={28} stroke={1.5} />,
          title: "Capital-labor shift",
          description: (
            <>
              AI may shift income from labor to capital. Across European regions
              from 2000 to 2017,{" "}
              <Source id="Minnitietal2025">
                Minniti, Prettner and Venturini (2025)
              </Source>{" "}
              estimate that each doubling of a region's AI patents per worker
              lowered its labor share by 0.5–1.6%. An{" "}
              <Source id="Rockalletal2025">IMF working paper (2025)</Source>{" "}
              calibrated to UK data finds AI could narrow wage inequality but
              widen wealth inequality, most when firms choose how much AI to
              adopt.
            </>
          ),
        },
        {
          icon: <IconUsers size={28} stroke={1.5} />,
          title: "Labor displacement",
          description: (
            <>
              <Source id="Chopraetal2025">MIT's Iceberg Index</Source> estimates
              that AI can technically perform skills worth 11.7% of US wage
              value, about $1.2 trillion. It measures exposure, not job loss.
            </>
          ),
        },
      ];
  const callout = isUK ? (
    <>
      UK-specific research is thinner than the US evidence base. In January
      2026 the government reported setting up a{" "}
      <Source id="DSIT2026">Future of Work Unit</Source> to provide evidence on
      AI's labour-market effects, and in June 2026 it announced an{" "}
      <Source id="HMTDSIT2026">AI Economics Institute</Source> that
      incorporates the unit. This prototype shows how that evidence can feed
      distributional policy analysis.
    </>
  ) : (
    <>
      <Source id="CBO2025">CBO</Source> scores bills with a point estimate,
      not a range, against a single current-law baseline. AI amplifies the
      need for{" "}
      <Source id="BrynjolfssonKorinekAgrawal2025">scenario planning</Source>{" "}
      across multiple growth trajectories.
    </>
  );

  return (
    <div className="challenge-section">
      <div className="section-header">
        <span className="eyebrow">Why this matters</span>
        <h2>The challenge</h2>
        <p className="section-intro">
          AI could reshape market incomes through three mechanisms, each
          creating profound uncertainty:
        </p>
      </div>

      <div className="challenge-cards">
        {mechanisms.map((item, idx) => (
          <div key={idx} className="mechanism-card">
            <div className="mechanism-icon">{item.icon}</div>
            <h3>{item.title}</h3>
            <p>{item.description}</p>
          </div>
        ))}
      </div>

      <div className="challenge-callout">
        <p>{callout}</p>
      </div>
    </div>
  );
}

export default Challenge;
