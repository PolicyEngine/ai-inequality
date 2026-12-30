import { describe, expect, it } from "vitest";
import aiScenariosData from "../data/aiScenariosData.json";
import {
  equivalentShift,
  forecastBand,
  forecastMarkers,
  tiltInScenarioRun,
} from "./forecastEquivalence";

describe("equivalentShift", () => {
  it("matches the proportional labor-share fall from the calibration", () => {
    // Rapid: labor share 55.5% -> 52.0% implies (55.5 - 52.0) / 55.5 = 6.31%.
    // Growth rates are the Budget Lab's committed v1.0.1 cell parameters.
    const rapid = equivalentShift({
      gdpGrowth: 0.0716663637828425,
      laborGrowth: 0.00408380030104152,
    });
    expect(rapid).toBeCloseTo((55.5 - 52.0) / 55.5, 10);
  });

  it("is zero for the shares-fixed counterfactual", () => {
    expect(equivalentShift({ gdpGrowth: 0.0717, laborGrowth: 0.0717 })).toBe(0);
  });

  it("returns null when inputs are missing", () => {
    expect(equivalentShift({})).toBeNull();
    expect(equivalentShift(null)).toBeNull();
  });
});

describe("forecastMarkers on the committed payload", () => {
  it("yields one marker per scenario, in ascending order", () => {
    const markers = forecastMarkers(aiScenariosData);
    expect(markers.map((m) => m.name)).toEqual(["Slow", "Moderate", "Rapid"]);
  });

  it("reproduces the published labor-share targets", () => {
    // Slow 55.0, Moderate 54.0, Rapid 52.0, from a 55.5 pre-shock share
    // (Karger et al. 2026 via The Budget Lab, Table 1 as revised 9 October
    // 2026; the July table had 53.8 and 51.3).
    const markers = forecastMarkers(aiScenariosData);
    const byName = Object.fromEntries(markers.map((m) => [m.name, m.shiftPct]));
    expect(byName.Slow).toBeCloseTo(((55.5 - 55.0) / 55.5) * 100, 6);
    expect(byName.Moderate).toBeCloseTo(((55.5 - 54.0) / 55.5) * 100, 6);
    expect(byName.Rapid).toBeCloseTo(((55.5 - 52.0) / 55.5) * 100, 6);
  });

  it("keeps the whole band inside the first tenth of the sweep axis", () => {
    const band = forecastBand(aiScenariosData);
    expect(band.maxPct).toBeGreaterThan(6);
    expect(band.maxPct).toBeLessThan(10);
  });
});

describe("tiltInScenarioRun", () => {
  const row = (name, extra) => ({
    name,
    realizationRate: 1,
    ...extra,
  });

  it("measures the tilt against growth with factor shares held fixed", () => {
    const data = {
      year: 2030,
      scenarios: [
        row("Rapid", {
          inequality: "none",
          holdSharesFixed: true,
          revenueChange: 500,
          marketIncomeChange: 1500,
        }),
        row("Rapid", {
          inequality: "proportional",
          holdSharesFixed: false,
          revenueChange: 200,
          marketIncomeChange: 700,
        }),
        // Neither another variant nor a sensitivity's realization rate counts.
        row("Rapid", {
          inequality: "compressive",
          holdSharesFixed: false,
          revenueChange: -999,
          marketIncomeChange: -999,
        }),
        row("Rapid", {
          inequality: "proportional",
          holdSharesFixed: false,
          realizationRate: 0.5,
          revenueChange: -999,
          marketIncomeChange: -999,
        }),
      ],
    };
    expect(tiltInScenarioRun(data, "Rapid")).toEqual({
      name: "Rapid",
      year: 2030,
      sharesFixedRevenueB: 500,
      tiltedRevenueB: 200,
      revenueCostB: 300,
      marketIncomeCostB: 800,
    });
  });

  it("returns null when either row or a field is missing", () => {
    expect(tiltInScenarioRun({ scenarios: [] }, "Rapid")).toBeNull();
    expect(
      tiltInScenarioRun(
        {
          scenarios: [
            row("Rapid", { holdSharesFixed: true, revenueChange: 1 }),
            row("Rapid", {
              inequality: "proportional",
              revenueChange: 1,
              marketIncomeChange: 1,
            }),
          ],
        },
        "Rapid",
      ),
    ).toBeNull();
  });

  it("on the committed payload, the tilt lowers both household market income and revenue", () => {
    // The scenarios grow household capital income at the economy-wide rate,
    // so household market income falls with the tilt. The sweep's "For
    // scale" note rests on this; if a rerun conserved household income, the
    // note would need rewriting.
    const band = forecastBand(aiScenariosData);
    expect(band.tilt.name).toBe("Rapid");
    expect(band.tilt.year).toBe(aiScenariosData.year);
    expect(band.tilt.marketIncomeCostB).toBeGreaterThan(0);
    expect(band.tilt.revenueCostB).toBeGreaterThan(0);
  });
});
