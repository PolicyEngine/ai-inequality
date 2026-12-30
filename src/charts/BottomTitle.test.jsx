import { cloneElement } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Line, LineChart, XAxis, YAxis } from "recharts";
import { vi } from "vitest";

import AIScenarios from "../components/AIScenarios";
import IncomeDistributionBreakdown from "../components/IncomeDistributionBreakdown";
import ShiftSweep from "../components/ShiftSweep";
import sweepData from "../data/shiftSweepData.json";
import { TITLES } from "../../tests/e2e/axisTitlesCharts";
import BottomTitle, { FILL, bottomTitleWidth } from "./BottomTitle";
import { AXIS_LABEL_STYLE, AXIS_PROPS } from "./kitTheme";

// jsdom lays nothing out, so ResponsiveContainer never measures itself. This
// one draws each chart at the width the test sets.
const size = vi.hoisted(() => ({ width: 246 }));
vi.mock("recharts", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    ResponsiveContainer: ({ children, height, id }) => (
      <div id={id} className="recharts-responsive-container">
        {cloneElement(children, { width: size.width, height })}
      </div>
    ),
  };
});

// Recharts' Text measures each word in a hidden span before it wraps a line.
// jsdom measures every span at 0px, so here each character is half the
// span's font size wide: 6.5px at the titles' 13px. A span left with no
// size of its own measures at the page's 16px, as a browser's would.
const CHAR = 6.5;
const original = Element.prototype.getBoundingClientRect;
beforeAll(() => {
  Element.prototype.getBoundingClientRect = function box() {
    if (this.id !== "recharts_measurement_span") return original.call(this);
    const size = parseFloat(this.style.fontSize) || 16;
    const width = (this.textContent.length * size) / 2;
    return { left: 0, top: 0, right: width, bottom: 15, width, height: 15 };
  };
});
afterAll(() => {
  Element.prototype.getBoundingClientRect = original;
});
afterEach(() => {
  size.width = 246;
});

describe("bottomTitleWidth", () => {
  it("gives a title FILL of twice the room from its centre to the nearer edge", () => {
    expect(FILL).toBe(0.9);
    // A 301px chart whose plot runs from 80px to 271px: its centre sits
    // 125.5px from the right edge.
    expect(bottomTitleWidth(301, { x: 80, width: 191 })).toBe(225);
    // A box centred nearer the left edge.
    expect(bottomTitleWidth(300, { x: 0, width: 100 })).toBe(90);
    // A box that spans the chart.
    expect(bottomTitleWidth(222, { x: 0, width: 222 })).toBe(199);
    expect(bottomTitleWidth(40, { x: 80, width: 0 })).toBe(0);
  });
});

// Each horizontal x-axis title the charts draw: its text, its lines, the x
// it centres on, the width Recharts wrapped it to, and the chart and plot it
// sits in. The plot is the rect Recharts clips the chart's series to.
function readTitle(label) {
  const lines = [...label.querySelectorAll("tspan")].map(
    (line) => line.textContent,
  );
  const svg = label.closest("svg.recharts-surface");
  const plot = svg.querySelector("clipPath rect");
  return {
    text: lines.join(" "),
    lines,
    x: Number(label.getAttribute("x")),
    width: Number(label.getAttribute("width")),
    style: label.getAttribute("style"),
    chartWidth: Number(svg.getAttribute("width")),
    plot: {
      x: Number(plot.getAttribute("x")),
      width: Number(plot.getAttribute("width")),
    },
  };
}
const X_TITLES = [
  TITLES.sweepX,
  TITLES.decileX,
  TITLES.stateX,
  TITLES.realizationX,
  TITLES.incomeDistributionX,
  { match: ({ text }) => text === "Share of tax returns" },
];
const xTitles = () =>
  [...document.querySelectorAll("text.recharts-label")]
    .map(readTitle)
    .filter((title) => X_TITLES.some(({ match }) => match(title)));

// Where a title belongs. Recharts' Text adds a word to a line while the line
// stays narrower than its room, so a title fits on the plot on one line when
// it is narrower than the plot's room. A title that fits stays centred on
// the plot, with the plot's room. One that doesn't centres on the chart,
// with the chart's room, and each of its lines fits that room.
function expectPlaced({ text, lines, x, width, chartWidth, plot }) {
  const plotRoom = bottomTitleWidth(chartWidth, plot);
  if (text.length * CHAR < plotRoom) {
    expect({ x, width, lines }, text).toEqual({
      x: plot.x + plot.width / 2,
      width: plotRoom,
      lines: [text],
    });
    return "plot";
  }
  const chartRoom = bottomTitleWidth(chartWidth, { x: 0, width: chartWidth });
  expect({ x, width }, text).toEqual({ x: chartWidth / 2, width: chartRoom });
  for (const line of lines) {
    expect(line.length * CHAR, line).toBeLessThan(chartRoom);
  }
  return "chart";
}
const where = () => xTitles().map(expectPlaced);

const STYLE =
  "font-family: var(--font-sans); font-size: 13px; fill: var(--muted-foreground);";

const sweep = () => (
  <MemoryRouter>
    <ShiftSweep sweepData={sweepData} />
  </MemoryRouter>
);
const revenue = () =>
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
const realization = () => (
  <MemoryRouter>
    <AIScenarios />
  </MemoryRouter>
);
const PAGES = [
  [
    "the realization chart",
    realization,
    ["Realized share of new capital income (100% = today's rate)"],
  ],
  ["the sweep chart", sweep, ["Share of labor income shifted to capital"]],
  [
    "the revenue decomposition, decile and state charts",
    sweep,
    [
      "Share of labor income shifted to capital",
      "Share of labor income shifted to capital",
      "Baseline market-income decile",
      "Change in state net revenue vs baseline ($B)",
    ],
    revenue,
  ],
  [
    "the income-distribution chart",
    () => <IncomeDistributionBreakdown />,
    ["Percent of group total"],
  ],
];

async function draw(page, choose, width) {
  size.width = width;
  render(page());
  choose();
  await act(async () => {});
  return xTitles();
}

// From a phone's chart, 320px less the 74px the page leaves, to a desktop's.
const WIDTHS = [246, 260, 301, 420, 640, 1200];

describe.each(PAGES)("%s", (_, page, texts, choose = () => {}) => {
  it.each(WIDTHS)(
    "puts each x-axis title where it fits at %ipx, in its own words and the kit's style",
    async (width) => {
      const titles = await draw(page, choose, width);
      expect(titles.map(({ text }) => text)).toEqual(texts);
      for (const title of titles) {
        expectPlaced(title);
        expect(title.style, title.text).toBe(STYLE);
      }
    },
  );
});

it("wraps the realization title onto two even lines at 246px", async () => {
  const [title] = await draw(realization, () => {}, 246);
  expect(expectPlaced(title)).toBe("chart");
  expect(title.lines).toEqual([
    "Realized share of new capital",
    "income (100% = today's rate)",
  ]);
});

// At 260px the income-distribution chart's plot has room on one line for
// "Percent of group total" but not for "Percent of national total".
it("moves a title to the chart and back as its text changes", async () => {
  const view = async (name) => {
    fireEvent.click(screen.getByRole("tab", { name }));
    await act(async () => {});
  };
  await draw(
    () => <IncomeDistributionBreakdown />,
    () => {},
    260,
  );
  expect(where()).toEqual(["plot"]);
  await view("Share of total");
  expect(xTitles()[0].text).toBe("Percent of national total");
  expect(where()).toEqual(["chart"]);
  await view("Composition");
  expect(xTitles()[0].text).toBe("Percent of group total");
  expect(where()).toEqual(["plot"]);
});

it("moves a title to the chart and back as the chart's width changes", async () => {
  const { rerender } = render(realization());
  const resize = async (width) => {
    size.width = width;
    rerender(realization());
    await act(async () => {});
  };
  await resize(246);
  expect(where()).toEqual(["chart"]);
  await resize(1200);
  expect(where()).toEqual(["plot"]);
  await resize(246);
  expect(where()).toEqual(["chart"]);
});

// A small chart whose width, right margin and y-axis width the test sets,
// so it can change the plot or the chart alone. "Share of tax returns" is
// 130px wide. On a 246px chart it is wider than the 122px of room the plot
// leaves it beside a 110px axis, and narrower than the 185px beside a 40px
// one.
function Small({ axisWidth, zIndex, width = 246, right = 5 }) {
  return (
    <LineChart
      width={width}
      height={200}
      margin={{ top: 5, right, bottom: 5, left: 5 }}
      data={[
        { x: 0, y: 1 },
        { x: 1, y: 2 },
      ]}
    >
      <XAxis
        {...AXIS_PROPS}
        dataKey="x"
        label={{
          value: "Share of tax returns",
          position: "bottom",
          offset: 0,
          style: AXIS_LABEL_STYLE,
          content: BottomTitle,
          zIndex,
        }}
      />
      <YAxis {...AXIS_PROPS} width={axisWidth} />
      <Line dataKey="y" />
    </LineChart>
  );
}

it("moves a title to the chart and back as the plot's width changes", async () => {
  const { rerender } = render(<Small axisWidth={110} />);
  const axis = async (axisWidth) => {
    rerender(<Small axisWidth={axisWidth} />);
    await act(async () => {});
  };
  await axis(110);
  expect(where()).toEqual(["chart"]);
  await axis(40);
  expect(where()).toEqual(["plot"]);
  await axis(110);
  expect(where()).toEqual(["chart"]);
});

// Widening the chart and its right margin together leaves the plot where
// it was, with more room around its centre: 248px on a 316px chart.
it("moves a title back to the plot as the chart widens around it", async () => {
  const { rerender } = render(<Small axisWidth={110} />);
  await act(async () => {});
  expect(where()).toEqual(["chart"]);
  const before = xTitles()[0].plot;
  rerender(<Small axisWidth={110} width={316} right={75} />);
  await act(async () => {});
  expect(xTitles()[0].plot).toEqual(before);
  expect(where()).toEqual(["plot"]);
});

// Recharts draws a label that has a zIndex of its own in a layer it makes
// for that zIndex. It asks its store for the layer, and the store batches
// updates on a timer, so the label draws after BottomTitle has rendered.
it("moves a title that Recharts draws later, in a layer of its own", async () => {
  render(<Small axisWidth={110} zIndex={9999} />);
  await act(() => new Promise((done) => setTimeout(done, 50)));
  expect(where()).toEqual(["chart"]);
});
