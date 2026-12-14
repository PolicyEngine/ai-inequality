import React from "react";
import { billions } from "../charts/billions";
import Header from "../components/Header";
import Footer from "../components/Footer";
import { PAPER_VERSION } from "../data/paperVersion";
// The paper charges each tax to the government that levies it, which splits
// the total differently from the interactive page's lines, so this summary
// quotes the paper's own numbers.
import headline from "../../income-shift-paper/_generated/headline.json";
import { withBasePath } from "../utils/basePath";
import { countrySearchParams } from "../utils/countryConfig";
import { PAPER_TITLE } from "../utils/routeMetadata";

function change(value, options = {}) {
  if (value === 0) return "break even";
  const amount = billions(value, { unit: "billion", ...options });
  return `${value < 0 ? "lose" : "gain"} ${amount}`;
}

function Revision() {
  const [, number, year, month, day] =
    /^r(\d+)-(\d{4})(\d{2})(\d{2})$/.exec(PAPER_VERSION);
  const date = `${year}-${month}-${day}`;
  const label = new Date(date).toLocaleDateString("en-GB", {
    dateStyle: "long",
    timeZone: "UTC",
  });
  return (
    <span className="paper-revision">
      Revision {number} · <time dateTime={date}>{label}</time> · Max Ghenis,
      PolicyEngine
    </span>
  );
}

function Paper() {
  // Vercel serves public HTML without its .html suffix and returns 404 for
  // /paper/web/index.html, so link the folder. GitHub Pages redirects it to
  // /paper/web/, which serves the same file.
  const html = withBasePath(`/paper/web?v=${PAPER_VERSION}`);
  const pdf = withBasePath(`/paper/web/index.pdf?v=${PAPER_VERSION}`);
  const usQuery = new URLSearchParams(countrySearchParams("us")).toString();
  const analysis = withBasePath(
    `/policy-analysis${usQuery ? `?${usQuery}` : ""}`,
  );

  return (
    <article className="paper-page" id="paper-top">
      <div className="section paper-content">
        <Header compact />
        <header className="paper-intro">
          <span className="paper-kicker">Working paper</span>
          <h1>{PAPER_TITLE}</h1>
          <p>
            If {headline.shift_pct}% of US labor income shifted to capital
            income in {headline.year}, with aggregate household market income
            unchanged and no behavioral response, federal, state and local
            governments would {change(headline.total_b)} in net revenue,
            counting health coverage. Charging each tax to the government that
            levies it, the federal government would{" "}
            {change(headline.federal_b)} and the states would{" "}
            {change(headline.states_b, { precision: 1 })}, while California
            would {change(headline.california_b)}.
          </p>
          <Revision />
        </header>
        <nav
          className="policy-analysis-actions paper-actions"
          aria-label="Paper actions"
        >
          <a
            className="policy-analysis-primary-link"
            href={html}
            target="_blank"
            rel="noopener noreferrer"
          >
            Open standalone HTML
          </a>
          <a href={pdf} download="income-shift-paper.pdf">
            Download PDF
          </a>
          <a href={analysis}>Live analysis</a>
          <a href="https://github.com/PolicyEngine/ai-inequality">
            Code and data
          </a>
        </nav>
        <div className="paper-reader">
          <iframe
            src={html}
            title={PAPER_TITLE}
            loading="lazy"
            sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
            referrerPolicy="same-origin"
          />
        </div>
        <Footer className="paper-footer">
          <a href={withBasePath("/paper#paper-top")}>Back to top</a>
          <a href={html} target="_blank" rel="noopener noreferrer">
            Open the paper in a new page
          </a>
        </Footer>
      </div>
    </article>
  );
}

export default Paper;
