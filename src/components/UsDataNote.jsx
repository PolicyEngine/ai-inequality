import React from "react";
import { Link } from "react-router-dom";
import { IconInfoCircle } from "@tabler/icons-react";
import "./AnalysisSection.css";
import { policyEngineLabel } from "../utils/modelMetadata";
import { sweepAsOf } from "../utils/runBasis";

// The errors in the US data behind the shift experiment
// (PolicyEngine/microcosm#2134 and #2105). Both pages that show the experiment
// carry this note until it runs on corrected data.
export default function UsDataNote({ sweepData }) {
  return (
    <div className="analysis-callout">
      <IconInfoCircle size={20} stroke={1.5} />
      <div>
        {sweepAsOf(sweepData)} We ran the shift experiment on{" "}
        {policyEngineLabel(sweepData.metadata)}. Our US data has known errors:
        too much self-employment income, too many retirement withdrawals, almost
        no tax returns with income above $10 million and no capital losses. A
        rerun on corrected data could change these results. We list changes in
        the <Link to="/changelog">changelog</Link>.
      </div>
    </div>
  );
}
