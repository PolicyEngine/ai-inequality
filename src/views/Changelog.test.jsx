import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Changelog from "./Changelog";
import AIScenarios from "../components/AIScenarios";
import BudgetLabMemo from "./BudgetLabMemo";
import Home from "./Home";
import { changelogMarkdown } from "../data/changelog";
import { memoMarkdown } from "../data/memoContent";
import scenariosData from "../data/aiScenariosData.json";

function renderAt(path) {
  window.history.replaceState(null, "", `${path}/changelog`);
  return render(
    <MemoryRouter>
      <Changelog />
    </MemoryRouter>,
  );
}

// "| Label | before | now |" -> [before, now]
function row(markdown, label) {
  const line = markdown
    .split("\n")
    .find((text) => text.startsWith(`| ${label} |`));
  expect(line, label).toBeTruthy();
  return line
    .split("|")
    .slice(2, 4)
    .map((cell) => cell.trim());
}

const flat = (text) => text.replace(/\s+/g, " ");

describe("Changelog", () => {
  afterEach(() => {
    cleanup();
    window.history.replaceState(null, "", "/");
  });

  it("gives the old and new figures the memo's revision table gives", () => {
    for (const [ours, memos] of [
      ["Government revenue, net of benefits", "Rapid / proportional: revenue"],
      [
        "Poverty rate, percentage points",
        "Rapid / proportional: poverty, points",
      ],
      [
        "Revenue if households realized none of the new capital income",
        "Rapid, no new capital income realized: revenue",
      ],
    ]) {
      expect(row(changelogMarkdown, ours), ours).toEqual(
        row(memoMarkdown, memos),
      );
    }
  });

  it("gives the comparison with the Budget Lab as the memo does", () => {
    expect(flat(changelogMarkdown)).toContain(
      "our total exceeds theirs by 20%, where we had reported 40%",
    );
    expect(flat(memoMarkdown)).toMatch(
      /corporate estimate included, 40% above theirs\..*on the corrected inputs it gives 20%/,
    );
  });

  it("names the run the scenarios' data record", () => {
    const { runDate } = scenariosData.metadata;
    expect(runDate).toBe("2026-12-22");
    expect(flat(changelogMarkdown)).toContain(
      "We ran the new scenarios on December 22, 2026, with policyengine-us 1.764.6",
    );
    expect(JSON.stringify(scenariosData.metadata)).toContain("1.764.6");
  });

  it("carries the memo's update date", () => {
    const [, updated] = memoMarkdown.match(/Updated (\w+ \d+, \d{4})/);
    expect(changelogMarkdown).toContain(`## ${updated}: `);
  });

  it("opens the US experiment from either country's path", () => {
    renderAt("/uk/ai-inequality");
    expect(
      screen.getByRole("link", { name: "income shift page" }),
    ).toHaveAttribute("href", "/income-shift?country=us");
    cleanup();
    renderAt("/us/ai-inequality");
    expect(
      screen.getByRole("link", { name: "income shift page" }),
    ).toHaveAttribute("href", "/income-shift");
    expect(
      screen.getByRole("link", { name: "Budget Lab memo" }),
    ).toHaveAttribute("href", "/budget-lab");
  });

  it.each([
    ["the overview", Home, /^Changelog/],
    ["the memo", BudgetLabMemo, /^Changelog$/],
    ["the scenario panel", AIScenarios, /^see what changed$/],
  ])("is linked from %s", (_, View, name) => {
    render(
      <MemoryRouter>
        <View />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name })).toHaveAttribute(
      "href",
      "/changelog",
    );
  });
});
