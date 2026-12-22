import React from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import AIScenarios, { realizationBreakeven, stateTaxMove } from "./AIScenarios";
import scenariosData from "../data/aiScenariosData.json";
import { microcosmBuildLabel } from "../utils/modelMetadata";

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

describe("AIScenarios", () => {
  it("renders the section with scenario and variant controls", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(
      screen.getByText("What forecasters expect, under current law"),
    ).toBeTruthy();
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
    expect(screen.queryByText(/turns negative below the breakeven/)).toBeNull();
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

  it("shows the crossover wage only for spread variants", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(screen.queryByText(/workers earning below/i)).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Wages spread" }));
    expect(screen.getByText(/workers earning below/i)).toBeTruthy();
  });

  it("measures the crossover against the CBO baseline, where the transform leaves pay unchanged", () => {
    // The run exports T = C ** (1 / (1 - lambda)), the wage C * Y ** lambda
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
      `workers earning below $${shown.toLocaleString("en-US")} lose wage income against the CBO baseline.`,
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
      `Under rapid adoption with proportional wage changes, we estimate that state income and use taxes before refundable credits ${stateTaxMoveOf("Rapid", "proportional")}. Those state taxes include New York City's income tax and Maryland's county income taxes.`,
    );
    fireEvent.click(screen.getByRole("radio", { name: "Wages spread" }));
    expect(document.body.textContent).toContain(
      `Under rapid adoption with wages spreading, we estimate that state income and use taxes before refundable credits ${stateTaxMoveOf("Rapid", "expansive")}.`,
    );
    expect(document.body.textContent).not.toMatch(/proportional wage changes/);
    fireEvent.click(screen.getByRole("radio", { name: "Slow" }));
    fireEvent.click(screen.getByRole("radio", { name: "Wages compress" }));
    expect(document.body.textContent).toContain(
      `Under slow adoption with wages compressing, we estimate that state income and use taxes before refundable credits ${stateTaxMoveOf("Slow", "compressive")}.`,
    );
  });

  it("words a state tax change that rounds to $0B without a direction", () => {
    expect(stateTaxMove(0.3)).toBe("change by less than $0.5B");
    expect(stateTaxMove(0.49)).toBe("change by less than $0.5B");
    expect(stateTaxMove(-0.49)).toBe("change by less than $0.5B");
    expect(stateTaxMove(0.5)).toBe("rise by $1B");
    expect(stateTaxMove(-0.5)).toBe("fall by $1B");
    expect(stateTaxMove(0.6)).toBe("rise by $1B");
    expect(stateTaxMove(-12.4)).toBe("fall by $12B");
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
      "Net government revenue = federal, state and local income and payroll taxes + state use taxes − refundable credits such as the EITC and refundable CTC − benefits such as SNAP, SSI, TANF, WIC and school meals. We count no sales, property or excise taxes, and we leave out health coverage such as Medicaid, CHIP and ACA premium tax credits.",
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

  it("carries the corporate-tax scope note from the payload", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expect(screen.getByText(/no corporate income tax/i)).toBeTruthy();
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
