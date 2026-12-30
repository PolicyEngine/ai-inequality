import { test, expect } from "@playwright/test";
import Papa from "papaparse";
import { appUrl } from "./basePath";
import { UK_PATH, serveUkStudyPath } from "./ukStudyRoute";

// On a 375px phone the policy-analysis and income-shift pages, at their US and
// UK addresses, and the research page's uprating explorer are never wider
// than the screen. On the first two pages that holds with every chart's
// tooltip closed or open, and an open tooltip, once it settles, stays inside
// its chart. The test measures each of those pages:
// - on load, and with the benchmark tables open;
// - in every combination of the income breakdown's tabs, and of the
//   AI-scenario pickers;
// - under each sweep measure, right after it opens and in every combination
//   of the sweep's own options;
// - for each jurisdiction in the revenue view.
// A test of its own per page opens the revenue view and its tooltips, and on
// each income-shift page then switches to the other country with a shift
// picked, and measures the page there.
// In each state it checks the page's width, the AI-scenario stat tiles, their
// grid and the grid's card, the AI section where the page draws one, that the
// state's charts have drawn and that each legend drawn inside a chart stays
// inside it. It opens tooltips, by keyboard and by click, on
// every chart on load and after the country switch, and in the other states
// on the charts each control redraws: the breakdown chart under its tabs, the
// AI charts under the AI pickers, the sweep's line chart in every combination
// of each measure's options, the revenue charts as the revenue view opens, the
// decile and state charts with every shift picker at 100%, and the
// decomposition charts for federal, CA, TX and NY.
// On a 320px phone it measures, tooltips included, the US income-shift page
// on load, in every combination of the AI-scenario pickers, whose stat tiles
// and table are the widest things on it, and with the revenue view open; and
// the US policy-analysis page on load and in every combination of the income
// breakdown's tabs, whose chart has the narrowest plot of any.
// The tests above turn off the 400ms slide Recharts gives each tooltip, as
// Recharts itself does for a reader who asks for reduced motion. Three more
// sets of tests cover the times a tooltip's box can draw past its chart:
// with reduced motion, a test per page reopens the sweep's tooltip after a
// change of income concept; with motion on, a test per page closes and
// reopens each chart's tooltip by click and reads the page on every frame of
// the slide; and eight tests turn a phone from landscape to portrait on the
// US income-shift page: one with its tooltips closed, one per chart (with
// motion on) with its tooltip left open by touch, and two with each chart's
// tooltip left open by the keyboard (one with the slide off, one with motion
// on).
const WIDTH = 375;
const HEIGHT = 812;

// A phone, not a narrow desktop window. Chromium then lays the page out at the
// screen's width only because the page's viewport tag asks it to, as a phone
// does. Playwright Test has no `screen` option and gives the page a screen the
// size of the viewport; contextOptions makes that portrait phone screen
// explicit.
function phone(width, height) {
  return {
    viewport: { width, height },
    contextOptions: { screen: { width, height } },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 2,
  };
}
test.use(phone(WIDTH, HEIGHT));

// Every tab and radio group outside the sweep's measure picker. Each group is
// named by its role, its label and its options' labels, in order.
const GROUPS = "[role=radiogroup]:not([aria-label='Measure']), [role=tablist]";
const groupText = (role, label, options) =>
  `${role} ${label}: ${options.join(" | ")}`;

// The groups each version draws, in page order. The income breakdown sits
// outside the sweep and draws the same groups under every measure. The test
// checks the groups and the measures against these, then clicks through the
// options listed here, so a group or an option that stops rendering, or an
// option that changes its label, fails it instead of shrinking it.
const BREAKDOWN = [
  groupText("tablist", "Income concept", ["Market income", "Net income"]),
  groupText("tablist", "View", ["Composition", "Absolute", "Share of total"]),
];
// The income-shift page's country toggle. It sets the query on the same path,
// ?country=uk on the US page and ?country=us on the UK one, and the sweep
// keeps its state, such as its measure and the decile chart's shift. The test
// clicks it once, after the measures, with the revenue view open.
const COUNTRY = groupText("radiogroup", "Country", [
  "United States",
  "United Kingdom",
]);
const AI_PICKERS = [
  groupText("radiogroup", "AI adoption scenario", [
    "Slow",
    "Moderate",
    "Rapid",
  ]),
  groupText("radiogroup", "Wage inequality variant", [
    "Wages compress",
    "Proportional",
    "Wages spread",
  ]),
];
const CONCEPT = groupText("radiogroup", "Income concept", [
  "Market income",
  "Net income",
]);
// The decile chart's shift, then the state exposure chart's. Each chart opens
// at a 10% shift, its first option, checked.
const SHIFT = groupText("radiogroup", "Shift percentage", [
  "10%",
  "20%",
  "40%",
  "60%",
  "80%",
  "100%",
]);
const UK_UNITS = groupText("radiogroup", "Units", [
  "£ billions",
  "% of Income Tax, Capital Gains Tax and National Insurance revenue",
]);

// The charts each part of a page draws, named by the id on each chart's
// container, in page order. The US policy-analysis page draws its revenue
// figures and its income breakdown above the sweep, and the US income-shift
// page its AI scenarios.
const LINE_PANELS = [
  "chart-government-revenue-federal",
  "chart-government-revenue-states",
  "chart-california-revenue",
];
const BREAKDOWN_CHART = "chart-income-distribution";
const AI_CHARTS = [
  "chart-tilt-cost",
  "chart-variant-revenue",
  "chart-variant-poverty",
  "chart-realization",
];
const SWEEP_CHARTS = ["chart-shift-sweep"];
// The revenue view's charts for a US jurisdiction: its decomposition, with the
// federal income tax's under federal only, then the decile and state charts.
function decompositionCharts(jurisdiction) {
  return jurisdiction === "federal"
    ? ["chart-revenue-decomposition", "chart-income-tax-decomposition"]
    : ["chart-revenue-decomposition"];
}
function usRevenueCharts(jurisdiction) {
  return [
    ...decompositionCharts(jurisdiction),
    "chart-decile-impact",
    "chart-state-exposure",
  ];
}
const UK_REVENUE_CHARTS = [
  "chart-revenue-decomposition",
  "chart-decile-impact",
];

// The points each chart's tooltip steps through: the sweep's 11 shifts, 0% to
// 100% in 10-point steps; the breakdown's 10 income groups; 10 deciles; the
// 50 states and DC; the three AI scenarios or wage variants; and the five
// realization rates.
const POINTS = {
  "chart-government-revenue-federal": 11,
  "chart-government-revenue-states": 11,
  "chart-california-revenue": 11,
  "chart-income-distribution": 10,
  "chart-tilt-cost": 3,
  "chart-variant-revenue": 3,
  "chart-variant-poverty": 3,
  "chart-realization": 5,
  "chart-shift-sweep": 11,
  "chart-revenue-decomposition": 11,
  "chart-income-tax-decomposition": 11,
  "chart-decile-impact": 10,
  "chart-state-exposure": 51,
};

// Federal, then the 50 states and DC, in the order the picker lists them.
const US_JURISDICTIONS = [
  "federal",
  ..."AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY".split(
    " ",
  ),
];
// The jurisdictions whose decomposition tooltips the test opens. Every state's
// chart draws the same series, so one state's tooltip differs from another's
// only in its figures. CA, TX and NY change the most (CA's figures reach
// $100B, TX's $60B and NY's $52B), so theirs print widest. Opening all 52
// would add more than a minute to each US run.
const TOOLTIP_JURISDICTIONS = ["federal", "CA", "TX", "NY"];

// Each measure's sweep groups and charts, and where the test opens the charts'
// tooltips: in every combination of the measure's groups ("each"), or once,
// right after the measure opens ("open"). The income concept names the line
// chart's series, so each concept prints a tooltip of its own; the revenue
// view's pickers change only its figures. Those figures grow with the shift
// (the largest US decile change at 100% runs about nine times its size at the
// 10% the charts open at), so the test also opens the decile and state charts'
// tooltips in each combination with every shift picker at 100% ("fullShift").
// Both pages draw the same sweep.
const INEQUALITY = {
  groups: [CONCEPT],
  charts: SWEEP_CHARTS,
  tooltips: "each",
};
const REVENUE = "Net government revenue change";
const US_MEASURES = {
  "Gini coefficient": INEQUALITY,
  "Top 10% share": INEQUALITY,
  "SPM poverty rate": { groups: [], charts: SWEEP_CHARTS, tooltips: "each" },
  [REVENUE]: {
    groups: [SHIFT, SHIFT],
    charts: usRevenueCharts("federal"),
    tooltips: "open",
    fullShift: ["chart-decile-impact", "chart-state-exposure"],
    headings: jurisdictionHeadings("federal"),
    jurisdictions: US_JURISDICTIONS,
  },
};
const UK_MEASURES = {
  "Gini coefficient": INEQUALITY,
  "Top 10% share": INEQUALITY,
  "Top 1% share": INEQUALITY,
  "Top 0.1% share": INEQUALITY,
  [REVENUE]: {
    groups: [UK_UNITS, SHIFT],
    charts: UK_REVENUE_CHARTS,
    tooltips: "open",
    fullShift: ["chart-decile-impact"],
    headings: ["UK revenue decomposition"],
  },
};

// The UK versions load the address policyengine.org serves the UK view at.
// Only the US income-shift page draws the AI scenarios. Each version lists
// the charts it draws outside the sweep, and those the groups outside the
// sweep redraw. An income-shift version also says what its country toggle
// switches to. Each sets its time limit from a rough count of what it checks,
// at about a second per chart whose tooltip it opens.
const VERSIONS = [
  {
    name: "US",
    page: "policy-analysis",
    url: appUrl("/policy-analysis"),
    benchmarks: true,
    aiScenarios: false,
    outside: BREAKDOWN,
    charts: [...LINE_PANELS, BREAKDOWN_CHART],
    pickerCharts: [BREAKDOWN_CHART],
    measures: US_MEASURES,
    // About 100 states and 31 charts' tooltips.
    timeout: 300,
  },
  {
    name: "UK",
    page: "policy-analysis",
    url: `${UK_PATH}/policy-analysis`,
    benchmarks: false,
    aiScenarios: false,
    outside: [],
    charts: [],
    pickerCharts: [],
    measures: UK_MEASURES,
    // About 25 states and 13 charts' tooltips.
    timeout: 150,
  },
  {
    name: "US",
    page: "income-shift",
    url: appUrl("/income-shift"),
    benchmarks: false,
    aiScenarios: true,
    outside: [COUNTRY, ...AI_PICKERS],
    charts: AI_CHARTS,
    pickerCharts: AI_CHARTS,
    measures: US_MEASURES,
    other: {
      country: "United Kingdom",
      query: "?country=uk",
      aiScenarios: false,
      outside: [COUNTRY],
      groups: UK_MEASURES[REVENUE].groups,
      headings: UK_MEASURES[REVENUE].headings,
      charts: UK_REVENUE_CHARTS,
    },
    // About 105 states and 63 charts' tooltips.
    timeout: 420,
  },
  {
    name: "UK",
    page: "income-shift",
    url: `${UK_PATH}/income-shift`,
    benchmarks: false,
    aiScenarios: false,
    outside: [COUNTRY],
    charts: [],
    pickerCharts: [],
    measures: UK_MEASURES,
    other: {
      country: "United States",
      query: "?country=us",
      aiScenarios: true,
      outside: [COUNTRY, ...AI_PICKERS],
      groups: US_MEASURES[REVENUE].groups,
      headings: US_MEASURES[REVENUE].headings,
      charts: [...AI_CHARTS, ...usRevenueCharts("federal")],
    },
    // About 25 states and 21 charts' tooltips.
    timeout: 180,
  },
];

// The decomposition charts' headings for each US jurisdiction.
function jurisdictionHeadings(value) {
  return value === "federal"
    ? ["Federal revenue decomposition", "Federal income tax decomposition"]
    : [`${value} state revenue decomposition`];
}

const measureOption = (page, label) =>
  page
    .locator("#shift-sweep")
    .getByRole("radiogroup", { name: "Measure", exact: true })
    .getByRole("radio", { name: label, exact: true });
const shiftPickers = (page) =>
  page.locator("#shift-sweep [role=radiogroup][aria-label='Shift percentage']");
// Every shift picker as the revenue view opens: each has one option checked,
// 10%, the one that holds its tab stop.
async function expectShiftsOpenAtTen(page) {
  const pickers = shiftPickers(page);
  const count = await pickers.count();
  expect(count).toBeGreaterThan(0);
  await expect(
    pickers.locator("[role=radio][aria-checked=true]"),
  ).toHaveText(Array(count).fill("10%"));
  await expect(pickers.locator("[role=radio][tabindex='0']")).toHaveText(
    Array(count).fill("10%"),
  );
}

// Recharts slides each chart's tooltip to its next point, with a 400ms
// transition it writes on the tooltip's box. The test turns the slide off, so
// a read sees where the box comes to rest, not a frame partway there.
const SETTLED_TOOLTIPS =
  ".recharts-tooltip-wrapper { transition: none !important; }";

// How long the test first waits for a key press to move a tooltip (Recharts
// moves it within the key's own event, so the move shows a frame or two
// later), how long a tooltip may take to show or to move, and how long a state
// may take to draw.
const STEP_MS = 150;
const SHOW_MS = 2000;
const SETTLE_MS = 5000;
// No chart has more points than this.
const MAX_POINTS = 60;
// The charts laid out top to bottom, where ArrowLeft steps forward.
const TOP_TO_BOTTOM = new Set([
  "chart-income-distribution",
  "chart-state-exposure",
]);
// Where the test clicks each plot, as fractions of its width and height: near
// its bottom right, at its middle and near its top left. The first click opens
// the tooltip, and Recharts places a tooltip as it opens by the size it last
// measured, so the first click goes where the box must turn to the pointer's
// left to fit.
const CLICKS = [
  [0.9, 0.85],
  [0.5, 0.5],
  [0.1, 0.15],
];
// Each test's page, and for each chart there the arrow key that last moved its
// tooltip, which leaves the keyboard at that end of the chart's points.
const keyboardEnds = new WeakMap();
const softExpect = expect.configure({ soft: true });

// Runs in the page. Once the fonts have loaded, waits frame by frame until the
// page draws the given charts and two frames in a row read the same, so a
// font swap, a resize Recharts hasn't drawn yet or a chart still drawing
// can't pass on an early read; gives up after `timeout` ms. Returns the charts
// drawn, how wide the page is, which AI-scenario stat tile's text runs past
// the tile's padding, which tile runs out of its grid, and which grid runs
// out of its card.
// A chart has drawn once its plot has a size and holds a bar, a line or an
// area that has a size and isn't transparent or hidden. A bar counts only
// inside a bar series' layer: the sweep's forecast
// band on the US income-shift page is a reference area, drawn as the same
// kind of rectangle, and would otherwise pass for a chart whose line is
// missing.
// The tiles' grid columns can shrink below their text (minmax(0, 1fr)), so a
// spill stays inside the page and the width check alone wouldn't see it.
// Columns that can't shrink below their text (plain 1fr) widen the tiles
// instead, past the grid's edge but not the page's: each tile's text still
// fits inside the tile's own padding, so the spill check sees nothing, and
// the page keeps its width. So the read also measures how wide each grid's
// content runs and where each tile ends. A grid that grows wider than its
// card keeps its tiles inside it and can still leave the page its width, so
// the read also checks that each grid ends inside its card's padding.
async function readSettledPage({ charts, timeout }) {
  await document.fonts.ready;
  const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const contentBox = (element) => {
    const box = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    return {
      left:
        box.left +
        parseFloat(style.borderLeftWidth) +
        parseFloat(style.paddingLeft),
      right:
        box.right -
        parseFloat(style.borderRightWidth) -
        parseFloat(style.paddingRight),
    };
  };
  const read = () => {
    const root = document.documentElement;
    const drawn = [...document.querySelectorAll(".recharts-wrapper")]
      .filter((wrapper) => wrapper.getClientRects().length > 0)
      .map((wrapper) => {
        const id =
          wrapper.closest(".recharts-responsive-container")?.id ||
          "a chart with no id";
        const svg = wrapper.querySelector(
          ":scope > svg.recharts-surface[role=application]",
        );
        const plot = svg?.querySelector(":scope > defs > clipPath > rect");
        const marks = svg
          ? [
              ...svg.querySelectorAll(
                ".recharts-bar-rectangle .recharts-rectangle, .recharts-line-curve, .recharts-area-area",
              ),
            ]
          : [];
        const hasPlot =
          Number(plot?.getAttribute("width")) > 0 &&
          Number(plot?.getAttribute("height")) > 0 &&
          marks.some((mark) => {
            const box = mark.getBoundingClientRect();
            return (
              (box.width > 0 || box.height > 0) &&
              mark.checkVisibility({
                opacityProperty: true,
                visibilityProperty: true,
              })
            );
          });
        return hasPlot ? id : `${id} (not drawn)`;
      });
    const spills = [...document.querySelectorAll(".ai-scenarios-stat")]
      .flatMap((tile, index) => {
        const { left, right } = contentBox(tile);
        // Each line of text, measured by its glyphs rather than its block.
        return [...tile.children].map((line) => {
          if (line.textContent.trim() === "") return null;
          const range = document.createRange();
          range.selectNodeContents(line);
          const text = range.getBoundingClientRect();
          const past = Math.max(left - text.left, text.right - right);
          return past > 0.5
            ? `tile ${index + 1}'s "${line.textContent.trim()}" runs ${Math.round(past)}px past its padding`
            : null;
        });
      })
      .filter(Boolean);
    const grids = [...document.querySelectorAll(".ai-scenarios-stats")].flatMap(
      (grid, g) => {
        const problems =
          grid.scrollWidth > grid.clientWidth
            ? [
                `grid ${g + 1}'s tiles span ${grid.scrollWidth}px of its ${grid.clientWidth}px`,
              ]
            : [];
        const own = grid.getBoundingClientRect();
        const card = contentBox(grid.parentElement);
        const out = Math.max(card.left - own.left, own.right - card.right);
        if (out > 0.5) {
          problems.push(
            `grid ${g + 1} ends ${Math.round(out)}px past its card's content box`,
          );
        }
        const { left, right } = contentBox(grid);
        [...grid.children].forEach((tile, t) => {
          const box = tile.getBoundingClientRect();
          const past = Math.max(left - box.left, box.right - right);
          if (past > 0.5) {
            problems.push(
              `tile ${t + 1} ends ${Math.round(past)}px past grid ${g + 1}'s content box`,
            );
          }
        });
        return problems;
      },
    );
    // Figure.css clips each chart sideways, so a legend Recharts draws inside
    // the chart and that runs past its sides would lose its text without
    // widening the page. Each such legend, text included, must stay inside its
    // chart.
    const legends = [...document.querySelectorAll(".recharts-wrapper")]
      .filter((wrapper) => wrapper.getClientRects().length > 0)
      .flatMap((wrapper) => {
        const id =
          wrapper.closest(".recharts-responsive-container")?.id ||
          "a chart with no id";
        const own = wrapper.getBoundingClientRect();
        return [
          ...wrapper.querySelectorAll(":scope > .recharts-legend-wrapper"),
        ].map((legend) => {
          const range = document.createRange();
          range.selectNodeContents(legend);
          const boxes = [
            legend.getBoundingClientRect(),
            range.getBoundingClientRect(),
          ].filter((box) => box.width > 0);
          const past = Math.max(
            0,
            ...boxes.map((box) =>
              Math.max(own.left - box.left, box.right - own.right),
            ),
          );
          return past > 0.5
            ? `${id}'s legend runs ${Math.round(past)}px past the chart`
            : null;
        });
      })
      .filter(Boolean);
    return {
      charts: drawn,
      innerWidth: window.innerWidth,
      scrollWidth: root.scrollWidth,
      clientWidth: root.clientWidth,
      spills,
      grids,
      legends,
    };
  };
  const expected = JSON.stringify(charts);
  const start = performance.now();
  let last = JSON.stringify(read());
  for (;;) {
    await frame();
    const next = read();
    const key = JSON.stringify(next);
    if (
      (key === last && JSON.stringify(next.charts) === expected) ||
      performance.now() - start > timeout
    ) {
      return next;
    }
    last = key;
  }
}

// The page has drawn this state's charts, in page order, and fits the screen:
// it lays out at the screen's width, scrolls no wider than it, and keeps each
// AI-scenario stat tile's text inside the tile, each tile inside its grid and
// each grid inside its card.
async function expectFits(page, state, charts) {
  const { width } = page.viewportSize();
  const read = await page.evaluate(readSettledPage, {
    charts,
    timeout: SETTLE_MS,
  });
  // Soft, so one run lists every failing state.
  expect.soft(read.charts, `${state}: the charts drawn`).toEqual(charts);
  expect
    .soft(
      read.innerWidth,
      `${state}: the page lays out ${read.innerWidth}px wide`,
    )
    .toBe(width);
  expect
    .soft(
      read.scrollWidth,
      `${state}: the page is ${read.scrollWidth}px wide on a ${read.clientWidth}px screen`,
    )
    .toBeLessThanOrEqual(read.clientWidth);
  expect
    .soft(read.spills, `${state}: a stat tile's text runs out of it`)
    .toEqual([]);
  expect
    .soft(
      read.grids,
      `${state}: a stat tile runs out of its grid, or the grid out of its card`,
    )
    .toEqual([]);
  expect
    .soft(read.legends, `${state}: a chart's legend runs out of the chart`)
    .toEqual([]);
}

// Runs in the page. Waits frame by frame until the chart's tooltip shows, with
// text other than `previous`, and reads the same for two frames in a row,
// after at least `minFrames` frames; then returns that read, settled. After
// `timeout` ms it returns the last read, unsettled, and stale if it still
// shows `previous`. A hidden tooltip keeps its box in the chart with
// `visibility: hidden`, so a tooltip shows only when it holds text and
// neither its box nor its content is hidden or transparent. Its box counts its
// text too, which can run past the box. Places are relative to the chart's
// svg, so a scroll in flight doesn't unsettle a read.
async function awaitTooltip({ id, previous, minFrames, timeout }) {
  const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const read = () => {
    const root = document.documentElement;
    const page = {
      innerWidth: window.innerWidth,
      scrollWidth: root.scrollWidth,
      clientWidth: root.clientWidth,
      scrollY: window.scrollY,
    };
    const wrapper = document
      .getElementById(id)
      ?.querySelector(".recharts-wrapper");
    const svg = wrapper?.querySelector(
      ":scope > svg.recharts-surface[role=application]",
    );
    const tip = wrapper?.querySelector(":scope > .recharts-tooltip-wrapper");
    const text = tip?.textContent.trim() ?? "";
    const visible = (element) =>
      element?.checkVisibility({
        opacityProperty: true,
        visibilityProperty: true,
      }) === true;
    if (
      !svg ||
      !tip ||
      text === "" ||
      !visible(tip) ||
      !visible(tip.firstElementChild)
    ) {
      return { ...page, shown: false, text };
    }
    const chart = svg.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(tip);
    const boxes = [tip.getBoundingClientRect(), range.getBoundingClientRect()];
    return {
      ...page,
      shown: true,
      text,
      label:
        tip.querySelector(".recharts-tooltip-label")?.textContent.trim() ||
        text,
      left: Math.min(...boxes.map((box) => box.left)) - chart.left,
      right: Math.max(...boxes.map((box) => box.right)) - chart.left,
      top: Math.min(...boxes.map((box) => box.top)) - chart.top,
      bottom: Math.max(...boxes.map((box) => box.bottom)) - chart.top,
      width: chart.width,
      height: chart.height,
    };
  };
  const start = performance.now();
  let last = "";
  for (let frames = 0; ; frames += 1) {
    const next = read();
    // A scroll in flight moves the chart and its tooltip together, so the
    // page's scroll doesn't count toward a settled read.
    const key = JSON.stringify({ ...next, scrollY: 0 });
    if (
      next.shown &&
      next.text !== previous &&
      frames >= minFrames &&
      key === last
    ) {
      return { ...next, settled: true };
    }
    if (performance.now() - start > timeout) {
      return {
        ...next,
        settled: false,
        stale: next.shown && next.text === previous,
      };
    }
    last = key;
    await frame();
  }
}

// Runs in the page. Scrolls the chart's plot point at these fractions of the
// plot's width and height to the middle of the screen, waits for the page and
// the plot to stop moving, and returns where the point is on the screen and
// what lies on top there, or null for a chart with no plot. The plot's box is
// the rect in the clip path Recharts draws first in the chart's svg, found
// afresh on every frame, since a redraw can replace the svg.
// The site scrolls smoothly (index.css gives html scroll-behavior: smooth), so
// a scroll still running can move the page on by another 18-29px after an
// instant scroll lands (measured in a 320px Chromium page), and a page still
// laying out can move the plot with no scroll at all. The first click sits
// 25px above the tilt-cost plot's foot at 320px, so either move can put it
// below the plot, where Recharts opens no tooltip. So the point is read only
// once the page's scroll and the point's place on the screen have both held
// for 150ms.
async function plotPoint({ id, fx, fy }) {
  const locate = () => {
    const svg = document
      .getElementById(id)
      ?.querySelector(
        ".recharts-wrapper > svg.recharts-surface[role=application]",
      );
    const plot = svg?.querySelector(":scope > defs > clipPath > rect");
    if (!plot) return null;
    const at = (name) => Number(plot.getAttribute(name));
    const box = svg.getBoundingClientRect();
    const plotLeft = box.left + at("x");
    const plotTop = box.top + at("y");
    const plotWidth = at("width");
    const plotHeight = at("height");
    return {
      svg,
      x: plotLeft + fx * plotWidth,
      y: plotTop + fy * plotHeight,
      svgLeft: box.left,
      plotLeft,
      plotTop,
      plotHeight,
    };
  };
  const first = locate();
  if (!first) return null;
  window.scrollTo({
    left: 0,
    top: window.scrollY + first.y - window.innerHeight / 2,
    behavior: "instant",
  });
  const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const place = () => {
    const spot = locate();
    return spot ? `${window.scrollY} ${spot.x} ${spot.y}` : "no plot";
  };
  const start = performance.now();
  let last = place();
  let stillSince = start;
  while (
    performance.now() - stillSince < 150 &&
    performance.now() - start < 2000
  ) {
    await frame();
    const next = place();
    if (next !== last) {
      last = next;
      stillSince = performance.now();
    }
  }
  const point = locate();
  if (!point) return null;
  const top = document.elementFromPoint(point.x, point.y);
  const hit = !top
    ? "nothing"
    : point.svg.contains(top)
      ? "the chart"
      : `${top.tagName.toLowerCase()}${top.id ? `#${top.id}` : ""}${
          typeof top.className === "string" && top.className
            ? `.${top.className.trim().split(/\s+/).join(".")}`
            : ""
        }`;
  return {
    x: point.x,
    y: point.y,
    hit,
    scrollY: window.scrollY,
    svgLeft: point.svgLeft,
    plotLeft: point.plotLeft,
    plotTop: point.plotTop,
    plotHeight: point.plotHeight,
  };
}

// Runs in the page. Records in window.__delivered where the page's next
// mousedown goes: what it lands on, whether that is the chart's svg, where
// it falls on the plot, as fractions of the plot's width and height, and the
// control it lands on, if any. A click aimed from plotPoint's read can still
// land elsewhere if the page moves between the read and the click, so the
// test checks the click itself.
function armClick(id) {
  const controls =
    "a, button, input, select, textarea, label, summary, [role=radio], [role=tab], [role=button], [role=link], [role=checkbox], [role=switch], [role=option]";
  window.__delivered = null;
  window.addEventListener(
    "mousedown",
    (event) => {
      const svg = document
        .getElementById(id)
        ?.querySelector(
          ".recharts-wrapper > svg.recharts-surface[role=application]",
        );
      const plot = svg?.querySelector(":scope > defs > clipPath > rect");
      const target = event.target;
      const onChart = Boolean(
        svg && target instanceof Node && svg.contains(target),
      );
      let fx = NaN;
      let fy = NaN;
      if (plot) {
        const box = svg.getBoundingClientRect();
        const at = (name) => Number(plot.getAttribute(name));
        fx = (event.clientX - box.left - at("x")) / at("width");
        fy = (event.clientY - box.top - at("y")) / at("height");
      }
      const control =
        !onChart && target instanceof Element ? target.closest(controls) : null;
      window.__delivered = {
        onPlot: onChart && fx >= 0 && fx <= 1 && fy >= 0 && fy <= 1,
        control: control
          ? `the ${control.getAttribute("role") || control.tagName.toLowerCase()} "${control.textContent.trim().slice(0, 40)}"`
          : null,
        target: !(target instanceof Element)
          ? "nothing"
          : onChart
            ? "the chart"
            : `${target.tagName.toLowerCase()}${target.id ? `#${target.id}` : ""}`,
        fx: Math.round(fx * 100) / 100,
        fy: Math.round(fy * 100) / 100,
      };
    },
    { capture: true, once: true },
  );
}

// Runs in the page. A point in the screen's side margin, beside the charts and
// away from every control, where a click only moves the pointer and the focus
// off whatever had them. A scroll can't bring a chart under that point.
function outsidePoint() {
  const control =
    ".recharts-wrapper, a, button, input, select, textarea, label, summary, [role=radio], [role=tab], [role=button], [role=link], [role=checkbox], [role=switch], [role=option]";
  for (const x of [2, window.innerWidth - 2]) {
    for (const fraction of [0.5, 0.25, 0.75]) {
      const y = window.innerHeight * fraction;
      const target = document.elementFromPoint(x, y);
      if (target && !target.closest(control)) return { x, y };
    }
  }
  return null;
}

// Runs in the page. The charts whose tooltips show.
function openTooltips() {
  return [...document.querySelectorAll(".recharts-tooltip-wrapper")]
    .filter(
      (tip) =>
        getComputedStyle(tip).visibility === "visible" &&
        tip.textContent.trim() !== "",
    )
    .map(
      (tip) =>
        tip.closest(".recharts-responsive-container")?.id ||
        "a chart with no id",
    );
}

async function clickOutside(page) {
  const point = await page.evaluate(outsidePoint);
  expect(point, "a spot beside the charts, away from every control").not.toBe(
    null,
  );
  await page.mouse.click(point.x, point.y);
}

// Runs in the page. Records in window.__touched where the page's touchmove
// events land relative to the chart's wrapper and plot, until readTouch.
function armTouch(id) {
  const controls =
    "a, button, input, select, textarea, label, summary, [role=radio], [role=tab], [role=button], [role=link], [role=checkbox], [role=switch], [role=option]";
  window.__touchedStop?.abort();
  const stop = new AbortController();
  window.__touchedStop = stop;
  window.__touched = null;
  window.addEventListener(
    "touchmove",
    (event) => {
      const touch = event.touches[0];
      if (!touch) return;
      const wrapper = document.querySelector(`#${id} .recharts-wrapper`);
      const svg = wrapper?.querySelector(
        ":scope > svg.recharts-surface[role=application]",
      );
      const plot = svg?.querySelector(":scope > defs > clipPath > rect");
      const target = event.target;
      const onChart = Boolean(
        wrapper && target instanceof Node && wrapper.contains(target),
      );
      let fx = NaN;
      let fy = NaN;
      if (svg && plot) {
        const box = svg.getBoundingClientRect();
        const at = (name) => Number(plot.getAttribute(name));
        fx = (touch.clientX - box.left - at("x")) / at("width");
        fy = (touch.clientY - box.top - at("y")) / at("height");
      }
      const control =
        !onChart && target instanceof Element ? target.closest(controls) : null;
      window.__touched = {
        onChart,
        onPlot: onChart && fx >= 0 && fx <= 1 && fy >= 0 && fy <= 1,
        control: control
          ? `the ${control.getAttribute("role") || control.tagName.toLowerCase()} "${control.textContent.trim().slice(0, 40)}"`
          : null,
        target: !(target instanceof Element)
          ? "nothing"
          : onChart
            ? "the chart"
            : `${target.tagName.toLowerCase()}${target.id ? `#${target.id}` : ""}`,
        fx: Math.round(fx * 100) / 100,
        fy: Math.round(fy * 100) / 100,
      };
    },
    { capture: true, signal: stop.signal },
  );
}

// Runs in the page. Stops armTouch and returns the last touchmove it saw.
function readTouch() {
  window.__touchedStop?.abort();
  return window.__touched;
}

// Dispatches a short horizontal touch slide from x0 to x1 at y via Chromium's
// DevTools protocol. Moving past Chromium's tap slop cancels tap recognition,
// so the browser delivers real touchmove events to Recharts without
// synthesising the trailing mouseout/mouseleave toward its unmoved cursor at
// (0, 0) that Playwright's touchscreen.tap triggers in headless Chromium.
async function touchSlide(cdp, x0, x1, y) {
  const mid = (x0 + x1) / 2;
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchStart",
    touchPoints: [{ x: x0, y, id: 1 }],
  });
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchMove",
    touchPoints: [{ x: mid, y, id: 1 }],
  });
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchMove",
    touchPoints: [{ x: x1, y, id: 1 }],
  });
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchEnd",
    touchPoints: [],
  });
}

// Slides a finger onto the chart's plot at (fx, fy), verifying via armTouch
// that the final touchmove landed on the plot. With `before`, calls that once
// just before the first slide whose aim holds, so a retry never replaces a
// watch started for delivered input.
async function touchPlot(page, cdp, id, fx, fy, { before } = {}) {
  const misses = [];
  let point = null;
  let armed = false;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    point = await page.evaluate(plotPoint, { id, fx, fy });
    if (!point) return { point, landed: false, misses };
    if (point.hit !== "the chart") {
      misses.push(`the aim finds ${point.hit} on top`);
      continue;
    }
    const startX = Math.max(point.plotLeft + 4, point.x - 24);
    await page.evaluate(armTouch, id);
    if (!armed) {
      armed = true;
      await before?.();
    }
    await touchSlide(cdp, startX, point.x, point.y);
    const delivered = await page.evaluate(readTouch);
    if (delivered?.onPlot) {
      if (misses.length > 0) {
        console.log(`${id}: aimed again after ${misses.join("; ")}`);
      }
      return { point, landed: true, misses };
    }
    if (delivered?.control) {
      misses.push(
        `the touch lands on a control, ${delivered.control}, at (${delivered.fx}, ${delivered.fy}) of the plot`,
      );
      return { point, landed: false, misses, control: delivered.control };
    }
    misses.push(
      delivered
        ? `the touch lands on ${delivered.target} at (${delivered.fx}, ${delivered.fy}) of the plot`
        : "the touch sends no touchmove",
    );
  }
  return { point, landed: false, misses };
}

// Slides a finger horizontally across the chart's y-axis band (inside
// .recharts-wrapper, outside the plot) to verify off-plot touchmove keeps a
// held tooltip shut.
async function touchMargin(page, cdp, id) {
  const point = await page.evaluate(plotPoint, { id, fx: 0.5, fy: 0.5 });
  if (!point) return null;
  const x0 = point.svgLeft + 8;
  const x1 = Math.min(point.plotLeft - 8, point.svgLeft + 32);
  const y = point.plotTop + 0.5 * point.plotHeight;
  await page.evaluate(armTouch, id);
  await touchSlide(cdp, x0, x1, y);
  return page.evaluate(readTouch);
}

// Clicks the chart's plot at these fractions of its width and height. It aims
// from plotPoint's read, and clicks only where that read finds the chart on
// top. It then checks where the mousedown landed, and aims again when it
// missed the plot, up to three times in all. A miss that lands on a control,
// such as a picker's option, may have changed what the page shows, so it aims
// no more and names the control in `control`, for the caller to fail. With
// `before`, it calls that once, just before the first click whose aim holds,
// so a retry never replaces a watch started for delivered input. Returns the
// last point aimed at, whether a click landed on the plot, and each miss.
async function clickPlot(page, id, fx, fy, { before } = {}) {
  const misses = [];
  let point = null;
  let armed = false;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    point = await page.evaluate(plotPoint, { id, fx, fy });
    if (!point) return { point, landed: false, misses };
    if (point.hit !== "the chart") {
      misses.push(`the aim finds ${point.hit} on top`);
      continue;
    }
    await page.evaluate(armClick, id);
    if (!armed) {
      armed = true;
      await before?.();
    }
    await page.mouse.click(point.x, point.y);
    const delivered = await page.evaluate(() => window.__delivered);
    if (delivered?.onPlot) {
      if (misses.length > 0) {
        console.log(`${id}: aimed again after ${misses.join("; ")}`);
      }
      return { point, landed: true, misses };
    }
    if (delivered?.control) {
      misses.push(
        `the click lands on a control, ${delivered.control}, at (${delivered.fx}, ${delivered.fy}) of the plot`,
      );
      return { point, landed: false, misses, control: delivered.control };
    }
    misses.push(
      delivered
        ? `the click lands on ${delivered.target} at (${delivered.fx}, ${delivered.fy}) of the plot`
        : "the click sends no mousedown",
    );
  }
  return { point, landed: false, misses };
}

// Soft, so a tooltip that stays open fails the test without stopping it.
async function expectNoTooltipOpen(page, message) {
  await softExpect
    .poll(() => page.evaluate(openTooltips), { message, timeout: SHOW_MS })
    .toEqual([]);
}

// An open tooltip can run past its chart, so the test opens each listed
// chart's tooltip at every point, by keyboard and by click, and measures the
// page with it open. (A closed tooltip's hidden box can lie past its chart
// too, where the clip in Figure.css holds it in; the motion and turn tests
// below cover that.)
// Keyboard: Recharts 3 makes each chart's svg a keyboard stop. Focusing a
// chart whose tooltip the keyboard has never moved shows its first point.
// The test focuses the chart without scrolling to it, so the focus starts no
// smooth scroll that could move a plot the clicks then aim at.
// The arrow keys step from point to point: ArrowRight forward on a chart laid
// out left to right, and back on one laid out top to bottom, such as the
// state and breakdown bar charts. Enter shows or hides the tooltip at the
// point the keyboard last reached. So the test focuses the chart, checks that
// it has the focus, and presses Enter if no tooltip shows. Then it steps
// forward, or, when the keyboard last left this chart at its far end, back,
// until the tooltip stops moving, and the other way if that leaves points
// unseen. A press that hasn't moved the tooltip after STEP_MS gets until
// SHOW_MS while any expected point is unseen, so a slow frame can't end the
// walk early. The walk must show each chart's points, each label once.
// Pointer: it clicks three points spread across the plot with the mouse. It
// aims each click once the page and the plot hold still, and records where
// the click's mousedown lands. A click that lands off the plot says nothing
// about the tooltip, so the test aims again, up to three times, and fails
// only if none lands on the plot; a click that lands on the plot must show
// the tooltip.
// Recharts opens a tooltip on mousemove or touchmove, never on touchstart or
// touchend, so a tap opens one only through the mouse events a browser sends
// after it (mousemove, mousedown, mouseup, click), which a click sends too.
// On CI, Playwright's touchscreen taps opened no tooltip on the three charts
// they reached (a revenue line chart, the sweep and the tilt-cost bars),
// while the keyboard opened all three, so the test clicks.
// At each point the chart's own tooltip must show, the page must keep the
// screen's width, and the tooltip, text included, must stay inside the
// chart: between its sides, and between its top and its foot, so it covers
// nothing below the chart.
// Between the keyboard and the clicks the test blurs the chart, which hides
// the keyboard's tooltip. After the clicks it lists what it found, then clicks
// outside the chart and requires no tooltip to stay open anywhere. A chart
// whose tooltip never shows, by keyboard or by click, fails the test. The
// tooltip checks here are soft, so one run lists every chart that fails and
// still reaches every later state. A chart that can't take the focus, or a
// page with no free spot beside its charts to click, stops the test.
async function expectTooltipsFit(page, state, ids) {
  if (ids.length === 0) return;
  const { width } = page.viewportSize();
  // The click moves the pointer off the controls the walk clicked, so a scroll
  // can't bring a chart under it and open a tooltip by hover.
  await clickOutside(page);
  await expectNoTooltipOpen(page, `${state}: a tooltip is already open`);
  for (const id of ids) {
    const where = `${state} / ${id}`;
    const chart = page.locator(
      `#${id} .recharts-wrapper > svg.recharts-surface[role=application]`,
    );
    const problems = [];
    // `clicked` is where a click went: what lay there, and how far the page
    // had scrolled when the test read the point.
    const check = (read, how, clicked) => {
      if (!read.settled) {
        const moved =
          clicked && read.scrollY !== clicked.scrollY
            ? `, and the page then moved ${Math.round(read.scrollY - clicked.scrollY)}px`
            : "";
        const why = read.stale
          ? "the tooltip stays at the last click's point"
          : read.shown
            ? "the tooltip doesn't settle"
            : `no tooltip shows${clicked ? ` (the click lands on ${clicked.hit}${moved})` : ""}`;
        problems.push(`${how}: ${why}`);
        return;
      }
      const at = `${how} at "${read.label}"`;
      if (read.innerWidth !== width) {
        problems.push(`${at}: the page lays out ${read.innerWidth}px wide`);
      }
      if (read.scrollWidth > read.clientWidth) {
        problems.push(
          `${at}: the page is ${read.scrollWidth}px wide on a ${read.clientWidth}px screen`,
        );
      }
      const past = Math.max(-read.left, read.right - read.width);
      if (past > 0.5) {
        problems.push(
          `${at}: the tooltip runs ${Math.round(past)}px past the chart`,
        );
      }
      if (read.top < -0.5) {
        problems.push(
          `${at}: the tooltip runs ${Math.round(-read.top)}px above the chart`,
        );
      }
      const below = read.bottom - read.height;
      if (below > 0.5) {
        problems.push(
          `${at}: the tooltip hangs ${Math.round(below)}px below the chart`,
        );
      }
    };
    const awaitRead = (previous, minFrames, timeout) =>
      page.evaluate(awaitTooltip, { id, previous, minFrames, timeout });

    // The keyboard's walk: the labels of the points it shows.
    const seen = new Set();
    const total = POINTS[id] ?? MAX_POINTS;
    // Set when the keyboard's first tooltip shows but never settles. The walk
    // then can't run, and that one problem says why.
    let unsettled = false;
    const [forward, back] = TOP_TO_BOTTOM.has(id)
      ? ["ArrowLeft", "ArrowRight"]
      : ["ArrowRight", "ArrowLeft"];
    if (!keyboardEnds.has(page)) keyboardEnds.set(page, new Map());
    const ends = keyboardEnds.get(page);
    let keys = [forward, back];
    // A time limit, so a chart that never drew fails here instead of waiting
    // out the test.
    await chart.evaluate((svg) => svg.focus({ preventScroll: true }), null, {
      timeout: SHOW_MS,
    });
    await softExpect(chart, `${where}: the chart takes the focus`).toBeFocused({
      timeout: SHOW_MS,
    });
    // Focus shows the first point only on a chart the keyboard hasn't moved,
    // so the test waits the full time only there.
    let read = await awaitRead(null, 1, ends.has(id) ? STEP_MS : SHOW_MS);
    if (!read.shown) {
      // The keyboard has reached this chart before, so focus alone shows
      // nothing; Enter shows the tooltip where the keyboard left it. A
      // tooltip that focus showed late, and that Enter hid again, takes a
      // second Enter.
      await page.keyboard.press("Enter");
      read = await awaitRead(null, 1, SHOW_MS);
      if (!read.shown) {
        await page.keyboard.press("Enter");
        read = await awaitRead(null, 1, SHOW_MS);
      }
      if (ends.get(id) === forward) keys = [back, forward];
    } else if (!read.settled) {
      read = await awaitRead(null, 1, SHOW_MS);
    }
    if (read.shown && !read.settled) {
      unsettled = true;
      problems.push("keyboard: the tooltip shows but doesn't settle");
    }
    if (read.settled) {
      seen.add(read.label);
      check(read, "keyboard");
      for (const key of keys) {
        for (let step = 0; step <= MAX_POINTS; step += 1) {
          await page.keyboard.press(key);
          let next = await awaitRead(read.text, 1, STEP_MS);
          // A tooltip that has moved but hasn't yet read the same on two
          // frames in a row, as when the page stalls for a frame, and a press
          // that hasn't moved it while points are still unseen, get the time
          // a tooltip has to show.
          if (
            !next.settled &&
            ((next.shown && next.text !== read.text) || seen.size < total)
          ) {
            next = await awaitRead(read.text, 1, SHOW_MS);
          }
          if (!next.settled) {
            if (!next.shown) {
              problems.push(`${key} after "${read.label}": the tooltip closes`);
            }
            break;
          }
          read = next;
          seen.add(read.label);
          ends.set(id, key);
          check(read, key);
        }
        if (seen.size >= total) break;
      }
    }
    await chart.blur({ timeout: SHOW_MS });

    let clicked = 0;
    // The last tooltip a click showed. A tooltip stays open at the last
    // click's point until the pointer moves, and every chart puts each of the
    // three clicks on a different point, so each click after the first must
    // move the tooltip off that point. Otherwise a click that lands late could
    // pass on the tooltip the one before it left open, and the read would
    // measure the wrong point.
    let lastClick = null;
    for (const [index, [fx, fy]] of CLICKS.entries()) {
      const aimed = await clickPlot(page, id, fx, fy);
      if (!aimed.point) {
        problems.push(`click ${index + 1}: the chart has no plot to click`);
        break;
      }
      if (!aimed.landed) {
        problems.push(
          `click ${index + 1}: no click aimed at the plot lands on it (${aimed.misses.join("; ")})`,
        );
        // A click on a control may have changed the page, so the clicks stop.
        if (aimed.control) break;
        continue;
      }
      const point = aimed.point;
      // Recharts moves the tooltip on a frame after the pointer moves, so the
      // read waits for a few frames before it takes the tooltip as settled.
      // The first click follows the blur, which hid the keyboard's tooltip,
      // so whatever tooltip it reads is its own.
      const read = await awaitRead(lastClick, 4, SHOW_MS);
      if (read.settled) {
        clicked += 1;
        lastClick = read.text;
      }
      check(read, `click ${index + 1}`, point);
    }

    // The overflow found, listed before the checks below can stop the test,
    // so a tooltip that fails to close doesn't hide it.
    expect.soft(problems, `${where}: with its tooltip open`).toEqual([]);
    if (!unsettled) {
      softExpect(
        [...seen],
        `${where}: the keyboard shows ${total} different points`,
      ).toHaveLength(total);
    }
    await clickOutside(page);
    await expectNoTooltipOpen(
      page,
      `${where}: a tooltip stays open after a click outside the chart`,
    );
    if (!unsettled) {
      softExpect(
        seen.size,
        `${where}: the keyboard never shows the tooltip`,
      ).toBeGreaterThan(0);
    }
    softExpect(
      clicked,
      `${where}: no click on the plot shows the tooltip`,
    ).toBeGreaterThan(0);
  }
}

// The chart under this heading has drawn its plot. A chart that fails to draw
// would leave the page narrower, and the width check would still pass.
async function expectChartDrawn(page, title) {
  await expect
    .poll(
      () =>
        page.evaluate((title) => {
          const heading = [
            ...document.querySelectorAll("h3.analysis-chart-title"),
          ].find((node) => node.textContent.trim() === title);
          const plot = heading?.nextElementSibling?.querySelector(
            "svg.recharts-surface .recharts-cartesian-grid",
          );
          return plot ? plot.getBoundingClientRect().height : 0;
        }, title),
      { message: `${title}: no chart with a plot under the heading` },
    )
    .toBeGreaterThan(0);
}

// The AI-scenario section has drawn its stat grid with four tiles and its
// capital-scope table's three scenario rows, or, on a page without it, none
// of them. A section that fails to draw would leave the page narrower, and a
// grid the page no longer finds would leave the grid checks nothing to
// measure. Each tile and row holds text and is neither hidden nor
// transparent. The state's chart list holds the section's four charts.
async function expectAiScenarios(page, drawn) {
  await expect(page.locator(".ai-scenarios-stats")).toHaveCount(drawn ? 1 : 0);
  const tiles = page.locator(".ai-scenarios-stats > .ai-scenarios-stat");
  await expect(tiles).toHaveCount(drawn ? 4 : 0);
  const table = page.locator("table.ai-scenarios-scope-table");
  const rows = table.locator("tbody tr");
  await expect(rows).toHaveCount(drawn ? 3 : 0);
  if (!drawn) return;
  await expect(table).toBeVisible();
  const unseen = async (items, name) =>
    (
      await items.evaluateAll((nodes) =>
        nodes.map(
          (node) =>
            node.textContent.trim() !== "" &&
            node.checkVisibility({
              opacityProperty: true,
              visibilityProperty: true,
            }),
        ),
      )
    ).flatMap((shown, index) => (shown ? [] : [`${name} ${index + 1}`]));
  expect
    .soft(
      [...(await unseen(tiles, "tile")), ...(await unseen(rows, "row"))],
      "an AI-scenario tile or table row is empty, hidden or transparent",
    )
    .toEqual([]);
}

// Everything the test checks in one state: the AI section, then the page's
// width and its charts, then the listed charts with their tooltips open.
async function expectState(page, state, { ai, charts, tooltips = [] }) {
  await expectAiScenarios(page, ai);
  await expectFits(page, state, charts);
  await expectTooltipsFit(page, state, tooltips);
}

// Each group on the page: its place among GROUPS, whether it sits in the
// sweep, its role, its label and its options' labels.
async function readGroups(page) {
  const groups = await page.locator(GROUPS).evaluateAll((nodes) =>
    nodes.map((node, index) => ({
      index,
      sweep: node.closest("#shift-sweep") !== null,
      role: node.getAttribute("role"),
      label: node.getAttribute("aria-label"),
      options: [...node.querySelectorAll("[role=radio], [role=tab]")].map(
        (option) => option.textContent.trim(),
      ),
    })),
  );
  return groups.map((group) => ({
    ...group,
    text: groupText(group.role, group.label, group.options),
  }));
}

// The groups are the ones expected, each with the expected options in order.
function expectGroups(groups, expected) {
  expect(groups.map((group) => group.text)).toEqual(expected);
}

// Click through every combination of the groups' options, checking each
// combination's state with `check`, which also gets the options picked, each
// with its group's label. The groups are ones expectGroups has checked, and
// the test clicks each option by its label. After each check every option
// picked must still be selected: a click the check aimed at a chart could
// land on a control and change one, and the walk would then check a state
// other than the one it names.
async function visitEveryCombination(page, groups, state, check, picked = []) {
  if (groups.length === 0) {
    await check(state, picked);
    for (const { label, option, index, role } of picked) {
      await expect(
        page
          .locator(GROUPS)
          .nth(index)
          .getByRole(role, { name: option, exact: true }),
        `${state}: after the checks, ${label} still reads ${option}`,
      ).toHaveAttribute(
        role === "tab" ? "aria-selected" : "aria-checked",
        "true",
      );
    }
    return;
  }
  const [first, ...rest] = groups;
  const group = page.locator(GROUPS).nth(first.index);
  const [role, selected] =
    first.role === "tablist"
      ? ["tab", "aria-selected"]
      : ["radio", "aria-checked"];
  for (const text of first.options) {
    const option = group.getByRole(role, { name: text, exact: true });
    await option.click();
    await expect(option).toHaveAttribute(selected, "true");
    await visitEveryCombination(
      page,
      rest,
      `${state} / ${first.label}: ${text}`,
      check,
      [
        ...picked,
        { label: first.label, option: text, index: first.index, role },
      ],
    );
  }
}

// The charts whose tooltips the test opens in one combination of a measure's
// options: every chart under an "each" measure, and, under the revenue view,
// its fullShift charts once every shift picker reads 100%.
function comboTooltips(expected, picked) {
  if (expected.tooltips === "each") return expected.charts;
  const shifts = picked.filter(({ label }) => label === "Shift percentage");
  const full =
    shifts.length > 0 && shifts.every(({ option }) => option === "100%");
  return full ? (expected.fullShift ?? []) : [];
}

// Switch the income-shift page to the other country with the revenue view
// open and the decile chart at an 80% shift, then check the other country's
// view, every chart's tooltip included. The sweep keeps its measure and the
// decile chart its shift, so this reaches a state no direct load does.
async function switchCountry(page, other) {
  const revenue = measureOption(page, REVENUE);
  await expect(revenue).toHaveAttribute("aria-checked", "true");
  const shift = shiftPickers(page)
    .first()
    .getByRole("radio", { name: "80%", exact: true });
  await shift.click();
  await expect(shift).toHaveAttribute("aria-checked", "true");

  const { pathname } = new URL(page.url());
  const country = page
    .getByRole("radiogroup", { name: "Country", exact: true })
    .getByRole("radio", { name: other.country, exact: true });
  await country.click();
  // The other country's view has drawn: its radio is checked, the query names
  // it on the same path, and its decomposition headings have plots under
  // them.
  await expect(country).toHaveAttribute("aria-checked", "true");
  await expect
    .poll(() => {
      const url = new URL(page.url());
      return `${url.pathname}${url.search}`;
    })
    .toBe(`${pathname}${other.query}`);
  for (const title of other.headings) {
    await expectChartDrawn(page, title);
  }
  await expect(revenue).toHaveAttribute("aria-checked", "true");
  await expect(shift).toHaveAttribute("aria-checked", "true");

  const groups = await readGroups(page);
  expectGroups(
    groups.filter((group) => !group.sweep),
    other.outside,
  );
  expectGroups(
    groups.filter((group) => group.sweep),
    other.groups,
  );
  await expectState(
    page,
    `Country: ${other.country} / Measure: ${REVENUE} / Shift percentage: 80%`,
    { ai: other.aiScenarios, charts: other.charts, tooltips: other.charts },
  );
}

for (const version of VERSIONS) {
  test(`the ${version.name} ${version.page} page fits a 375px phone with every chart option`, async ({
    page,
  }) => {
    test.setTimeout(version.timeout * 1000);
    const upstreamFailures = [];
    await serveUkStudyPath(page, (upstream, response) => {
      if (![200, 304].includes(response.status())) {
        upstreamFailures.push(`${upstream.pathname}: ${response.status()}`);
      }
    });
    await page.goto(version.url);
    await page.addStyleTag({ content: SETTLED_TOOLTIPS });

    // The page has drawn the sweep's measure picker and the baseline table.
    // count() doesn't wait, so wait for the first measure first.
    const measures = page.locator(
      "#shift-sweep [role=radiogroup][aria-label='Measure'] [role=radio]",
    );
    await expect(measures.first()).toBeVisible();
    expect(
      (await measures.allTextContents()).map((text) => text.trim()),
    ).toEqual(Object.keys(version.measures));
    await expect(
      page.locator("table.baseline-distribution-table"),
    ).toBeVisible();
    // The page opens on its first measure, the Gini coefficient.
    const onLoad = {
      ai: version.aiScenarios,
      charts: [...version.charts, ...Object.values(version.measures)[0].charts],
    };
    await expectState(page, "On load", { ...onLoad, tooltips: onLoad.charts });

    // Open the benchmark tables, which only the US policy-analysis page has.
    const benchmarks = page.locator("details.income-benchmark-disclosure");
    await expect(benchmarks).toHaveCount(version.benchmarks ? 1 : 0);
    if (version.benchmarks) {
      await benchmarks.locator("summary").click();
      await expect(benchmarks).toHaveAttribute("open", "");
      await expect(page.locator("table.income-benchmark-table")).toBeVisible();
      await expectState(page, "Benchmarks open", onLoad);
    }

    // The groups outside the sweep, once, all but the country toggle. With
    // none, the page is still in its on-load state, already checked.
    const outside = (await readGroups(page)).filter((group) => !group.sweep);
    expectGroups(outside, version.outside);
    const walked = outside.filter((group) => group.text !== COUNTRY);
    if (walked.length > 0) {
      await visitEveryCombination(page, walked, "Outside the sweep", (state) =>
        expectState(page, state, {
          ...onLoad,
          tooltips: version.pickerCharts,
        }),
      );
    }

    const jurisdiction = page.locator("#jurisdiction-select");
    for (const [label, expected] of Object.entries(version.measures)) {
      const measure = measureOption(page, label);
      await measure.click();
      await expect(measure).toHaveAttribute("aria-checked", "true");
      for (const title of expected.headings ?? []) {
        await expectChartDrawn(page, title);
      }
      const at = {
        ai: version.aiScenarios,
        charts: [...version.charts, ...expected.charts],
      };

      const groups = await readGroups(page);
      expectGroups(
        groups.filter((group) => !group.sweep),
        version.outside,
      );
      const sweep = groups.filter((group) => group.sweep);
      expectGroups(sweep, expected.groups);

      // The measure as it opens, before the test picks any of its options.
      // The revenue view opens with every shift picker at 10%.
      if (expected.groups.includes(SHIFT)) {
        await expectShiftsOpenAtTen(page);
      }
      await expectState(page, `Measure: ${label}`, {
        ...at,
        tooltips: expected.tooltips === "open" ? expected.charts : [],
      });
      await visitEveryCombination(
        page,
        sweep,
        `Measure: ${label}`,
        (state, picked) =>
          expectState(page, state, {
            ...at,
            tooltips: comboTooltips(expected, picked),
          }),
      );

      await expect(jurisdiction).toHaveCount(expected.jurisdictions ? 1 : 0);
      if (!expected.jurisdictions) continue;
      const values = await jurisdiction
        .locator("option")
        .evaluateAll((nodes) => nodes.map((node) => node.value));
      expect(values).toEqual(expected.jurisdictions);
      for (const value of values) {
        await jurisdiction.selectOption(value);
        // Wait for the chosen jurisdiction's chart headings, each with a drawn
        // plot under it, so the check runs after the switch.
        for (const title of jurisdictionHeadings(value)) {
          await expectChartDrawn(page, title);
        }
        await expectState(page, `Measure: ${label} / Jurisdiction: ${value}`, {
          ...at,
          charts: [...version.charts, ...usRevenueCharts(value)],
          tooltips: TOOLTIP_JURISDICTIONS.includes(value)
            ? decompositionCharts(value)
            : [],
        });
      }
      await jurisdiction.selectOption(values[0]);
      for (const title of jurisdictionHeadings(values[0])) {
        await expectChartDrawn(page, title);
      }
    }

    expect(upstreamFailures).toEqual([]);
  });
}

// The revenue view as it opens, with its tooltips, and on the income-shift
// pages the switch to the other country, in a test of their own so a failure
// earlier on the page can't keep them from running.
for (const version of VERSIONS) {
  test(`the ${version.name} ${version.page} page fits a 375px phone with the revenue view as it opens${version.other ? ", and after a switch to the other country" : ""}`, async ({
    page,
  }) => {
    test.setTimeout(180 * 1000);
    const upstreamFailures = [];
    await serveUkStudyPath(page, (upstream, response) => {
      if (![200, 304].includes(response.status())) {
        upstreamFailures.push(`${upstream.pathname}: ${response.status()}`);
      }
    });
    await page.goto(version.url);
    await page.addStyleTag({ content: SETTLED_TOOLTIPS });
    const revenue = measureOption(page, REVENUE);
    await revenue.click();
    await expect(revenue).toHaveAttribute("aria-checked", "true");
    const expected = version.measures[REVENUE];
    for (const title of expected.headings) {
      await expectChartDrawn(page, title);
    }
    // The revenue view as it opens, with every shift picker at 10%.
    await expectShiftsOpenAtTen(page);
    await expectState(page, `Measure: ${REVENUE}`, {
      ai: version.aiScenarios,
      charts: [...version.charts, ...expected.charts],
      tooltips: expected.charts,
    });
    if (version.other) await switchCountry(page, version.other);
    expect(upstreamFailures).toEqual([]);
  });
}

// With reduced motion Recharts moves a tooltip to its next place at once. A
// tooltip that reopens wider than it closed is placed by the size Recharts
// measured while it was hidden, then measured again and moved. In Chromium's
// phone emulation that once left the page laid out wider than the screen, and
// the page stayed that wide. The
// sequence: focus the sweep's chart, step to its last point, leave the chart,
// pick the other income concept, then focus the chart and press Enter. These
// tests leave Recharts' transitions as the page sets them.
test.describe("with reduced motion", () => {
  for (const version of VERSIONS) {
    test(`the ${version.name} ${version.page} page keeps a 375px phone's width as the sweep's tooltip reopens`, async ({
      page,
    }) => {
      test.setTimeout(60 * 1000);
      await serveUkStudyPath(page);
      // contextOptions would replace the phone's, so the test sets the
      // preference on the page.
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.goto(version.url);
      expect(
        await page.evaluate(
          () => matchMedia("(prefers-reduced-motion: reduce)").matches,
        ),
        "the page asks for reduced motion",
      ).toBe(true);
      const { width } = page.viewportSize();
      const id = "chart-shift-sweep";
      const chart = page.locator(
        `#${id} .recharts-wrapper > svg.recharts-surface[role=application]`,
      );
      await expect(chart).toBeVisible();
      const awaitRead = (previous) =>
        page.evaluate(awaitTooltip, {
          id,
          previous,
          minFrames: 1,
          timeout: SHOW_MS,
        });

      await chart.focus();
      await expect(chart).toBeFocused();
      let read = await awaitRead(null);
      expect(read.settled, "focus shows the sweep's tooltip").toBe(true);
      for (
        let step = 0;
        step < POINTS[id] && read.label !== "100% shift";
        step += 1
      ) {
        await page.keyboard.press("ArrowRight");
        read = await awaitRead(read.text);
        expect(read.settled, "ArrowRight moves the sweep's tooltip").toBe(true);
      }
      expect(read.label).toBe("100% shift");
      await chart.blur();
      await clickOutside(page);

      const market = page
        .locator("#shift-sweep")
        .getByRole("radiogroup", { name: "Income concept", exact: true })
        .getByRole("radio", { name: "Market income", exact: true });
      await market.click();
      await expect(market).toHaveAttribute("aria-checked", "true");
      // Off the radio, so the scroll focus() starts can't bring a chart under
      // the pointer and open a tooltip by hover.
      await clickOutside(page);

      await chart.focus();
      await page.keyboard.press("Enter");
      read = await awaitRead(null);
      expect(read.settled, "Enter shows the sweep's tooltip again").toBe(true);
      softExpect(
        read.label,
        "Enter reopens the tooltip at the last point",
      ).toBe("100% shift");
      // The page as it settles, a few frames after the tooltip reopened.
      const settled = await page.evaluate(async () => {
        for (let frame = 0; frame < 10; frame += 1) {
          await new Promise((resolve) => requestAnimationFrame(resolve));
        }
        const root = document.documentElement;
        return {
          innerWidth: window.innerWidth,
          scrollWidth: root.scrollWidth,
          clientWidth: root.clientWidth,
        };
      });
      for (const [when, at] of [
        ["as the tooltip reopens", read],
        ["once the page settles", settled],
      ]) {
        softExpect(
          at.innerWidth,
          `${when}: the page lays out ${at.innerWidth}px wide`,
        ).toBe(width);
        softExpect(
          at.scrollWidth,
          `${when}: the page is ${at.scrollWidth}px wide on a ${at.clientWidth}px screen`,
        ).toBeLessThanOrEqual(at.clientWidth);
      }
    });
  }
});

// Runs in the page. Reads the page on every frame for `ms` ms, from now, and
// keeps the widest layout and the most it scrolls sideways in
// window.__widest, which settles once the time is up. With `afterResize` it
// starts reading, and timing, at the first frame after the window resizes,
// so it sees the frames before the charts redraw at the new width.
// With `tips` it also measures each showing tooltip's box and text against
// its chart's svg and against the chart's container, whose clip (Figure.css)
// cuts off what runs past it. A chart has redrawn at a new width once its
// svg's width attribute, which Recharts' store sets, matches its container's
// width. Before that, ResponsiveContainer has yet to measure the new width,
// or the store has yet to take it, and a tooltip left open still shows where
// the old width put it, cut off by the clip; nothing the page draws can hide
// it then. The frames where the clip cuts off a tooltip on a chart yet to
// redraw go in `clippedBeforeRedraw`, and the farthest such a tooltip runs
// past in `pastBeforeRedraw`, for a test to report. On the frames after its
// chart has redrawn, `tipPast` keeps the farthest any showing tooltip runs
// past either box. With `chart`, the id of the chart under test, it counts
// the frames that chart has yet to redraw in `outOfStep`, keeps in
// `lastOutOfStep` whether the last frame read was one, so a test can check
// the reads it kept, and counts in `shownAfterRedraw` the frames that chart
// shows a tooltip once it has redrawn.
function watchWidth(arg) {
  const {
    ms,
    afterResize = false,
    tips = false,
    chart: chartId = null,
  } = typeof arg === "number" ? { ms: arg } : arg;
  const root = document.documentElement;
  const widest = {
    innerWidth: 0,
    overflow: -Infinity,
    frames: 0,
    tipPast: 0,
    clippedBeforeRedraw: 0,
    pastBeforeRedraw: 0,
    outOfStep: 0,
    lastOutOfStep: false,
    shownAfterRedraw: 0,
    // What the kit's Tooltip says of the chart under test (its g's
    // data-tooltip-hold: "held", "shown" or "none"), on the first and last
    // frames read, and on how many frames it held the tooltip.
    holdAtStart: null,
    lastHold: null,
    held: 0,
    // The first frame, once the chart has redrawn, that shows its tooltip.
    firstShown: null,
    // The frame, once its chart has redrawn, that shows a tooltip furthest
    // past its chart, with that tooltip's place and transition.
    worst: null,
  };
  let start = performance.now();
  const since = () => Math.round(performance.now() - start);
  // ResponsiveContainer's div, which holds nothing but the chart.
  const containerOf = (svg) =>
    svg?.closest(".recharts-responsive-container") ?? null;
  // Whether a chart has yet to redraw at its container's width.
  // ResponsiveContainer rounds the width it measures.
  const drawsOutOfStep = (svg) => {
    const container = containerOf(svg);
    return (
      !svg ||
      !container ||
      Math.abs(
        Number(svg.getAttribute("width")) -
          container.getBoundingClientRect().width,
      ) > 1
    );
  };
  const readTips = () => {
    let clipped = false;
    for (const tip of document.querySelectorAll(".recharts-tooltip-wrapper")) {
      if (
        getComputedStyle(tip).visibility !== "visible" ||
        tip.textContent.trim() === ""
      ) {
        continue;
      }
      const svg = tip.parentElement?.querySelector(
        ":scope > svg.recharts-surface",
      );
      if (!svg) continue;
      const range = document.createRange();
      range.selectNodeContents(tip);
      let past = 0;
      for (const outer of [svg, containerOf(svg)].filter(Boolean)) {
        const edge = outer.getBoundingClientRect();
        for (const box of [
          tip.getBoundingClientRect(),
          range.getBoundingClientRect(),
        ]) {
          past = Math.max(
            past,
            edge.left - box.left,
            box.right - edge.right,
            edge.top - box.top,
            box.bottom - edge.bottom,
          );
        }
      }
      if (drawsOutOfStep(svg)) {
        widest.pastBeforeRedraw = Math.max(widest.pastBeforeRedraw, past);
        if (past > 0.5) clipped = true;
        continue;
      }
      widest.tipPast = Math.max(widest.tipPast, past);
      if (past > 0.5 && past > (widest.worst?.past ?? 0)) {
        widest.worst = {
          past: Math.round(past),
          frame: widest.frames,
          ms: since(),
          chart: tip.closest("[id^='chart-']")?.id ?? "a chart with no id",
          transform: tip.style.transform,
          transition: tip.style.transition || "none",
          text: tip.textContent.trim().slice(0, 40),
        };
      }
      if (chartId != null && document.getElementById(chartId)?.contains(tip)) {
        widest.shownAfterRedraw += 1;
        widest.firstShown ??= { frame: widest.frames, ms: since() };
      }
    }
    if (clipped) widest.clippedBeforeRedraw += 1;
  };
  const read = () => {
    widest.frames += 1;
    widest.innerWidth = Math.max(widest.innerWidth, window.innerWidth);
    widest.overflow = Math.max(
      widest.overflow,
      root.scrollWidth - root.clientWidth,
    );
    if (chartId != null) {
      widest.lastOutOfStep = drawsOutOfStep(
        document.querySelector(
          `#${chartId} .recharts-wrapper > svg.recharts-surface`,
        ),
      );
      if (widest.lastOutOfStep) widest.outOfStep += 1;
      const hold =
        document
          .querySelector(`#${chartId} g[data-tooltip-hold]`)
          ?.getAttribute("data-tooltip-hold") ?? "missing";
      widest.holdAtStart ??= hold;
      widest.lastHold = hold;
      if (hold === "held") widest.held += 1;
    }
    if (tips) readTips();
  };
  window.__widest = new Promise((resolve) => {
    const run = () => {
      start = performance.now();
      read();
      const frame = () => {
        read();
        if (performance.now() - start > ms) resolve(widest);
        else requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    };
    if (afterResize) window.addEventListener("resize", run, { once: true });
    else run();
  });
}

// With motion on, a tooltip that a click closed slides back from where it
// closed when the next click reopens it, over Recharts' 400ms transition,
// and the box can run past the chart's right edge as it starts. For each
// chart on load, and each revenue chart once that view opens, the test clicks
// near the plot's bottom right, clicks beside the charts to close the
// tooltip, clicks the same spot again and then near the plot's top left, and
// reads the page on every frame for 700ms after each click. These tests keep
// the slide.
test.describe("with motion on", () => {
  for (const version of VERSIONS) {
    test(`the ${version.name} ${version.page} page keeps a 375px phone's width as each chart's tooltip closes and reopens`, async ({
      page,
    }) => {
      test.setTimeout(120 * 1000);
      await serveUkStudyPath(page);
      await page.emulateMedia({ reducedMotion: "no-preference" });
      await page.goto(version.url);
      expect(
        await page.evaluate(
          () => matchMedia("(prefers-reduced-motion: reduce)").matches,
        ),
        "the page asks for motion",
      ).toBe(false);
      const { width } = page.viewportSize();
      await expect(measureOption(page, "Gini coefficient")).toBeVisible();
      const reopen = async (state, ids) => {
        for (const id of ids) {
          const where = `${state} / ${id}`;
          const steps = [
            ["click", [0.9, 0.85]],
            ["close", null],
            ["reopen", [0.9, 0.85]],
            ["move", [0.1, 0.15]],
          ];
          for (const [step, at] of steps) {
            const point = at
              ? await page.evaluate(plotPoint, { id, fx: at[0], fy: at[1] })
              : await page.evaluate(outsidePoint);
            expect(point, `${where}: a spot to ${step}`).not.toBe(null);
            if (at) {
              softExpect(
                point.hit,
                `${where}, ${step}: the click lands on the chart`,
              ).toBe("the chart");
            }
            await page.evaluate(watchWidth, 700);
            await page.mouse.click(point.x, point.y);
            const widest = await page.evaluate(() => window.__widest);
            if (at) {
              softExpect(
                await page.evaluate(openTooltips),
                `${where}, ${step}: the chart's tooltip shows`,
              ).toContain(id);
            }
            softExpect(
              widest.innerWidth,
              `${where}, ${step}: the page lays out ${widest.innerWidth}px wide`,
            ).toBe(width);
            softExpect(
              widest.overflow,
              `${where}, ${step}: the page scrolls ${widest.overflow}px sideways`,
            ).toBeLessThanOrEqual(0);
            if (step === "close") {
              await expectNoTooltipOpen(
                page,
                `${where}: a tooltip stays open after a click outside the chart`,
              );
            }
          }
        }
      };
      const first = Object.values(version.measures)[0];
      // The charts have drawn before the first click.
      await expectFits(page, "On load", [...version.charts, ...first.charts]);
      await reopen("On load", [...version.charts, ...first.charts]);
      const revenue = measureOption(page, REVENUE);
      await revenue.click();
      await expect(revenue).toHaveAttribute("aria-checked", "true");
      for (const title of version.measures[REVENUE].headings) {
        await expectChartDrawn(page, title);
      }
      await expectFits(page, `Measure: ${REVENUE}`, [
        ...version.charts,
        ...version.measures[REVENUE].charts,
      ]);
      await reopen(`Measure: ${REVENUE}`, version.measures[REVENUE].charts);
    });
  }
});

// Runs in the page. Waits up to 2s for the chart to draw at its container's
// width and hold it for two frames, as it does once ResponsiveContainer has
// measured the container after a turn. Returns whether it did.
async function awaitRedraw(id) {
  const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const start = performance.now();
  let held = 0;
  while (performance.now() - start < 2000) {
    const container = document.getElementById(id);
    // ResponsiveContainer holds the chart in a div of its own, and rounds
    // the width it measures.
    const chart = container?.querySelector(".recharts-wrapper");
    held =
      chart &&
      Math.abs(
        chart.getBoundingClientRect().width -
          container.getBoundingClientRect().width,
      ) <= 1
        ? held + 1
        : 0;
    if (held >= 2) return true;
    await frame();
  }
  return false;
}

// Runs in the page. Each chart whose tooltip shows with any of its box or
// text outside the chart's svg or the chart's container, and by how far.
function tooltipsOutside() {
  return [...document.querySelectorAll(".recharts-tooltip-wrapper")]
    .filter(
      (tip) =>
        getComputedStyle(tip).visibility === "visible" &&
        tip.textContent.trim() !== "",
    )
    .flatMap((tip) => {
      const container = tip.closest(".recharts-responsive-container");
      const svg = tip.parentElement?.querySelector(
        ":scope > svg.recharts-surface",
      );
      const range = document.createRange();
      range.selectNodeContents(tip);
      const boxes = [
        tip.getBoundingClientRect(),
        range.getBoundingClientRect(),
      ];
      let past = 0;
      for (const outer of [svg, container].filter(Boolean)) {
        const edge = outer.getBoundingClientRect();
        for (const box of boxes) {
          past = Math.max(
            past,
            edge.left - box.left,
            box.right - edge.right,
            edge.top - box.top,
            box.bottom - edge.bottom,
          );
        }
      }
      return past > 0.5
        ? [`${container?.id || "a chart with no id"}: ${Math.round(past)}px`]
        : [];
    });
}

// A phone that turns from landscape to portrait with its tooltips closed.
// Recharts leaves a closed tooltip's hidden box where it last stood, which on
// the wider screen can lie past the narrower one's edge, and a hidden box
// still counts toward the page's width; in a 375px Chromium page, with the
// clip off, one such box ended 250px past the page's edge. And until
// ResponsiveContainer redraws a chart at the new width, the chart keeps its
// landscape width: in the same page, at the first frame after the turn, the
// charts ran up to 348px past the screen. The test clicks each chart the page
// draws on load near its plot's right edge on an 812px-wide screen, closes
// the tooltip, turns the screen to 375px and reads the page on every frame
// for 700ms from the first frame after the turn. It then requires a hidden
// box to lie past its chart, so a pass shows the clip holding the page.
test.describe("after a turn to portrait", () => {
  test.use(phone(HEIGHT, WIDTH));
  const version = VERSIONS.find(
    ({ name, page }) => name === "US" && page === "income-shift",
  );
  test(`the ${version.name} ${version.page} page keeps a 375px phone's width after the phone turns with its tooltips closed`, async ({
    page,
  }) => {
    test.setTimeout(60 * 1000);
    await serveUkStudyPath(page);
    await page.goto(version.url);
    await page.addStyleTag({ content: SETTLED_TOOLTIPS });
    const charts = [
      ...version.charts,
      ...Object.values(version.measures)[0].charts,
    ];
    await expectFits(page, "On load, in landscape", charts);
    for (const id of charts) {
      const point = await page.evaluate(plotPoint, { id, fx: 0.9, fy: 0.85 });
      expect(point, `${id}: a plot to click`).not.toBe(null);
      softExpect(point.hit, `${id}: the click lands on the chart`).toBe(
        "the chart",
      );
      await page.mouse.click(point.x, point.y);
      await softExpect
        .poll(() => page.evaluate(openTooltips), {
          message: `${id}: the click shows the chart's tooltip`,
          timeout: SHOW_MS,
        })
        .toContain(id);
      await clickOutside(page);
      await expectNoTooltipOpen(
        page,
        `${id}: a tooltip stays open after a click outside the chart`,
      );
    }
    await page.evaluate(watchWidth, { ms: 700, afterResize: true });
    await page.setViewportSize({ width: WIDTH, height: HEIGHT });
    const widest = await page.evaluate(() => window.__widest);
    softExpect(
      widest.innerWidth,
      `after the turn the page lays out ${widest.innerWidth}px wide`,
    ).toBe(WIDTH);
    softExpect(
      widest.overflow,
      `after the turn the page scrolls ${widest.overflow}px sideways`,
    ).toBeLessThanOrEqual(0);
    await expectFits(page, "After the turn", charts);
    // A clip changes what the page paints and scrolls, not where a box lies,
    // so this reads the hidden boxes the clip holds in.
    const past = await page.evaluate(
      (ids) =>
        ids.filter((id) => {
          const chart = document.querySelector(`#${id} .recharts-wrapper`);
          const tip = chart?.querySelector(".recharts-tooltip-wrapper");
          return (
            tip &&
            tip.getBoundingClientRect().right >
              chart.getBoundingClientRect().right + 0.5
          );
        }),
      charts,
    );
    softExpect(
      past.length,
      "after the turn no chart's hidden tooltip lies past the chart, so this test shows nothing about the clip",
    ).toBeGreaterThan(0);
  });

  // A phone that turns with a tooltip open. Recharts keeps the place it gave
  // the tooltip on the wide chart, past the narrower chart's edge, where the
  // clip would cut off all of its text while the tooltip stayed open; in a
  // 375px page a tooltip opened at the Gini sweep's right end lay wholly past
  // the 309px chart, from 44px to 273px beyond its edge. The kit's Tooltip
  // hides it instead, once Recharts redraws the chart at its new width,
  // until the reader moves it. On an 812px-wide screen, each test below
  // opens a chart's tooltip near the plot's right edge, by a touch slide or
  // by the keyboard walking to the chart's last point, and requires it to
  // show, then turns the screen to 375px (see expectTurnHides). The reader's
  // next on-plot touch slide, or the arrow key back, must then show the
  // tooltip inside the chart, with no frame between that shows any tooltip
  // past its chart (see expectShows).
  const charts = [
    ...version.charts,
    ...Object.values(version.measures)[0].charts,
  ];

  // A test per chart for touch, each in a page of its own and with motion on,
  // driving the page by touch alone (via touchPlot, which slides past
  // Chromium's tap slop so headless Chromium doesn't synthesise a trailing
  // mouseout/mouseleave toward its unmoved cursor at (0, 0), which otherwise
  // races Recharts' rAF and either clears the hold early or closes the
  // tooltip). After the turn to portrait, the test checks that the tooltip is
  // held shut, that an off-plot touchmove on the y-axis band keeps it held,
  // and that an on-plot touch shows it again inside its chart with Recharts'
  // transition off (no frame past the chart, hold "shown"). It then turns
  // back to 812px and to 375px again with no input between, checks that the
  // tooltip is held again, and touches the exact same plot point, where
  // Recharts computes the coordinate it already held and the kit's Tooltip
  // must show it again without a slide.
  for (const id of charts) {
    test(`the ${version.name} ${version.page} page, with motion on, hides the ${id} tooltip touch left open across a turn until the next on-plot touch`, async ({
      page,
    }) => {
      test.setTimeout(90 * 1000);
      await serveUkStudyPath(page);
      await page.goto(version.url);
      expect(
        await page.evaluate(
          () => matchMedia("(prefers-reduced-motion: reduce)").matches,
        ),
        "the page asks for motion",
      ).toBe(false);
      await expectFits(page, "On load, in landscape", charts);
      expect(
        await page.evaluate(awaitRedraw, id),
        `${id}: the chart draws in landscape`,
      ).toBe(true);
      const cdp = await page.context().newCDPSession(page);
      const opened = await touchPlot(page, cdp, id, 0.9, 0.85);
      expect(
        opened.control,
        `${id}: the touch lands on a control (${opened.misses.join("; ")})`,
      ).toBeUndefined();
      expect(
        opened.landed,
        `${id}: the touch lands on the plot (${opened.misses.join("; ")})`,
      ).toBe(true);
      const before = await page.evaluate(awaitTooltip, {
        id,
        previous: null,
        minFrames: 2,
        timeout: SHOW_MS,
      });
      expect(
        before.settled,
        `${id}: the touch shows the tooltip before the turn`,
      ).toBe(true);
      await expectTurnHides(page, id, "touch");
      softExpect(
        await page.evaluate(holdOf, id),
        `${id}: after the turn the kit's Tooltip holds the touched tooltip shut`,
      ).toBe("held");
      const marginTouch = await touchMargin(page, cdp, id);
      softExpect(
        marginTouch?.onChart,
        `${id}: the off-plot touch reaches the chart's wrapper`,
      ).toBe(true);
      softExpect(
        marginTouch?.onPlot,
        `${id}: the off-plot touch stays outside the plot`,
      ).toBe(false);
      await page.evaluate(async () => {
        for (let i = 0; i < 4; i += 1) {
          await new Promise((resolve) => requestAnimationFrame(resolve));
        }
      });
      softExpect(
        await page.evaluate(holdOf, id),
        `${id}: an off-plot touchmove on the y-axis band keeps the tooltip held`,
      ).toBe("held");
      softExpect(
        await page.evaluate(openTooltips),
        `${id}: an off-plot touchmove shows no tooltip`,
      ).not.toContain(id);
      const slide = (when) => async (arm) => {
        const moved = await touchPlot(page, cdp, id, 0.9, 0.85, {
          before: arm,
        });
        softExpect(
          moved.landed,
          `${id}: the touch ${when} lands on the plot (${moved.misses.join("; ")})`,
        ).toBe(true);
      };
      await expectShows(
        page,
        id,
        "the touch after the turn",
        slide("after the turn"),
      );
      softExpect(
        await page.evaluate(holdOf, id),
        `${id}: after revealing on touch, the hold reads shown`,
      ).toBe("shown");
      for (const [width, height] of [
        [HEIGHT, WIDTH],
        [WIDTH, HEIGHT],
      ]) {
        await page.setViewportSize({ width, height });
        expect(
          await page.evaluate(awaitRedraw, id),
          `${id}: the chart redraws ${width}px wide`,
        ).toBe(true);
      }
      softExpect(
        await page.evaluate(openTooltips),
        `${id}: the tooltips that show once the screen has turned back and forth with no input`,
      ).not.toContain(id);
      softExpect(
        await page.evaluate(holdOf, id),
        `${id}: once the screen has turned back and forth after the touch, the hold reads held`,
      ).toBe("held");
      const again =
        "on the same point once the screen has turned back and forth";
      await expectShows(page, id, `the touch ${again}`, slide(again));
      softExpect(
        await page.evaluate(holdOf, id),
        `${id}: after revealing on the same point after a round trip, the hold reads shown`,
      ).toBe("shown");
    });
  }

  // The keyboard's tests, each in one page for all five charts: one with the
  // tooltips' slide off and one with motion on. A key moves the tooltip with
  // no mouse involved, so the turn leaves it open and the kit's Tooltip must
  // hold it shut, which the test checks. The chart must keep the keyboard's
  // focus through the turn. With motion on, Recharts would otherwise slide
  // the newly filled box from where the held label-only box stood; the kit's
  // Tooltip turns the transition off until the tooltip next moves, so the key
  // after the turn must show it with no frame past its chart (see
  // expectShows). Last, the test blurs the chart and clicks beside it, and no
  // tooltip may stay open.
  for (const motion of [false, true]) {
    test(
      motion
        ? `the ${version.name} ${version.page} page, with motion on, shows a tooltip the keyboard left open across a turn without sliding it in from past its chart`
        : `the ${version.name} ${version.page} page hides a tooltip left open by the keyboard as the phone turns, until the reader moves it`,
      async ({ page }) => {
        test.setTimeout(120 * 1000);
        await serveUkStudyPath(page);
        await page.goto(version.url);
        if (motion) {
          expect(
            await page.evaluate(
              () => matchMedia("(prefers-reduced-motion: reduce)").matches,
            ),
            "the page asks for motion",
          ).toBe(false);
        } else {
          await page.addStyleTag({ content: SETTLED_TOOLTIPS });
        }
        await expectFits(page, "On load, in landscape", charts);
        for (const id of charts) {
          await page.setViewportSize({ width: HEIGHT, height: WIDTH });
          expect(
            await page.evaluate(awaitRedraw, id),
            `${id}: the chart redraws in landscape`,
          ).toBe(true);
          const svg = page.locator(
            `#${id} .recharts-wrapper > svg.recharts-surface[role=application]`,
          );
          const [forward, back] = TOP_TO_BOTTOM.has(id)
            ? ["ArrowLeft", "ArrowRight"]
            : ["ArrowRight", "ArrowLeft"];
          await svg.evaluate((el) => el.focus({ preventScroll: true }));
          for (let step = 1; step < POINTS[id]; step += 1) {
            await page.keyboard.press(forward);
          }
          const before = await page.evaluate(awaitTooltip, {
            id,
            previous: null,
            minFrames: 2,
            timeout: SHOW_MS,
          });
          expect(
            before.settled,
            `${id}: the keyboard shows the tooltip before the turn`,
          ).toBe(true);
          await svg.evaluate((el) => {
            window.__focusedChart = el;
          });
          await expectTurnHides(page, id, "keyboard");
          softExpect(
            await page.evaluate(holdOf, id),
            `${id}: after the turn the kit's Tooltip holds the keyboard's tooltip shut, rather than finding it closed`,
          ).toBe("held");
          softExpect(
            await page.evaluate(
              () => document.activeElement === window.__focusedChart,
            ),
            `${id}: the chart keeps the focus through the turn`,
          ).toBe(true);
          await expectShows(
            page,
            id,
            `the ${back} key after the turn`,
            async (arm) => {
              await arm();
              await page.keyboard.press(back);
            },
          );
          softExpect(
            await page.evaluate(holdOf, id),
            `${id}: after revealing on ${back}, the hold reads shown`,
          ).toBe("shown");
          await svg.blur();
          await clickOutside(page);
          await expectNoTooltipOpen(
            page,
            `${id}: a tooltip stays open after a click outside the chart`,
          );
        }
      },
    );
  }
});

// Turns the screen from 812px landscape to 375px portrait with the tooltip
// under test open, and reads the page on every frame for 700ms from the
// first frame after the turn (see watchWidth). The page must keep the
// screen's width on every frame. The chart must redraw at its new width by
// the last frame, and within 10. Once it has, it must show no tooltip, and
// no tooltip may show past its chart's svg or container. On the frames
// before, the clip cuts off a tooltip left open, and the test only reports
// them. Once the 700ms are up, no tooltip may show past its svg or its
// container.
async function expectTurnHides(page, id, input) {
  await page.evaluate(watchWidth, {
    ms: 700,
    afterResize: true,
    tips: true,
    chart: id,
  });
  await page.setViewportSize({ width: WIDTH, height: HEIGHT });
  const widest = await page.evaluate(() => window.__widest);
  softExpect(
    widest.innerWidth,
    `${id}: after the turn the page lays out ${widest.innerWidth}px wide`,
  ).toBe(WIDTH);
  softExpect(
    widest.overflow,
    `${id}: after the turn the page scrolls ${widest.overflow}px sideways`,
  ).toBeLessThanOrEqual(0);
  softExpect(
    widest.lastOutOfStep,
    `${id}: 700ms after the turn the chart has yet to redraw at its container's width (${widest.outOfStep} of ${widest.frames} frames)`,
  ).toBe(false);
  softExpect(
    widest.outOfStep,
    `${id}: after the turn the chart takes ${widest.outOfStep} of ${widest.frames} frames to redraw at its container's width`,
  ).toBeLessThanOrEqual(10);
  softExpect(
    widest.shownAfterRedraw,
    `${id}: after the ${input} and the turn, the chart shows its tooltip on ${widest.shownAfterRedraw} of the ${widest.frames} frames once it has redrawn`,
  ).toBe(0);
  softExpect(
    widest.tipPast,
    `${id}: after the ${input} and the turn, a tooltip shows ${Math.round(widest.tipPast)}px past its chart once the chart has redrawn (${framesSeen(widest)})`,
  ).toBeLessThanOrEqual(0.5);
  console.log(`${id}: after the ${input} and the turn, ${framesSeen(widest)}`);
  if (widest.clippedBeforeRedraw > 0) {
    console.log(
      `${id}: before the chart redrew, the clip cut off a tooltip on ${widest.clippedBeforeRedraw} of ${widest.frames} frames, by up to ${Math.round(widest.pastBeforeRedraw)}px`,
    );
  }
  softExpect(
    await page.evaluate(tooltipsOutside),
    `${id}: 700ms after the turn, the tooltips showing past their charts`,
  ).toEqual([]);
}

// Moves the tooltip under test with `move`, which calls the `arm` it's given
// just before its input, to read the page on every frame for 700ms from
// then (see watchWidth). The tooltip must then settle inside its chart, and
// on no frame read may any tooltip show past its chart's svg or container,
// as a tooltip shown for a frame at its old place would.
async function expectShows(page, id, what, move) {
  await page.evaluate(() => {
    window.__widest = null;
  });
  await move(() =>
    page.evaluate(watchWidth, { ms: 700, tips: true, chart: id }),
  );
  const after = await page.evaluate(awaitTooltip, {
    id,
    previous: null,
    minFrames: 4,
    timeout: SHOW_MS,
  });
  softExpect(after.settled, `${id}: ${what} shows the tooltip`).toBe(true);
  if (after.settled) {
    const past = Math.max(
      -after.left,
      after.right - after.width,
      -after.top,
      after.bottom - after.height,
    );
    softExpect(
      past,
      `${id}: ${what} shows the tooltip at "${after.label}", ${Math.round(past)}px past its chart`,
    ).toBeLessThanOrEqual(0.5);
  }
  const widest = await page.evaluate(() => window.__widest);
  softExpect(widest, `${id}: ${what} is read frame by frame`).not.toBe(null);
  if (widest) {
    softExpect(
      widest.firstShown,
      `${id}: as ${what} shows the tooltip, it becomes visible within the sampled frames (${framesSeen(widest)})`,
    ).not.toBe(null);
    softExpect(
      widest.tipPast,
      `${id}: as ${what} shows the tooltip, a tooltip shows ${Math.round(widest.tipPast)}px past its chart (${framesSeen(widest)})`,
    ).toBeLessThanOrEqual(0.5);
    console.log(`${id}: as ${what} shows the tooltip, ${framesSeen(widest)}`);
  }
}

// What watchWidth saw of the kit's Tooltip on the chart under test, and the
// frame that showed a tooltip furthest past its chart, if any.
function framesSeen(widest) {
  const shown = widest.firstShown
    ? `first shown on frame ${widest.firstShown.frame} (${widest.firstShown.ms}ms)`
    : "not shown once redrawn";
  const worst = widest.worst
    ? `; furthest past: ${widest.worst.chart}'s tooltip, ${widest.worst.past}px, on frame ${widest.worst.frame} (${widest.worst.ms}ms), at ${widest.worst.transform || "no transform"}, transition ${widest.worst.transition}, reading "${widest.worst.text}"`
    : "";
  return `the hold reads ${widest.holdAtStart} then ${widest.lastHold}, held on ${widest.held} of ${widest.frames} frames; ${shown}${worst}`;
}

// Runs in the page. What the kit's Tooltip says of a chart's tooltip: "held"
// while it holds it shut, "shown" until it next moves, "none" otherwise.
function holdOf(id) {
  return (
    document
      .querySelector(`#${id} g[data-tooltip-hold]`)
      ?.getAttribute("data-tooltip-hold") ?? "missing"
  );
}

// A 320px phone, the narrowest in common use, such as the first iPhone SE.
test.describe("on a 320px phone", () => {
  test.use(phone(320, 568));

  test("the US income-shift page fits with every AI-scenario option and the revenue view open", async ({
    page,
  }) => {
    // About 10 states and 45 charts' tooltips.
    test.setTimeout(240 * 1000);
    await page.goto(appUrl("/income-shift"));
    await page.addStyleTag({ content: SETTLED_TOOLTIPS });
    await expect(measureOption(page, "Gini coefficient")).toBeVisible();
    const onLoad = { ai: true, charts: [...AI_CHARTS, ...SWEEP_CHARTS] };
    await expectState(page, "On load", { ...onLoad, tooltips: onLoad.charts });

    const pickers = (await readGroups(page)).filter(
      (group) => !group.sweep && group.text !== COUNTRY,
    );
    expectGroups(pickers, AI_PICKERS);
    await visitEveryCombination(page, pickers, "AI scenarios", (state) =>
      expectState(page, state, { ...onLoad, tooltips: AI_CHARTS }),
    );

    // The revenue view as it opens, with every shift picker at 10%.
    const revenue = measureOption(page, REVENUE);
    await revenue.click();
    await expect(revenue).toHaveAttribute("aria-checked", "true");
    for (const title of US_MEASURES[REVENUE].headings) {
      await expectChartDrawn(page, title);
    }
    expectGroups(
      (await readGroups(page)).filter((group) => group.sweep),
      US_MEASURES[REVENUE].groups,
    );
    await expectShiftsOpenAtTen(page);
    await expectState(page, `Measure: ${REVENUE}`, {
      ai: true,
      charts: [...AI_CHARTS, ...US_MEASURES[REVENUE].charts],
      tooltips: US_MEASURES[REVENUE].charts,
    });
  });

  // The income breakdown's bar chart keeps a 92px category axis, so at 320px
  // its plot is about 72px wide, the narrowest of any chart, and its tooltip
  // has the least room. The revenue view draws the same charts as on the
  // income-shift page, which the test above opens at this width.
  test("the US policy-analysis page fits with every income-breakdown option", async ({
    page,
  }) => {
    // About 7 states and 11 charts' tooltips.
    test.setTimeout(120 * 1000);
    await page.goto(appUrl("/policy-analysis"));
    await page.addStyleTag({ content: SETTLED_TOOLTIPS });
    await expect(measureOption(page, "Gini coefficient")).toBeVisible();
    await expect(
      page.locator("table.baseline-distribution-table"),
    ).toBeVisible();
    const onLoad = {
      ai: false,
      charts: [...LINE_PANELS, BREAKDOWN_CHART, ...SWEEP_CHARTS],
    };
    await expectState(page, "On load", { ...onLoad, tooltips: onLoad.charts });

    const breakdown = (await readGroups(page)).filter((group) => !group.sweep);
    expectGroups(breakdown, BREAKDOWN);
    await visitEveryCombination(page, breakdown, "Income breakdown", (state) =>
      expectState(page, state, { ...onLoad, tooltips: [BREAKDOWN_CHART] }),
    );
  });
});

// The research page's uprating explorer. An open card is a grid item, so its
// track grows to the card's widest unbreakable line, and the results summary
// repeats the search, so a long path or word in either widens the page. The
// test opens the ACA benchmark premium card, which took the page to 430px
// before its items' rows could wrap, then every card, then searches for the
// rows with the table's longest path, longest description word and longest
// uprating, opening each one's card, then for a long path that matches
// nothing. It reads the rows from the CSV the page fetches. Each open card's
// item list scrolls inside its own box, so the test also checks that every
// list fits its box, which the page's width can't show. The page draws no
// chart, so each width check expects none.
test("the research page's uprating explorer fits a 375px phone", async ({
  page,
}) => {
  test.setTimeout(60 * 1000);
  const table = await page.request.get(appUrl("/data/uprating_analysis.csv"));
  expect(table.ok()).toBe(true);
  const { data: rows, errors } = Papa.parse(await table.text(), {
    header: true,
    skipEmptyLines: true,
  });
  expect(errors).toEqual([]);
  const longestWord = (text) =>
    text.split(/\s+/).reduce((a, b) => (b.length > a.length ? b : a), "");
  const longestBy = (length) =>
    rows.reduce((a, b) => (length(b) > length(a) ? b : a));
  const searches = [
    ["longest path", longestBy((row) => row.path.length)],
    [
      "longest description word",
      longestBy((row) => longestWord(row.description).length),
    ],
    ["longest uprating", longestBy((row) => longestWord(row.uprating).length)],
  ];
  const aca = rows.find(
    (row) => row.uprating_category === "ACA benchmark premium",
  );
  expect(aca, "the table has an ACA benchmark premium row").toBeTruthy();

  await page.goto(appUrl("/research"));
  await page
    .getByRole("button", { name: "Interactive uprating explorer" })
    .click();
  const explorer = page.locator("#uprating-viewer");
  const cards = explorer.locator(".grid > .card");
  const names = () => cards.locator("h3 > span:first-child").allTextContents();
  await expect(cards).toHaveCount(
    new Set(rows.map((row) => row.uprating_category)).size,
  );
  await expectFits(page, "Explorer open", []);

  // The page fits the screen, and each open card's item list fits its box.
  async function expectExplorerFits(state) {
    await expectFits(page, state, []);
    const lists = await explorer.evaluate((root) =>
      [
        ...new Set(
          [...root.querySelectorAll("[data-uprating-item]")].map(
            (item) => item.parentElement,
          ),
        ),
      ].map((list) => ({
        category: list.closest(".card")?.querySelector("h3 > span:first-child")
          ?.textContent,
        scrollWidth: list.scrollWidth,
        clientWidth: list.clientWidth,
      })),
    );
    for (const { category, scrollWidth, clientWidth } of lists) {
      expect
        .soft(
          scrollWidth,
          `${state}: the ${category} list is ${scrollWidth}px wide in a ${clientWidth}px box`,
        )
        .toBeLessThanOrEqual(clientWidth);
    }
  }

  // Opens the card for this category, unless it is open, and waits for its
  // items, or for this one.
  async function open(category, path) {
    const shown = await names();
    expect(shown, `no ${category} card`).toContain(category);
    const card = cards.nth(shown.indexOf(category));
    if (!(await card.evaluate((node) => node.classList.contains("expanded")))) {
      await card.locator("h3").click();
    }
    await expect(card).toHaveClass(/\bexpanded\b/);
    await expect(
      card
        .locator(
          path ? `[data-uprating-item="${path}"]` : "[data-uprating-item]",
        )
        .first(),
    ).toBeVisible();
  }

  await open(aca.uprating_category, aca.path);
  await expectExplorerFits(`Card open: ${aca.uprating_category}`);
  for (const category of await names()) {
    await open(category);
    await expectExplorerFits(`Card open: ${category}`);
  }

  const search = explorer.getByPlaceholder(
    "Search by parameter name, path, or description...",
  );
  const summary = explorer.locator("p").filter({ hasText: /^Showing \d/ });
  for (const [what, row] of searches) {
    await search.fill(row.path);
    await expect(summary).toContainText(`matching "${row.path}"`);
    await expectExplorerFits(`Search for the row with the ${what}`);
    await open(row.uprating_category, row.path);
    await expectExplorerFits(`Search for the row with the ${what}, card open`);
  }

  const nothing = `${searches[0][1].path}_none`;
  await search.fill(nothing);
  await expect(
    explorer.getByText("No parameter file or variable matches your search."),
  ).toBeVisible();
  await expect(summary).toContainText(`matching "${nothing}"`);
  await expectExplorerFits("Search that matches nothing");
});

for (const width of [320, 375]) {
  test.describe(`Phone tooltips at ${width}px`, () => {
    test.use(phone(width, HEIGHT));
    const id = SWEEP_CHARTS[0];
    test.setTimeout(90000);

    test("a turn hides the box immediately and one Enter restores it", async ({ page }) => {
      await page.setViewportSize({ width: HEIGHT, height: width });
      await page.goto(appUrl("/income-shift"));
      const svg = page.locator(`#${id} svg[role=application]`);
      await expect(svg).toBeVisible({ timeout: 30000 });
      await svg.focus();
      for (let i = 1; i < POINTS[id]; i++) {
        await page.keyboard.press("ArrowRight");
      }
      const tip = page.locator(`#${id} .recharts-tooltip-wrapper`);
      await expect(tip).toContainText("100%");
      await expect(tip).toBeVisible();
      await tip.evaluate((box) => {
        window.addEventListener("resize", () => {
          window.__visibilityAtTurn = getComputedStyle(box).visibility;
        }, { once: true });
      });
      await page.evaluate(watchWidth, {
        ms: 700,
        afterResize: true,
        tips: true,
        chart: id,
      });
      await page.setViewportSize({ width, height: HEIGHT });
      const frames = await page.evaluate(() => window.__widest);
      expect.soft(await page.evaluate(() => window.__visibilityAtTurn)).toBe("hidden");
      expect.soft(frames.clippedBeforeRedraw).toBe(0);
      expect.soft(frames.shownAfterRedraw).toBe(0);
      await expect(svg).toBeFocused();
      await expectShows(page, id, "one Enter", async (arm) => {
        await arm();
        await page.keyboard.press("Enter");
      });
      await expect(tip).toContainText("100%");
      await page.keyboard.press("Enter");
      await expect(tip).toBeHidden();
    });

    test("an outside press clears touch but respects keyboard focus", async ({ page }) => {
      await page.goto(appUrl("/income-shift"));
      const svg = page.locator(`#${id} svg[role=application]`);
      await expect(svg).toBeVisible({ timeout: 30000 });
      const tip = page.locator(`#${id} .recharts-tooltip-wrapper`);
      const press = () =>
        page.locator("body").dispatchEvent("pointerdown", { pointerType: "touch" });
      await svg.focus();
      await expect(tip).toBeVisible();
      await press();
      await expect(svg).toBeFocused();
      await expect(tip).toBeVisible();
      await svg.blur();
      const cdp = await page.context().newCDPSession(page);
      expect((await touchPlot(page, cdp, id, 0.9, 0.8)).landed).toBe(true);
      await expect(tip).toBeVisible();
      await press();
      await expect(tip).toBeHidden();
    });

    test("dense boxes reopen inside the ring and clear the active point", async ({ page }) => {
      await page.goto(appUrl("/policy-analysis"));
      for (const chart of [BREAKDOWN_CHART, ...decompositionCharts("federal")]) {
        if (chart === "chart-revenue-decomposition") {
          await measureOption(page, REVENUE).click();
          await page.mouse.move(1, 1);
        }
        const svg = page.locator(`#${chart} svg[role=application]`);
        await expect(svg).toBeVisible({ timeout: 30000 });
        await svg.evaluate((el) => el.focus({ preventScroll: true }));
        const tip = page.locator(`#${chart} .recharts-tooltip-wrapper`);
        await expect(tip).toBeVisible();
        await page.keyboard.press("Enter");
        await expect(tip).toBeHidden();
        await expectShows(page, chart, "reopen", async (arm) => {
          await arm();
          await page.keyboard.press("Enter");
        });
        await expect(svg).toBeFocused();
        await expect(tip).toHaveCSS("transition-duration", "0s");
        const box = await page.evaluate(awaitTooltip, {
          id: chart,
          previous: null,
          minFrames: 2,
          timeout: SHOW_MS,
        });
        expect(box.settled).toBe(true);
        const inset = Math.min(
          box.left,
          box.top,
          box.width - box.right,
          box.height - box.bottom,
        );
        expect(inset).toBeGreaterThan(2);
        expect(box.bottom - box.top).toBeLessThan(box.height / 2);
        expect(box.right - box.left).toBeGreaterThan(box.width / 2);
        const point = await svg.evaluate((el) => {
          const marker = el.querySelector(".recharts-active-dot") ??
            el.querySelector(".recharts-tooltip-cursor");
          const bounds = marker.getBoundingClientRect();
          return bounds.top + bounds.height / 2 - el.getBoundingClientRect().top;
        });
        expect(point < box.top || point > box.bottom).toBe(true);
      }
    });
  });
}
