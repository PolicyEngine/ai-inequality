import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import history from "../data/shiftResultHistory.json";
import sweepData from "../data/shiftSweepData.json";
import { longDate, sweepAsOf } from "../utils/runBasis";
import { policyEngineLabel } from "../utils/modelMetadata";
import IncomeShift from "../views/IncomeShift";
import PolicyAnalysis from "../views/PolicyAnalysis";

const at = (pct) => sweepData.scenarios.find((s) => s.shift_pct === pct);

function renderView(View, query = "") {
  return render(
    <MemoryRouter initialEntries={[`/${query}`]}>
      <View />
    </MemoryRouter>,
  );
}

describe("US results by version", () => {
  afterEach(cleanup);

  it("starts with the live run", () => {
    const [live] = history;
    const lowest = sweepData.scenarios.reduce((low, s) =>
      s.total_rev_change_b < low.total_rev_change_b ? s : low,
    );
    expect(live.model).toBe(policyEngineLabel(sweepData.metadata));
    expect(sweepAsOf(sweepData)).toBe(
      `Results as of ${longDate(live.published)}.`,
    );
    // The file's path ends its build's name with the day it was built.
    const [, year, month, day] = /-(\d{4})(\d{2})(\d{2})\//.exec(
      sweepData.metadata.dataset_uri,
    );
    expect(live.data).toBe(
      `Microcosm US 2024, build of ${longDate(`${year}-${month}-${day}`)}`,
    );
    for (const [i, pct] of [0, 100].entries()) {
      expect(live.netGini[i]).toBeCloseTo(at(pct).net_gini, 5);
      expect(live.spmPovertyRate[i]).toBeCloseTo(at(pct).spm_poverty_rate, 5);
    }
    expect(live.revenueAt10B).toBeCloseTo(at(10).total_rev_change_b, 2);
    expect(live.revenueAt10ExcludingHealthB).toBeCloseTo(
      at(10).total_rev_change_excluding_health_b,
      2,
    );
    expect(live.lowestRevenueB).toBeCloseTo(lowest.total_rev_change_b, 2);
    expect(live.lowestRevenueShift).toBe(lowest.shift_pct);
  });

  it("lists each version once, newest first", () => {
    const dates = history.map((run) => run.published);
    expect(dates).toEqual([...new Set(dates)].sort().reverse());
  });

  it.each([
    ["income shift", IncomeShift],
    ["policy analysis", PolicyAnalysis],
  ])("the %s page shows it for the US only", (_, View) => {
    const { unmount } = renderView(View);
    const table = within(
      screen.getByRole("region", { name: "US results by version" }),
    ).getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(history.length + 1);
    for (const text of [
      "10 December 2026",
      "0.473 to 0.775",
      "13.9% to 59.7%",
      "\u2212$158B",
      "\u2212$1,129B at a 90% shift",
      "\u2212$195B",
      "\u2212$2,011B at a 100% shift",
    ]) {
      expect(table).toHaveTextContent(text);
    }
    unmount();
    renderView(View, "?country=uk");
    expect(screen.queryByText("US results by version")).toBeNull();
  });
});
