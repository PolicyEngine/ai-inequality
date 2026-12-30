// The charts the axis-title spec expects, and how it reads them. They live
// here, apart from the spec, so Vitest can test them on pages built to break
// them (src/axisTitlesCharts.test.js). readCharts runs in the page through
// page.evaluate, so it must use nothing from outside itself.

// Each drawn chart: the id on its container, its width, how many legend
// items it draws, and each label it draws, with how far the label runs past
// the chart's edges and the tick labels and legend items it covers. A label
// wrapped onto several lines draws each line as a <tspan>; its text joins
// the lines, and any text outside them, with spaces, and its box holds them
// all. Recharts draws a chart only once it has measured its width. A chart
// draws its legend inside its wrapper, or in a .chart-legend element right
// after it.
// Positions are relative to the chart's top-left corner, so scrolling doesn't
// change a read.
export function readCharts() {
  const crosses = (a, b) =>
    Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
  const visible = (element) => element.getClientRects().length > 0;
  // A chart draws in a .recharts-wrapper, which a ResponsiveContainer
  // carrying the chart's id normally holds. A wrapper outside one counts as a
  // chart with no id, so the spec can't overlook it.
  const roots = [
    ...document.querySelectorAll(".recharts-responsive-container"),
    ...[...document.querySelectorAll(".recharts-wrapper")].filter(
      (wrapper) => !wrapper.closest(".recharts-responsive-container"),
    ),
  ].filter(visible);
  const charts = [];
  let undrawn = 0;
  for (const root of roots) {
    const contained = root.classList.contains("recharts-responsive-container");
    const chart = root.querySelector(
      contained
        ? ".recharts-wrapper > svg.recharts-surface"
        : ":scope > svg.recharts-surface",
    );
    const ticks = chart
      ? [...chart.querySelectorAll(".recharts-cartesian-axis-tick-value")]
      : [];
    const edges = chart?.getBoundingClientRect();
    if (
      !edges?.width ||
      !chart.querySelector("defs clipPath rect") ||
      ticks.length < 2
    ) {
      undrawn += 1;
      continue;
    }
    const place = (element) => {
      const box = element.getBoundingClientRect();
      return {
        left: box.left - edges.left,
        top: box.top - edges.top,
        right: box.right - edges.left,
        bottom: box.bottom - edges.top,
      };
    };
    const after = root.nextElementSibling;
    const legend = [
      ...chart.parentElement.querySelectorAll(".recharts-legend-item"),
      ...(after?.classList.contains("chart-legend")
        ? after.querySelectorAll(".recharts-legend-item")
        : []),
    ].map((item) => ({ text: item.textContent.trim(), box: place(item) }));
    const obstacles = [
      ...ticks.map((tick) => ({ text: tick.textContent, box: place(tick) })),
      ...legend,
    ];
    const titles = [...chart.querySelectorAll("text.recharts-label")].map(
      (label) => {
        const box = place(label);
        const past = {
          top: -box.top,
          right: box.right - edges.width,
          bottom: box.bottom - edges.height,
          left: -box.left,
        };
        return {
          text: [...label.childNodes]
            .map((node) => node.textContent.trim())
            .filter(Boolean)
            .join(" "),
          rotated: /rotate/.test(label.getAttribute("transform") ?? ""),
          box: [box.left, box.top, box.right, box.bottom].map(Math.round),
          past: Object.entries(past)
            .filter(([, px]) => px > 1)
            .map(([edge, px]) => `${edge} by ${Math.round(px)}px`),
          covers: obstacles
            .filter((obstacle) => crosses(box, obstacle.box))
            .map((obstacle) => obstacle.text),
        };
      },
    );
    charts.push({
      id: contained ? root.id : "",
      width: Math.round(edges.width),
      legend: legend.length,
      legendPast: legend
        .filter(({ box }) => box.left < -1 || box.right > edges.width + 1)
        .map(({ text }) => text),
      titles,
    });
  }
  return { undrawn, charts };
}

const SWEEP_X = /^Share of (labor|labour) income shifted to capital$/;
const REALIZATION_X =
  /^Realized share of new capital income \(100% = today's rate\)$/;
const DECOMPOSITION_Y = /^Change vs baseline/;
const DECILE_Y = /^Change in (decile-total|mean household) net income/;
const INCOME_DISTRIBUTION_X =
  /^(Percent of group total|Aggregate dollars \(\$B\)|Percent of national total)$/;

// The titles a chart must draw, each exactly once.
export const TITLES = {
  sweepX: { name: "x-axis title", match: (title) => SWEEP_X.test(title.text) },
  rotated: { name: "y-axis title", match: (title) => title.rotated },
  decompositionY: {
    name: "y-axis title",
    match: (title) => title.rotated && DECOMPOSITION_Y.test(title.text),
  },
  decileY: {
    name: "y-axis title",
    match: (title) => title.rotated && DECILE_Y.test(title.text),
  },
  decileX: {
    name: "x-axis title",
    match: (title) => title.text === "Baseline market-income decile",
  },
  stateX: {
    name: "x-axis title",
    match: (title) =>
      title.text.startsWith("Change in state net revenue vs baseline"),
  },
  aiY: {
    name: "y-axis title",
    match: (title) => title.rotated && title.text === "Revenue change ($B)",
  },
  realizationX: {
    name: "x-axis title",
    match: (title) => REALIZATION_X.test(title.text),
  },
  incomeDistributionX: {
    name: "x-axis title",
    match: (title) => INCOME_DISTRIBUTION_X.test(title.text),
  },
};

// The charts outside the shift sweep that each page draws in every state, by
// the id on each chart's container, with the titles each must draw and
// whether it draws a legend.
export const PAGE_CHARTS = {
  us: {
    "/income-shift": {
      "chart-tilt-cost": { titles: [TITLES.aiY], legend: true },
      "chart-variant-revenue": { titles: [] },
      "chart-variant-poverty": { titles: [] },
      "chart-realization": { titles: [TITLES.aiY, TITLES.realizationX] },
    },
    "/policy-analysis": {
      "chart-government-revenue-federal": { titles: [] },
      "chart-government-revenue-states": { titles: [] },
      "chart-california-revenue": { titles: [] },
      "chart-income-distribution": {
        titles: [TITLES.incomeDistributionX],
        legend: true,
      },
    },
  },
  uk: { "/income-shift": {}, "/policy-analysis": {} },
};

// Every chart a state must draw, by id. Revenue states draw a decomposition
// chart, plus the federal income tax decomposition in the US federal view,
// then the decile chart and, in the US, the state chart. Other measures draw
// the sweep chart alone.
export function expectedCharts(country, path, { measure, jurisdiction }) {
  const charts = { ...PAGE_CHARTS[country][path] };
  if (!/revenue/i.test(measure)) {
    charts["chart-shift-sweep"] = { titles: [TITLES.sweepX, TITLES.rotated] };
    return charts;
  }
  const decomposition = {
    titles: [TITLES.sweepX, TITLES.decompositionY],
    legend: true,
  };
  charts["chart-revenue-decomposition"] = decomposition;
  if (jurisdiction === "federal") {
    charts["chart-income-tax-decomposition"] = decomposition;
  }
  charts["chart-decile-impact"] = { titles: [TITLES.decileY, TITLES.decileX] };
  if (country === "us") {
    charts["chart-state-exposure"] = { titles: [TITLES.stateX] };
  }
  return charts;
}

// What a read still lacks: each expected chart drawn exactly once, no other
// chart, and each chart's own titles and legend.
export function missingFrom({ undrawn, charts }, expected) {
  if (undrawn) return [`${undrawn} charts haven't drawn`];
  const ids = charts.map((chart) => chart.id);
  return [
    ...Object.keys(expected)
      .filter((id) => ids.filter((drawn) => drawn === id).length !== 1)
      .map(
        (id) =>
          `chart ${id} drew ${ids.filter((drawn) => drawn === id).length} times`,
      ),
    ...ids
      .filter((id) => !(id in expected))
      .map((id) => `an unexpected chart, "${id || "no id"}"`),
    ...charts
      .filter((chart) => chart.id in expected)
      .flatMap((chart) => {
        const { titles, legend } = expected[chart.id];
        return [
          ...titles
            .map(({ name, match }) => [name, chart.titles.filter(match).length])
            .filter(([, count]) => count !== 1)
            .map(
              ([name, count]) => `chart ${chart.id}: ${count} of its ${name}`,
            ),
          ...(legend && chart.legend < 2
            ? [`chart ${chart.id}: its legend`]
            : []),
        ];
      }),
  ];
}

// What a settled read breaks: a chart drawn wider than the phone cap, if
// there is one, a legend item past its chart's edge, and each label, rotated
// or not, that runs past an edge of its chart or covers a tick label or
// legend item.
export function problemsIn(charts, cap = null) {
  return [
    ...charts
      .filter((chart) => cap !== null && chart.width > cap)
      .map(
        (chart) =>
          `a chart drew ${chart.width}px wide, past the ${cap}px phone cap`,
      ),
    ...charts.flatMap((chart) =>
      chart.legendPast.map(
        (item) => `legend item "${item}" runs past its chart's edge`,
      ),
    ),
    ...charts
      .flatMap((chart) => chart.titles)
      .flatMap(({ text, past, covers }) => [
        ...(past.length ? [`"${text}" runs past the ${past.join(", ")}`] : []),
        ...(covers.length ? [`"${text}" covers ${covers.join(", ")}`] : []),
      ]),
  ];
}
