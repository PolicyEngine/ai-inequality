import React from "react";
import { Link } from "react-router-dom";
import history from "../data/shiftResultHistory.json";
import { longDate } from "../utils/runBasis";
import "./ShiftResultHistory.css";

const percent = (value) => `${(value * 100).toFixed(1)}%`;

function billions(value) {
  const whole = Math.round(Math.abs(value)).toLocaleString("en-US");
  return `${value < 0 ? "\u2212" : "+"}$${whole}B`;
}

// The main US results of each published version of the shift experiment, newest
// first. A rerun adds a row to shiftResultHistory.json, whose first row must
// match the live sweep (ShiftResultHistory.test.jsx).
export default function ShiftResultHistory() {
  return (
    <div className="shift-result-history">
      <h2>US results by version</h2>
      <p>
        We rerun the shift experiment as PolicyEngine&apos;s model and data
        change. Net revenue counts health coverage spending. We describe what
        changed in the <Link to="/changelog">changelog</Link>.
      </p>
      {/* Focusable, so a keyboard can scroll it on a narrow screen. */}
      <div
        className="shift-result-history-wrap"
        role="region"
        aria-label="US results by version"
        tabIndex={0}
      >
        <table className="shift-result-history-table">
          <thead>
            <tr>
              <th scope="col">Published</th>
              <th scope="col">Model and data</th>
              <th scope="col">Net Gini, no shift to 100%</th>
              <th scope="col">SPM poverty, no shift to 100%</th>
              <th scope="col">Net revenue at a 10% shift</th>
              <th scope="col">Lowest net revenue</th>
            </tr>
          </thead>
          <tbody>
            {history.map((run) => (
              <tr key={run.published}>
                <th scope="row">{longDate(run.published)}</th>
                <td>
                  {run.model}
                  <br />
                  {run.data}
                </td>
                <td>{run.netGini.map((g) => g.toFixed(3)).join(" to ")}</td>
                <td>{run.spmPovertyRate.map(percent).join(" to ")}</td>
                <td>{billions(run.revenueAt10B)}</td>
                <td>
                  {billions(run.lowestRevenueB)} at a {run.lowestRevenueShift}%
                  shift
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
