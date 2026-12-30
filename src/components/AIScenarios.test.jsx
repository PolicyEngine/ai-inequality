import React, { cloneElement } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import AIScenarios, {
  billionsMove,
  payrollMoves,
  realizationBreakeven,
  variantSpan,
} from "./AIScenarios";
import scenariosData from "../data/aiScenariosData.json";
import { microcosmBuildLabel } from "../utils/modelMetadata";

// jsdom gives ResponsiveContainer no size, so Recharts draws nothing there. A
// fixed size lets these tests read the charts' text.
vi.mock("recharts", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    ResponsiveContainer: ({ children, height }) =>
      cloneElement(children, {
        width: 800,
        height: typeof height === "number" ? height : 400,
      }),
  };
});

// Derive expected strings from the committed payload so a data-build refresh
// changes the numbers without breaking the tests. This mirrors the
// component's own formatter.
const fmtBillions = (value) =>
  `${value >= 0 ? "+" : "\u2212"}$${Math.abs(value).toFixed(0)}B`;

function revenueOf(name, variant) {
  const row = scenariosData.scenarios.find(
    (r) => r.name === name && r.inequality === variant && !r.holdSharesFixed,
  );
  return fmtBillions(row.revenueChange);
}

// The state tax note's change, as the component words it.
function stateTaxMoveOf(name, variant) {
  const row = scenariosData.scenarios.find(
    (r) => r.name === name && r.inequality === variant && !r.holdSharesFixed,
  );
  const verb = row.stateTaxChange >= 0 ? "rise" : "fall";
  return `${verb} by $${Math.abs(row.stateTaxChange).toFixed(0)}B`;
}

const NAMES = ["Slow", "Moderate", "Rapid"];
const VARIANT_TABS = {
  compressive: "Wages compress",
  proportional: "Proportional",
  expansive: "Wages spread",
};

function cellOf(name, variant) {
  return scenariosData.scenarios.find(
    (r) => r.name === name && r.inequality === variant && !r.holdSharesFixed,
  );
}

// Each stat tile's label, value and subtitle, in page order.
function statTiles() {
  return [...document.querySelectorAll(".ai-scenarios-stat")].map((tile) =>
    ["label", "value", "delta"].map(
      (part) => tile.querySelector(`.ai-scenarios-stat-${part}`).textContent,
    ),
  );
}

const signed = (value, digits) =>
  `${value >= 0 ? "+" : "\u2212"}${Math.abs(value).toFixed(digits)}`;
const pct1 = (value) => `${(Math.abs(value) * 100).toFixed(1)}%`;
const riseOrFall = (value) => (value >= 0 ? "rises" : "falls");

// The comparison analysis/website_exports.py writes, with the made-up amounts
// analysis/tests/test_ai_scenarios_export.py checks it on.
const RAPID_FEDERAL_TAX = {
  oursFullYear: 85,
  budgetLabFullYear: 49,
  budgetLabPublishedFiscalYear: 39,
};
const withComparison = (metadata) => ({
  ...scenariosData,
  metadata: {
    ...scenariosData.metadata,
    budgetLabVersion: "v1.0.1",
    rapidFederalTax: RAPID_FEDERAL_TAX,
    ...metadata,
  },
});
function calloutOf(payload) {
  const { container, unmount } = render(
    <MemoryRouter>
      <AIScenarios scenariosData={payload} />
    </MemoryRouter>,
  );
  const text = container.querySelector(".analysis-callout").textContent;
  unmount();
  return text;
}

describe("AIScenarios", () => {
  it("renders the section with scenario and variant controls", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(
      screen.getByRole("heading", {
        name: "Three AI futures under current law",
      }),
    ).toBeTruthy();
    // Each forecast assumes a pace of AI progress, so nobody expects all three.
    expect(document.body.textContent).toContain(
      "asked economists what they would expect if AI advanced slowly, moderately or rapidly.",
    );
    expect(document.body.textContent).not.toMatch(/forecasters (actually )?expect/);
    expect(screen.getByRole("radio", { name: "Rapid" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Proportional" })).toBeTruthy();
  });

  it("defaults to Rapid / proportional and shows its revenue", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(
      screen.getAllByText(revenueOf("Rapid", "proportional")).length,
    ).toBeGreaterThan(0);
  });

  it("states the survey inputs the payload was run on", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    // Rapid: 3.3% growth, labor share to 52.0% (revised 9 October 2026).
    expect(
      screen.getByText(/assumes 3\.3% annual real GDP growth/),
    ).toBeTruthy();
    expect(screen.getByText(/labor share falling to 52\.0%/)).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Moderate" }));
    expect(screen.getByText(/labor share falling to 54\.0%/)).toBeTruthy();
  });

  it("shows every scenario and variant's own numbers in the tiles and the growth sentence", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    const { povertyRate, netGini } = scenariosData.baseline;
    for (const name of NAMES) {
      fireEvent.click(screen.getByRole("radio", { name }));
      for (const [variant, tab] of Object.entries(VARIANT_TABS)) {
        fireEvent.click(screen.getByRole("radio", { name: tab }));
        const row = cellOf(name, variant);
        expect(statTiles()).toEqual([
          [
            "Net government revenue",
            fmtBillions(row.revenueChange),
            "income, payroll and use taxes, net of transfers",
          ],
          [
            "SPM poverty",
            `${signed((row.povertyRate - povertyRate) * 100, 2)}pp`,
            `${pct1(povertyRate)} at baseline`,
          ],
          [
            "Payroll receipts",
            fmtBillions(row.payrollChange),
            "Social Security and Medicare taxes",
          ],
          [
            "Net income Gini",
            signed(row.netGini - netGini, 4),
            `${netGini.toFixed(4)} at baseline`,
          ],
        ]);
        expect(document.body.textContent).toContain(
          `Against the CBO baseline, capital income ${riseOrFall(row.capitalGrowth)} ${pct1(row.capitalGrowth)} and labor income ${riseOrFall(row.laborGrowth)} ${pct1(row.laborGrowth)}.`,
        );
      }
    }
    // The payload covers both directions, so a fixed verb would fail above.
    expect(cellOf("Slow", "proportional").laborGrowth).toBeLessThan(0);
    expect(cellOf("Rapid", "proportional").laborGrowth).toBeGreaterThan(0);
  });

  it("states the share of the Rapid gain the tilt keeps", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    const fixed = scenariosData.scenarios.find(
      (r) => r.name === "Rapid" && r.holdSharesFixed,
    ).revenueChange;
    const kept = Math.round(
      (100 * cellOf("Rapid", "proportional").revenueChange) / fixed,
    );
    expect(document.body.textContent).toContain(
      `Under Rapid the tilt keeps ${kept}% of the revenue gain on this all-government basis.`,
    );
  });

  it("draws a breakeven line only when the payload's revenue crosses zero", () => {
    const crossing = {
      ...scenariosData,
      sensitivities: {
        ...scenariosData.sensitivities,
        realization: [
          { realizationRate: 0, revenueChange: -50 },
          { realizationRate: 1, revenueChange: 150 },
        ],
      },
    };
    render(
      <MemoryRouter>
        <AIScenarios scenariosData={crossing} />
      </MemoryRouter>,
    );
    expect(document.body.textContent).toContain("Breakeven ≈ 25%");
    expect(document.body.textContent).toContain(
      "shrinks almost linearly and turns negative below the breakeven.",
    );
  });

  // Made-up amounts that take each revenue axis below and above zero. The small
  // one gives ticks under $10B, which stay whole: "$6B", not "$6.0B".
  it.each([150, 12])("signs falls only on every revenue axis, $%iB", (size) => {
    const mixed = {
      ...scenariosData,
      scenarios: scenariosData.scenarios.map((row) => ({
        ...row,
        revenueChange:
          row.inequality === "proportional" && !row.holdSharesFixed
            ? -size
            : size,
      })),
      sensitivities: {
        ...scenariosData.sensitivities,
        realization: [
          { realizationRate: 0, revenueChange: -size },
          { realizationRate: 1, revenueChange: size },
        ],
      },
    };
    const { container } = render(
      <MemoryRouter>
        <AIScenarios scenariosData={mixed} />
      </MemoryRouter>,
    );
    const axes = [...container.querySelectorAll(".recharts-wrapper")]
      .map((chart) =>
        [
          ...chart.querySelectorAll(
            ".recharts-yAxis-tick-labels .recharts-cartesian-axis-tick-value",
          ),
        ].map((tick) => tick.textContent),
      )
      // Every y-axis but the poverty chart's, which prints percentage points.
      .filter((ticks) => !ticks.some((tick) => tick.endsWith("pp")));
    // The tilt chart, the wage variants and the realization chart.
    expect(axes).toHaveLength(3);
    for (const [index, ticks] of axes.entries()) {
      for (const tick of ticks) {
        expect(tick, `axis ${index}`).toMatch(/^(?:-?\$[1-9]\d*|\$0)B$/);
      }
      expect(ticks, `axis ${index}`).toContain("$0B");
      expect(ticks.some((tick) => tick.startsWith("-$"))).toBe(true);
      expect(ticks.some((tick) => /^\$[1-9]/.test(tick))).toBe(true);
    }
  });

  it("shows the revised realization and scope results from the payload", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    const unrealized = scenariosData.sensitivities.realization.find(
      (row) => row.realizationRate === 0,
    );
    expect(document.body.textContent).toContain(
      `to ${fmtBillions(unrealized.revenueChange)} if none of it does`,
    );
    // Nothing on the page names a breakeven rate, in the text or on the chart.
    expect(document.body.textContent).not.toMatch(/breakeven/i);
    // At a 0% realized share, only the labor shock moves revenue.
    expect(unrealized.laborGrowth).toBeGreaterThan(0);
    expect(document.body.textContent).toContain(
      `That remainder comes from Rapid's ${(unrealized.laborGrowth * 100).toFixed(1)}% rise in labor income.`,
    );
    const full = scenariosData.scenarios.find(
      (r) =>
        r.name === "Rapid" &&
        r.inequality === "proportional" &&
        !r.holdSharesFixed,
    ).revenueChange;
    const excluded =
      scenariosData.sensitivities.capital_scope_excluding_retirement.find(
        (r) => r.name === "Rapid",
      ).revenueChange;
    const cut = Math.round((100 * (full - excluded)) / full);
    expect(document.body.textContent).toContain(
      `cuts the Rapid estimate by ${cut}% and turns Slow negative`,
    );
  });

  it("says what holds across the three wage variants of every scenario", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    for (const name of ["Slow", "Moderate", "Rapid"]) {
      fireEvent.click(screen.getByRole("radio", { name }));
      const { compressive, expansive, revenueRises, povertyFlips } =
        variantSpan(scenariosData.scenarios, name);
      expect(revenueRises && povertyFlips).toBe(true);
      expect(screen.getByText("Revenue stays positive…")).toBeTruthy();
      expect(screen.getByText("…while poverty flips sign")).toBeTruthy();
      const points = (row) =>
        Math.abs(row.povertyRateChange * 100).toFixed(2);
      expect(document.body.textContent).toContain(
        `Under ${name} adoption, we estimate that poverty falls ${points(compressive)} percentage points if wages compress and rises ${points(expansive)} percentage points if they spread.`,
      );
      // Same total labor income, so the cap alone moves payroll receipts.
      expect(compressive.laborGrowth).toBe(expansive.laborGrowth);
      expect(compressive.payrollChange).toBeGreaterThan(
        expansive.payrollChange,
      );
      expect(document.body.textContent).toContain(
        `so payroll receipts ${payrollMoves(compressive.payrollChange, expansive.payrollChange)}.`,
      );
    }
  });

  it("words payroll moves by direction, and repeats the verb only when it changes", () => {
    expect(payrollMoves(57.95, -47.26)).toBe(
      "rise by $58B if wages compress and fall by $47B if they spread",
    );
    expect(payrollMoves(-1.09, -9.71)).toBe(
      "fall by $1B if wages compress and by $10B if they spread",
    );
    expect(payrollMoves(0.2, -9.71)).toBe(
      "change by less than $0.5B if wages compress and fall by $10B if they spread",
    );
    expect(payrollMoves(0.2, 0.1)).toBe(
      "change by less than $0.5B if wages compress and change by less than $0.5B if they spread",
    );
  });

  it("drops the revenue half of the variant titles when one case loses revenue", () => {
    const losing = {
      ...scenariosData,
      scenarios: scenariosData.scenarios.map((row) =>
        row.name === "Rapid" && row.inequality === "expansive"
          ? { ...row, revenueChange: -5 }
          : row,
      ),
    };
    expect(variantSpan(losing.scenarios, "Rapid").revenueRises).toBe(false);
    render(
      <MemoryRouter>
        <AIScenarios scenariosData={losing} />
      </MemoryRouter>,
    );
    expect(document.body.textContent).not.toMatch(/stays positive|flips sign/);
    expect(
      screen.getByRole("heading", { name: "Revenue change" }),
    ).toBeTruthy();
  });

  it("drops the contrast from the variant titles when the data don't show it", () => {
    const negative = {
      ...scenariosData,
      scenarios: scenariosData.scenarios.map((row) =>
        row.name === "Rapid" && row.inequality === "expansive"
          ? { ...row, povertyRateChange: -0.001 }
          : row,
      ),
    };
    render(
      <MemoryRouter>
        <AIScenarios scenariosData={negative} />
      </MemoryRouter>,
    );
    expect(document.body.textContent).not.toMatch(/stays positive|flips sign/);
    expect(document.body.textContent).toContain(
      "and falls 0.10 percentage points if they spread",
    );
  });

  it("credits the wage-spread assumption to the Budget Lab, not the survey", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(document.body.textContent).not.toMatch(/forecasters flag/);
    expect(document.body.textContent).toContain(
      "The Budget Lab found no compelling evidence or survey forecasts on whether AI will compress or spread wages, so it runs all three cases.",
    );
    expect(document.body.textContent).not.toContain(
      "Social Security cap effect",
    );
  });

  it("states each microdata limit once, with its issue", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(
      document.body.textContent.match(
        /give them to a dependent/g,
      ),
    ).toHaveLength(1);
    expect(
      document.body.textContent.match(/overstate withdrawals/g),
    ).toHaveLength(1);
    expect(
      screen.getByRole("link", {
        name: "give them to a dependent",
      }),
    ).toHaveAttribute(
      "href",
      "https://github.com/PolicyEngine/microcosm/issues/2105",
    );
    expect(
      screen.getByRole("link", { name: "overstate withdrawals" }),
    ).toHaveAttribute(
      "href",
      "https://github.com/PolicyEngine/microcosm/issues/2134",
    );
  });

  it("links the revision and reports the matching federal share", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(scenariosData.metadata.budgetLabVersion).toBe("v1.0.1");
    expect(screen.getByRole("link", { name: "the write-up" })).toHaveAttribute(
      "href",
      "/budget-lab",
    );
    expect(document.body.textContent).toContain(
      `it keeps ${scenariosData.metadata.rapidFederalKeptPct}%`,
    );
  });

  it("switches scenario when a tab is clicked", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("radio", { name: "Slow" }));
    expect(
      screen.getAllByText(revenueOf("Slow", "proportional")).length,
    ).toBeGreaterThan(0);
  });

  it("shows the crossover only for spread variants", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(screen.queryByText(/workers with less than/i)).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Wages spread" }));
    expect(screen.getByText(/workers with less than/i)).toBeTruthy();
  });

  it("measures the crossover against the CBO baseline, where the transform leaves pay unchanged", () => {
    // The run exports T = C ** (1 / (1 - lambda)), the labor income C * Y ** lambda
    // leaves unchanged. Below it, spreading pays less than the baseline and
    // compressing pays more. Against proportional growth the crossover would
    // sit elsewhere, so the sentence must not name the proportional case.
    const variants = scenariosData.scenarios.filter(
      (r) => r.inequality !== "proportional" && !r.holdSharesFixed,
    );
    expect(variants.length).toBe(6);
    for (const row of variants) {
      const lambda = row.inequalityLambda;
      const c = row.laborCrossoverIncome ** (1 - lambda);
      const ratio = (y) => (c * y ** lambda) / y;
      expect(ratio(row.laborCrossoverIncome)).toBeCloseTo(1, 9);
      const below = ratio(0.8 * row.laborCrossoverIncome);
      expect(row.inequality === "expansive" ? below < 1 : below > 1).toBe(true);
    }
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("radio", { name: "Wages spread" }));
    const rapid = variants.find(
      (r) => r.name === "Rapid" && r.inequality === "expansive",
    );
    const shown = Math.round(rapid.laborCrossoverIncome);
    expect(document.body.textContent).toContain(
      `workers with less than $${shown.toLocaleString("en-US")} in wages and nonfarm self-employment income, before losses, earn less from the two combined than in the CBO baseline.`,
    );
    expect(document.body.textContent).not.toContain("relative to the proportional case");
  });

  it("names the selected wage variant in the state tax note", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(document.body.textContent).toContain(
      `Payroll receipts leave out the Additional Medicare Tax, which net government revenue counts. Under Rapid adoption with proportional wage changes, we estimate that state income and use taxes before refundable credits ${stateTaxMoveOf("Rapid", "proportional")}. Those state taxes include New York City's income tax and Maryland's county income taxes.`,
    );
    fireEvent.click(screen.getByRole("radio", { name: "Wages spread" }));
    expect(document.body.textContent).toContain(
      `Under Rapid adoption with wages spreading, we estimate that state income and use taxes before refundable credits ${stateTaxMoveOf("Rapid", "expansive")}.`,
    );
    const note = screen.getByText(/Payroll receipts leave out the Additional Medicare Tax/);
    expect(note).not.toHaveTextContent("with proportional wage changes");
    expect(screen.getAllByRole("heading", { name: /with proportional wage changes/ }))
      .toHaveLength(2);
    fireEvent.click(screen.getByRole("radio", { name: "Slow" }));
    fireEvent.click(screen.getByRole("radio", { name: "Wages compress" }));
    expect(document.body.textContent).toContain(
      `Under Slow adoption with wages compressing, we estimate that state income and use taxes before refundable credits ${stateTaxMoveOf("Slow", "compressive")}.`,
    );
  });

  it("words a change that rounds to $0B without a direction", () => {
    expect(billionsMove(0.3)).toBe("change by less than $0.5B");
    expect(billionsMove(0.49)).toBe("change by less than $0.5B");
    expect(billionsMove(-0.49)).toBe("change by less than $0.5B");
    expect(billionsMove(0.5)).toBe("rise by $1B");
    expect(billionsMove(-0.5)).toBe("fall by $1B");
    expect(billionsMove(0.6)).toBe("rise by $1B");
    expect(billionsMove(-12.4)).toBe("fall by $12B");
  });

  it("defines net government revenue in the stat tile and its note", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(document.body.textContent).toContain(
      "income, payroll and use taxes, net of transfers",
    );
    expect(document.body.textContent).toContain(
      "Net government revenue = federal, state and some local income and payroll taxes + state use taxes − refundable credits such as the EITC and refundable CTC − benefits such as SNAP, SSI, TANF, WIC and school meals. We count Washington's tax on capital gains but no sales, property, corporate or severance taxes, and we leave out health coverage such as Medicaid, CHIP and ACA premium tax credits.",
    );
  });

  it("puts the capital-scope table in a named box a keyboard can scroll", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    const box = screen.getByRole("region", {
      name: /^What counts as capital/,
    });
    expect(box).toHaveClass("ai-scenarios-scope-table-wrap");
    expect(box.tabIndex).toBe(0);
    expect(box.querySelector("table.ai-scenarios-scope-table")).not.toBeNull();
  });

  it("compares with the Budget Lab on the federal basis both models share", () => {
    const { container } = render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    const callout = container.querySelector(".analysis-callout").textContent;
    expect(callout).toContain("It has no corporate income tax");
    expect(callout).toContain(
      "Our totals also count state taxes and subtract benefits, which the Budget Lab leaves out.",
    );
    // Our full-year totals don't belong beside fiscal-year receipts.
    expect(callout).not.toMatch(/Compare our totals|published|fiscal/i);
  });

  it("prints both models' federal tax for the same full year", () => {
    expect(calloutOf(withComparison())).toContain(
      "Counting only federal individual income tax, net of refundable credits, and payroll tax, we estimate +$85B for the full year 2030 under Rapid adoption if all wages change proportionally. From the Budget Lab's results, we calculate +$49B for the same full year. Their payroll tax includes the Additional Medicare Tax, which ours leaves out.",
    );
    // The published fiscal-year amount covers another period.
    expect(calloutOf(withComparison())).not.toContain("$39B");
  });

  it.each([
    ["other Budget Lab inputs", { budgetLabVersion: "v1.0.0" }],
    ["no Budget Lab version", { budgetLabVersion: undefined }],
    ["no comparison", { rapidFederalTax: undefined }],
    ...["oursFullYear", "budgetLabFullYear"].flatMap((key) =>
      [undefined, null].map((value) => [
        `${key} ${value}`,
        { rapidFederalTax: { ...RAPID_FEDERAL_TAX, [key]: value } },
      ]),
    ),
  ])("leaves the federal comparison out of a payload with %s", (_, metadata) => {
    const callout = calloutOf(withComparison(metadata));
    expect(callout).toContain("which the Budget Lab leaves out.");
    expect(callout).not.toMatch(/Counting only federal|the same full year/);
  });

  it("reads the federal comparison from the committed payload", () => {
    const { metadata } = scenariosData;
    const callout = calloutOf(scenariosData);
    if (metadata.rapidFederalTax === undefined) {
      expect(callout).not.toContain("Counting only federal");
      return;
    }
    expect(Object.keys(metadata.rapidFederalTax)).toEqual(
      Object.keys(RAPID_FEDERAL_TAX),
    );
    const { oursFullYear, budgetLabFullYear } = metadata.rapidFederalTax;
    expect(callout).toContain(
      `we estimate ${fmtBillions(oursFullYear)} for the full year ${scenariosData.year}`,
    );
    expect(callout).toContain(
      `we calculate ${fmtBillions(budgetLabFullYear)} for the same full year`,
    );
  });

  it("says the scenarios model no behavioral responses", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(document.body.textContent).toContain(
      "We change what workers earn and keep every worker employed, so our poverty estimates leave out job losses. In Rapid, if all wages change proportionally, the 0.17-point fall in poverty has a 95% sampling interval of 0.06 to 0.30 points. We model no behavioral responses, such as changes in hours or in when people sell assets.",
    );
  });

  it("cites the model and data build", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    const { certifiedDataBuildId, countryModelVersion } =
      scenariosData.metadata;
    const label = microcosmBuildLabel(certifiedDataBuildId);
    expect(label).toMatch(/^Microcosm US /);
    const note = screen.getByText((text) => text.includes(label));
    expect(note).toHaveTextContent(countryModelVersion);
    expect(note.textContent).not.toContain(certifiedDataBuildId);
    expect(note.textContent).not.toContain(scenariosData.metadata.datasetName);
    expect(note.textContent).not.toContain(scenariosData.metadata.dataPackage);
  });
});

describe("realizationBreakeven", () => {
  it("interpolates the zero crossing", () => {
    const rows = [
      { realizationRate: 0, revenueChange: -60 },
      { realizationRate: 0.25, revenueChange: 5 },
      { realizationRate: 1, revenueChange: 205 },
    ];
    // Crosses zero between 0 and 0.25: 60 / 65 of the way.
    expect(realizationBreakeven(rows)).toBeCloseTo(0.25 * (60 / 65), 5);
  });

  it("returns null when revenue never crosses zero", () => {
    expect(
      realizationBreakeven([
        { realizationRate: 0, revenueChange: 10 },
        { realizationRate: 1, revenueChange: 200 },
      ]),
    ).toBeNull();
  });

  it("finds no crossing in the committed payload", async () => {
    // On the Budget Lab's revised inputs Rapid labor income grows, so revenue
    // stays positive even at a 0% realized share. (On the July inputs it
    // crossed zero near 22.5%.)
    const { default: data } = await import("../data/aiScenariosData.json");
    const rows = data.sensitivities.realization;
    expect(realizationBreakeven(rows)).toBeNull();
    const unrealized = rows.find((row) => row.realizationRate === 0);
    expect(unrealized.revenueChange).toBeGreaterThan(0);
  });
});
