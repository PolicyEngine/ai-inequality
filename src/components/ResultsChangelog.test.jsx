import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import changelog from "../data/shiftResultsChangelog.json";
import sweepData from "../data/shiftSweepData.json";
import { policyEngineLabel } from "../utils/modelMetadata";
import { longDate, sweepAsOf } from "../utils/runBasis";
import { FORMATS } from "./ResultsChangelog";
import IncomeShift from "../views/IncomeShift";
import PolicyAnalysis from "../views/PolicyAnalysis";

const { entries, measures } = changelog;
const at = (pct) => sweepData.scenarios.find((s) => s.shift_pct === pct);
const PAGES = [
  ["income shift", IncomeShift],
  ["policy analysis", PolicyAnalysis],
];

function renderView(View, query = "") {
  return render(
    <MemoryRouter initialEntries={[`/${query}`]}>
      <View />
    </MemoryRouter>,
  );
}

const cells = (row) =>
  [...row.querySelectorAll("th, td")].map((cell) => cell.textContent);

describe("the shift experiment's results changelog", () => {
  afterEach(cleanup);

  it("starts with the live run", () => {
    const [live] = entries;
    expect(live.versions.model).toBe(policyEngineLabel(sweepData.metadata));
    expect(live.versions.policyengine).toBe(
      sweepData.metadata.policyengine_version,
    );
    expect(sweepAsOf(sweepData)).toBe(`Results as of ${longDate(live.date)}.`);
    // The file's folder is named for its build, which ends in the build's day.
    const [, year, month, day] = /-(\d{4})(\d{2})(\d{2})\//.exec(
      sweepData.metadata.dataset_uri,
    );
    expect(live.versions.data).toBe(
      `Microcosm US 2024, build of ${longDate(`${year}-${month}-${day}`)}`,
    );
    const shown = {
      giniNoShift: at(0).net_gini,
      giniFullShift: at(100).net_gini,
      povertyNoShift: at(0).spm_poverty_rate,
      povertyFullShift: at(100).spm_poverty_rate,
      revenue10: at(10).total_rev_change_b,
      revenueFullShift: at(100).total_rev_change_b,
    };
    expect(Object.keys(live.results)).toEqual(Object.keys(shown));
    for (const { id, unit } of measures) {
      // The file keeps three decimals of billions and six of the rest.
      const stored = Number(shown[id].toFixed(unit === "billions" ? 3 : 6));
      expect(live.results[id], id).toBe(stored);
      expect(FORMATS[unit](live.results[id]), id).toBe(
        FORMATS[unit](shown[id]),
      );
    }
  });

  it("gives every measure in every entry, newest first", () => {
    const ids = measures.map(({ id }) => id);
    for (const { date, results, reason, link } of entries) {
      expect(Object.keys(results), date).toEqual(ids);
      expect(Object.values(results).every(Number.isFinite), date).toBe(true);
      expect(reason, date).toMatch(/\.$/);
      expect(link, date).toMatch(
        /^https:\/\/github\.com\/PolicyEngine\/ai-inequality\/pull\/\d+$/,
      );
    }
    const dates = entries.map(({ date }) => date);
    expect(dates).toEqual([...new Set(dates)].sort().reverse());
  });

  it("explains December's change with its own figures", () => {
    const december = entries.find(({ date }) => date === "2026-12-10");
    const november = entries.find(({ date }) => date === "2026-11-17");
    // Leaving health coverage out, at a 10% shift: src/data/shiftSweepData.json
    // at eea837a and at e3fe745.
    const outside = { november: -129.0092, december: -125.9391 };
    const change = december.results.revenue10 - november.results.revenue10;
    const health = change - (outside.december - outside.november);
    expect(december.reason).toContain(
      `$${Math.round(health)}B of the $${Math.round(change)}B change at a 10% shift`,
    );
  });

  it.each(PAGES)("the %s page shows it for the US only", (_, View) => {
    const { container, unmount } = renderView(View);
    expect(container.querySelector(".results-as-of")).toHaveTextContent(
      "Shift experiment results as of 10 December 2026, policyengine-us 2.201.4. Results changelog",
    );
    const link = screen.getByRole("link", { name: "Results changelog" });
    const section = container.querySelector(link.getAttribute("href"));
    expect(
      within(section).getByRole("heading", { name: "Results changelog" }),
    ).toBeVisible();
    const rows = (date) =>
      within(
        within(section).getByRole("table", { name: `Results of ${date}` }),
      )
        .getAllByRole("row")
        .map(cells);
    expect(rows("10 December 2026")).toEqual([
      ["Result", "Before", "After"],
      ["Net-income Gini, no shift", "0.475", "0.473"],
      ["Net-income Gini, 100% shift", "0.778", "0.775"],
      ["SPM poverty, no shift", "13.2%", "13.9%"],
      ["SPM poverty, 100% shift", "61.1%", "59.7%"],
      ["Change in net revenue, 10% shift", "\u2212$195B", "\u2212$158B"],
      [
        "Change in net revenue, 100% shift",
        "\u2212$2,011B",
        "\u2212$1,100B",
      ],
    ]);
    // The first version has nothing before it.
    expect(rows("17 November 2026")[0]).toEqual(["Result", "Value"]);
    unmount();
    renderView(View, "?country=uk");
    expect(screen.queryByText("Results changelog")).toBeNull();
  });
});

it("shows signed whole dollars and leaves rounded zero unsigned", () => {
  expect(FORMATS.dollars(1233.6)).toBe("+$1,234");
  expect(FORMATS.dollars(-55.5)).toBe("−$56");
  for (const value of [-0.49, 0, 0.49]) {
    expect(FORMATS.dollars(value)).toBe("$0");
    expect(FORMATS.billions(value)).toBe("$0B");
  }
});
