import {
  TITLES,
  expectedCharts,
  missingFrom,
  problemsIn,
  readCharts,
} from "../tests/e2e/axisTitlesCharts";

// The axis-title spec runs readCharts in the browser, judges each read with
// missingFrom against expectedCharts, and lists what it breaks with
// problemsIn. These tests feed those functions
// pages built to break them, so a check that never fires fails here.
// jsdom lays nothing out, so each element's box comes from a data-box
// attribute, "left top right bottom" in page pixels, and an element without
// one isn't drawn.
const original = {
  box: Element.prototype.getBoundingClientRect,
  rects: Element.prototype.getClientRects,
};
beforeAll(() => {
  Element.prototype.getBoundingClientRect = function box() {
    const [left, top, right, bottom] = (this.getAttribute("data-box") ?? "")
      .split(" ")
      .map(Number);
    return this.hasAttribute("data-box")
      ? { left, top, right, bottom, width: right - left, height: bottom - top }
      : { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 };
  };
  Element.prototype.getClientRects = function rects() {
    return this.hasAttribute("data-box") ? [this.getBoundingClientRect()] : [];
  };
});
afterAll(() => {
  Element.prototype.getBoundingClientRect = original.box;
  Element.prototype.getClientRects = original.rects;
});
afterEach(() => {
  document.body.innerHTML = "";
});

// A title each TITLES rule accepts, and where it sits in a 400 × 300 chart:
// rotated titles up the left side, horizontal ones along the bottom.
const SAMPLES = {
  sweepX: "Share of labor income shifted to capital",
  rotated: "Gini coefficient",
  decompositionY: "Change vs baseline ($B)",
  decileY: "Change in decile-total net income ($B)",
  decileX: "Baseline market-income decile",
  stateX: "Change in state net revenue vs baseline ($B)",
  aiY: "Revenue change ($B)",
  realizationX: "Realized share of new capital income (100% = today's rate)",
  incomeDistributionX: "Percent of group total",
};
const ROTATED = new Set(["rotated", "decompositionY", "decileY", "aiY"]);
const sampleOf = (rule) =>
  Object.keys(TITLES).find((key) => TITLES[key] === rule);

const title = (key, box) =>
  `<text class="recharts-label"${
    ROTATED.has(key) ? ' transform="rotate(-90, 12, 150)"' : ""
  } data-box="${box ?? (ROTATED.has(key) ? "5 80 20 220" : "120 270 300 285")}">${
    SAMPLES[key]
  }</text>`;
// A title wrapped as Recharts' Text wraps it: one <tspan> per line, with no
// space between the lines, two lines high.
const wrapped = (key, box = "140 266 280 296") => {
  const words = SAMPLES[key].split(" ");
  const half = Math.ceil(words.length / 2);
  return `<text class="recharts-label" data-box="${box}"><tspan>${words
    .slice(0, half)
    .join(" ")}</tspan><tspan>${words.slice(half).join(" ")}</tspan></text>`;
};
const legendItems = (count, top = 310) =>
  Array.from(
    { length: count },
    (_, i) =>
      `<li class="recharts-legend-item" data-box="${10 + i * 70} ${top} ${
        70 + i * 70
      } ${top + 15}">Item ${i + 1}</li>`,
  ).join("");

// One chart as Recharts draws it: a ResponsiveContainer holding a wrapper and
// its svg, with a legend inside the wrapper or in a .chart-legend element
// right after the container.
function chart({
  id,
  titles = [],
  legend = 0,
  legendBelow = 0,
  contained = true,
  drawn = true,
  between = "",
  width = 400,
  ticks = 2,
}) {
  const tickLabels = [
    '<text class="recharts-cartesian-axis-tick-value" data-box="30 285 50 295">0</text>',
    '<text class="recharts-cartesian-axis-tick-value" data-box="350 285 370 295">100</text>',
  ].slice(0, ticks);
  const svg = `<svg class="recharts-surface" data-box="0 0 ${width} 300">${
    drawn ? "<defs><clipPath><rect></rect></clipPath></defs>" : ""
  }${tickLabels.join("")}${titles.join("")}</svg>`;
  const wrapper = `<div class="recharts-wrapper" data-box="0 0 400 300">${svg}${
    legend ? `<ul>${legendItems(legend, 260)}</ul>` : ""
  }</div>`;
  const below = legendBelow
    ? `<div class="chart-legend">${legendItems(legendBelow)}</div>`
    : "";
  return contained
    ? `<div class="recharts-responsive-container" id="${id}" data-box="0 0 400 300">${wrapper}</div>${between}${below}`
    : wrapper;
}

// A page that draws each expected chart with its own titles and, where it
// needs one, a two-item legend: inside the tilt-cost chart, as the app draws
// it, and below the others.
function chartsFor(expected) {
  return Object.entries(expected).map(([id, { titles, legend }]) =>
    chart({
      id,
      titles: titles.map((rule) => title(sampleOf(rule))),
      ...(legend &&
        (id === "chart-tilt-cost" ? { legend: 2 } : { legendBelow: 2 })),
    }),
  );
}

const STATES = [
  ["us", "/income-shift", { measure: "Net revenue", jurisdiction: "federal" }],
  ["us", "/income-shift", { measure: "Net revenue", jurisdiction: "CA" }],
  ["us", "/income-shift", { measure: "Gini coefficient", jurisdiction: null }],
  [
    "us",
    "/policy-analysis",
    { measure: "Net revenue", jurisdiction: "federal" },
  ],
  ["us", "/policy-analysis", { measure: "Poverty rate", jurisdiction: null }],
  ["uk", "/income-shift", { measure: "Net revenue", jurisdiction: null }],
  [
    "uk",
    "/policy-analysis",
    { measure: "Gini coefficient", jurisdiction: null },
  ],
];

test("expectedCharts lists the charts each state draws", () => {
  const ids = (country, path, state) =>
    Object.keys(expectedCharts(country, path, state)).sort();
  expect(ids(...STATES[0])).toEqual([
    "chart-decile-impact",
    "chart-income-tax-decomposition",
    "chart-realization",
    "chart-revenue-decomposition",
    "chart-state-exposure",
    "chart-tilt-cost",
    "chart-variant-poverty",
    "chart-variant-revenue",
  ]);
  expect(ids(...STATES[1])).not.toContain("chart-income-tax-decomposition");
  expect(ids(...STATES[4])).toEqual([
    "chart-california-revenue",
    "chart-government-revenue-federal",
    "chart-government-revenue-states",
    "chart-income-distribution",
    "chart-shift-sweep",
  ]);
  expect(ids(...STATES[5])).toEqual([
    "chart-decile-impact",
    "chart-revenue-decomposition",
  ]);
  expect(ids(...STATES[6])).toEqual(["chart-shift-sweep"]);
});

test.each(STATES)(
  "a page that draws each expected chart passes (%s %s)",
  (country, path, state) => {
    const expected = expectedCharts(country, path, state);
    document.body.innerHTML = chartsFor(expected).join("");
    expect(missingFrom(readCharts(), expected)).toEqual([]);
  },
);

describe("each kind of break fails", () => {
  const expected = expectedCharts(...STATES[0]);
  const page = () => chartsFor(expected);
  const indexOf = (id) => Object.keys(expected).indexOf(id);
  const read = (charts) => {
    document.body.innerHTML = charts.join("");
    return missingFrom(readCharts(), expected);
  };
  const replace = (id, html) => {
    const charts = page();
    charts[indexOf(id)] = html;
    return charts;
  };
  const decomposition = (options) =>
    chart({
      id: "chart-income-tax-decomposition",
      titles: [title("sweepX"), title("decompositionY")],
      ...options,
    });

  test("a legend below a chart that draws no items", () => {
    expect(
      read(replace("chart-income-tax-decomposition", decomposition({}))),
    ).toEqual(["chart chart-income-tax-decomposition: its legend"]);
  });

  test("a legend that no longer sits right after its chart", () => {
    expect(
      read(
        replace(
          "chart-income-tax-decomposition",
          decomposition({ legendBelow: 2, between: "<p>A note</p>" }),
        ),
      ),
    ).toEqual(["chart chart-income-tax-decomposition: its legend"]);
  });

  test("the tilt-cost chart without its legend", () => {
    expect(
      read(
        replace(
          "chart-tilt-cost",
          chart({ id: "chart-tilt-cost", titles: [title("aiY")] }),
        ),
      ),
    ).toEqual(["chart chart-tilt-cost: its legend"]);
  });

  test("a chart that goes missing", () => {
    const charts = page();
    charts.splice(indexOf("chart-income-tax-decomposition"), 1);
    expect(read(charts)).toEqual([
      "chart chart-income-tax-decomposition drew 0 times",
    ]);
  });

  test("a chart that draws twice in place of another", () => {
    const charts = page();
    charts[indexOf("chart-income-tax-decomposition")] =
      charts[indexOf("chart-revenue-decomposition")];
    expect(read(charts)).toEqual([
      "chart chart-revenue-decomposition drew 2 times",
      "chart chart-income-tax-decomposition drew 0 times",
    ]);
  });

  test("a chart without an id, or outside a container", () => {
    expect(read([...page(), chart({ id: "" })])).toEqual([
      'an unexpected chart, "no id"',
    ]);
    expect(read([...page(), chart({ contained: false })])).toEqual([
      'an unexpected chart, "no id"',
    ]);
  });

  test("a title drawn on another chart", () => {
    const charts = replace(
      "chart-tilt-cost",
      chart({ id: "chart-tilt-cost", legend: 2 }),
    );
    charts[indexOf("chart-realization")] = chart({
      id: "chart-realization",
      titles: [title("aiY"), title("aiY"), title("realizationX")],
    });
    expect(read(charts)).toEqual([
      "chart chart-tilt-cost: 0 of its y-axis title",
      "chart chart-realization: 2 of its y-axis title",
    ]);
  });

  test.each([
    ["no clip path yet", { drawn: false }],
    ["no width yet", { width: 0 }],
    ["one tick label", { ticks: 1 }],
  ])("a chart that hasn't drawn: %s", (_, options) => {
    expect(
      read(
        replace(
          "chart-income-tax-decomposition",
          decomposition({ legendBelow: 2, ...options }),
        ),
      ),
    ).toEqual(["1 charts haven't drawn"]);
  });
});

test("readCharts measures each label against its chart and legend", () => {
  document.body.innerHTML = chart({
    id: "chart-revenue-decomposition",
    titles: [
      title("decompositionY", "5 -40 20 220"),
      title("sweepX", "60 300 260 318"),
      title("decileX", "330 280 390 298"),
    ],
    legendBelow: 6,
  });
  const [read] = readCharts().charts;
  expect(read.id).toBe("chart-revenue-decomposition");
  expect(read.legend).toBe(6);
  expect(read.legendPast).toEqual(["Item 6"]);
  const [rotated, horizontal, overTick] = read.titles;
  expect(rotated).toMatchObject({ rotated: true, past: ["top by 40px"] });
  expect(horizontal).toMatchObject({
    rotated: false,
    past: ["bottom by 18px"],
    covers: ["Item 1", "Item 2", "Item 3", "Item 4"],
  });
  expect(overTick).toMatchObject({ past: [], covers: ["100"] });
});

test("readCharts reads a title wrapped onto lines as one title", () => {
  const expected = expectedCharts(...STATES[0]);
  const wraps = new Set([
    TITLES.sweepX,
    TITLES.stateX,
    TITLES.realizationX,
    TITLES.decileX,
  ]);
  document.body.innerHTML = Object.entries(expected)
    .map(([id, { titles, legend }]) =>
      chart({
        id,
        titles: titles.map((rule) =>
          wraps.has(rule) ? wrapped(sampleOf(rule)) : title(sampleOf(rule)),
        ),
        ...(legend &&
          (id === "chart-tilt-cost" ? { legend: 2 } : { legendBelow: 2 })),
      }),
    )
    .join("");
  expect(
    document.querySelector("#chart-realization tspan").textContent,
  ).not.toContain("returns");
  const read = readCharts();
  expect(missingFrom(read, expected)).toEqual([]);
  expect(
    read.charts.find(({ id }) => id === "chart-realization").titles,
  ).toContainEqual(
    expect.objectContaining({ text: SAMPLES.realizationX, rotated: false }),
  );
  expect(problemsIn(read.charts, 400)).toEqual([]);
});

test("readCharts reads text outside a title's lines as part of the title", () => {
  const expected = expectedCharts(...STATES[0]);
  document.body.innerHTML = chartsFor(expected)
    .map((html, i) =>
      i === Object.keys(expected).indexOf("chart-realization")
        ? chart({
            id: "chart-realization",
            titles: [
              title("aiY"),
              `<text class="recharts-label" data-box="120 270 300 285">Wrong prefix <tspan>${SAMPLES.realizationX}</tspan></text>`,
            ],
          })
        : html,
    )
    .join("");
  const read = readCharts();
  expect(
    read.charts.find(({ id }) => id === "chart-realization").titles,
  ).toContainEqual(
    expect.objectContaining({ text: `Wrong prefix ${SAMPLES.realizationX}` }),
  );
  expect(missingFrom(read, expected)).toEqual([
    `chart chart-realization: 0 of its ${TITLES.realizationX.name}`,
  ]);
});

describe("problemsIn", () => {
  const expected = expectedCharts(...STATES[0]);
  const settled = (charts) => {
    document.body.innerHTML = charts.join("");
    const read = readCharts();
    expect(missingFrom(read, expected)).toEqual([]);
    return read.charts;
  };

  test("passes charts whose labels all fit, on a phone or not", () => {
    const charts = settled(chartsFor(expected));
    expect(problemsIn(charts)).toEqual([]);
    expect(problemsIn(charts, 400)).toEqual([]);
  });

  test("flags a chart wider than the phone cap, and only on a phone", () => {
    const charts = settled(chartsFor(expected));
    expect(problemsIn(charts, 399)).toHaveLength(charts.length);
    expect(problemsIn(charts, 399)[0]).toBe(
      "a chart drew 400px wide, past the 399px phone cap",
    );
  });

  test("flags every horizontal title that runs past an edge, at any width", () => {
    // The realization title once had an exception at phone widths; it has
    // none now, and no other title has one.
    const charts = settled(
      chartsFor(expected).map((html, i) =>
        i === Object.keys(expected).indexOf("chart-realization")
          ? chart({
              id: "chart-realization",
              titles: [title("aiY"), title("realizationX", "20 270 437 285")],
            })
          : i === Object.keys(expected).indexOf("chart-state-exposure")
            ? chart({
                id: "chart-state-exposure",
                titles: [title("stateX", "-5 270 300 285")],
              })
            : html,
      ),
    );
    expect(problemsIn(charts, 400)).toEqual([
      `"${SAMPLES.realizationX}" runs past the right by 37px`,
      `"${SAMPLES.stateX}" runs past the left by 5px`,
    ]);
    expect(problemsIn(charts)).toEqual(problemsIn(charts, 400));
  });

  test("flags a wrapped title whose last line runs past the bottom", () => {
    const charts = settled(
      chartsFor(expected).map((html, i) =>
        i === Object.keys(expected).indexOf("chart-decile-impact")
          ? chart({
              id: "chart-decile-impact",
              titles: [title("decileY"), wrapped("decileX", "140 280 260 309")],
            })
          : html,
      ),
    );
    expect(problemsIn(charts, 400)).toEqual([
      `"${SAMPLES.decileX}" runs past the bottom by 9px`,
    ]);
  });

  test("flags a wrapped title whose box covers a tick label", () => {
    const charts = settled(
      chartsFor(expected).map((html, i) =>
        i === Object.keys(expected).indexOf("chart-decile-impact")
          ? chart({
              id: "chart-decile-impact",
              titles: [title("decileY"), wrapped("decileX", "300 270 390 298")],
            })
          : html,
      ),
    );
    expect(problemsIn(charts, 400)).toEqual([
      `"${SAMPLES.decileX}" covers 100`,
    ]);
  });

  test("flags a rotated title past the top, a title over a tick label and a legend item past the edge", () => {
    const charts = settled(
      chartsFor(expected).map((html, i) =>
        i === Object.keys(expected).indexOf("chart-revenue-decomposition")
          ? chart({
              id: "chart-revenue-decomposition",
              titles: [
                title("sweepX", "40 280 240 296"),
                title("decompositionY", "5 -12 20 220"),
              ],
              legendBelow: 6,
            })
          : html,
      ),
    );
    expect(problemsIn(charts, 400)).toEqual([
      'legend item "Item 6" runs past its chart\'s edge',
      `"${SAMPLES.sweepX}" covers 0`,
      `"${SAMPLES.decompositionY}" runs past the top by 12px`,
    ]);
  });
});
