import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Changelog from "./Changelog";
import AIScenarios from "../components/AIScenarios";
import BudgetLabMemo from "./BudgetLabMemo";
import Home from "./Home";
import IncomeShift from "./IncomeShift";
import PolicyAnalysis from "./PolicyAnalysis";
import { changelogMarkdown } from "../data/changelog";
import { memoMarkdown } from "../data/memoContent";
import scenariosData from "../data/aiScenariosData.json";
import sweepData from "../data/shiftSweepData.json";
import sepTest from "../../analysis/outputs/shift_sep_test.json";
// The runs the December 23 entry describes. The entry stays as history when a
// rerun replaces the live data, so its figures are checked against this copy.
import december23 from "../../tests/fixtures/changelog-2026-12-23.json";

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

// "2026-12-22" -> "December 22, 2026"
const usDate = (iso) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", {
    dateStyle: "long",
    timeZone: "UTC",
  });

const ranOn = ({ runDate, countryModelVersion }) =>
  `on ${usDate(runDate)}, with policyengine-us ${countryModelVersion}`;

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

  it("gives the memo's three reversals and Rapid's labor share and income", () => {
    const [memo, log] = [flat(memoMarkdown), flat(changelogMarkdown)];
    expect(memo).toContain(
      "The choice between Slow and Rapid now moves revenue more than the choice between full and zero realization. We had reported the reverse.",
    );
    expect(log).toContain(
      "The choice between Rapid and Slow, our slowest-growth scenario, now moves revenue more than whether households realize all or none of the new capital income. We had reported the reverse.",
    );
    expect(log).toContain("Three conclusions reverse:");
    expect(memo).toContain("from 51.3% to 52.0% in Rapid");
    expect(log).toContain("rises from 51.3% to 52.0%");
    expect(row(memoMarkdown, "Rapid: aggregate labor income")).toEqual([
      "\u22120.94%",
      "+0.41%",
    ]);
    expect(log).toContain(
      "labor income ends 0.41% above the Congressional Budget Office's path, where we had reported 0.94% below",
    );
  });

  it("gives the comparison with the Budget Lab as the memo does", () => {
    expect(flat(changelogMarkdown)).toContain(
      "our total exceeds theirs by 20%, where we had reported 40%",
    );
    expect(flat(memoMarkdown)).toMatch(
      /corporate estimate included, 40% above theirs\..*on the corrected inputs it gives 20%/,
    );
  });

  it("names the scenario run the December 23 entry describes", () => {
    expect(flat(changelogMarkdown)).toContain(
      "We ran the new scenarios on December 22, 2026, with policyengine-us 1.764.6",
    );
    expect(ranOn(december23.scenarios)).toBe(
      "on December 22, 2026, with policyengine-us 1.764.6",
    );
  });

  it("names the run behind the scenarios the site shows", () => {
    expect(flat(changelogMarkdown)).toContain(ranOn(scenariosData.metadata));
  });

  // A rerun replaces the live sweep and leaves the entry as it is, so this
  // check is skipped once the site shows another run.
  it.skipIf(
    sweepData.metadata.code_commit !== december23.sweep.code_commit,
  )("holds the live sweep's own figures in the frozen copy", () => {
    const { metadata, scenarios } = sweepData;
    expect(metadata.country_model_version).toBe(
      december23.sweep.country_model_version,
    );
    expect(scenarios).toMatchObject(december23.sweep.scenarios);
    const { deciles } = metadata.baseline_facts.decile_impacts.scenarios.find(
      (s) => s.shift_pct === 100,
    );
    expect(
      Object.fromEntries(deciles.map((d) => [d.decile, d.pct_change])),
    ).toEqual(december23.sweep.decile_pct_change_at_100);
  });

  it("carries the memo's update date", () => {
    const [, updated] = memoMarkdown.match(/Updated (\w+ \d+, \d{4})/);
    expect(changelogMarkdown).toContain(`## ${updated}: `);
  });

  it("gives the shift experiment's Gini changes and middle deciles as its data did", () => {
    const { scenarios, decile_pct_change_at_100: losses } = december23.sweep;
    const [first, last] = [0, 100].map((pct) =>
      scenarios.find((s) => s.shift_pct === pct),
    );
    const net = (last.net_gini - first.net_gini).toFixed(3);
    const market = (last.market_gini - first.market_gini).toFixed(3);
    expect(flat(changelogMarkdown)).toContain(
      `the Gini index rises ${net} with taxes and benefits and ${market} without them`,
    );
    const [fifth, sixth] = [losses[5], losses[6]];
    expect(fifth).toBeLessThan(sixth);
    expect(Math.round(fifth / 10)).toBe(-5);
    expect(Math.round(sixth / 10)).toBe(-5);
    expect(flat(changelogMarkdown)).toContain(
      "the fifth and sixth deciles each lose about half of their net income at a 100% shift. It had named only the fifth, which loses more in our results.",
    );
  });

  it("describes the test of retirement withdrawals as its results do", () => {
    const text = flat(changelogMarkdown);
    expect(text).toContain(
      `on policyengine-us ${sepTest.policyengine_us_version}, we cut withdrawals from simplified employee pensions, which our data overstate, and the order reversed at a 100% shift. At a 10% or 50% shift, taxes and benefits still dampened the rise. When we count health coverage, they dampen it at every shift, in our results and in the test.`,
    );
    expect(text).toContain("In the same test, the sixth loses more.");
    // The rise in the Gini index with taxes and benefits, less the rise without.
    const gap = (scenarios, pct, key) => {
      const [first, at] = [0, pct].map((p) =>
        scenarios.find((s) => s.shift_pct === p),
      );
      return at[key] - first[key] - (at.market_gini - first.market_gini);
    };
    const { as_stored: stored, sep_withdrawals_cut: cut } = sepTest.runs;
    expect(gap(stored.scenarios, 100, "net_gini")).toBeLessThan(0);
    expect(gap(cut.scenarios, 100, "net_gini")).toBeGreaterThan(0);
    expect(gap(cut.scenarios, 10, "net_gini")).toBeLessThan(0);
    expect(gap(cut.scenarios, 50, "net_gini")).toBeLessThan(0);
    const withHealth = "net_gini_including_health_benefits";
    for (const scenarios of [
      december23.sweep.scenarios,
      stored.scenarios,
      cut.scenarios,
    ]) {
      for (const { shift_pct: pct } of scenarios.slice(1)) {
        expect(gap(scenarios, pct, withHealth)).toBeLessThan(0);
      }
    }
    const losses = cut.decile_pct_change_at_100;
    expect(losses[6]).toBeLessThan(losses[5]);
  });

  it.each([
    ["income shift", IncomeShift],
    ["policy analysis", PolicyAnalysis],
  ])("the %s page names the errors in its US data only", (_, View) => {
    const { container, unmount } = render(
      <MemoryRouter>
        <View />
      </MemoryRouter>,
    );
    expect(flat(container.textContent)).toContain(
      `Results as of 10 December 2026. We ran the shift experiment on policyengine-us ${sweepData.metadata.country_model_version}. Our US data has known errors. It overstates self-employment income and withdrawals from simplified employee pensions (SEPs), assigns some tax filers' income to their dependents, and includes almost no tax returns with income above $10 million and no capital losses. A rerun on corrected data could change these results.`,
    );
    unmount();
    const uk = render(
      <MemoryRouter initialEntries={["/?country=uk"]}>
        <View />
      </MemoryRouter>,
    );
    expect(uk.container.textContent).not.toContain("known errors");
  });

  it("opens the US experiment from either country's path", () => {
    renderAt("/uk/ai-inequality");
    expect(
      screen.getByRole("link", { name: "income shift page" }),
    ).toHaveAttribute("href", "/income-shift?country=us");
    expect(
      screen.getByRole("link", { name: "policy analysis" }),
    ).toHaveAttribute("href", "/policy-analysis?country=us");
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
