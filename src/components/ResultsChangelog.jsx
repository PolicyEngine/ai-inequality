import React, { useEffect } from "react";
import { longDate } from "../utils/runBasis";
import "./ResultsChangelog.css";

const ANCHOR = "results-changelog";

function dollars(value) {
  const amount = Math.round(Math.abs(value));
  if (!amount) return "$0";
  return `${value < 0 ? "−" : "+"}$${amount.toLocaleString("en-US")}`;
}

export const FORMATS = {
  index: (value) => value.toFixed(3),
  rate: (value) => `${(value * 100).toFixed(1)}%`,
  dollars,
  billions: (value) => `${dollars(value)}B`,
};

// A changelog holds the measures every entry reports and one entry for each
// version published since its first, newest first. An entry stores its own
// results alone: the entry below it supplies the results before. Its reason
// explains what changed and why. If a change corrects a mistake of ours, the
// reason says so in plain words.

// When a page's results were published and on which model, for its top.
export function ResultsAsOf({ subject, changelog }) {
  const [latest] = changelog.entries;
  return (
    <p className="results-as-of">
      {subject} as of {longDate(latest.date)}, {latest.versions.model}.{" "}
      <a href={`#${ANCHOR}`}>Results changelog</a>
    </p>
  );
}

function Entry({ entry, previous, measures }) {
  const date = longDate(entry.date);
  return (
    <article className="results-changelog-entry">
      <h3>{date}</h3>
      <p className="results-changelog-versions">
        {entry.versions.model}, policyengine {entry.versions.policyengine},{" "}
        {entry.versions.data}
      </p>
      <p>
        {entry.reason}{" "}
        <a href={entry.link} target="_blank" rel="noreferrer">
          See the code change
        </a>
        .
      </p>
      <table aria-label={`Results of ${date}`}>
        <thead>
          <tr>
            <th scope="col">Result</th>
            {previous && <th scope="col">Before</th>}
            <th scope="col">{previous ? "After" : "Value"}</th>
          </tr>
        </thead>
        <tbody>
          {measures.map(({ id, label, unit }) => (
            <tr key={id}>
              <th scope="row">{label}</th>
              {previous && <td>{FORMATS[unit](previous.results[id])}</td>}
              <td>{FORMATS[unit](entry.results[id])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </article>
  );
}

export default function ResultsChangelog({ changelog }) {
  const { entries, measures } = changelog;
  useEffect(() => {
    if (window.location.hash === `#${ANCHOR}`) {
      document.getElementById(ANCHOR).scrollIntoView({ behavior: "instant" });
    }
  }, []);

  return (
    <section className="section results-changelog" id={ANCHOR}>
      <h2>Results changelog</h2>
      {entries.map((entry, i) => (
        <Entry
          key={entry.date}
          entry={entry}
          previous={entries[i + 1]}
          measures={measures}
        />
      ))}
    </section>
  );
}
