import { cloneElement } from "react";
import { readFileSync } from "node:fs";
import { dirname, join, relative, resolve as resolvePath } from "node:path";
import * as UI_KIT_CHARTS from "@policyengine/ui-kit/charts";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

import AIScenarios from "../components/AIScenarios";
import IncomeDistributionBreakdown from "../components/IncomeDistributionBreakdown";
import ShiftSweep from "../components/ShiftSweep";
import sweepData from "../data/shiftSweepData.json";
import LinePanel from "./LinePanel";
import { GRID_STYLE, TEXT } from "./kitTheme";
import { parseModule, sourceFiles, walk } from "./sourceTree";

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
const SOURCES = ["src", "app"]
  .flatMap((dir) => sourceFiles(join(ROOT, dir)))
  .map((path) => [relative(ROOT, path), readFileSync(path, "utf8")]);

// Recharts writes each tooltip row in its series' colour unless the Tooltip
// sets itemStyle, and its default tooltip keeps each row on one line, so a
// long series name can run past the chart and widen a phone's page. Every
// Tooltip in the site's chart code takes the kit's styles, text that wraps
// and a box capped so it stays inside its chart, through kitTheme's
// fitTooltipProps.
describe("chart tooltips", () => {
  const KIT_TOOLTIP = "src/charts/Tooltip.jsx";
  const tooltips = SOURCES.filter(([path]) => path !== KIT_TOOLTIP).flatMap(
    ([path, code]) =>
      [...code.matchAll(/<Tooltip\b[\s\S]*?\/>/g)].map(([tag]) => [path, tag]),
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

  // The scan reads <Tooltip ... /> tags as text, so every Tooltip must be one:
  // none imported or exported under another name, through a namespace, given
  // another name, made with createElement or written with a closing tag. A
  // tag whose props hold JSX that closes with "/>" would cut the scan short,
  // which leaves the captured tag with more "{" than "}". The kit's own
  // Tooltip, which wraps Recharts' Tooltip and exports the wrapper as
  // Tooltip, is the one exception.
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
    expect(kit.match(/<Tooltip\b/g)).toHaveLength(1);
    expect(kit).toMatch(
      /<Tooltip\s+\{\.\.\.props\}\s+active=\{[^{}]*\}\s+isAnimationActive=\{[^{}]*\}\s*\/>/,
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
  // and the y-axis width that its own chart reads, and no second spread or
  // explicit style/escape prop overrides it. The AST scan below checks every
  // chart module directly: fitTooltipProps must come from kitTheme and stay
  // unbound elsewhere in the file, every <Tooltip> must sit in a
  // <ResponsiveContainer> with one chart and one <YAxis> (and no non-portal
  // side <Legend>), and every <Tooltip> must carry exactly one spread —
  // {...fitTooltipProps(margin)} or {...fitTooltipProps(margin, width)} —
  // whose argument nodes match the chart's margin and y-axis width.
  const KIT_THEME = "src/charts/kitTheme";
  const CHART_TAGS = new Set([
    "LineChart",
    "BarChart",
    "ComposedChart",
    "AreaChart",
    "ScatterChart",
  ]);
  const DISALLOWED_TOOLTIP_PROPS = new Set([
    "content",
    "position",
    "allowEscapeViewBox",
    "reverseDirection",
    "portal",
    "contentStyle",
    "wrapperStyle",
    "labelStyle",
    "itemStyle",
    "wrapperClassName",
    "labelClassName",
  ]);

  function jsxTagName(opening) {
    return opening.name.type === "JSXIdentifier" ? opening.name.name : null;
  }

  function jsxStringValue(attr) {
    if (!attr?.value) return null;
    if (attr.value.type === "Literal" && typeof attr.value.value === "string") {
      return attr.value.value;
    }
    if (
      attr.value.type === "JSXExpressionContainer" &&
      attr.value.expression.type === "Literal" &&
      typeof attr.value.expression.value === "string"
    ) {
      return attr.value.expression.value;
    }
    return null;
  }

  function jsxIdentifierValue(attr) {
    return attr?.value?.type === "JSXExpressionContainer" &&
      attr.value.expression.type === "Identifier"
      ? attr.value.expression.name
      : null;
  }

  function bindsName(pattern, name) {
    if (!pattern) return false;
    if (pattern.type === "Identifier") return pattern.name === name;
    if (pattern.type === "AssignmentPattern") {
      return bindsName(pattern.left, name);
    }
    if (pattern.type === "RestElement") {
      return bindsName(pattern.argument, name);
    }
    if (pattern.type === "ArrayPattern") {
      return pattern.elements.some((el) => bindsName(el, name));
    }
    if (pattern.type === "ObjectPattern") {
      return pattern.properties.some((prop) =>
        prop.type === "RestElement"
          ? bindsName(prop.argument, name)
          : bindsName(prop.value, name),
      );
    }
    return false;
  }

  function hasKitFitImport(path, ast) {
    let importedFromKit = false;
    let otherBinding = false;
    for (const stmt of ast.body) {
      if (stmt.type === "ImportDeclaration") {
        const resolved = join(dirname(path), stmt.source.value).replace(
          /\.js$/,
          "",
        );
        for (const spec of stmt.specifiers) {
          if (spec.local.name !== "fitTooltipProps") continue;
          if (
            spec.type === "ImportSpecifier" &&
            spec.imported.name === "fitTooltipProps" &&
            resolved === KIT_THEME
          ) {
            importedFromKit = true;
          } else {
            otherBinding = true;
          }
        }
      }
    }
    walk(ast, (node) => {
      if (
        (node.type === "VariableDeclarator" &&
          bindsName(node.id, "fitTooltipProps")) ||
        ((node.type === "FunctionDeclaration" ||
          node.type === "FunctionExpression" ||
          node.type === "ClassDeclaration" ||
          node.type === "ClassExpression") &&
          node.id?.name === "fitTooltipProps") ||
        (node.type === "CatchClause" &&
          bindsName(node.param, "fitTooltipProps")) ||
        ((node.type === "FunctionDeclaration" ||
          node.type === "FunctionExpression" ||
          node.type === "ArrowFunctionExpression") &&
          node.params.some((param) => bindsName(param, "fitTooltipProps")))
      ) {
        otherBinding = true;
      }
    });
    return importedFromKit && !otherBinding;
  }

  function tooltipCapProblems(path, code) {
    const ast = parseModule(code);
    const allTooltips = [];
    const containers = [];
    walk(ast, (node) => {
      if (node.type !== "JSXElement") return;
      const name = jsxTagName(node.openingElement);
      if (name === "Tooltip") allTooltips.push(node);
      if (name === "ResponsiveContainer") containers.push(node);
    });
    if (allTooltips.length === 0) return [];
    const problems = [];
    if (!hasKitFitImport(path, ast)) {
      problems.push(
        `${path}: fitTooltipProps must be imported from ${KIT_THEME} without shadowing`,
      );
    }
    const seen = new Set();
    for (const container of containers) {
      const containerTooltips = [];
      const chartNodes = [];
      const yAxes = [];
      const legends = [];
      walk(container, (node) => {
        if (node.type !== "JSXElement") return;
        const name = jsxTagName(node.openingElement);
        if (name === "Tooltip") containerTooltips.push(node);
        else if (CHART_TAGS.has(name)) chartNodes.push(node);
        else if (name === "YAxis") yAxes.push(node);
        else if (name === "Legend") legends.push(node);
      });
      if (containerTooltips.length === 0) continue;
      for (const tip of containerTooltips) seen.add(tip);
      const line = containerTooltips[0].loc.start.line;
      if (containerTooltips.length !== 1) {
        problems.push(
          `${path}:${line}: expected 1 <Tooltip> in ResponsiveContainer, found ${containerTooltips.length}`,
        );
        continue;
      }
      if (chartNodes.length !== 1) {
        problems.push(
          `${path}:${line}: expected 1 chart element in ResponsiveContainer, found ${chartNodes.length}`,
        );
        continue;
      }
      if (yAxes.length !== 1) {
        problems.push(
          `${path}:${line}: expected 1 <YAxis> in ResponsiveContainer, found ${yAxes.length}`,
        );
        continue;
      }
      const hasSideLegend = legends.some((legend) => {
        const attrs = legend.openingElement.attributes.filter(
          (attr) => attr.type === "JSXAttribute",
        );
        const byName = (prop) => attrs.find((attr) => attr.name.name === prop);
        if (byName("portal")) return false;
        const align = jsxStringValue(byName("align"));
        const layout = jsxStringValue(byName("layout"));
        const vAlign = jsxStringValue(byName("verticalAlign"));
        return (
          (align === "left" || align === "right") &&
          (layout === "vertical" || vAlign === "middle")
        );
      });
      if (hasSideLegend) {
        problems.push(`${path}:${line}: side <Legend> beside the plot`);
        continue;
      }
      const chartAttrs = chartNodes[0].openingElement.attributes;
      if (chartAttrs.some((attr) => attr.type === "JSXSpreadAttribute")) {
        problems.push(`${path}:${line}: chart spreads unknown props`);
        continue;
      }
      const marginAttrs = chartAttrs.filter(
        (attr) => attr.type === "JSXAttribute" && attr.name.name === "margin",
      );
      const marginName =
        marginAttrs.length === 1 ? jsxIdentifierValue(marginAttrs[0]) : null;
      if (!marginName) {
        problems.push(`${path}:${line}: chart must pass a named margin`);
        continue;
      }
      const yAttrs = yAxes[0].openingElement.attributes;
      const badYSpread = yAttrs.some(
        (attr) =>
          attr.type === "JSXSpreadAttribute" &&
          !(
            attr.argument.type === "Identifier" &&
            attr.argument.name === "AXIS_PROPS"
          ),
      );
      if (badYSpread) {
        problems.push(
          `${path}:${line}: YAxis spreads a prop other than AXIS_PROPS`,
        );
        continue;
      }
      const widthAttrs = yAttrs.filter(
        (attr) => attr.type === "JSXAttribute" && attr.name.name === "width",
      );
      if (widthAttrs.length > 1) {
        problems.push(`${path}:${line}: YAxis sets width more than once`);
        continue;
      }
      let widthName = null;
      if (widthAttrs.length === 1) {
        widthName = jsxIdentifierValue(widthAttrs[0]);
        if (!widthName) {
          problems.push(
            `${path}:${line}: YAxis width must be a named identifier`,
          );
          continue;
        }
      }
      const tipAttrs = containerTooltips[0].openingElement.attributes;
      const spreads = tipAttrs.filter(
        (attr) => attr.type === "JSXSpreadAttribute",
      );
      if (spreads.length !== 1) {
        problems.push(
          `${path}:${line}: Tooltip must have exactly 1 spread (found ${spreads.length})`,
        );
        continue;
      }
      const badProp = tipAttrs.find(
        (attr) =>
          attr.type === "JSXAttribute" &&
          DISALLOWED_TOOLTIP_PROPS.has(attr.name.name),
      );
      if (badProp) {
        problems.push(
          `${path}:${line}: Tooltip sets disallowed prop ${badProp.name.name}`,
        );
        continue;
      }
      const call = spreads[0].argument;
      const expectedArgs = widthName ? [marginName, widthName] : [marginName];
      const argsOk =
        call.type === "CallExpression" &&
        call.callee.type === "Identifier" &&
        call.callee.name === "fitTooltipProps" &&
        call.arguments.length === expectedArgs.length &&
        call.arguments.every(
          (arg, i) => arg.type === "Identifier" && arg.name === expectedArgs[i],
        );
      if (!argsOk) {
        problems.push(
          `${path}:${line}: Tooltip spread must be {...fitTooltipProps(${expectedArgs.join(", ")})}`,
        );
      }
    }
    for (const tip of allTooltips) {
      if (!seen.has(tip)) {
        problems.push(
          `${path}:${tip.loc.start.line}: Tooltip lies outside ResponsiveContainer`,
        );
      }
    }
    return problems;
  }

  it("each take their cap from their own chart's margin and y-axis width", () => {
    const problems = SOURCES.filter(([path]) => path !== KIT_TOOLTIP).flatMap(
      ([path, code]) => tooltipCapProblems(path, code),
    );
    expect(problems).toEqual([]);
  });

  it("rejects a second fitTooltipProps spread, mismatched arguments, or style overrides", () => {
    const chartWith = (
      tooltipTag,
      { bodyPrefix = "", fitImport = "./kitTheme" } = {},
    ) => `
      import { LineChart, ResponsiveContainer, YAxis } from "recharts";
      import { Tooltip } from "./Tooltip";
      import { AXIS_PROPS } from "./kitTheme";
      import { fitTooltipProps } from "${fitImport}";
      const MARGIN = { top: 8, right: 16, bottom: 4, left: 0 };
      const Y_AXIS_WIDTH = 68;
      export default function Sample({ data }) {
        ${bodyPrefix}
        return (
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={data} margin={MARGIN}>
              <YAxis {...AXIS_PROPS} width={Y_AXIS_WIDTH} />
              ${tooltipTag}
            </LineChart>
          </ResponsiveContainer>
        );
      }
    `;
    expect(
      tooltipCapProblems(
        "src/charts/Sample.jsx",
        chartWith("<Tooltip {...fitTooltipProps(MARGIN, Y_AXIS_WIDTH)} />"),
      ),
    ).toEqual([]);
    expect(
      tooltipCapProblems(
        "src/charts/Sample.jsx",
        chartWith(
          "<Tooltip {...fitTooltipProps(MARGIN, Y_AXIS_WIDTH)} {...fitTooltipProps(MARGIN, 0)} />",
        ),
      ),
    ).not.toEqual([]);
    expect(
      tooltipCapProblems(
        "src/charts/Sample.jsx",
        chartWith("<Tooltip {...fitTooltipProps(MARGIN, 0)} />"),
      ),
    ).not.toEqual([]);
    expect(
      tooltipCapProblems(
        "src/charts/Sample.jsx",
        chartWith("<Tooltip {...fitTooltipProps(MARGIN)} />"),
      ),
    ).not.toEqual([]);
    expect(
      tooltipCapProblems(
        "src/charts/Sample.jsx",
        chartWith(
          '<Tooltip {...fitTooltipProps(MARGIN, Y_AXIS_WIDTH)} wrapperStyle={{ maxWidth: "none" }} />',
        ),
      ),
    ).not.toEqual([]);
    expect(
      tooltipCapProblems(
        "src/charts/Sample.jsx",
        chartWith("<Tooltip {...fitTooltipProps(MARGIN, Y_AXIS_WIDTH)} />", {
          bodyPrefix: "const fitTooltipProps = () => ({});",
        }),
      ),
    ).not.toEqual([]);
    expect(
      tooltipCapProblems(
        "src/charts/Sample.jsx",
        chartWith("<Tooltip {...fitTooltipProps(MARGIN, Y_AXIS_WIDTH)} />", {
          fitImport: "./otherHelper",
        }),
      ),
    ).not.toEqual([]);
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

  it("fit a line panel's plot", () => {
    render(
      <LinePanel
        data={[
          { shift_pct: 0, main: 0 },
          { shift_pct: 50, main: -120 },
          { shift_pct: 100, main: -240 },
        ]}
        series={[{ key: "main", name: "Federal revenue", style: "main" }]}
        ticks={[-300, -150, 0]}
        label="Revenue over the shift"
      />,
    );
    expectTooltipsFitTheirPlots();
  });
});

// Recharts draws axis lines, tick marks and tick text in #666 unless an axis
// sets them, so every axis takes the kit's settings, through AXIS_PROPS or
// one by one: tick text and axis titles in muted ink, axis lines in the
// grid's colour or none, and no tick marks.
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

// The props each XAxis and YAxis in a module ends up with, read from the
// code: AXIS_PROPS sets the axis line, tick marks and tick text, and an
// attribute after it wins, as it does in React. An axis passes when its axis
// line takes GRID_STYLE.stroke or is off, as the kit's own charts draw
// some; its tick marks are off; its tick text is off or takes AXIS_STYLE,
// alone or spread into an object that adds only text layout; and any title
// takes AXIS_LABEL_STYLE, with BottomTitle as its content or none. The scan
// fails what it can't read: a spread it can't read, wherever it sits, since
// it could set any prop; a child, or a children, className, style,
// tickTextProps or colour-named prop, since each can paint the axis (a
// <Label> draws its title in Recharts' #808080); and a key outside the short
// list each tick, axis line and title object may set.
//
// What the scan guards against: chart code written in ordinary ways and
// reviewed in a pull request. It doesn't defend against code written to
// evade it.
//
// What the scan reads. It reads one module's syntax at a time, not its data
// flow, and it takes React as what renders a component. A component of the
// module is a component tag, one that doesn't start with a to z or hold a
// "-", or a member tag, whose root name no import binds or the module binds
// again; React hands it the element's props and children, which its code
// could change.
// - Axes: each <XAxis> and <YAxis> tag, with recharts imported as
//   import { XAxis, … } from "recharts", each name as itself.
// - Rendering: an element is rendered where it stands when it is a child of
//   a rendered element that isn't a component of the module, a branch or
//   item of one, or the return value or arrow body of a function that
//   renders. A function renders when it is a function declaration, a
//   function a variable holds or the module exports as default, a class's
//   render method, or the callback of a .map() call, ?.map() included,
//   rendered where it stands.
// - The kit's names: AXIS_PROPS, AXIS_STYLE, AXIS_LABEL_STYLE and GRID_STYLE
//   imported from src/charts/kitTheme under their own names, BottomTitle
//   imported as the default from src/charts/BottomTitle.jsx, by a path with
//   no extension or with .jsx, under its own name,
//   and module constants, each bound once. Each counts while every use of it
//   sits where the scan can follow it: a JSX prop's value on an element
//   rendered where it stands that isn't a component of the module, a spread
//   or property value in an object that sits there too, a module constant's
//   value, a condition, a comparison, or text, but not a tagged template or
//   instanceof, which hand the value to a function.
// - Strings: each string, template and regular expression the module
//   writes, and each + or template of them, with a name standing for what
//   the module gives it by a default value, by destructuring a literal array
//   or object, or by an = that doesn't read the name it sets.
//
// What fails whole, since code the scan can't read could change the kit's
// objects or draw an axis it can't see:
// - a kit name used anywhere else, as in a call, a delete, an alias or a
//   prop of a component of the module, or bound again; a kit object imported
//   under another name or through a namespace; kitTheme imported by any
//   other path; ui-kit's chart objects imported anywhere but kitTheme.js,
//   from its chart entry or its root entry, which shares them; and the name
//   undefined bound;
// - recharts imported any other way, loaded any other way, or named in a
//   string outside an import, and the same for ui-kit and kitTheme; require
//   used as a name; and an import() of a path not written out;
// - XAxis or YAxis used other than as a whole tag, and any tag, such as
//   <XAxis.type>, rooted in one of them or in another recharts name;
// - an axis not rendered where it stands, such as one passed as a prop to
//   Recharts' <Customized> or as a child to a component of the module;
// - a literal destructured where the scan can't match each name to its
//   value: a computed, numeric or repeated key, a spread or rest, a getter,
//   a method or __proto__; and a + or template with more than the 256
//   distinct spellings the scan keeps;
// - in a module that imports recharts or the kit: any import(); reading
//   props, this.props included, by any key the scan spells or one that uses
//   a name the module builds up, by += or another compound assignment or by
//   an = that reads the name it sets; any string with no whitespace that
//   spells props, since chart code takes its props as parameters and a key
//   holds no whitespace; and the name map in code, a JSX attribute or a
//   string other than as a .map() call, since a map of the module's own
//   could take a .map()'s callback.
//
// So the scan rejects some correct code no chart file writes:
// - a component wrapped in memo(), held in an object or given by a later =;
//   a chart held in a local const; a props object built inside a function;
//   a render method that is a class field or has a computed name; recharts
//   imported by a namespace, default or renamed import; and an import() in a
//   chart module;
// - an axis inside a callback other than a .map()'s, or inside a function
//   passed as a child or prop; an axis or chart as a child of a component of
//   the module;
// - anything read from a kit name that sits under a component of the
//   module, as its prop or on an element inside it, or inside a function
//   passed as a prop, such as GRID_STYLE.stroke for the border of a
//   Tooltip's content; and a module constant an axis also takes, used there;
// - a kit name tested other than by ?: or a comparison, such as in an if,
//   after ! or typeof, or on the left of a && whose value the scan doesn't
//   follow;
// - a checked prop not written out in an accepted form: tick, tickLine,
//   axisLine and label each pass only as a kit value, false where that is
//   allowed, or an object of allowed keys, so a conditional between two
//   passing values fails, and so does a title or axis line that spreads a
//   module constant;
// - an imported name bound again anywhere in the module, such as a
//   parameter named LineChart, since the import's tags then count as the
//   module's own components; and, in any module, a literal destructured
//   with a spread, rest or computed, numeric or repeated key;
// - a computed key that uses a name built up by += or by an = that reads
//   it, even a name with nothing to do with props; and a string, such as a
//   caption, that names recharts, ui-kit or kitTheme.
//
// What it doesn't read: code that calls a component as a function; a string
// built any other way, such as by join(), from a member such as PARTS.head,
// or by += or an = that reads the name it sets, except as the key of a
// member read such as el[key]; reflection on an element, such as Reflect or
// Object.values; a write to a member of an imported name, such as
// Figure.Frame = Wrap; a module that imports itself, whose components then
// pass as another module's; another file beside BottomTitle.jsx, such as a
// BottomTitle.ts that the bundler tries first for the path with no
// extension, since the scan reads the path, not the file it resolves to;
// require reached as a member, such as
// module.require; another module that changes what this one exports or
// passes as a prop; code that changes how JavaScript itself behaves, such
// as a Proxy, Symbol.species or another well-known symbol, a write to a
// built-in prototype, eval or new Function; and axes other than XAxis and
// YAxis, such as CartesianAxis and the polar axes. No chart file takes any
// of these routes.
//
// What it passes but CI can't build: a module path only a case-insensitive
// file system resolves, such as one whose K is a Kelvin sign, which CI's
// ubuntu-24.04 runner can't find; and Vite's import.meta.glob(), which
// Next's build leaves undefined, so a call at module scope fails the static
// export and any other throws in the browser before it loads anything; and
// createRequire() from node:module, which Next's build can't bundle for a
// client component, and whose require it can't resolve elsewhere from a
// path the scan can't spell.
const AXIS_COMPONENTS = new Set(["XAxis", "YAxis"]);
const COLOUR_KEY = /(?:fill|stroke|colou?r|background)$/i;
const KIT_NAMES = new Set([
  "AXIS_PROPS",
  "AXIS_STYLE",
  "AXIS_LABEL_STYLE",
  "GRID_STYLE",
]);
const KIT_MODULE = join(process.cwd(), "src", "charts", "kitTheme");
// The one title content a label may take: BottomTitle, which hands Recharts'
// own Label every prop the label has, plus the width it may wrap to.
const TITLE_MODULE = join(process.cwd(), "src", "charts", "BottomTitle");
// What ui-kit's chart entry exports. Its root entry shares these objects.
const UI_KIT_CHART_NAMES = new Set(Object.keys(UI_KIT_CHARTS));
// A string names recharts, ui-kit or the kit's module wherever the name
// stands whole in it: "recharts/lib/…", "../node_modules/recharts" and
// "Recharts" name recharts, and "./compareCharts.js" doesn't.
const whole = (name) => new RegExp(`(?:^|[^\\w$-])${name}(?:[^\\w$-]|$)`, "i");
const NAMES_RECHARTS = whole("recharts");
const NAMES_UI_KIT = whole("ui-kit");
const NAMES_KIT_MODULE = whole("kitTheme");
// The package's own name, or one of its entries, such as
// @policyengine/ui-kit/layout.
const UI_KIT_PATH = /^@policyengine\/ui-kit(?:\/[\w.-]+)*$/;
// Where a sample with no file of its own reads from: beside kitTheme.js.
const SAMPLE_FILE = join(process.cwd(), "src", "charts", "sample.jsx");
// A prop on an axis that can paint it and that no kit setting covers.
const paints = (key) =>
  key === null ||
  ["children", "className", "style", "tickTextProps"].includes(key) ||
  COLOUR_KEY.test(key);
// The keys each object may set besides its kit spread: text layout for tick
// text and a title's style, a title's placement, and an axis line's width
// and dashes.
const TICK_KEYS = new Set([
  "fontSize",
  "fontWeight",
  "fontFamily",
  "fontStyle",
  "letterSpacing",
  "dx",
  "dy",
  "angle",
  "textAnchor",
  "verticalAnchor",
  "width",
]);
const TITLE_STYLE_KEYS = new Set([
  "fontSize",
  "fontWeight",
  "fontFamily",
  "fontStyle",
  "letterSpacing",
  "textAnchor",
]);
const LABEL_KEYS = new Set([
  "value",
  "position",
  "offset",
  "angle",
  "dx",
  "dy",
  "textAnchor",
  "style",
]);
const AXIS_LINE_KEYS = new Set(["stroke", "strokeWidth", "strokeDasharray"]);
const KIT = Symbol("AXIS_PROPS");

const isName = (node, name) =>
  node?.type === "Identifier" && node.name === name;
const isMember = (node, object, property) =>
  node?.type === "MemberExpression" &&
  !node.computed &&
  isName(node.object, object) &&
  isName(node.property, property);
const isFalse = (node) => node?.type === "Literal" && node.value === false;
const isNoTitle = (node) =>
  isFalse(node) ||
  (node?.type === "Literal" && node.value === null) ||
  isName(node, "undefined");
const keyName = (property) =>
  property.computed ? null : (property.key.name ?? property.key.value);
// A plain key: value pair, not a getter, method or computed key.
const plainProperty = (property, keys) =>
  property.type === "Property" &&
  property.kind === "init" &&
  !property.method &&
  keys.has(keyName(property));
// An import's name, string names such as { "XAxis" as Axis } included.
const importedName = (specifier) =>
  specifier.imported?.name ?? specifier.imported?.value;

export function axisProblems(source, file = SAMPLE_FILE) {
  const ast = parseModule(source);
  const text = (node) => source.slice(...node.range);
  // Problems that belong to the module, not one axis.
  const moduleProblems = [];
  const flag = (node, name, problem) => {
    const { line } = node.loc.start;
    const text = `${line}: ${problem}`;
    if (moduleProblems.some((found) => found.problems[0] === text)) return;
    moduleProblems.push({ line, name, problems: [text] });
  };
  const parents = new Map();
  const link = (node, parent) => {
    if (!node || typeof node.type !== "string") return;
    parents.set(node, parent);
    for (const [key, value] of Object.entries(node)) {
      if (key === "loc" || key === "range") continue;
      if (Array.isArray(value)) value.forEach((child) => link(child, node));
      else if (value && typeof value === "object") link(value, node);
    }
  };
  link(ast, null);

  // The names the module's recharts import binds, and which of them are
  // XAxis and YAxis. The scan reads recharts imported one way,
  // import { XAxis, … } from "recharts", each name as itself.
  const rechartsLocals = new Set();
  const axisLocals = new Set();
  // The kit's names, imported from kitTheme under their own names.
  const kitImports = new Set();
  const fromKit = (path) =>
    /^\.\.?\//.test(path) &&
    resolvePath(dirname(file), path).replace(/\.js$/, "") === KIT_MODULE;
  const isKitFile = file.replace(/\.js$/, "") === KIT_MODULE;
  // BottomTitle.jsx itself, written with no extension or with .jsx; a
  // BottomTitle.js would be another file.
  const fromTitle = (path) =>
    /^\.\.?\//.test(path) &&
    [TITLE_MODULE, `${TITLE_MODULE}.jsx`].includes(
      resolvePath(dirname(file), path),
    );
  // BottomTitle, default-imported from src/charts/BottomTitle under its own
  // name.
  const titleImports = new Set();
  // Module-level constants, so tick={SMALL_TICK} reads SMALL_TICK's value.
  const constants = new Map();
  // Whether the module loads recharts or the kit, so draws a chart.
  let drawsCharts = false;
  for (const statement of ast.body) {
    if (statement.type === "ImportDeclaration") {
      const source = statement.source.value;
      if (source === "recharts" || fromKit(source)) drawsCharts = true;
      // kitTheme by another path, such as "./KitTheme" or "./kitTheme.js?raw",
      // could load the kit's objects where the scan doesn't look.
      if (NAMES_KIT_MODULE.test(source) && !fromKit(source)) {
        flag(
          statement,
          "kitTheme",
          "imports kitTheme by a path the scan doesn't read",
        );
      }
      // ui-kit's root entry shares the chart entry's objects, and a path into
      // its build reaches them under other names, so outside kitTheme.js a
      // ui-kit import takes only names the chart entry doesn't export.
      if (NAMES_UI_KIT.test(source) && !isKitFile) {
        if (!UI_KIT_PATH.test(source)) {
          flag(
            statement,
            "ui-kit",
            "imports ui-kit by a path the scan doesn't read",
          );
        } else if (
          /^@policyengine\/ui-kit\/charts(?:\/|$)/.test(source) ||
          statement.specifiers.some(
            (specifier) =>
              specifier.type !== "ImportSpecifier" ||
              UI_KIT_CHART_NAMES.has(importedName(specifier)),
          )
        ) {
          flag(statement, "ui-kit", "imports the kit's objects past kitTheme");
        }
      }
      for (const specifier of statement.specifiers) {
        const local = specifier.local.name;
        if (
          fromTitle(source) &&
          specifier.type === "ImportDefaultSpecifier" &&
          local === "BottomTitle"
        ) {
          titleImports.add(local);
        }
        if (source === "recharts") {
          rechartsLocals.add(local);
          // A namespace, default or renamed import, such as
          // { default as Recharts }, draws axes under names the scan
          // doesn't read.
          if (
            specifier.type !== "ImportSpecifier" ||
            importedName(specifier) !== local
          ) {
            flag(specifier, local, `imports recharts as ${local}`);
          } else if (AXIS_COMPONENTS.has(local)) {
            axisLocals.add(local);
          }
        }
        if (
          fromKit(statement.source.value) &&
          specifier.type === "ImportSpecifier" &&
          importedName(specifier) === local &&
          KIT_NAMES.has(local)
        ) {
          kitImports.add(local);
        } else if (
          fromKit(statement.source.value) &&
          (specifier.type !== "ImportSpecifier" ||
            KIT_NAMES.has(importedName(specifier)))
        ) {
          // Kit objects under another name could change where the scan
          // doesn't look.
          flag(specifier, local, `imports the kit as ${local}`);
        }
      }
    }
    const declaration =
      statement.type === "ExportNamedDeclaration"
        ? statement.declaration
        : statement;
    if (
      declaration?.type === "VariableDeclaration" &&
      declaration.kind === "const"
    ) {
      for (const declarator of declaration.declarations) {
        if (declarator.id.type === "Identifier" && declarator.init) {
          constants.set(declarator.id.name, declarator.init);
        }
      }
    }
  }
  // A tag naming a component of this module: a component tag, or a member
  // tag, whose root name no import binds, or one the module binds again. JSX
  // makes a tag a string, such as "div", only when it starts with a to z or
  // holds a "-", so <Wrap>, <_Wrap> and <écrin> each name a component. React
  // hands such a component the element's props and children, which its code
  // could change.
  const imported = new Set(
    ast.body
      .filter((statement) => statement.type === "ImportDeclaration")
      .flatMap((statement) => statement.specifiers)
      .map((specifier) => specifier.local.name),
  );
  const ownComponent = (element) => {
    let name = element?.openingElement?.name;
    if (!name || name.type === "JSXNamespacedName") return false;
    if (
      name.type === "JSXIdentifier" &&
      (/^[a-z]/.test(name.name) || name.name.includes("-"))
    ) {
      return false;
    }
    while (name.type === "JSXMemberExpression") name = name.object;
    return !imported.has(name.name) || bound.get(name.name) !== 1;
  };
  // Every name the module binds, to find one bound twice.
  const bound = new Map();
  const bindings = new Map();
  const bind = (pattern) => {
    if (!pattern) return;
    if (pattern.type === "Identifier") {
      bound.set(pattern.name, (bound.get(pattern.name) ?? 0) + 1);
      bindings.set(pattern.name, [
        ...(bindings.get(pattern.name) ?? []),
        pattern,
      ]);
      // label={undefined} reads as no title only while undefined means it.
      if (pattern.name === "undefined") {
        flag(pattern, "undefined", "binds undefined");
      }
    } else if (pattern.type === "ObjectPattern") {
      pattern.properties.forEach((property) =>
        bind(
          property.type === "RestElement" ? property.argument : property.value,
        ),
      );
    } else if (pattern.type === "ArrayPattern") {
      pattern.elements.forEach(bind);
    } else if (pattern.type === "RestElement") {
      bind(pattern.argument);
    } else if (pattern.type === "AssignmentPattern") {
      bind(pattern.left);
    }
  };
  walk(ast, (node) => {
    if (node.type === "VariableDeclarator") bind(node.id);
    if (/^(?:Function|ArrowFunction|Class)/.test(node.type)) {
      bind(node.id);
      node.params?.forEach(bind);
    }
    if (node.type === "CatchClause") bind(node.param);
    if (/^Import\w*Specifier$/.test(node.type)) bind(node.local);
  });

  // Each place an identifier reads a name, not where it declares one or
  // names a property.
  const isReference = (node) => {
    const parent = parents.get(node);
    switch (parent?.type) {
      case "VariableDeclarator":
        return parent.id !== node;
      case "MemberExpression":
        return parent.object === node || parent.computed;
      case "Property":
      case "PropertyDefinition":
      case "MethodDefinition":
        return (
          parent.value === node || (parent.computed && parent.key === node)
        );
      case "ImportSpecifier":
      case "ImportDefaultSpecifier":
      case "ImportNamespaceSpecifier":
      case "LabeledStatement":
      case "BreakStatement":
      case "ContinueStatement":
        return false;
      // export { XAxis } from "recharts" names another module's export.
      case "ExportSpecifier":
        return parent.local === node && !parents.get(parent)?.source;
      case "FunctionDeclaration":
      case "FunctionExpression":
      case "ArrowFunctionExpression":
        return parent.id !== node && !parent.params.includes(node);
      case "ClassDeclaration":
      case "ClassExpression":
        return parent.id !== node;
      case "CatchClause":
        return parent.param !== node;
      default:
        return Boolean(parent);
    }
  };
  const references = [];
  walk(ast, (node) => {
    if (node.type === "Identifier" && isReference(node)) references.push(node);
  });

  // A kit name bound again, as a parameter or a local, could stand for the
  // kit's object wherever the scan reads it as the other binding.
  for (const name of [...kitImports, ...titleImports]) {
    if (bound.get(name) > 1) {
      flag(
        bindings
          .get(name)
          .find((node) => !/^Import/.test(parents.get(node)?.type)),
        name,
        `binds ${name} again, so the scan can't tell its uses apart`,
      );
    }
  }
  // The kit's names and module constants the scan can follow: bound once,
  // and every use where its value stays readable.
  const tracked = new Set(
    [...kitImports, ...titleImports, ...constants.keys()].filter(
      (name) => bound.get(name) === 1,
    ),
  );
  // A value rendered where it stands: a child of a rendered element, the
  // return value or arrow body of a function that renders, or a branch or
  // item of one. An element stored in a variable, passed to a call or set on
  // an object hands its props to code the scan doesn't follow. With inProps
  // false, an element passed as another element's prop doesn't count either.
  const rendered = (node, inProps = true) => {
    const parent = parents.get(node);
    switch (parent?.type) {
      case "JSXElement":
        return (
          !ownComponent(parent) &&
          parent.openingElement !== node &&
          rendered(parent, inProps)
        );
      case "JSXFragment":
      case "ConditionalExpression":
      case "LogicalExpression":
      case "ArrayExpression":
        return parent.test !== node && rendered(parent, inProps);
      case "JSXExpressionContainer":
        return parents.get(parent)?.type === "JSXAttribute"
          ? inProps && takesProps(owner(parents.get(parent)), inProps)
          : rendered(parent, inProps);
      case "ReturnStatement": {
        let fn = parent;
        while (fn && !/Function/.test(fn.type)) fn = parents.get(fn);
        return renders(fn, inProps);
      }
      case "ArrowFunctionExpression":
        return parent.body === node && renders(parent, inProps);
      // ids?.map(…) wraps its call in a chain.
      case "ChainExpression":
        return rendered(parent, inProps);
      default:
        return false;
    }
  };
  // A function whose return value React renders: a function declaration, a
  // function a variable holds or the module exports, a class's render
  // method, or the callback of a .map() rendered where it stands. Any other
  // callback, and a function passed as a child or prop, hands its return
  // value to code that calls it, and a getter or another method renders
  // nothing the scan can follow.
  const renders = (fn, inProps) => {
    if (!fn) return false;
    if (fn.type === "FunctionDeclaration") return true;
    const parent = parents.get(fn);
    switch (parent?.type) {
      case "VariableDeclarator":
        return parent.init === fn;
      case "ExportDefaultDeclaration":
        return true;
      case "MethodDefinition":
        return (
          parent.kind === "method" &&
          !parent.static &&
          keyName(parent) === "render"
        );
      case "CallExpression":
        return (
          parent.arguments[0] === fn &&
          parent.callee.type === "MemberExpression" &&
          !parent.callee.computed &&
          isName(parent.callee.property, "map") &&
          rendered(parent, inProps)
        );
      default:
        return false;
    }
  };
  // The element a JSX attribute sits on.
  const owner = (attribute) => parents.get(parents.get(attribute));
  // Whether an element's props stay where the scan reads them: it is rendered
  // where it stands, and its tag isn't a component of this module.
  const takesProps = (element, inProps = true) =>
    !ownComponent(element) && rendered(element, inProps);
  const followed = (expression) => {
    const parent = parents.get(expression);
    const grandparent = parents.get(parent);
    switch (parent?.type) {
      case "JSXExpressionContainer":
        return (
          grandparent?.type === "JSXAttribute" && takesProps(owner(grandparent))
        );
      case "JSXSpreadAttribute":
        return takesProps(owner(parent));
      case "SpreadElement":
      case "Property":
        return (
          (parent.type === "SpreadElement" || parent.value === expression) &&
          grandparent?.type === "ObjectExpression" &&
          followed(grandparent)
        );
      case "ConditionalExpression":
        return parent.test === expression || followed(parent);
      case "LogicalExpression":
      case "ChainExpression":
        return followed(parent);
      // A tag function or Symbol.hasInstance receives the value itself.
      case "TemplateLiteral":
        return grandparent?.type !== "TaggedTemplateExpression";
      case "BinaryExpression":
        return parent.operator !== "instanceof";
      case "VariableDeclarator":
        return (
          parent.init === expression &&
          parent.id.type === "Identifier" &&
          constants.has(parent.id.name) &&
          tracked.has(parent.id.name)
        );
      default:
        return false;
    }
  };
  const escapes = new Map();
  for (let changed = true; changed; ) {
    changed = false;
    for (const node of references) {
      if (!tracked.has(node.name)) continue;
      let top = node;
      while (
        parents.get(top)?.type === "MemberExpression" &&
        parents.get(top).object === top
      ) {
        top = parents.get(top);
      }
      if (!followed(top)) {
        tracked.delete(node.name);
        escapes.set(node.name, node);
        changed = true;
      }
    }
  }
  for (const [name, node] of escapes) {
    if (kitImports.has(name) || titleImports.has(name)) {
      flag(node, name, `${name} goes where the scan can't follow it`);
    }
  }
  // Axes the scan would miss: an axis component used outside a JSX tag.
  for (const node of references) {
    if (axisLocals.has(node.name)) {
      flag(
        node,
        node.name,
        `${node.name} is used where the scan can't follow it`,
      );
    }
  }
  // An axis tag takes one form, <XAxis>. Any tag rooted in an axis or another
  // recharts name, such as <XAxis.type>, draws what the scan can't read.
  walk(ast, (node) => {
    if (node.type !== "JSXMemberExpression") return;
    if (parents.get(node)?.type === "JSXMemberExpression") return;
    // A paired tag names its element twice; read the opening tag.
    if (parents.get(node)?.type === "JSXClosingElement") return;
    let root = node.object;
    while (root.type === "JSXMemberExpression") root = root.object;
    if (
      root.type === "JSXIdentifier" &&
      (AXIS_COMPONENTS.has(root.name) || rechartsLocals.has(root.name))
    ) {
      flag(node, root.name, `${text(node)} draws what the scan can't read`);
    }
  });
  // recharts has no exports map, so recharts/lib/cartesian/XAxis loads too,
  // and so does a path into node_modules/recharts.
  const loadsRecharts = (path) =>
    typeof path === "string" && NAMES_RECHARTS.test(path);
  // A module path written out: a string, or a template with no ${}.
  const staticPath = (node) =>
    node?.type === "Literal" && typeof node.value === "string"
      ? node.value
      : node?.type === "TemplateLiteral" && node.expressions.length === 0
        ? (node.quasis[0].value.cooked ?? null)
        : null;
  // Every value the module gives each name, so a key held in a variable is
  // read: const key = "props" makes el[key] read props. A name takes a value
  // by =, by a default value, or by destructuring a literal array or object,
  // as const [key] = ["props"] does.
  const values = new Map();
  const give = (name, value) =>
    values.set(name, [...(values.get(name) ?? []), value]);
  // A key the scan matches as written: a name or a string, not computed.
  const plainKey = (property) =>
    property.type === "Property" &&
    !property.computed &&
    (property.key.type === "Identifier" ||
      (property.key.type === "Literal" &&
        typeof property.key.value === "string"));
  // Whether the scan can match each name a pattern binds to the value a
  // literal gives it: no spread or rest, every key plain, and in the literal
  // no getter, method, __proto__ or key written twice.
  const readsInFull = (pattern, value) => {
    if (pattern.type === "ArrayPattern") {
      return (
        !pattern.elements.some((element) => element?.type === "RestElement") &&
        !value.elements.some((element) => element?.type === "SpreadElement")
      );
    }
    const keys = value.properties.map(
      (item) => plainKey(item) && keyName(item),
    );
    return (
      pattern.properties.every(plainKey) &&
      value.properties.every(
        (item) =>
          plainKey(item) &&
          item.kind === "init" &&
          !item.method &&
          keyName(item) !== "__proto__",
      ) &&
      new Set(keys).size === keys.length
    );
  };
  const givePattern = (pattern, value) => {
    if (!pattern || !value) return;
    if (
      ((pattern.type === "ArrayPattern" && value.type === "ArrayExpression") ||
        (pattern.type === "ObjectPattern" &&
          value.type === "ObjectExpression")) &&
      !readsInFull(pattern, value)
    ) {
      flag(
        pattern,
        "destructuring",
        "destructures a literal the scan can't read in full",
      );
      return;
    }
    if (pattern.type === "Identifier") give(pattern.name, value);
    else if (pattern.type === "AssignmentPattern") {
      givePattern(pattern.left, value);
    } else if (
      pattern.type === "ArrayPattern" &&
      value.type === "ArrayExpression"
    ) {
      pattern.elements.forEach((element, index) =>
        givePattern(element, value.elements[index]),
      );
    } else if (
      pattern.type === "ObjectPattern" &&
      value.type === "ObjectExpression"
    ) {
      for (const property of pattern.properties) {
        if (property.type !== "Property" || keyName(property) === null) {
          continue;
        }
        const match = value.properties.find(
          (item) =>
            item.type === "Property" && keyName(item) === keyName(property),
        );
        if (match) givePattern(property.value, match.value);
      }
    }
  };
  // Names a compound assignment such as += builds up, with what each adds,
  // and names an = builds from themselves, as key = key + "s" does; the scan
  // doesn't spell what they end up holding.
  const built = new Map();
  const readsItself = (node) => {
    let found = false;
    walk(node.right, (inner) => {
      if (isName(inner, node.left.name) && isReference(inner)) found = true;
    });
    return found;
  };
  walk(ast, (node) => {
    if (node.type === "VariableDeclarator") givePattern(node.id, node.init);
    else if (node.type === "AssignmentPattern") {
      givePattern(node.left, node.right);
    } else if (node.type === "AssignmentExpression") {
      if (node.operator === "=") givePattern(node.left, node.right);
      if (
        node.left.type === "Identifier" &&
        (node.operator !== "=" || readsItself(node))
      ) {
        built.set(node.left.name, [
          ...(built.get(node.left.name) ?? []),
          node.right,
        ]);
      }
    }
  });
  // The strings an expression can spell from the module's own text: a
  // string, a template, a + of two, or a variable given one of those. With
  // loose set, a part the scan can't spell stands as \0, so "x" + "props"
  // still spells props around it.
  const UNREAD = "\u0000";
  // Each + or template with more spellings than the scan keeps fails, since
  // one it drops could spell anything.
  const cut = new Set();
  const capped = (node, spellings) => {
    const distinct = [...new Set(spellings)];
    if (distinct.length > 256) cut.add(node);
    return distinct.slice(0, 256);
  };
  const spelled = (node, seen = new Set(), loose = false) => {
    const unread = loose ? [UNREAD] : [];
    if (node?.type === "Literal" && typeof node.value === "string") {
      return [node.value];
    }
    if (node?.type === "TemplateLiteral") {
      return capped(
        node,
        node.quasis.reduce(
          (heads, quasi, index) => {
            const tails = [quasi.value.cooked ?? quasi.value.raw].flatMap(
              (cooked) =>
                index < node.expressions.length
                  ? spelled(node.expressions[index], new Set(seen), loose).map(
                      (part) => cooked + part,
                    )
                  : [cooked],
            );
            return capped(
              node,
              heads.flatMap((head) => tails.map((tail) => head + tail)),
            );
          },
          [""],
        ),
      );
    }
    if (node?.type === "BinaryExpression" && node.operator === "+") {
      const right = spelled(node.right, new Set(seen), loose);
      return capped(
        node,
        spelled(node.left, new Set(seen), loose).flatMap((left) =>
          right.map((tail) => left + tail),
        ),
      );
    }
    if (node?.type === "ConditionalExpression") {
      return [node.consequent, node.alternate].flatMap((branch) =>
        spelled(branch, new Set(seen), loose),
      );
    }
    if (node?.type === "LogicalExpression") {
      return [node.left, node.right].flatMap((side) =>
        spelled(side, new Set(seen), loose),
      );
    }
    if (node?.type === "SequenceExpression") {
      return spelled(node.expressions.at(-1), seen, loose);
    }
    if (node?.type === "AssignmentExpression" && node.operator === "=") {
      return spelled(node.right, seen, loose);
    }
    if (node?.type === "Identifier" && !seen.has(node.name)) {
      seen.add(node.name);
      const given = (values.get(node.name) ?? []).flatMap((value) =>
        spelled(value, new Set(seen), loose),
      );
      return given.length > 0 ? [...new Set(given)] : unread;
    }
    return unread;
  };
  // Whether an expression leans on a string built up by +=, so may spell
  // anything. A counter such as i += 1 holds no string.
  const buildsString = (name) =>
    built.has(name) &&
    [{ type: "Identifier", name }, ...built.get(name)].some(
      (part) => spelled(part).length > 0,
    );
  const leansOnBuilt = (node, seen = new Set()) => {
    let found = false;
    walk(node, (inner) => {
      if (
        found ||
        inner.type !== "Identifier" ||
        !isReference(inner) ||
        seen.has(inner.name)
      ) {
        return;
      }
      seen.add(inner.name);
      found =
        buildsString(inner.name) ||
        (values.get(inner.name) ?? []).some((value) =>
          leansOnBuilt(value, seen),
        );
    });
    return found;
  };
  const spellsProps = (node) =>
    spelled(node).includes("props") || leansOnBuilt(node);
  // Whether a string is the path a load names: the source of an import or
  // export, or the path an import() or require() takes. Each such load is
  // checked as a load. A template's parts stand for the template.
  const loadPath = (node) => {
    const string = node.type === "TemplateElement" ? parents.get(node) : node;
    const parent = parents.get(string);
    return (
      (/^(?:Import|Export\w*)Declaration$|^ImportExpression$/.test(
        parent?.type,
      ) &&
        parent.source === string) ||
      (parent?.type === "CallExpression" &&
        isName(parent.callee, "require") &&
        parent.arguments[0] === string)
    );
  };
  // The strings the module writes: each string, template and regular
  // expression, and each + or template of them, spelled loosely.
  const written = [];
  walk(ast, (node) => {
    if (node.type === "Literal" && typeof node.value === "string") {
      written.push([node, [node.value]]);
    } else if (node.type === "Literal" && node.regex) {
      written.push([node, [node.regex.pattern]]);
    } else if (node.type === "TemplateElement") {
      written.push([node, [node.value.cooked ?? node.value.raw]]);
    } else if (
      (node.type === "TemplateLiteral" && node.expressions.length > 0) ||
      (node.type === "BinaryExpression" && node.operator === "+")
    ) {
      written.push([node, spelled(node, new Set(), true)]);
    }
  });
  for (const [node, strings] of written) {
    const load = loadPath(node);
    const named = load ? [] : strings;
    const names = (pattern) => named.some((s) => pattern.test(s));
    // A string naming recharts or the kit outside an import, such as one
    // handed to createRequire()'s require, loads what the scan can't follow.
    if (names(NAMES_RECHARTS)) {
      flag(node, "recharts", "names recharts where the scan can't follow it");
    }
    if (names(NAMES_UI_KIT)) {
      flag(node, "ui-kit", "names ui-kit where the scan can't follow it");
    }
    if (names(NAMES_KIT_MODULE)) {
      flag(node, "kitTheme", "names kitTheme where the scan can't follow it");
    }
    // Chart code takes its props as parameters, so a string spelling props
    // could only read an element's props. A key holds no whitespace, so prose
    // such as "sets chart props" can't be the key props.
    if (
      drawsCharts &&
      named.some((s) => !/\s/.test(s) && s.includes("props"))
    ) {
      flag(node, "props", "spells props, which can read an element's props");
    }
    if (drawsCharts && strings.includes("map")) {
      flag(node, "map", "uses the name map other than as a .map() call");
    }
  }
  walk(ast, (node) => {
    // A module loaded at run time is one the scan doesn't follow: any
    // import() in a module that draws charts, and anywhere an import() of a
    // path not written out or naming the kit. Next's dynamic() loads the app
    // shell this way, from a module that draws none.
    if (node.type === "ImportExpression") {
      const path = staticPath(node.source);
      if (loadsRecharts(path)) {
        flag(node, "recharts", "loads recharts where the scan can't follow it");
      } else if (
        drawsCharts ||
        path === null ||
        NAMES_UI_KIT.test(path) ||
        NAMES_KIT_MODULE.test(path)
      ) {
        flag(
          node,
          "import",
          "loads a module with import(), which the scan doesn't follow",
        );
      }
    }
    if (node.type === "Identifier" && node.name === "require") {
      const call = parents.get(node);
      if (
        call?.type === "CallExpression" &&
        call.callee === node &&
        loadsRecharts(staticPath(call.arguments[0]))
      ) {
        flag(node, "recharts", "loads recharts where the scan can't follow it");
      } else if (isReference(node)) {
        flag(node, "require", "uses require, which the scan doesn't follow");
      }
    }
    if (
      (/^Export(?:Named|All)Declaration$/.test(node.type) &&
        loadsRecharts(node.source?.value)) ||
      (node.type === "ImportDeclaration" &&
        loadsRecharts(node.source.value) &&
        node.source.value !== "recharts")
    ) {
      flag(node, "recharts", "loads recharts where the scan can't follow it");
    }
    if (
      /^Export(?:Named|All)Declaration$/.test(node.type) &&
      (NAMES_UI_KIT.test(node.source?.value ?? "") ||
        NAMES_KIT_MODULE.test(node.source?.value ?? ""))
    ) {
      flag(node, "kit", "re-exports the kit where the scan can't follow it");
    }
    // A .map() counts as rendering its callback only while map means an
    // array's: the name used any other way, as a key, a binding or a member
    // that isn't called, could give the module a map of its own.
    if (drawsCharts && node.type === "Identifier" && node.name === "map") {
      const member = parents.get(node);
      const called =
        member?.type === "MemberExpression" &&
        member.property === node &&
        !member.computed &&
        parents.get(member)?.type === "CallExpression" &&
        parents.get(member).callee === member;
      if (!called) {
        flag(node, "map", "uses the name map other than as a .map() call");
      }
    }
    // A JSX attribute named map hands a component a map of its own.
    if (
      drawsCharts &&
      node.type === "JSXIdentifier" &&
      node.name === "map" &&
      parents.get(node)?.type === "JSXAttribute"
    ) {
      flag(node, "map", "uses the name map other than as a .map() call");
    }
    // An element's props, read back, are values the scan can't follow.
    if (
      drawsCharts &&
      ((node.type === "MemberExpression" &&
        (node.computed
          ? spellsProps(node.property)
          : isName(node.property, "props"))) ||
        (node.type === "Property" &&
          parents.get(node)?.type === "ObjectPattern" &&
          (node.computed ? spellsProps(node.key) : keyName(node) === "props")))
    ) {
      flag(
        node,
        "props",
        "reads an element's props, which the scan can't follow",
      );
    }
  });

  for (const node of cut) {
    flag(node, "spelling", "spells more strings than the scan reads");
  }
  const trusted = new Set(
    [...kitImports, ...titleImports].filter((name) => tracked.has(name)),
  );
  const isKit = (node, name) => isName(node, name) && trusted.has(name);
  const isKitMember = (node, object, property) =>
    isMember(node, object, property) && trusted.has(object);
  // A module constant's value, when the scan can follow it.
  const resolve = (node, seen = new Set()) => {
    if (
      node?.type !== "Identifier" ||
      !constants.has(node.name) ||
      !tracked.has(node.name)
    ) {
      return node;
    }
    if (seen.has(node.name)) return node;
    seen.add(node.name);
    return resolve(constants.get(node.name), seen);
  };
  const axisName = (name) =>
    name.type === "JSXIdentifier" && AXIS_COMPONENTS.has(name.name)
      ? name.name
      : undefined;

  // An object that spreads one of allowed and otherwise sets only keys.
  const plainObject = (node, allowed, keys) =>
    node?.type === "ObjectExpression" &&
    node.properties.every((property) =>
      property.type === "SpreadElement"
        ? allowed(resolve(property.argument))
        : plainProperty(property, keys),
    ) &&
    node.properties.some(
      (property) =>
        property.type === "SpreadElement" &&
        allowed(resolve(property.argument)),
    );
  const kitTick = (node) =>
    isKit(node, "AXIS_STYLE") ||
    isKitMember(node, "AXIS_PROPS", "tick") ||
    plainObject(node, kitTick, TICK_KEYS);
  const kitTitleStyle = (node) =>
    isKit(node, "AXIS_LABEL_STYLE") ||
    plainObject(node, kitTitleStyle, TITLE_STYLE_KEYS);
  const CHECKS = {
    axisLine: [
      "an axis line in GRID_STYLE.stroke, or none",
      (node) =>
        isFalse(node) ||
        isKitMember(node, "AXIS_PROPS", "axisLine") ||
        (node?.type === "ObjectExpression" &&
          node.properties.every((property) =>
            property.type === "SpreadElement"
              ? isKitMember(
                  resolve(property.argument),
                  "AXIS_PROPS",
                  "axisLine",
                )
              : plainProperty(property, AXIS_LINE_KEYS) &&
                (keyName(property) !== "stroke" ||
                  isKitMember(resolve(property.value), "GRID_STYLE", "stroke")),
          ) &&
          node.properties.some(
            (property) =>
              property.type === "SpreadElement" ||
              keyName(property) === "stroke",
          )),
    ],
    tickLine: [
      "no tick marks",
      (node) => isFalse(node) || isKitMember(node, "AXIS_PROPS", "tickLine"),
    ],
    tick: [
      "tick text in AXIS_STYLE, or none",
      (node) => isFalse(node) || kitTick(node),
    ],
    label: [
      "a title in AXIS_LABEL_STYLE",
      (node) =>
        isNoTitle(node) ||
        (node?.type === "ObjectExpression" &&
          node.properties.every(
            (property) =>
              (plainProperty(property, LABEL_KEYS) ||
                plainProperty(property, new Set(["content"]))) &&
              (keyName(property) === "style"
                ? kitTitleStyle(resolve(property.value))
                : keyName(property) === "content"
                  ? isKit(property.value, "BottomTitle")
                  : keyName(property) !== "value" ||
                    !/^JSX/.test(property.value.type)),
          ) &&
          node.properties.some((property) => keyName(property) === "style")),
    ],
  };
  const checked = (key) => Object.hasOwn(CHECKS, key);

  const axes = [];
  walk(ast, (element) => {
    if (element.type !== "JSXElement") return;
    const node = element.openingElement;
    const name = axisName(node.name);
    if (!name) return;
    const line = node.loc.start.line;
    // Props that can paint the axis and that no kit setting covers.
    const painted = [];
    // Each checked prop's final value: KIT from AXIS_PROPS, or the
    // expression an attribute sets.
    const props = new Map();
    // A spread the scan can't read could set any prop, before or after.
    let unread = false;
    const spread = (argument) => {
      const value = resolve(argument);
      if (isKit(value, "AXIS_PROPS")) {
        for (const key of ["axisLine", "tickLine", "tick"]) props.set(key, KIT);
      } else if (value?.type === "ObjectExpression") {
        for (const property of value.properties) {
          const key = property.type === "Property" ? keyName(property) : null;
          if (property.type === "SpreadElement") spread(property.argument);
          else if (key === null || property.kind !== "init") unread = true;
          else if (checked(key)) props.set(key, resolve(property.value));
          else if (paints(key)) painted.push(key);
        }
      } else {
        unread = true;
      }
    };
    for (const attribute of node.attributes) {
      if (attribute.type === "JSXSpreadAttribute") {
        spread(attribute.argument);
        continue;
      }
      if (attribute.name.type === "JSXNamespacedName") {
        painted.push(text(attribute.name));
        continue;
      }
      const key = attribute.name.name;
      if (!checked(key)) {
        if (paints(key)) painted.push(key);
        continue;
      }
      const { value } = attribute;
      props.set(
        key,
        value === null
          ? { type: "Literal", value: true, raw: "true" }
          : value.type === "JSXExpressionContainer"
            ? resolve(value.expression)
            : value,
      );
    }
    const problems = painted.map(
      (key) => `${line}: ${name} sets ${key}, which can paint the axis`,
    );
    // Code that receives an axis, such as cloneElement() or Recharts'
    // <Customized>, can change its props.
    if (!rendered(element, false)) {
      problems.push(`${line}: ${name} isn't rendered where it stands`);
    }
    if (unread) {
      problems.push(`${line}: ${name} takes a spread the scan can't read`);
    } else {
      for (const [key, [wanted, passes]] of Object.entries(CHECKS)) {
        const value = props.get(key);
        // An axis with no title draws none; every other prop has a default
        // that Recharts draws in #666.
        if (value === undefined && key === "label") continue;
        if (value === KIT) continue;
        if (value === undefined) {
          problems.push(`${line}: ${name} has no ${key}, so not ${wanted}`);
        } else if (!passes(value)) {
          problems.push(
            `${line}: ${name} ${key}=${value.range ? text(value) : value.raw}, not ${wanted}`,
          );
        }
      }
    }
    // A child of a paired tag, such as a <Label>, draws what the scan can't read.
    const child = element.children.find(
      (item) =>
        !(item.type === "JSXText" && !item.value.trim()) &&
        item.expression?.type !== "JSXEmptyExpression",
    );
    if (child) {
      problems.push(`${line}: ${name} has a child the scan can't read`);
    }
    axes.push({ line, name, problems });
  });
  // Sort is stable, so an axis keeps its place before its module's problems.
  return [...axes, ...moduleProblems].sort((a, b) => a.line - b.line);
}

describe("chart axes", () => {
  it("the axis scan reads each axis's final props", () => {
    const sample = [
      'import { AXIS_LABEL_STYLE, AXIS_PROPS, AXIS_STYLE, GRID_STYLE } from "./kitTheme";',
      'import { XAxis, YAxis } from "recharts";',
      "// Each line below is the one its expectation names.",
      "const SMALL = { ...AXIS_STYLE, fontSize: 11 };",
      "const INKED = { ...AXIS_STYLE, fill: TEXT.primary };",
      "const a = () => <XAxis {...AXIS_PROPS} tick={SMALL} />;",
      "const b = () => <XAxis axisLine={true} tickLine={false} />;",
      "const c = () => <YAxis {...AXIS_PROPS} axisLine />;",
      "const d = () => <YAxis {...AXIS_PROPS} tickLine={true} />;",
      "const e = () => <XAxis {...AXIS_PROPS} tick={{ fontSize: 11 }} />;",
      "const f = () => <XAxis {...AXIS_PROPS} tick={INKED} />;",
      "const g = () => <XAxis axisLine={true} {...AXIS_PROPS} />;",
      'const h = () => <YAxis {...AXIS_PROPS} label="Billions" />;',
      "const i = () => <YAxis {...AXIS_PROPS} label={{ value: 'B', style: { fontSize: 13 } }} />;",
      "const j = () => <YAxis {...AXIS_PROPS} label={{ value: 'B', style: AXIS_LABEL_STYLE }} />;",
      "const k = () => <YAxis {...AXIS_PROPS} {...rest} />;",
      "const l = () => <XAxis tick={AXIS_STYLE} tickLine={false}>{c}</XAxis>;",
      "const m = () => <YAxis tick={AXIS_STYLE} axisLine={false} tickLine={false} />;",
      "const n = () => <YAxis {...AXIS_PROPS} axisLine={{ stroke: TEXT.primary }} />;",
      "const o = () => <YAxis {...AXIS_PROPS} {...{ tickLine: true }} />;",
      "const p = () => <XAxis {...AXIS_PROPS} label={{ value: 'B', style: AXIS_LABEL_STYLE, fill: TEXT.primary }} />;",
      'const q = () => <XAxis {...AXIS_PROPS}><Label value="B" /></XAxis>;',
      "const r = () => <YAxis {...AXIS_PROPS} style={{ fill: TEXT.primary }} />;",
      "const s = () => <YAxis {...AXIS_PROPS} tickTextProps={{ fill: c }} stroke={c} />;",
      "const t = () => <XAxis {...AXIS_PROPS} tick={{ ...AXIS_STYLE, style: { fill: c } }} />;",
      "const u = () => <XAxis {...AXIS_PROPS} {...{ style: {} }} />;",
      "const v = () => <XAxis {...AXIS_PROPS} axisLine={{ stroke: GRID_STYLE.stroke, style: {} }}>{/* note */}</XAxis>;",
      "const w = () => <XAxis {...rest} {...AXIS_PROPS} label={false} />;",
      'const x = () => <XAxis {...AXIS_PROPS} children={<Label value="B" />} />;',
      "const y = () => <YAxis {...AXIS_PROPS} label={{ value: 'B', style: AXIS_LABEL_STYLE, content: () => null }} />;",
      "const z = () => <YAxis {...AXIS_PROPS} label={null} />;",
      'const aa = () => <XAxis {...AXIS_PROPS} className="axis" />;',
      "const ab = () => <XAxis {...AXIS_PROPS} tick={{ ...AXIS_STYLE, className: 't' }} />;",
      "const ac = () => <XAxis {...AXIS_PROPS} label={{ value: <tspan>B</tspan>, style: AXIS_LABEL_STYLE }} />;",
      "const ad = () => <YAxis {...AXIS_PROPS} label={{ value: 'B', angle: -90, textAnchor: 'middle', style: AXIS_LABEL_STYLE }} />;",
      "const ae = () => <YAxis {...AXIS_PROPS} label={{ value: 'B', style: { ...AXIS_LABEL_STYLE, textAnchor: 'middle' } }} />;",
    ].join("\n");
    expect(axisProblems(sample)).toEqual([
      { line: 6, name: "XAxis", problems: [] },
      {
        line: 7,
        name: "XAxis",
        problems: [
          "7: XAxis axisLine=true, not an axis line in GRID_STYLE.stroke, or none",
          "7: XAxis has no tick, so not tick text in AXIS_STYLE, or none",
        ],
      },
      {
        line: 8,
        name: "YAxis",
        problems: [
          "8: YAxis axisLine=true, not an axis line in GRID_STYLE.stroke, or none",
        ],
      },
      {
        line: 9,
        name: "YAxis",
        problems: ["9: YAxis tickLine=true, not no tick marks"],
      },
      {
        line: 10,
        name: "XAxis",
        problems: [
          "10: XAxis tick={ fontSize: 11 }, not tick text in AXIS_STYLE, or none",
        ],
      },
      {
        line: 11,
        name: "XAxis",
        problems: [
          "11: XAxis tick={ ...AXIS_STYLE, fill: TEXT.primary }, not tick text in AXIS_STYLE, or none",
        ],
      },
      { line: 12, name: "XAxis", problems: [] },
      {
        line: 13,
        name: "YAxis",
        problems: [
          '13: YAxis label="Billions", not a title in AXIS_LABEL_STYLE',
        ],
      },
      {
        line: 14,
        name: "YAxis",
        problems: [
          "14: YAxis label={ value: 'B', style: { fontSize: 13 } }, not a title in AXIS_LABEL_STYLE",
        ],
      },
      { line: 15, name: "YAxis", problems: [] },
      {
        line: 16,
        name: "YAxis",
        problems: ["16: YAxis takes a spread the scan can't read"],
      },
      {
        line: 17,
        name: "XAxis",
        problems: [
          "17: XAxis has no axisLine, so not an axis line in GRID_STYLE.stroke, or none",
          "17: XAxis has a child the scan can't read",
        ],
      },
      { line: 18, name: "YAxis", problems: [] },
      {
        line: 19,
        name: "YAxis",
        problems: [
          "19: YAxis axisLine={ stroke: TEXT.primary }, not an axis line in GRID_STYLE.stroke, or none",
        ],
      },
      {
        line: 20,
        name: "YAxis",
        problems: ["20: YAxis tickLine=true, not no tick marks"],
      },
      {
        line: 21,
        name: "XAxis",
        problems: [
          "21: XAxis label={ value: 'B', style: AXIS_LABEL_STYLE, fill: TEXT.primary }, not a title in AXIS_LABEL_STYLE",
        ],
      },
      {
        line: 22,
        name: "XAxis",
        problems: ["22: XAxis has a child the scan can't read"],
      },
      {
        line: 23,
        name: "YAxis",
        problems: ["23: YAxis sets style, which can paint the axis"],
      },
      {
        line: 24,
        name: "YAxis",
        problems: [
          "24: YAxis sets tickTextProps, which can paint the axis",
          "24: YAxis sets stroke, which can paint the axis",
        ],
      },
      {
        line: 25,
        name: "XAxis",
        problems: [
          "25: XAxis tick={ ...AXIS_STYLE, style: { fill: c } }, not tick text in AXIS_STYLE, or none",
        ],
      },
      {
        line: 26,
        name: "XAxis",
        problems: ["26: XAxis sets style, which can paint the axis"],
      },
      {
        line: 27,
        name: "XAxis",
        problems: [
          "27: XAxis axisLine={ stroke: GRID_STYLE.stroke, style: {} }, not an axis line in GRID_STYLE.stroke, or none",
        ],
      },
      {
        line: 28,
        name: "XAxis",
        problems: ["28: XAxis takes a spread the scan can't read"],
      },
      {
        line: 29,
        name: "XAxis",
        problems: ["29: XAxis sets children, which can paint the axis"],
      },
      {
        line: 30,
        name: "YAxis",
        problems: [
          "30: YAxis label={ value: 'B', style: AXIS_LABEL_STYLE, content: () => null }, not a title in AXIS_LABEL_STYLE",
        ],
      },
      { line: 31, name: "YAxis", problems: [] },
      {
        line: 32,
        name: "XAxis",
        problems: ["32: XAxis sets className, which can paint the axis"],
      },
      {
        line: 33,
        name: "XAxis",
        problems: [
          "33: XAxis tick={ ...AXIS_STYLE, className: 't' }, not tick text in AXIS_STYLE, or none",
        ],
      },
      {
        line: 34,
        name: "XAxis",
        problems: [
          "34: XAxis label={ value: <tspan>B</tspan>, style: AXIS_LABEL_STYLE }, not a title in AXIS_LABEL_STYLE",
        ],
      },
      { line: 35, name: "YAxis", problems: [] },
      { line: 36, name: "YAxis", problems: [] },
    ]);
  });

  it("the axis scan trusts the kit's names only from kitTheme", () => {
    // A local AXIS_PROPS and AXIS_STYLE read as the objects they are.
    const local = [
      'import { XAxis } from "recharts";',
      "const AXIS_STYLE = { fill: c };",
      "const AXIS_PROPS = { tick: AXIS_STYLE, tickLine: false, axisLine: false };",
      "const a = () => <XAxis {...AXIS_PROPS} />;",
    ].join("\n");
    expect(axisProblems(local)).toEqual([
      {
        line: 4,
        name: "XAxis",
        problems: [
          "4: XAxis tick={ fill: c }, not tick text in AXIS_STYLE, or none",
        ],
      },
    ]);
    // An import from elsewhere isn't the kit's, a parameter that shadows a
    // kit import fails, and a constant a function binds again isn't read.
    const shadowed = [
      'import { AXIS_PROPS } from "./theme";',
      'import { AXIS_STYLE, GRID_STYLE } from "./kitTheme";',
      "const b = () => <XAxis {...AXIS_PROPS} />;",
      "function Chart({ AXIS_STYLE }) {",
      "  return <YAxis tick={AXIS_STYLE} tickLine={false} axisLine={{ stroke: GRID_STYLE.stroke }} />;",
      "}",
      "const SMALL = { ...AXIS_STYLE };",
      "function Other() {",
      "  const SMALL = { fill: c };",
      "  return <YAxis tick={SMALL} tickLine={false} axisLine={false} />;",
      "}",
      'import { XAxis, YAxis } from "recharts";',
    ].join("\n");
    expect(axisProblems(shadowed)).toEqual([
      {
        line: 3,
        name: "XAxis",
        problems: ["3: XAxis takes a spread the scan can't read"],
      },
      {
        line: 4,
        name: "AXIS_STYLE",
        problems: [
          "4: binds AXIS_STYLE again, so the scan can't tell its uses apart",
        ],
      },
      {
        line: 5,
        name: "YAxis",
        problems: [
          "5: YAxis tick=AXIS_STYLE, not tick text in AXIS_STYLE, or none",
        ],
      },
      {
        line: 10,
        name: "YAxis",
        problems: [
          "10: YAxis tick=SMALL, not tick text in AXIS_STYLE, or none",
        ],
      },
    ]);
  });

  it("the axis scan follows the kit's names and the axes wherever they go", () => {
    const followed = [
      'import { AXIS_PROPS, AXIS_STYLE, AXIS_LABEL_STYLE } from "./kitTheme";',
      'import { XAxis, YAxis } from "recharts";',
      'import * as Recharts from "recharts";',
      "const tick = { ...AXIS_STYLE };",
      "delete tick.fill;",
      "const a = () => <XAxis {...AXIS_PROPS} tick={tick} />;",
      "delete AXIS_STYLE.fill;",
      "const b = YAxis;",
      "const c = createElement(XAxis);",
      "use({ style: AXIS_LABEL_STYLE });",
      'export { XAxis } from "recharts";',
      "const d = () => <XAxis tickLine />;",
      'import XAxisRaw from "recharts/lib/cartesian/XAxis";',
    ].join("\n");
    expect(axisProblems(followed)).toEqual([
      {
        line: 3,
        name: "Recharts",
        problems: ["3: imports recharts as Recharts"],
      },
      {
        line: 6,
        name: "XAxis",
        problems: ["6: XAxis tick=tick, not tick text in AXIS_STYLE, or none"],
      },
      {
        line: 7,
        name: "AXIS_STYLE",
        problems: ["7: AXIS_STYLE goes where the scan can't follow it"],
      },
      {
        line: 8,
        name: "YAxis",
        problems: ["8: YAxis is used where the scan can't follow it"],
      },
      {
        line: 9,
        name: "XAxis",
        problems: ["9: XAxis is used where the scan can't follow it"],
      },
      {
        line: 10,
        name: "AXIS_LABEL_STYLE",
        problems: ["10: AXIS_LABEL_STYLE goes where the scan can't follow it"],
      },
      {
        line: 11,
        name: "recharts",
        problems: ["11: loads recharts where the scan can't follow it"],
      },
      {
        line: 12,
        name: "XAxis",
        problems: [
          "12: XAxis has no axisLine, so not an axis line in GRID_STYLE.stroke, or none",
          "12: XAxis tickLine=true, not no tick marks",
          "12: XAxis has no tick, so not tick text in AXIS_STYLE, or none",
        ],
      },
      {
        line: 13,
        name: "recharts",
        problems: ["13: loads recharts where the scan can't follow it"],
      },
    ]);
    // Only src/charts/kitTheme counts, read from the importing file's folder,
    // and any other path naming kitTheme fails.
    const axis = "const a = () => <XAxis {...AXIS_PROPS} />;";
    expect(
      axisProblems(`import { AXIS_PROPS } from "./other/kitTheme";\n${axis}`),
    ).toEqual([
      {
        line: 1,
        name: "kitTheme",
        problems: ["1: imports kitTheme by a path the scan doesn't read"],
      },
      {
        line: 2,
        name: "XAxis",
        problems: ["2: XAxis takes a spread the scan can't read"],
      },
    ]);
    expect(
      axisProblems(
        `import { AXIS_PROPS } from "../charts/kitTheme";\nimport { XAxis } from "recharts";\n${axis}`,
        join(process.cwd(), "src", "components", "Chart.jsx"),
      ),
    ).toEqual([{ line: 3, name: "XAxis", problems: [] }]);
  });

  it("the axis scan reads only elements rendered where they stand", () => {
    // Round 2's reproducer: a stored element hands its props to code that
    // changes them.
    const reproducer = [
      'import { AXIS_PROPS, AXIS_STYLE } from "./kitTheme";',
      'import { XAxis } from "recharts";',
      "const tick = { ...AXIS_STYLE };",
      "const saved = <div data-style={tick} />;",
      'delete saved.props["data-style"].fill;',
      "const a = () => <XAxis {...AXIS_PROPS} tick={tick} />;",
    ].join("\n");
    expect(axisProblems(reproducer)).toEqual([
      {
        line: 3,
        name: "AXIS_STYLE",
        problems: ["3: AXIS_STYLE goes where the scan can't follow it"],
      },
      {
        line: 5,
        name: "props",
        problems: ["5: reads an element's props, which the scan can't follow"],
      },
      {
        line: 6,
        name: "XAxis",
        problems: ["6: XAxis tick=tick, not tick text in AXIS_STYLE, or none"],
      },
    ]);
    // A stored element fails without the props read too.
    const stored = [
      'import { AXIS_PROPS, AXIS_STYLE } from "./kitTheme";',
      'import { XAxis } from "recharts";',
      'import * as Recharts from "recharts";',
      "const tick = { ...AXIS_STYLE };",
      "const saved = <div data-style={tick} />;",
      'delete saved.props["data-style"].fill;',
      "const a = () => <XAxis {...AXIS_PROPS} tick={tick} />;",
      "const b = <div data-style={AXIS_STYLE} />;",
      "const c = <XAxis {...AXIS_PROPS} />;",
      "const d = () => <XAxis.type {...AXIS_PROPS} />;",
      "const e = () => <Recharts.XAxis.type {...AXIS_PROPS} />;",
      "const f = ({ props }) => props;",
      "const g = (el) => el.props;",
      "const h = (el) => el[`props`];",
      'const key = "pro" + "ps";',
      "const i = (el) => el[key];",
      "const j = (el) => el[`${'pr'}ops`];",
      "const k = ({ [key]: p }) => p;",
      "class Old extends React.Component { render() { return this.props.v; } }",
      'import { XAxis as Aliased } from "recharts";',
      "const l = () => <Aliased.type {...AXIS_PROPS} />;",
      "const m = () => <XAxis.type {...AXIS_PROPS}>{null}</XAxis.type>;",
    ].join("\n");
    expect(axisProblems(stored)).toEqual([
      {
        line: 3,
        name: "Recharts",
        problems: ["3: imports recharts as Recharts"],
      },
      {
        line: 6,
        name: "props",
        problems: ["6: reads an element's props, which the scan can't follow"],
      },
      {
        line: 7,
        name: "XAxis",
        problems: ["7: XAxis takes a spread the scan can't read"],
      },
      {
        line: 8,
        name: "AXIS_STYLE",
        problems: ["8: AXIS_STYLE goes where the scan can't follow it"],
      },
      {
        line: 9,
        name: "XAxis",
        problems: [
          "9: XAxis isn't rendered where it stands",
          "9: XAxis takes a spread the scan can't read",
        ],
      },
      {
        line: 9,
        name: "AXIS_PROPS",
        problems: ["9: AXIS_PROPS goes where the scan can't follow it"],
      },
      {
        line: 10,
        name: "XAxis",
        problems: ["10: XAxis.type draws what the scan can't read"],
      },
      {
        line: 11,
        name: "Recharts",
        problems: ["11: Recharts.XAxis.type draws what the scan can't read"],
      },
      {
        line: 12,
        name: "props",
        problems: ["12: reads an element's props, which the scan can't follow"],
      },
      {
        line: 13,
        name: "props",
        problems: ["13: reads an element's props, which the scan can't follow"],
      },
      {
        line: 14,
        name: "props",
        problems: ["14: spells props, which can read an element's props"],
      },
      {
        line: 14,
        name: "props",
        problems: ["14: reads an element's props, which the scan can't follow"],
      },
      {
        line: 15,
        name: "props",
        problems: ["15: spells props, which can read an element's props"],
      },
      {
        line: 16,
        name: "props",
        problems: ["16: reads an element's props, which the scan can't follow"],
      },
      {
        line: 17,
        name: "props",
        problems: ["17: spells props, which can read an element's props"],
      },
      {
        line: 17,
        name: "props",
        problems: ["17: reads an element's props, which the scan can't follow"],
      },
      {
        line: 18,
        name: "props",
        problems: ["18: reads an element's props, which the scan can't follow"],
      },
      {
        line: 19,
        name: "props",
        problems: ["19: reads an element's props, which the scan can't follow"],
      },
      {
        line: 20,
        name: "Aliased",
        problems: ["20: imports recharts as Aliased"],
      },
      {
        line: 21,
        name: "Aliased",
        problems: ["21: Aliased.type draws what the scan can't read"],
      },
      {
        line: 22,
        name: "XAxis",
        problems: ["22: XAxis.type draws what the scan can't read"],
      },
    ]);
    // A module that draws no chart may load another at run time only by a
    // path it writes out, and never the kit's; require fails anywhere.
    const loads = [
      "const { XAxis: Axis } = await import(`recharts`);",
      "const other = await import(name);",
      "const more = require(`./${name}`);",
      "const plain = await import(`./kitTheme`);",
      'const App = dynamic(() => import("./App"));',
    ].join("\n");
    expect(axisProblems(loads)).toEqual([
      {
        line: 1,
        name: "recharts",
        problems: ["1: loads recharts where the scan can't follow it"],
      },
      {
        line: 2,
        name: "import",
        problems: [
          "2: loads a module with import(), which the scan doesn't follow",
        ],
      },
      {
        line: 3,
        name: "require",
        problems: ["3: uses require, which the scan doesn't follow"],
      },
      {
        line: 4,
        name: "import",
        problems: [
          "4: loads a module with import(), which the scan doesn't follow",
        ],
      },
    ]);
  });

  // The routes an attack pass after round 2 of #61's review rendered in
  // Recharts' #666 or another non-kit colour while the scan passed them.
  it("the axis scan fails the routes the round-2 attack pass found", () => {
    const kit =
      'import { AXIS_PROPS, AXIS_STYLE, GRID_STYLE } from "./kitTheme";\n' +
      'import { XAxis } from "recharts";\n';
    const routes = {
      taggedTemplate: [
        "const TICK = { ...AXIS_STYLE };\nrecolour`${TICK}`;\nconst a = () => <XAxis {...AXIS_PROPS} tick={TICK} />;",
        [
          "3: AXIS_STYLE goes where the scan can't follow it",
          "5: XAxis tick=TICK, not tick text in AXIS_STYLE, or none",
        ],
      ],
      instanceOf: [
        "const TICK = { ...AXIS_STYLE };\nconst x = TICK instanceof Recolour;\nconst a = () => <XAxis {...AXIS_PROPS} tick={TICK} />;",
        [
          "3: AXIS_STYLE goes where the scan can't follow it",
          "5: XAxis tick=TICK, not tick text in AXIS_STYLE, or none",
        ],
      ],
      uiKit: [
        'import * as UiKit from "@policyengine/ui-kit/charts";\nUiKit.GRID_STYLE.stroke = c;\nconst a = () => <XAxis tick={AXIS_STYLE} tickLine={false} axisLine={{ stroke: GRID_STYLE.stroke }} />;',
        ["3: imports the kit's objects past kitTheme"],
      ],
      getterType: [
        "const T = { get axis() { return <XAxis {...AXIS_PROPS} />; } };\nconst Across = T.axis.type;\nconst a = () => <Across />;",
        [
          "3: XAxis isn't rendered where it stands",
          "3: XAxis takes a spread the scan can't read",
          "3: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
      mapClone: [
        "const AXES = [0].map(() => <XAxis {...AXIS_PROPS} />);\nconst a = () => cloneElement(AXES[0], { tickLine: true });",
        [
          "3: XAxis isn't rendered where it stands",
          "3: XAxis takes a spread the scan can't read",
          "3: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
      customized: [
        'import { Customized } from "recharts";\nconst a = () => <Customized component={<XAxis {...AXIS_PROPS} />} tickLine />;',
        ["4: XAxis isn't rendered where it stands"],
      ],
      conditionalKey: [
        'const saved = [0].map(() => <div />)[0];\nconst a = (on) => saved[on ? "props" : "type"];',
        [
          "4: spells props, which can read an element's props",
          "4: reads an element's props, which the scan can't follow",
        ],
      ],
      compoundKey: [
        'let field = "pro";\nfield += "ps";\nconst a = (el) => el[field];',
        ["5: reads an element's props, which the scan can't follow"],
      ],
      counterKey: ["let i = 1;\ni += 1;\nconst a = (rows) => rows[i - 1];", []],
      shadowedUndefined: [
        'const undefined = { value: "Billions" };\nconst a = () => <XAxis {...AXIS_PROPS} label={undefined} />;',
        [
          "3: binds undefined",
          '4: XAxis label={ value: "Billions" }, not a title in AXIS_LABEL_STYLE',
        ],
      ],
      relativeRecharts: [
        'const Lib = await import("../../node_modules/recharts");\nconst a = () => <Lib.XAxis />;',
        ["3: loads recharts where the scan can't follow it"],
      ],
      staticRelativeRecharts: [
        'import * as Lib from "../../node_modules/recharts";\nconst a = () => <Lib.XAxis />;',
        ["3: loads recharts where the scan can't follow it"],
      ],
      createRequire: [
        'const { XAxis: Across } = createRequire(import.meta.url)("recharts");\nconst a = () => <Across />;',
        ["3: names recharts where the scan can't follow it"],
      ],
      memoComponent: [
        "const Chart = memo(() => <XAxis {...AXIS_PROPS} />);",
        [
          "3: XAxis isn't rendered where it stands",
          "3: XAxis takes a spread the scan can't read",
          "3: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
    };
    for (const [route, [body, expected]] of Object.entries(routes)) {
      expect(
        axisProblems(kit + body).flatMap((axis) => axis.problems),
        route,
      ).toEqual(expected);
    }
    // The kit under another name, or through a namespace.
    expect(
      axisProblems(
        'import { AXIS_PROPS, AXIS_STYLE as KIT_TICK } from "./kitTheme";\nimport * as Kit from "./kitTheme";',
      ).flatMap((axis) => axis.problems),
    ).toEqual(["1: imports the kit as KIT_TICK", "2: imports the kit as Kit"]);
  });

  // Round 3 of #61's review found four routes the scan passed while Recharts
  // drew #666, and three correct forms it failed. Each route below fails
  // with its near variants, and the three forms pass.
  it("the axis scan closes the routes round 3 of the review found", () => {
    const kit =
      'import { AXIS_PROPS, AXIS_STYLE } from "./kitTheme";\n' +
      'import { XAxis } from "recharts";\n';
    const routes = {
      // A callback of a call other than .map() hands its element to the
      // callee, which reads its props by a key bound through destructuring.
      callbackKey: [
        'const tick = { ...AXIS_STYLE };\nconst useElement = (make) => { const [key] = ["props"]; delete make()[key]["data-style"].fill; return null; };\nconst a = () => <g>{useElement(() => <div data-style={tick} />)}<XAxis {...AXIS_PROPS} tick={tick} /></g>;',
        [
          "3: AXIS_STYLE goes where the scan can't follow it",
          "4: spells props, which can read an element's props",
          "4: reads an element's props, which the scan can't follow",
          "5: XAxis tick=tick, not tick text in AXIS_STYLE, or none",
        ],
      ],
      splitKey: [
        'const [head] = ["pro"];\nconst a = (el) => el[head + "ps"];',
        [
          "4: spells props, which can read an element's props",
          "4: reads an element's props, which the scan can't follow",
        ],
      ],
      otherCallback: [
        "const a = () => <g>{wrap(() => <XAxis {...AXIS_PROPS} />)}</g>;",
        [
          "3: XAxis isn't rendered where it stands",
          "3: XAxis takes a spread the scan can't read",
          "3: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
      childFunction: [
        "const a = () => <Wrap>{() => <XAxis {...AXIS_PROPS} />}</Wrap>;",
        [
          "3: XAxis isn't rendered where it stands",
          "3: XAxis takes a spread the scan can't read",
          "3: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
      ownMap: [
        "const rows = { map: (make) => [make()] };\nconst a = () => <g>{rows.map(() => <XAxis {...AXIS_PROPS} />)}</g>;",
        ["3: uses the name map other than as a .map() call"],
      ],
      // recharts imported any way but by plain names.
      defaultImport: [
        'import { default as Recharts } from "recharts";\nconst a = () => <Recharts.XAxis.type {...AXIS_PROPS} />;',
        [
          "3: imports recharts as Recharts",
          "4: Recharts.XAxis.type draws what the scan can't read",
        ],
      ],
      namespaceImport: [
        'import * as Recharts from "recharts";\nconst a = () => <Recharts.XAxis {...AXIS_PROPS} />;',
        [
          "3: imports recharts as Recharts",
          "4: Recharts.XAxis draws what the scan can't read",
        ],
      ],
      // recharts named in a string no load checks.
      createRequireBackticks: [
        "const { XAxis: Across } = createRequire(import.meta.url)(`recharts`);\nconst a = () => <Across />;",
        ["3: names recharts where the scan can't follow it"],
      ],
      createRequireJoined: [
        'const { XAxis: Across } = createRequire(import.meta.url)("re" + "charts");\nconst a = () => <Across />;',
        ["3: names recharts where the scan can't follow it"],
      ],
      // The kit's objects loaded where the scan doesn't follow them.
      dynamicKit: [
        'const Kit = await import("./kitTheme.js");\ndelete Kit.AXIS_PROPS.tick;\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: loads a module with import(), which the scan doesn't follow"],
      ],
      dynamicUiKit: [
        'const Kit = await import("@policyengine/ui-kit/charts");\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: loads a module with import(), which the scan doesn't follow"],
      ],
      requiredKit: [
        'const Kit = require("./kitTheme");\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: uses require, which the scan doesn't follow"],
      ],
      rootUiKit: [
        'import { AXIS_STYLE as Shared } from "@policyengine/ui-kit";\ndelete Shared.fill;\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: imports the kit's objects past kitTheme"],
      ],
      uiKitBuild: [
        'import { t } from "../../node_modules/@policyengine/ui-kit/dist/charts.js";\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: imports ui-kit by a path the scan doesn't read"],
      ],
      kitSpelling: [
        'import { GRID_STYLE } from "./KitTheme";\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: imports kitTheme by a path the scan doesn't read"],
      ],
      kitReexport: [
        'export * from "./kitTheme";\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: re-exports the kit where the scan can't follow it"],
      ],
      kitNamed: [
        'const path = "./kit" + "Theme";\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        ["3: names kitTheme where the scan can't follow it"],
      ],
      // A module path can hold whitespace, so a caption naming recharts, the
      // kit or ui-kit fails with it.
      captionNames: [
        'const NOTE = "Drawn with Recharts in ui-kit\'s colours from kitTheme.";\nconst a = () => <XAxis {...AXIS_PROPS} />;',
        [
          "3: names recharts where the scan can't follow it",
          "3: names ui-kit where the scan can't follow it",
          "3: names kitTheme where the scan can't follow it",
        ],
      ],
      spacedPath: [
        'const { XAxis: Across } = createRequire(import.meta.url)("recharts/ /..");\nconst a = () => <Across />;',
        ["3: names recharts where the scan can't follow it"],
      ],
    };
    for (const [route, [body, expected]] of Object.entries(routes)) {
      expect(
        axisProblems(kit + body).flatMap((axis) => axis.problems),
        route,
      ).toEqual(expected);
    }
    // The three forms round 3 found failing: a local module whose name ends
    // in "charts", and a class whose render method's name is quoted. (The
    // third, a CSS comment inside var(), is noHex.test.js's.)
    const passes = {
      localImport:
        'import { chartRows } from "./compareCharts.js";\nconst a = () => <XAxis {...AXIS_PROPS} />;',
      quotedRender:
        'class Chart extends React.Component {\n  "render"() {\n    return <XAxis {...AXIS_PROPS} />;\n  }\n}',
      // A key holds no whitespace, so prose can say props.
      prose:
        'const NOTE = "Sets each chart\'s props from the kit.";\nconst a = () => <XAxis {...AXIS_PROPS} />;',
    };
    for (const [form, body] of Object.entries(passes)) {
      expect(
        axisProblems(kit + body).flatMap((axis) => axis.problems),
        form,
      ).toEqual([]);
    }
    // ui-kit's other entries still load outside kitTheme, and so does a module
    // a chart-free module loads at run time by a written path.
    expect(
      axisProblems(
        'import { PolicyEngineShell } from "@policyengine/ui-kit/layout";\nimport "@policyengine/ui-kit/styles.css";\nconst App = dynamic(() => import("./App"));',
      ),
    ).toEqual([]);
  });

  // A check before round 4 compared the scan with 592f562's over correct
  // forms no chart file uses, and mutated the samples above. Four correct
  // forms failed and now pass. The routes it found passing now fail: an axis
  // or kit object handed to a component of the module, a literal the scan
  // can't read in full, a + past the spellings it keeps, a JSX attribute
  // named map, and a kit name bound twice.
  it("the axis scan reads the forms the pre-round-4 check found", () => {
    const kit =
      'import { AXIS_PROPS, AXIS_STYLE, GRID_STYLE } from "./kitTheme";\n' +
      'import { CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts";\n';
    const passes = {
      optionalMap:
        "const a = ({ ids }) => (\n  <LineChart>\n    <XAxis {...AXIS_PROPS} />\n    {ids?.map((id) => <YAxis key={id} yAxisId={id} {...AXIS_PROPS} />)}\n  </LineChart>\n);",
      optionalChain:
        "const a = ({ config }) => <LineChart>{config?.sides.filter(Boolean).map((side) => <YAxis key={side} yAxisId={side} {...AXIS_PROPS} />)}</LineChart>;",
      inOperator:
        'const a = () => <LineChart>{"stroke" in GRID_STYLE && <CartesianGrid {...GRID_STYLE} />}<XAxis {...AXIS_PROPS} /></LineChart>;',
      builtElsewhere:
        'function label(real) {\n  let key = "income";\n  if (real) key += "_real";\n  return key;\n}\nconst NAMES = { income: "Income" };\nconst a = ({ line }) => <LineChart><XAxis {...AXIS_PROPS} /><Line dataKey="income" name={NAMES[line.key]} /></LineChart>;',
    };
    for (const [form, body] of Object.entries(passes)) {
      expect(
        axisProblems(kit + body).flatMap((axis) => axis.problems),
        form,
      ).toEqual([]);
    }
    const routes = {
      mapAttribute: [
        'const Axes = (p) => <>{p.map((key) => <XAxis key={key} {...AXIS_PROPS} />)}</>;\nconst a = () => <LineChart><Axes map={(make) => [make("x")]} /></LineChart>;',
        ["4: uses the name map other than as a .map() call"],
      ],
      boundTwice: [
        "const sizeOf = (AXIS_STYLE) => AXIS_STYLE.fontSize;\ndelete AXIS_STYLE.fill;\nconst a = () => <XAxis {...AXIS_PROPS} />;",
        ["3: binds AXIS_STYLE again, so the scan can't tell its uses apart"],
      ],
      builtKey: [
        'const a = ({ rows, real }) => {\n  let key = "income";\n  if (real) key += "_real";\n  return <LineChart><XAxis {...AXIS_PROPS} name={rows[0][key]} /></LineChart>;\n};',
        ["6: reads an element's props, which the scan can't follow"],
      ],
      cloneChild: [
        "const Wrap = ({ children }) => cloneElement(children, { tickLine: true });\nconst a = () => <LineChart><Wrap><XAxis {...AXIS_PROPS} /></Wrap></LineChart>;",
        [
          "4: XAxis isn't rendered where it stands",
          "4: XAxis takes a spread the scan can't read",
          "4: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
      stripProp: [
        "const TICK = { ...AXIS_STYLE };\nfunction Strip({ s }) {\n  delete s.fill;\n  return null;\n}\nconst a = () => <LineChart><Strip s={TICK} /><XAxis {...AXIS_PROPS} tick={TICK} /></LineChart>;",
        [
          "3: AXIS_STYLE goes where the scan can't follow it",
          "8: XAxis tick=TICK, not tick text in AXIS_STYLE, or none",
        ],
      ],
      shadowedImport: [
        'import Wrap from "./Wrap";\nfunction Chart() {\n  const Wrap = ({ children }) => cloneElement(children, { tickLine: true });\n  return <LineChart><Wrap><XAxis {...AXIS_PROPS} /></Wrap></LineChart>;\n}',
        [
          "6: XAxis isn't rendered where it stands",
          "6: XAxis takes a spread the scan can't read",
          "6: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
      provider: [
        "const Kit = createContext(null);\nconst a = () => <Kit.Provider value={AXIS_PROPS}><LineChart><XAxis {...AXIS_PROPS} /></LineChart></Kit.Provider>;",
        [
          "4: XAxis isn't rendered where it stands",
          "4: XAxis takes a spread the scan can't read",
          "4: AXIS_PROPS goes where the scan can't follow it",
        ],
      ],
      computedKey: [
        'const { ["a"]: head } = { a: "pro" };\nconst a = (el) => el[head + "ps"];',
        ["3: destructures a literal the scan can't read in full"],
      ],
      numericKey: [
        'const { 1: head } = { "1": "pro" };\nconst a = (el) => el[head + "ps"];',
        ["3: destructures a literal the scan can't read in full"],
      ],
      repeatedKey: [
        'const { k: head } = { k: "x", k: "pro" };\nconst a = (el) => el[head + "ps"];',
        ["3: destructures a literal the scan can't read in full"],
      ],
      spreadArray: [
        'const [head] = [...["pro"]];\nconst a = (el) => el[head + "ps"];',
        ["3: destructures a literal the scan can't read in full"],
      ],
      // Nine names of two values each spell 512 distinct strings, and props,
      // the last, falls past the 256 the scan keeps.
      pastTheCut: [
        Array.from(
          { length: 9 },
          (_, i) => `let e${i} = "${"abcdefghi"[i]}";\ne${i} = "";`,
        )
          .concat(
            `const a = (el) => el["p" + ${Array.from({ length: 9 }, (_, i) => `e${i}`).join(" + ")} + "rops"];`,
          )
          .join("\n"),
        ["21: spells more strings than the scan reads"],
      ],
    };
    for (const [route, [body, expected]] of Object.entries(routes)) {
      expect(
        axisProblems(kit + body).flatMap((axis) => axis.problems),
        route,
      ).toEqual(expected);
    }
  });

  it("the axis scan reads the forms the check before round 4 rechecked", () => {
    const kit =
      'import { AXIS_PROPS } from "./kitTheme";\n' +
      'import { LineChart, XAxis } from "recharts";\n';
    const problems = (body) =>
      axisProblems(kit + body).flatMap((axis) => axis.problems);
    // Four panels give five names the same values, which spell one string.
    const panel = (name) =>
      `const ${name} = ({ u = "dollars", v = "a", w = "b", x = "c", y = "d" }) => <p aria-label={\`\${u} \${v} \${w} \${x} \${y}\`} />;`;
    const passes = {
      tickOff: "const a = () => <XAxis {...AXIS_PROPS} tick={false} />;",
      sharedDefaults: ["A", "B", "C", "D"].map(panel).join("\n"),
      // A sibling file with the module's name, such as a data helper.
      siblingFile:
        'import { rows } from "./sample.js";\nconst a = () => <LineChart data={rows}><XAxis {...AXIS_PROPS} /></LineChart>;',
    };
    for (const [form, body] of Object.entries(passes)) {
      expect(problems(body), form).toEqual([]);
    }
    const unrendered = (line) => [
      `${line}: XAxis isn't rendered where it stands`,
      `${line}: XAxis takes a spread the scan can't read`,
      `${line}: AXIS_PROPS goes where the scan can't follow it`,
    ];
    const wrap = (tag) =>
      `const ${tag} = ({ children }) => cloneElement(children, { tickLine: true });\nconst a = () => <LineChart><${tag}><XAxis {...AXIS_PROPS} /></${tag}></LineChart>;`;
    const routes = {
      underscoreTag: [wrap("_Wrap"), unrendered(4)],
      dollarTag: [wrap("$Wrap"), unrendered(4)],
      accentTag: [wrap("\u00e9crin"), unrendered(4)],
      equalsChain: [
        'let key = "p";\nkey = key + "ro";\nkey = key + "ps";\nconst a = (el) => el[key];',
        ["6: reads an element's props, which the scan can't follow"],
      ],
    };
    for (const [route, [body, expected]] of Object.entries(routes)) {
      expect(problems(body), route).toEqual(expected);
    }
  });

  // #69 wraps a long x-axis title with BottomTitle as its label's content.
  // A title takes that import and no other content.
  it("the axis scan takes BottomTitle as a title's content, and no other", () => {
    const head =
      'import { AXIS_PROPS, AXIS_LABEL_STYLE } from "./kitTheme";\n' +
      'import { XAxis } from "recharts";\n';
    const title = (content) =>
      `const a = () => <XAxis {...AXIS_PROPS} label={{ value: "Year", position: "bottom", style: AXIS_LABEL_STYLE, content: ${content} }} />;`;
    const problems = (source) =>
      axisProblems(source).flatMap((axis) => axis.problems);
    const notKit = (line, content) =>
      `${line}: XAxis label={ value: "Year", position: "bottom", style: AXIS_LABEL_STYLE, content: ${content} }, not a title in AXIS_LABEL_STYLE`;
    expect(
      problems(
        head +
          'import BottomTitle from "./BottomTitle";\n' +
          title("BottomTitle"),
      ),
    ).toEqual([]);
    expect(
      problems(
        head +
          'import BottomTitle from "../charts/BottomTitle.jsx";\n' +
          title("BottomTitle"),
      ),
    ).toEqual([]);
    const fails = {
      otherPath: [
        'import BottomTitle from "./bottomTitle";\n' + title("BottomTitle"),
        [notKit(4, "BottomTitle")],
      ],
      otherExtension: [
        'import BottomTitle from "./BottomTitle.js";\n' + title("BottomTitle"),
        [notKit(4, "BottomTitle")],
      ],
      renamed: [
        'import Title from "./BottomTitle";\n' + title("Title"),
        [notKit(4, "Title")],
      ],
      named: [
        'import { BottomTitle } from "./BottomTitle";\n' + title("BottomTitle"),
        [notKit(4, "BottomTitle")],
      ],
      local: [
        "const BottomTitle = () => null;\n" + title("BottomTitle"),
        [notKit(4, "BottomTitle")],
      ],
      inline: ["\n" + title("() => null"), [notKit(4, "() => null")]],
      changed: [
        'import BottomTitle from "./BottomTitle";\nBottomTitle.defaultProps = { fill: "red" };\n' +
          title("BottomTitle"),
        [
          "4: BottomTitle goes where the scan can't follow it",
          notKit(5, "BottomTitle"),
        ],
      ],
      boundTwice: [
        'import BottomTitle from "./BottomTitle";\nconst wrap = (BottomTitle) => BottomTitle;\n' +
          title("BottomTitle"),
        [
          "4: binds BottomTitle again, so the scan can't tell its uses apart",
          notKit(5, "BottomTitle"),
        ],
      ],
    };
    for (const [form, [body, expected]] of Object.entries(fails)) {
      expect(problems(head + body), form).toEqual(expected);
    }
  });

  it("the axis scan takes the kit's axis line, spread and widened", () => {
    const lines = [
      'import { AXIS_PROPS, GRID_STYLE } from "./kitTheme";',
      'import { XAxis } from "recharts";',
      "const a = () => <XAxis {...AXIS_PROPS} axisLine={{ ...AXIS_PROPS.axisLine, strokeWidth: 2 }} />;",
      "const b = () => <XAxis {...AXIS_PROPS} axisLine={{ ...AXIS_PROPS.axisLine, stroke: TEXT.primary }} />;",
      "const c = () => <XAxis {...AXIS_PROPS} axisLine={{ ...AXIS_PROPS, strokeWidth: 2 }} />;",
      "const d = () => <XAxis {...AXIS_PROPS} axisLine={{ ...GRID_STYLE, strokeWidth: 2 }} />;",
      "const e = () => <XAxis {...AXIS_PROPS} axisLine={{ strokeWidth: 2 }} />;",
    ].join("\n");
    const line = (n) =>
      `${n}: XAxis axisLine=` +
      lines.split("\n")[n - 1].match(/axisLine=\{(\{.*\})\} \/>/)[1] +
      ", not an axis line in GRID_STYLE.stroke, or none";
    expect(axisProblems(lines).map((axis) => axis.problems)).toEqual([
      [],
      [line(4)],
      [line(5)],
      [line(6)],
      [line(7)],
    ]);
  });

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
    const files = ["src", "app"].flatMap((dir) => sourceFiles(join(ROOT, dir)));
    const found = files.flatMap((path) =>
      axisProblems(readFileSync(path, "utf8"), path).map((axis) => ({
        ...axis,
        file: relative(ROOT, path),
      })),
    );
    // Every file that draws an axis today, so a scan that finds none fails;
    // a chart added elsewhere is read too.
    expect([...new Set(found.map(({ file }) => file))]).toEqual(
      expect.arrayContaining([
        "src/charts/LinePanel.jsx",
        "src/components/AIScenarios.jsx",
        "src/components/IncomeDistributionBreakdown.jsx",
        "src/components/ShiftSweep.jsx",
      ]),
    );
    expect(found.length).toBeGreaterThanOrEqual(20);
    expect(
      found.flatMap(({ file, problems }) =>
        problems.map((problem) => `${file}:${problem}`),
      ),
    ).toEqual([]);
  });
});
