import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  TOPICS,
  getReferencesByTopic,
  formatAPACitation,
} from "../data/references";
import { localSpelling } from "../utils/countryConfig";

/**
 * The Research card is a single topic from the references DB, rendered with
 * the topic blurb followed by the year-sorted reference list (collapsed
 * until clicked). All link text and summaries come from references.js so
 * there is one canonical source for the literature.
 */

export const TOPIC_ORDER = [
  "labor_markets",
  "productivity_empirical",
  "exposure_measurement",
  "ai_adoption",
  "growth_theory",
  "capital_labor",
  "inequality_distribution",
  "tax_policy",
  "ubi_transfers",
  "microsimulation",
  "general_equilibrium",
  "stochastic_forecasting",
  "transformative_ai",
  "scenarios",
  "existential_risk",
];

export const UK_TOPIC_ORDER = [
  "uk",
  "labor_markets",
  "productivity_empirical",
  "exposure_measurement",
  "inequality_distribution",
  "tax_policy",
  "ubi_transfers",
  "microsimulation",
];

function ReferenceItem({ reference }) {
  const href = reference.doi
    ? `https://doi.org/${reference.doi}`
    : reference.url;
  return (
    <li className="research-reference">
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        onClick={(e) => e.stopPropagation()}
        dangerouslySetInnerHTML={{
          __html: formatAPACitation(reference),
        }}
      />
      {reference.summary ? (
        <p className="research-reference-summary">{reference.summary}</p>
      ) : null}
    </li>
  );
}

function TopicCard({ slug, countryKey, isExpanded, onClick }) {
  const topic = TOPICS[slug];
  const refs = getReferencesByTopic(slug);
  if (!topic || refs.length === 0) return null;
  return (
    <div
      className={`card ${isExpanded ? "expanded" : ""}`}
      onClick={onClick}
      style={{ cursor: "pointer" }}
    >
      <h3
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "0.75rem",
        }}
      >
        <span>{localSpelling(topic.title, countryKey)}</span>
        <span
          aria-hidden="true"
          style={{
            fontSize: "1.4rem",
            color: "var(--primary)",
            flexShrink: 0,
          }}
        >
          {isExpanded ? "−" : "+"}
        </span>
      </h3>
      <p>{localSpelling(topic.blurb, countryKey)}</p>
      <p
        style={{
          fontSize: "0.85rem",
          color: "var(--muted-foreground)",
          marginTop: "-0.25rem",
        }}
      >
        {refs.length} reference{refs.length === 1 ? "" : "s"}
      </p>
      {isExpanded && (
        <ul
          style={{
            marginTop: "1rem",
            paddingLeft: "1.25rem",
          }}
        >
          {refs.map((ref) => (
            <ReferenceItem key={ref.id} reference={ref} />
          ))}
        </ul>
      )}
    </div>
  );
}

function Research({ countryKey = "us", countrySearch = "" }) {
  const [expanded, setExpanded] = useState(null);
  const order =
    countryKey === "uk"
      ? [...new Set([...UK_TOPIC_ORDER, ...TOPIC_ORDER])]
      : TOPIC_ORDER;
  return (
    <div id="research" className="section section-alt">
      <h2>Relevant research</h2>
      <p
        style={{
          textAlign: "center",
          maxWidth: "800px",
          margin: "0 auto 1rem",
        }}
      >
        {localSpelling(
          "Our work builds on research at the intersection of AI economics, labor markets, inequality, and public policy.",
          countryKey,
        )}{" "}
        Each card below opens to show the citations behind that topic.
      </p>
      <p
        style={{
          textAlign: "center",
          maxWidth: "800px",
          margin: "0 auto 2rem",
          fontSize: "0.95rem",
          color: "var(--muted-foreground)",
        }}
      >
        For the full bibliography (with BibTeX export), see the{" "}
        <Link to={{ pathname: "/references", search: countrySearch }}>
          references page
        </Link>
        .
      </p>
      <div className="grid">
        {order.map((slug) => (
          <TopicCard
            key={slug}
            slug={slug}
            countryKey={countryKey}
            isExpanded={expanded === slug}
            onClick={() => setExpanded(expanded === slug ? null : slug)}
          />
        ))}
      </div>
    </div>
  );
}

export default Research;
