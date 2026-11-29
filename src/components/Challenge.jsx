import React from "react";
import {
  IconTrendingUp,
  IconBuildingBank,
  IconUsers,
} from "@tabler/icons-react";

import { cite } from "../data/references";
import { incomeShiftUrl } from "../utils/countryConfig";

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
              <Source id="PwCUK2026">PwC's 2026 AI Jobs Barometer</Source>, which
              analyses job adverts, finds an average UK wage premium of 34.2% for
              specialist AI skills in 2025, up from 11% in 2024. By 2025, job
              postings for the most AI-exposed quarter of occupations had
              returned to about their 2012 level, while postings for the least
              exposed quarter had more than doubled.
            </>
          ),
        },
        {
          icon: <IconBuildingBank size={28} stroke={1.5} />,
          title: "Capital-labour shift",
          description: (
            <>
              In an <Source id="Rockalletal2025">IMF working paper</Source>, the
              authors calibrate a model to UK data and assume, in their
              baseline, that AI raises the aggregate capital share from 2014 to
              2048 by as much as automation did from 1980 to 2014. They find AI
              could widen wealth gaps even as it narrows wage gaps.
              PolicyEngine's{" "}
              <a
                href={incomeShiftUrl("uk")}
                target="_top"
                className="inline-page-link"
              >
                labour-to-capital shift experiment
              </a>{" "}
              runs stylised shifts of 0% to 100% of positive labour income into
              capital income through the UK tax-benefit system.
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
              complements and which it automates. In payroll data for a panel
              of ADP client firms,{" "}
              <Source id="BrynjolfssonChandarandChen2026">
                Stanford DEL (2026)
              </Source>{" "}
              finds that from November 2022 to June 2026, full-time employment
              among workers aged 22–25 fell about 11% in the two most
              AI-exposed quintiles of occupations and grew about 10% in the
              three least-exposed quintiles, leaving the exposed group 19% below
              where it would be had it kept pace. Experienced workers show no comparable gap, and
              base pay trends differ little by age or exposure.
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
              estimate that a region's labor share falls by 0.5–1.6% of its
              level for each doubling of its AI patent stock per worker. An{" "}
              <Source id="Rockalletal2025">IMF working paper (2025)</Source> that
              calibrates its model to UK data finds AI could narrow wage
              inequality but widen wealth inequality, most when firms choose how
              much AI to adopt.
            </>
          ),
        },
        {
          icon: <IconUsers size={28} stroke={1.5} />,
          title: "Labor displacement",
          description: (
            <>
              <Source id="Chopraetal2025">MIT's 2025 Iceberg Index</Source>{" "}
              estimates that AI can technically perform skills worth 11.7% of US
              wage value, about $1.2 trillion. It measures exposure, not job
              loss.
            </>
          ),
        },
      ];
  const callout = isUK ? (
    <>
      In January 2026 the government reported setting up a{" "}
      <Source id="DSIT2026">Future of Work Unit</Source> to provide evidence on
      AI's labour-market effects, and in June 2026 it announced an{" "}
      <Source id="HMTDSIT2026">AI Economics Institute</Source> that
      incorporates the unit.
    </>
  ) : (
    <>
      <Source id="CBO2025">CBO</Source> gives nearly every bill a full
      committee approves a point estimate, not a range, against its
      current-law baseline. For transformative AI,{" "}
      <Source id="BrynjolfssonKorinekAgrawal2025">
        Brynjolfsson, Korinek and Agrawal
      </Source>{" "}
      recommend scenario planning across several plausible futures.
    </>
  );

  return (
    <div className="challenge-section">
      <div className="section-header">
        <span className="eyebrow">Why this matters</span>
        <h2>The challenge</h2>
        <p className="section-intro">
          AI could reshape market incomes through three mechanisms, each of
          uncertain size:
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
