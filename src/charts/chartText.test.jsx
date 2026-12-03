import { cloneElement } from "react";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

import AIScenarios from "../components/AIScenarios";
import IncomeDistributionBreakdown from "../components/IncomeDistributionBreakdown";
import ShiftSweep from "../components/ShiftSweep";
import sweepData from "../data/shiftSweepData.json";
import { GRID_STYLE, TEXT } from "./kitTheme";

// jsdom gives ResponsiveContainer no size, so Recharts draws no legend there.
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

// Each legend entry's name, the colour it's written in and its swatch's
// accessible name.
function legendEntries() {
  return [...document.querySelectorAll(".recharts-legend-item")].map((item) => {
    const text = item.querySelector(".recharts-legend-item-text");
    return {
      name: text.textContent,
      colour: text.style.color,
      swatch: item.querySelector("svg").getAttribute("aria-label"),
    };
  });
}

function expectInkAndNames(entries) {
  expect(entries.length).toBeGreaterThan(0);
  for (const entry of entries) {
    expect(entry.colour).toBe(TEXT.muted);
    expect(entry.swatch).toBe(`${entry.name} legend icon`);
  }
}

describe("chart legends", () => {
  it("write the sweep's band names in ink, with plain swatch names", () => {
    render(
      <MemoryRouter>
        <ShiftSweep sweepData={sweepData} />
      </MemoryRouter>,
    );
    fireEvent.click(
      screen.getByRole("radio", { name: /net government revenue change/i }),
    );
    expectInkAndNames(legendEntries());
  });

  it("write the income components' names in ink, with plain swatch names", () => {
    render(<IncomeDistributionBreakdown />);
    expectInkAndNames(legendEntries());
  });

  it("write the AI scenarios' series names in ink, with plain swatch names", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expectInkAndNames(legendEntries());
  });
});

// The site's code, tests aside: every script under src and app, at any depth,
// as [path, source] pairs.
const ROOT = process.cwd();
function sourceFiles(dir) {
  return readdirSync(join(ROOT, dir), { withFileTypes: true }).flatMap(
    (entry) => {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) return sourceFiles(path);
      return /\.jsx?$/.test(entry.name) && !/\.test\./.test(entry.name)
        ? [path]
        : [];
    },
  );
}
const SOURCES = ["src", "app"]
  .flatMap(sourceFiles)
  .map((path) => [path, readFileSync(join(ROOT, path), "utf8")]);

// Recharts writes each tooltip row in its series' colour unless the Tooltip
// sets itemStyle, and its default tooltip keeps each row on one line, so a
// long series name can run past the chart and widen a phone's page. Every
// Tooltip in the site's chart code takes the kit's styles, text that wraps
// and a box capped so it stays inside its chart, through kitTheme's
// fitTooltipProps.
describe("chart tooltips", () => {
  const tooltips = SOURCES.flatMap(([path, code]) =>
    [...code.matchAll(/<Tooltip\b[\s\S]*?\/>/g)].map(([tag]) => [path, tag]),
  );
  // Each chart's container, which holds the chart, its axes and its tooltip.
  const charts = SOURCES.flatMap(([path, code]) =>
    [
      ...code.matchAll(
        /<ResponsiveContainer\b[\s\S]*?<\/ResponsiveContainer>/g,
      ),
    ].map(([block]) => [path, block]),
  );
  const FITS = /\{\s*\.\.\.\s*fitTooltipProps\s*\(/;
  // Any other spread, an object literal's included, which could set a box
  // style over the helper's.
  const OTHER_SPREAD = /\{\s*\.\.\.(?!\s*fitTooltipProps\s*\()/;
  // content swaps out the content that wraps (Recharts still clamps the box
  // around it). position fixes the box's place, allowEscapeViewBox lets it
  // leave the plot, reverseDirection turns it to open leftward, and portal
  // draws it outside the chart: Recharts keeps the box inside the chart only
  // without those four.
  const ESCAPES =
    /\b(?:content|position|allowEscapeViewBox|reverseDirection|portal)\s*=/;
  const where = ([path, tag]) => `${path}: ${tag.slice(0, 60)}`;
  const KIT_TOOLTIP = "src/charts/Tooltip.jsx";

  // The scan reads <Tooltip ... /> tags as text, so every Tooltip must be one:
  // none imported or exported under another name, through a namespace, given
  // another name, made with createElement or written with a closing tag. A
  // tag whose props hold JSX that closes with "/>" would cut the scan short,
  // which leaves the captured tag with more "{" than "}". The kit's own
  // Tooltip, which draws Recharts' under another name, is the one exception.
  it("are all written as <Tooltip /> tags", () => {
    const hidden = SOURCES.filter(
      ([path, code]) =>
        path !== KIT_TOOLTIP &&
        (/(?:import|export)\s*\{[^}]*\bTooltip\s+as\b[^}]*\}/.test(code) ||
          /import\s*\*\s*as\s+\w+\s+from\s*["']recharts["']/.test(code) ||
          /[=:]\s*Tooltip\s*[;,)}\n]/.test(code) ||
          /<\w+\.Tooltip\b/.test(code) ||
          /createElement\(\s*Tooltip\b/.test(code) ||
          /<\/Tooltip\s*>/.test(code)),
    ).map(([path]) => path);
    expect(hidden).toEqual([]);
    const cut = tooltips
      .filter(
        ([, tag]) =>
          (tag.match(/\{/g) ?? []).length !== (tag.match(/\}/g) ?? []).length,
      )
      .map(where);
    expect(cut).toEqual([]);
  });

  // The kit's Tooltip hides a tooltip left open as its chart changes width,
  // until the reader moves it (see Tooltip.jsx). So every file that draws a
  // tooltip imports that one, no other file imports Recharts' own, and the
  // kit's draws Recharts' with every prop it's given and sets only active
  // and isAnimationActive.
  it("all come from the kit's Tooltip", () => {
    const fromRecharts = SOURCES.filter(
      ([path, code]) =>
        path !== KIT_TOOLTIP &&
        /import\s*\{[^}]*\bTooltip\b[^}]*\}\s*from\s*["']recharts["']/.test(
          code,
        ),
    ).map(([path]) => path);
    expect(fromRecharts).toEqual([]);
    const drawing = [...new Set(tooltips.map(([path]) => path))];
    const notKit = drawing.filter((path) => {
      const code = SOURCES.find(([source]) => source === path)[1];
      const from = code.match(
        /import\s*\{\s*Tooltip\s*\}\s*from\s*["']([^"']+)["']/,
      )?.[1];
      return !from || join(dirname(path), from) !== KIT_TOOLTIP.slice(0, -4);
    });
    expect(notKit).toEqual([]);
    const kit = SOURCES.find(([path]) => path === KIT_TOOLTIP)[1];
    expect(kit.match(/<RechartsTooltip\b/g)).toHaveLength(1);
    expect(kit).toMatch(
      /<RechartsTooltip\s+\{\.\.\.props\}\s+active=\{[^{}]*\}\s+isAnimationActive=\{[^{}]*\}\s*\/>/,
    );
  });

  it("find the tooltips in every file that draws one", () => {
    const paths = tooltips.map(([path]) => path);
    for (const path of [
      "src/charts/LinePanel.jsx",
      "src/components/AIScenarios.jsx",
      "src/components/IncomeDistributionBreakdown.jsx",
      "src/components/ShiftSweep.jsx",
    ]) {
      expect(paths).toContain(path);
    }
  });

  it("each set the kit's label and item styles", () => {
    const missing = tooltips
      .filter(
        ([, tag]) =>
          !FITS.test(tag) &&
          !tag.includes("{...TOOLTIP_PROPS}") &&
          !(tag.includes("itemStyle=") && tag.includes("labelStyle=")),
      )
      .map(where);
    expect(missing).toEqual([]);
  });

  // A Tooltip that spreads fitTooltipProps sets no style of its own on the
  // box, its content, its label or its rows, and no class on its content or
  // label, any of which could undo the wrap or the cap. One that doesn't
  // spread it sets both itself. Neither spreads anything else, swaps in its
  // own content, fixes its position, lets its box escape the plot, turns it
  // to open leftward or draws it in a portal.
  it("each wrap their text and cap their box", () => {
    const loose = tooltips
      .filter(
        ([, tag]) =>
          ESCAPES.test(tag) ||
          OTHER_SPREAD.test(tag) ||
          (FITS.test(tag)
            ? /\b(?:contentStyle|wrapperStyle|labelStyle|itemStyle|wrapperClassName|labelClassName)\s*=/.test(
                tag,
              )
            : !(
                /wrapperStyle=\{\{[^}]*\bmaxWidth:/.test(tag) &&
                /contentStyle=\{\{[^}]*\bwhiteSpace:\s*["']normal["']/.test(
                  tag,
                ) &&
                /contentStyle=\{\{[^}]*\boverflowWrap:\s*["']anywhere["']/.test(
                  tag,
                )
              )),
      )
      .map(where);
    expect(loose).toEqual([]);
  });

  // fitTooltipProps caps a tooltip at its plot only when it reads the margin
  // and the y-axis width that its own chart reads. So each chart passes a
  // named margin, draws one y-axis, and hands its tooltip that margin and,
  // when the axis sets a width, that width too. The axis spreads nothing but
  // the kit's axis props, which set no width. No legend sits beside the plot:
  // Recharts would take its width off the plot too, and the cap doesn't count
  // it. A legend drawn in a portal takes no room in the chart.
  it("each take their cap from their own chart's margin and y-axis width", () => {
    const sideLegend = (block) =>
      [...block.matchAll(/<Legend\b[\s\S]*?\/>/g)].some(
        ([tag]) =>
          !/\bportal\s*=/.test(tag) &&
          /\balign\s*=\W*(?:left|right)\b/.test(tag) &&
          /\b(?:layout\s*=\W*vertical|verticalAlign\s*=\W*middle)\b/.test(tag),
      );
    const fitFor = (block) => {
      const margin = block.match(/\bmargin\s*=\s*\{\s*(\w+)\s*\}/)?.[1];
      const axes = [...block.matchAll(/<YAxis\b[\s\S]*?\/>/g)];
      if (!margin || axes.length !== 1 || sideLegend(block)) return null;
      // A spread among the axis's props, not one inside a prop's object.
      if (/\s\{\s*\.\.\.(?!\s*AXIS_PROPS\s*\})/.test(axes[0][0])) return null;
      const width = axes[0][0].match(/\bwidth\s*=\s*(\{[^}]*\}|\S+)/)?.[1];
      if (width === undefined) return `{...fitTooltipProps(${margin})}`;
      const name = width.match(/^\{\s*(\w+)\s*\}$/)?.[1];
      return name ? `{...fitTooltipProps(${margin}, ${name})}` : null;
    };
    const withTooltips = charts
      .map(([path, block]) => [
        path,
        block,
        block.match(/<Tooltip\b[\s\S]*?\/>/),
      ])
      .filter(([, , tooltip]) => tooltip);
    // Every tooltip sits in a chart's container, so the check reaches each.
    expect(withTooltips.length).toBe(tooltips.length);
    const loose = withTooltips
      .filter(([, block, [tag]]) => {
        const fit = fitFor(block);
        return !fit || !tag.includes(fit);
      })
      .map(([path, , [tag]]) => where([path, tag]));
    expect(loose).toEqual([]);
  });
});

// The scans above read the source. These renders check what Recharts draws:
// in each chart they reach, the tooltip's box wraps its text, and its cap
// takes off the chart's width exactly the room Recharts left of the plot,
// read from the x of the plot's clip rectangle. Recharts keeps a hidden
// tooltip's box in the page, so the box is there to read.
function expectTooltipsFitTheirPlots() {
  const boxes = [...document.querySelectorAll(".recharts-tooltip-wrapper")];
  expect(boxes.length).toBeGreaterThan(0);
  for (const box of boxes) {
    const surface = [...box.closest(".recharts-wrapper").children].find(
      (child) => child.tagName.toLowerCase() === "svg",
    );
    const clip = [...surface.querySelectorAll("[id]")].find(({ id }) =>
      /^recharts\d+-clip$/.test(id),
    );
    expect(clip, "the plot's clip rectangle").toBeDefined();
    // The kit's Tooltip finds its chart's wrapper div from a g it draws in
    // the svg, to watch the pointer there.
    expect(
      surface.querySelector("g[data-tooltip-hold]"),
      "the kit's Tooltip's g, inside the chart's svg",
    ).not.toBeNull();
    const plotLeft = Number(clip.querySelector("rect").getAttribute("x"));
    expect(box.style.maxWidth).toBe(`calc(100% - ${plotLeft}px)`);
    const content = box.querySelector(".recharts-default-tooltip");
    expect(content.style.whiteSpace).toBe("normal");
    expect(content.style.overflowWrap).toBe("anywhere");
  }
}

describe("chart tooltips, as drawn", () => {
  it("fit the sweep's plots, before and after Revenue opens", () => {
    render(
      <MemoryRouter>
        <ShiftSweep sweepData={sweepData} />
      </MemoryRouter>,
    );
    expectTooltipsFitTheirPlots();
    fireEvent.click(
      screen.getByRole("radio", { name: /net government revenue change/i }),
    );
    expectTooltipsFitTheirPlots();
  });

  it("fit the income components' plot", () => {
    render(<IncomeDistributionBreakdown />);
    expectTooltipsFitTheirPlots();
  });

  it("fit the AI scenarios' plots", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expectTooltipsFitTheirPlots();
  });
});

// Recharts draws axis lines, tick marks and tick text in #666 unless an axis
// sets them, so every axis takes the kit's settings through AXIS_PROPS: tick
// text and axis titles in muted ink, axis lines in the grid's colour and no
// tick marks.
const all = (selector) => [...document.querySelectorAll(selector)];
const KIT_PAINT = /^(none|var\(--[\w-]+\))$/;

// The colour an element paints: an inline style wins over the attribute, as
// it does in the browser. Recharts writes fill="#808080" on every axis title,
// and the kit's style covers it.
function paint(element, prop) {
  const style = element.getAttribute("style") ?? "";
  const match = style.match(new RegExp(`(?:^|;)\\s*${prop}:\\s*([^;]+)`));
  return match ? match[1].trim() : element.getAttribute(prop);
}

function expectKitAxes() {
  const lines = all(".recharts-cartesian-axis-line");
  const ticks = all(".recharts-cartesian-axis-tick-value");
  const titles = all(".recharts-label");
  expect(lines.length).toBeGreaterThan(0);
  expect(ticks.length).toBeGreaterThan(0);
  expect(titles.length).toBeGreaterThan(0);
  for (const line of lines)
    expect(paint(line, "stroke")).toBe(GRID_STYLE.stroke);
  expect(all(".recharts-cartesian-axis-tick-line")).toHaveLength(0);
  for (const tick of ticks) expect(paint(tick, "fill")).toBe(TEXT.muted);
  for (const title of titles) expect(paint(title, "fill")).toBe(TEXT.muted);
  // Nothing else in an axis paints a colour of its own.
  const painted = [
    ...all(".recharts-cartesian-axis, .recharts-cartesian-axis *"),
    ...ticks,
  ].flatMap((element) =>
    ["stroke", "fill"]
      .map((prop) => paint(element, prop))
      .filter((value) => value !== null && !KIT_PAINT.test(value)),
  );
  expect(painted).toEqual([]);
}

describe("chart axes", () => {
  it("draw the sweep's axes in the kit's colours", () => {
    render(
      <MemoryRouter>
        <ShiftSweep sweepData={sweepData} />
      </MemoryRouter>,
    );
    fireEvent.click(
      screen.getByRole("radio", { name: /net government revenue change/i }),
    );
    expectKitAxes();
  });

  it("draw the income components' axes in the kit's colours", () => {
    render(<IncomeDistributionBreakdown />);
    expectKitAxes();
  });

  it("draw the AI scenarios' axes in the kit's colours", () => {
    render(
      <MemoryRouter>
        <AIScenarios />
      </MemoryRouter>,
    );
    expectKitAxes();
  });

  // The renders above reach some of each file's charts; this reaches every
  // axis in the site's chart code.
  it("each take the kit's axis props", () => {
    const axes = SOURCES.flatMap(([path, code]) =>
      [...code.matchAll(/<(?:XAxis|YAxis)\b[\s\S]*?\/>/g)].map((match) => [
        path,
        match[0],
      ]),
    );
    expect(axes.length).toBeGreaterThan(0);
    const missing = axes
      .filter(
        ([, tag]) =>
          !tag.includes("{...AXIS_PROPS}") &&
          !(tag.includes("axisLine=") && tag.includes("tickLine={false}")),
      )
      .map(([path, tag]) => `${path}: ${tag.slice(0, 60)}`);
    expect(missing).toEqual([]);
  });
});
