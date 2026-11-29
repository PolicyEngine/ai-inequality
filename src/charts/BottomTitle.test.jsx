import { cloneElement } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

import AIScenarios from "../components/AIScenarios";
import IncomeDistributionBreakdown from "../components/IncomeDistributionBreakdown";
import ShiftSweep from "../components/ShiftSweep";
import sweepData from "../data/shiftSweepData.json";
import { TITLES } from "../../tests/e2e/axisTitlesCharts";
import { FILL, bottomTitleWidth } from "./BottomTitle";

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
// it centres on and the width Recharts wrapped it to.
const X_TITLES = [
  TITLES.sweepX,
  TITLES.decileX,
  TITLES.stateX,
  TITLES.realizationX,
  TITLES.incomeDistributionX,
];
function xTitles() {
  return [...document.querySelectorAll("text.recharts-label")]
    .map((label) => {
      const lines = [...label.querySelectorAll("tspan")].map(
        (line) => line.textContent,
      );
      return {
        text: lines.join(" "),
        lines,
        x: Number(label.getAttribute("x")),
        width: Number(label.getAttribute("width")),
        style: label.getAttribute("style"),
        rotated: /rotate/.test(label.getAttribute("transform") ?? ""),
      };
    })
    .filter((title) => X_TITLES.some(({ match }) => match(title)));
}

const sweep = () => (
  <MemoryRouter>
    <ShiftSweep sweepData={sweepData} />
  </MemoryRouter>
);
const revenue = () =>
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
const PAGES = [
  [
    "the realization chart",
    () => (
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>
    ),
    ["Share of the AI capital flow reaching tax returns"],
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

describe.each(PAGES)("%s", (_, page, texts, choose = () => {}) => {
  it("keeps each x-axis title on one line, centred on the plot, on a wide chart", async () => {
    const titles = await draw(page, choose, 1200);
    expect(titles.map(({ text }) => text)).toEqual(texts);
    for (const { text, lines, x } of titles) {
      expect(lines, text).toEqual([text]);
      // Every chart here has a wider inset on the left than the right, so
      // its plot's centre sits right of the chart's.
      expect(x, text).toBeGreaterThan(600);
    }
  });

  it("fits each x-axis title to a 246px chart, in the same words", async () => {
    const titles = await draw(page, choose, 246);
    expect(titles.map(({ text }) => text)).toEqual(texts);
    for (const { text, lines, x, width, style } of titles) {
      expect(width, text).toBeGreaterThan(0);
      for (const line of lines) {
        expect(line.length * CHAR, line).toBeLessThanOrEqual(width);
      }
      // A title that fits on the plot stays there, on one line. One that
      // doesn't centres on the chart, with the chart's whole width as its
      // room, where it may need one line or more.
      if (x === 123) {
        expect(width, text).toBe(bottomTitleWidth(246, { x: 0, width: 246 }));
      } else {
        expect(x, text).toBeGreaterThan(123);
        expect(lines, text).toHaveLength(1);
      }
      // The title keeps the kit's style; only its size is written as a
      // length.
      expect(style, text).toBe(
        "font-family: var(--font-sans); font-size: 13px; fill: var(--muted-foreground);",
      );
    }
  });
});

it("wraps the realization title onto two even lines at 246px", async () => {
  const page = PAGES[0][1];
  const [narrow] = await draw(page, () => {}, 246);
  expect(narrow.lines).toEqual([
    "Share of the AI capital flow",
    "reaching tax returns",
  ]);
});
