import React from "react";
import { Link, useSearchParams } from "react-router-dom";
import Research from "../components/Research";
import StochasticForecasting from "../components/StochasticForecasting";
import TechnicalRequirements from "../components/TechnicalRequirements";
import {
  countryFromSearchParams,
  countrySearchParams,
  localSpelling,
} from "../utils/countryConfig";

function ResearchPage() {
  const [searchParams] = useSearchParams();
  const countryKey = countryFromSearchParams(searchParams);
  const countrySearch = new URLSearchParams(
    countrySearchParams(countryKey),
  ).toString();
  const homePath = { pathname: "/", search: countrySearch };
  return (
    <>
      <div
        className="section"
        style={{ paddingTop: "2rem", paddingBottom: "0" }}
      >
        <Link
          to={homePath}
          style={{
            color: "var(--primary)",
            fontSize: "0.95rem",
            textDecoration: "none",
            fontWeight: 500,
            display: "inline-flex",
            alignItems: "center",
            gap: "0.25rem",
          }}
        >
          ← Back to overview
        </Link>
      </div>
      <div className="section section-alt" style={{ paddingTop: "2rem" }}>
        <h1
          style={{
            textAlign: "center",
            marginBottom: "1rem",
            fontSize: "clamp(2rem, 5vw, 3rem)",
            color: "var(--foreground)",
            letterSpacing: "-0.03em",
          }}
        >
          Research context
        </h1>
        <p
          style={{
            textAlign: "center",
            fontSize: "clamp(1rem, 2.5vw, 1.2rem)",
            maxWidth: "800px",
            margin: "0 auto 3rem",
            color: "var(--muted-foreground)",
            lineHeight: 1.7,
          }}
        >
          {localSpelling(
            "Research on AI economics, labor markets, and probabilistic forecasting for microsimulation",
            countryKey,
          )}
        </p>
      </div>
      <Research countryKey={countryKey} countrySearch={countrySearch} />
      {/* Both sections describe PolicyEngine US: its uprating parameters, US
          forecast sources and US microdata. UK visitors never had a link to
          them, so they stay US-only. */}
      {countryKey === "us" && (
        <>
          <StochasticForecasting />
          <TechnicalRequirements />
        </>
      )}
      <div
        className="section"
        style={{ textAlign: "center", padding: "3rem 2rem" }}
      >
        <Link
          to={homePath}
          style={{
            color: "var(--primary)",
            fontSize: "1.05rem",
            textDecoration: "none",
            fontWeight: 500,
          }}
        >
          ← Back to overview
        </Link>
      </div>
    </>
  );
}

export default ResearchPage;
