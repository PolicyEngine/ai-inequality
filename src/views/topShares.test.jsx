import React, { useLayoutEffect } from "react";
import { afterEach, describe, expect, it } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { chartRows } from "../components/IncomeDistributionBreakdown";
import incomeDistributionData from "../data/incomeDistributionData.json";
import IncomeShift from "./IncomeShift";
import PolicyAnalysis from "./PolicyAnalysis";

const PAGES = [
  ["income shift", IncomeShift],
  ["policy analysis", PolicyAnalysis],
];
const TOP_ONE_PERCENT = /\btop (?:1|0\.1)%|P9\d/i;

function renderView(View, query = "") {
  return render(
    <MemoryRouter initialEntries={[`/${query}`]}>
      <View />
    </MemoryRouter>,
  );
}

const groupsInTable = () =>
  within(screen.getByLabelText("Baseline income concentration"))
    .getAllByRole("rowheader")
    .map((cell) => cell.textContent);
const measures = () =>
  within(screen.getByRole("radiogroup", { name: "Measure" }))
    .getAllByRole("radio")
    .map((option) => option.textContent);

describe("income shares of the top 1% and top 0.1%", () => {
  afterEach(cleanup);

  it.each(PAGES)("the US %s page leaves them out", (_, View) => {
    const { container } = renderView(View);
    expect(groupsInTable()).toEqual(["Top 10%"]);
    expect(measures().filter((name) => name.startsWith("Top"))).toEqual([
      "Top 10% share",
    ]);
    expect(container).toHaveTextContent(
      "switch the chart between inequality, the top 10% share, and fiscal outcomes.",
    );
    // The IRS's own figure stays among the policy analysis page's benchmarks.
    const irs = incomeDistributionData.capitalBenchmarks.external[0].benchmark;
    expect(irs).toMatch(TOP_ONE_PERCENT);
    expect(container.textContent.replace(irs, "")).not.toMatch(TOP_ONE_PERCENT);
    // Attributes too, such as labels and titles.
    expect(container.innerHTML.replace(irs, "")).not.toMatch(
      /\btop (?:1|0\.1)%/i,
    );
  });

  it.each(PAGES)("the UK %s page keeps them", (_, View) => {
    renderView(View, "?country=uk");
    const groups = ["Top 10%", "Top 1%", "Top 0.1%"];
    expect(groupsInTable()).toEqual(groups);
    expect(measures().filter((name) => name.startsWith("Top"))).toEqual(
      groups.map((group) => `${group} share`),
    );
  });

  // A layout effect runs before the page's own effects can correct what it
  // shows, so it sees the first thing drawn after the switch.
  it.each(["Top 1% share", "Top 0.1% share"])(
    "switching to the US with %s picked never draws it",
    (label) => {
      const drawn = [];
      const Probe = () => {
        const { search } = useLocation();
        useLayoutEffect(() => {
          drawn.push([search, document.body.innerHTML]);
        });
        return null;
      };
      render(
        <MemoryRouter initialEntries={["/?country=uk"]}>
          <IncomeShift />
          <Probe />
        </MemoryRouter>,
      );
      fireEvent.click(screen.getByRole("radio", { name: label }));
      expect(screen.getByRole("radio", { name: label })).toBeChecked();
      fireEvent.click(screen.getByRole("radio", { name: "United States" }));
      const inUs = drawn.filter(([search]) => !search.includes("uk"));
      expect(inUs.length).toBeGreaterThan(0);
      for (const [, html] of inUs) {
        expect(html).toContain("Shift experiment results as of");
        expect(html).not.toMatch(/\btop (?:1|0\.1)%/i);
      }
      expect(
        screen.getByRole("radio", { name: "Gini coefficient" }),
      ).toBeChecked();
    },
  );

  it("the income breakdown adds the top decile's groups up", () => {
    for (const conceptKey of ["market", "net"]) {
      const { groups, total_b: national } = incomeDistributionData[conceptKey];
      for (const viewKey of ["composition", "absolute", "shareOfTotal"]) {
        const rows = chartRows(conceptKey, viewKey);
        expect(rows).toHaveLength(10);
        expect(rows.map((row) => row.group).join()).not.toMatch(
          TOP_ONE_PERCENT,
        );
      }
      const rows = chartRows(conceptKey, "absolute");
      expect(rows.at(-1).group).toBe("Top 10%");
      expect(rows.at(-1).total).toBeCloseTo(
        groups.slice(-3).reduce((sum, group) => sum + group.total_b, 0),
        6,
      );
      expect(rows.reduce((sum, row) => sum + row.total, 0)).toBeCloseTo(
        national,
        3,
      );
    }
  });
});
