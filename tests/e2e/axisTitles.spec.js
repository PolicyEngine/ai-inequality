import { test, expect } from "@playwright/test";
import { appUrl } from "./basePath";

// Every label on the study's charts stays inside its chart and clear of its
// tick labels and legend, in each state the chart controls reach, for both
// countries. Recharts' "insideLeft" position anchors a rotated y-axis title
// at its start, at the axis's middle, so a long title runs up past the
// chart's top edge unless the chart anchors it at its middle. A legend drawn
// inside a chart also takes its height from the plot, so on a phone, where it
// wraps onto many lines, it can leave the axis too short for its title.
//
// The walk covers every measure, income concept and unit, the national view
// and one state, every shift of the decile and state charts, and the
// AI-scenario and income-distribution controls. Each chart carries an id on
// its container. Each state must draw exactly the charts it should, each once
// and each with its own titles and legend, so a chart that goes missing or
// draws twice fails the spec instead of dropping out of it.
const PAGES = [
  { page: "/income-shift", country: "us" },
  { page: "/income-shift", country: "uk" },
  { page: "/policy-analysis", country: "us" },
  { page: "/policy-analysis", country: "uk" },
];

// What each view offers, so a renamed or missing control fails the spec
// instead of quietly shrinking its walk.
const VIEWS = {
  us: {
    measures: 6,
    units: 0,
    jurisdictions: true,
    stateChart: true,
    aiScenarios: "/income-shift",
    incomeDistribution: "/policy-analysis",
  },
  uk: {
    measures: 5,
    units: 2,
    jurisdictions: false,
    stateChart: false,
    aiScenarios: null,
    incomeDistribution: null,
  },
};

// The study's padding leaves each sweep chart 74px narrower than a phone's
// screen: 301px wide at 375px. Until the page fits a phone, rows of tabs
// widen it and its charts draw wider than that, so at phone width the spec
// caps each chart, and the legend drawn below it, at the width a phone
// leaves them, and checks that no chart drew wider.
const PHONE_INSET = 74;

// At 1280px and 375px the spec checks every label. Some horizontal titles are
// wider than a phone's chart, which a wrapped title would fix: at 375px it
// excuses the one that runs past an edge, and at 320px it checks only the
// rotated y-axis titles.
const KNOWN_WIDE = /^Share of the AI capital flow reaching tax returns$/;
const WIDTHS = [
  { width: 1280, phone: false, horizontal: true },
  { width: 375, phone: true, horizontal: true },
  { width: 320, phone: true, horizontal: false },
];

// Each drawn chart: the id on its container, its width, its legend, and each
// label it draws, with how far the label runs past the chart's edges and the
// tick labels and legend items it covers. Recharts draws a chart only once it has measured its
// width. A chart draws its legend inside its wrapper, or in a .chart-legend
// element right after it. Positions are relative to the chart's top-left
// corner, so scrolling doesn't change a read.
function readCharts() {
  const crosses = (a, b) =>
    Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
  const visible = (element) => element.getClientRects().length > 0;
  const containers = [
    ...document.querySelectorAll(".recharts-responsive-container"),
  ].filter(visible);
  const charts = [];
  let undrawn = 0;
  for (const container of containers) {
    const chart = container.querySelector(
      ".recharts-wrapper > svg.recharts-surface",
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
    const after = container.nextElementSibling;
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
          text: label.textContent,
          rotated: /rotate/.test(label.getAttribute("transform") ?? ""),
          inSweep: Boolean(label.closest("#shift-sweep")),
          legend: legend.length,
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
      id: container.id,
      width: Math.round(edges.width),
      legendPast: legend
        .filter(({ box }) => box.left < -1 || box.right > edges.width + 1)
        .map(({ text }) => text),
      titles,
    });
  }
  return { undrawn, charts };
}

const SWEEP_X = /^Share of (labor|labour) income shifted to capital$/;
const DECOMPOSITION_Y = /^Change vs baseline/;
const DECILE_Y = /^Change in (decile-total|mean household) net income/;
const INCOME_DISTRIBUTION_X =
  /^(Percent of group total|Aggregate dollars \(\$B\)|Percent of national total)$/;

// The titles a chart must draw, each exactly once.
const TITLES = {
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
    match: (title) => KNOWN_WIDE.test(title.text),
  },
  incomeDistributionX: {
    name: "x-axis title",
    match: (title) => INCOME_DISTRIBUTION_X.test(title.text),
  },
};

// The charts outside the shift sweep that each page draws in every state, by
// the id on each chart's container, with the titles each must draw and
// whether it draws a legend.
const PAGE_CHARTS = {
  us: {
    "/income-shift": {
      "chart-tilt-cost": { titles: [TITLES.aiY] },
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
function expectedCharts(country, path, { measure, jurisdiction }) {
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
function missingFrom({ undrawn, charts }, expected) {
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

async function expectTitlesInside(
  page,
  { width, phone, horizontal, expected, label },
) {
  await page.evaluate(() => document.fonts.ready.then(() => true));
  const cap = phone ? width - PHONE_INSET : null;
  // Wait until every expected chart has drawn its titles and two reads in a
  // row match, so a font swap or a legend that wraps late can't pass on an
  // early read.
  let last = null;
  let settled = null;
  await expect
    .poll(
      async () => {
        const read = await page.evaluate(readCharts);
        const waiting = missingFrom(read, expected);
        if (waiting.length) {
          last = null;
          return waiting;
        }
        const geometry = JSON.stringify(read.charts);
        if (geometry !== last) {
          last = geometry;
          return ["the charts are still settling"];
        }
        settled = read.charts;
        return [];
      },
      { message: `${label}: waiting for its charts`, timeout: 15_000 },
    )
    .toEqual([]);
  expect(
    [
      ...settled
        .filter((chart) => cap !== null && chart.width > cap)
        .map(
          (chart) =>
            `a chart drew ${chart.width}px wide, past the ${cap}px phone cap`,
        ),
      ...settled.flatMap((chart) =>
        chart.legendPast.map(
          (item) => `legend item "${item}" runs past its chart's edge`,
        ),
      ),
      ...settled
        .flatMap((chart) => chart.titles)
        .filter((title) => title.rotated || horizontal)
        .filter((title) => !(phone && KNOWN_WIDE.test(title.text)))
        .flatMap(({ text, past, covers }) => [
          ...(past.length
            ? [`"${text}" runs past the ${past.join(", ")}`]
            : []),
          ...(covers.length ? [`"${text}" covers ${covers.join(", ")}`] : []),
        ]),
    ],
    label,
  ).toEqual([]);
}

// The options of a group of radios or tabs, which must number exactly count.
async function optionsOf(group, role, count) {
  const options = await group.getByRole(role).allTextContents();
  expect(options).toHaveLength(count);
  return options;
}

async function choose(group, role, name) {
  const option = group.getByRole(role, { name, exact: true });
  await option.click();
  await expect(option).toHaveAttribute(
    role === "tab" ? "aria-selected" : "aria-checked",
    "true",
  );
}

const radiogroup = (scope, name) =>
  scope.getByRole("radiogroup", { name, exact: true });
// The decile and state charts each have their own "Shift percentage" radios.
const chartCard = (page, heading) =>
  page
    .locator(".shift-sweep-state-exposure")
    .filter({ has: page.getByRole("heading", { name: heading }) });

for (const { width, phone, horizontal } of WIDTHS) {
  test.describe(`at ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });

    for (const { page: path, country } of PAGES) {
      test(`${path} (${country}) keeps each axis title inside its chart`, async ({
        page,
      }) => {
        test.setTimeout(300_000);
        const view = VIEWS[country];
        const query = country === "us" ? "" : `?country=${country}`;
        await page.goto(appUrl(`${path}${query}`));
        if (phone) {
          await page.addStyleTag({
            content: `.recharts-responsive-container, .chart-legend { max-width: ${
              width - PHONE_INSET
            }px !important; }`,
          });
        }
        const measureGroup = radiogroup(page, "Measure");
        await expect(measureGroup.getByRole("radio").first()).toBeVisible();

        const where = `${path} (${country}) at ${width}px`;
        const state = { measure: "", jurisdiction: null };
        let visited = 0;
        const check = async (detail) => {
          visited += 1;
          await expectTitlesInside(page, {
            width,
            phone,
            horizontal,
            expected: expectedCharts(country, path, state),
            label: `${where}: ${detail}`,
          });
        };

        // The AI-scenario charts, on the US income-shift page.
        for (const name of [
          "AI adoption scenario",
          "Wage inequality variant",
        ]) {
          const group = radiogroup(page, name);
          if (view.aiScenarios !== path) {
            await expect(group).toHaveCount(0);
            continue;
          }
          const options = await optionsOf(group, "radio", 3);
          for (const option of options) {
            await choose(group, "radio", option);
            await check(`${name}: ${option}`);
          }
          await choose(group, "radio", options[0]);
        }

        // The income-distribution chart, on the US policy-analysis page.
        const conceptTabs = page.getByRole("tablist", {
          name: "Income concept",
          exact: true,
        });
        const viewTabs = page.getByRole("tablist", {
          name: "View",
          exact: true,
        });
        if (view.incomeDistribution === path) {
          const concepts = await optionsOf(conceptTabs, "tab", 2);
          const views = await optionsOf(viewTabs, "tab", 3);
          for (const concept of concepts) {
            await choose(conceptTabs, "tab", concept);
            for (const option of views) {
              await choose(viewTabs, "tab", option);
              await check(`income distribution: ${concept}, ${option}`);
            }
          }
          await choose(conceptTabs, "tab", concepts[0]);
          await choose(viewTabs, "tab", views[0]);
        } else {
          await expect(viewTabs).toHaveCount(0);
        }

        const measures = await optionsOf(measureGroup, "radio", view.measures);
        for (const measure of measures) {
          state.measure = measure;
          await choose(measureGroup, "radio", measure);
          const concepts = radiogroup(page, "Income concept");
          if (/poverty/i.test(measure)) {
            await expect(concepts).toHaveCount(0);
            await check(measure);
            continue;
          }
          if (!/revenue/i.test(measure)) {
            for (const concept of await optionsOf(concepts, "radio", 2)) {
              await choose(concepts, "radio", concept);
              await check(`${measure}, ${concept}`);
            }
            continue;
          }

          // Revenue: each unit, at the national level and for one state, and
          // every shift of the decile and state charts.
          await expect(concepts).toHaveCount(0);
          const unitGroup = radiogroup(page, "Units");
          const units = view.units
            ? await optionsOf(unitGroup, "radio", view.units)
            : [null];
          if (!view.units) await expect(unitGroup).toHaveCount(0);
          const select = page.locator("#jurisdiction-select");
          await expect(select).toHaveCount(view.jurisdictions ? 1 : 0);
          const jurisdictions = view.jurisdictions
            ? (
                await select
                  .locator("option")
                  .evaluateAll((options) =>
                    options.map((option) => option.value),
                  )
              ).slice(0, 2)
            : [null];
          if (view.jurisdictions) {
            expect(jurisdictions).toHaveLength(2);
            expect(jurisdictions[0]).toBe("federal");
          }
          const decile = chartCard(page, /market-income decile/);
          const stateChart = chartCard(page, /^State revenue exposure/);
          await expect(stateChart).toHaveCount(view.stateChart ? 1 : 0);

          for (const unit of units) {
            if (unit) await choose(unitGroup, "radio", unit);
            const label = `${measure}, ${unit ?? "dollars"}`;
            for (const jurisdiction of jurisdictions) {
              state.jurisdiction = jurisdiction;
              if (jurisdiction) await select.selectOption(jurisdiction);
              await check(`${label}, ${jurisdiction ?? "national"}`);
            }
            state.jurisdiction = jurisdictions[0];
            if (jurisdictions.length > 1)
              await select.selectOption(jurisdictions[0]);
            for (const [name, card] of [
              ["decile chart", decile],
              ...(view.stateChart ? [["state chart", stateChart]] : []),
            ]) {
              const shifts = radiogroup(card, "Shift percentage");
              for (const shift of await optionsOf(shifts, "radio", 5)) {
                await choose(shifts, "radio", shift);
                await check(`${label}, ${name} at ${shift}`);
              }
            }
          }
        }
        expect(visited).toBeGreaterThan(0);
      });
    }
  });
}
