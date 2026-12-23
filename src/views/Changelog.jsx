import React from "react";
import { Link } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { changelogMarkdown } from "../data/changelog";
import { countrySearchParams } from "../utils/countryConfig";
import "./BudgetLabMemo.css";

// The entries cover US results, so a link to either page that shows the
// experiment opens the US one on either country's path, as the memo's link
// does.
function EntryLink({ href, children }) {
  if (/^https:/.test(href)) {
    return (
      <a href={href} target="_blank" rel="noreferrer">
        {children}
      </a>
    );
  }
  const query =
    href === "/income-shift" || href === "/policy-analysis"
      ? new URLSearchParams(countrySearchParams("us")).toString()
      : "";
  return (
    <Link to={{ pathname: href, search: query ? `?${query}` : "" }}>
      {children}
    </Link>
  );
}

function Changelog() {
  return (
    <div className="section">
      <article className="memo-page">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{ a: EntryLink }}
        >
          {changelogMarkdown}
        </ReactMarkdown>
      </article>
    </div>
  );
}

export default Changelog;
