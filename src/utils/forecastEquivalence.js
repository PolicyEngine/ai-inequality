/**
 * Map the forecaster-calibrated AI scenarios onto the shift-sweep axis.
 *
 * The sweep moves k% of positive labor income into capital with output held
 * fixed. A scenario tilts factor shares while output grows. The dimension the
 * two share is the fraction of labor income relocated relative to a
 * shares-fixed world at the same output:
 *
 *   k = 1 - (1 + g_L) / (1 + g_Y)
 *
 * which equals (theta0_L - theta1_L) / theta0_L, the proportional fall in the
 * labor share. Derived from fields already in the scenario payload; nothing
 * here re-models anything.
 */

/** Equivalent sweep-shift fraction for one scenario row (0..1), or null. */
export function equivalentShift(scenario) {
  const gY = scenario?.gdpGrowth;
  const gL = scenario?.laborGrowth;
  if (!Number.isFinite(gY) || !Number.isFinite(gL) || 1 + gY === 0) {
    return null;
  }
  return 1 - (1 + gL) / (1 + gY);
}

/**
 * Markers for the sweep axis: one per named scenario, from the proportional
 * variant (the tilt itself, before any inequality overlay). Sorted ascending.
 */
export function forecastMarkers(aiScenariosData) {
  const rows = aiScenariosData?.scenarios ?? [];
  const markers = [];
  for (const row of rows) {
    if (row.inequality !== "proportional" || row.holdSharesFixed) continue;
    if ((row.realizationRate ?? 1) !== 1) continue;
    const shift = equivalentShift(row);
    if (shift == null || shift <= 0) continue;
    markers.push({ name: row.name, shiftPct: shift * 100 });
  }
  return markers.sort((a, b) => a.shiftPct - b.shiftPct);
}

/**
 * What one scenario's tilt does in the scenario run itself: its proportional
 * variant against growth with factor shares held fixed, in $B for the
 * scenario year. The match to the sweep axis covers labor income only. The
 * scenarios grow households' capital income at the economy-wide capital rate,
 * not by the amount the tilt takes from labor income, so household market
 * income falls with the tilt, while the sweep holds it fixed. Null when either
 * row is missing.
 */
export function tiltInScenarioRun(aiScenariosData, name) {
  const rows = aiScenariosData?.scenarios ?? [];
  const tilted = rows.find(
    (row) =>
      row.name === name &&
      row.inequality === "proportional" &&
      !row.holdSharesFixed &&
      (row.realizationRate ?? 1) === 1,
  );
  const sharesFixed = rows.find(
    (row) =>
      row.name === name &&
      row.holdSharesFixed &&
      (row.realizationRate ?? 1) === 1,
  );
  const fields = ["revenueChange", "marketIncomeChange"];
  if (
    !tilted ||
    !sharesFixed ||
    fields.some(
      (field) =>
        !Number.isFinite(tilted[field]) || !Number.isFinite(sharesFixed[field]),
    )
  ) {
    return null;
  }
  return {
    name,
    year: aiScenariosData.year,
    sharesFixedRevenueB: sharesFixed.revenueChange,
    tiltedRevenueB: tilted.revenueChange,
    revenueCostB: sharesFixed.revenueChange - tilted.revenueChange,
    marketIncomeCostB:
      sharesFixed.marketIncomeChange - tilted.marketIncomeChange,
  };
}

/**
 * The band from 0 to the largest forecast-equivalent shift, or null, with the
 * largest scenario's tilt in its own run for the sweep's "For scale" note.
 */
export function forecastBand(aiScenariosData) {
  const markers = forecastMarkers(aiScenariosData);
  if (markers.length === 0) return null;
  const largest = markers[markers.length - 1];
  return {
    markers,
    maxPct: largest.shiftPct,
    tilt: tiltInScenarioRun(aiScenariosData, largest.name),
  };
}
