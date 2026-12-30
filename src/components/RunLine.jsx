import React from "react";
import { dataLabel, policyEngineLabel } from "../utils/modelMetadata";

// The run behind one section of a page: its year, model, data and what it
// counts. The US income-shift page mixes runs, so each section carries one of
// these and a reader can see why two sections' numbers differ.
export function runLineParts({ yearLabel, metadata, capital, revenue }) {
  return [
    yearLabel == null ? null : String(yearLabel),
    policyEngineLabel(metadata ?? {}),
    dataLabel(metadata ?? {}),
    capital,
    revenue,
  ].filter(Boolean);
}

export default function RunLine({ children, ...run }) {
  return (
    <p className="analysis-metadata">
      <span className="run-line">Run: {runLineParts(run).join(" · ")}.</span>
      {children}
    </p>
  );
}
