import { readFileSync } from "node:fs";
import { join, relative } from "node:path";

import { parseModule, sourceFiles, walk } from "./sourceTree";

// Chart code draws every colour from kitTheme.js, so it holds no colour
// literal of its own: no hex and no CSS colour function such as rgb(),
// oklch() or color-mix() in any string, including one a template literal
// builds; no var() with a fallback, which could name a colour of its own; no
// CSS named colour such as "white" as a whole string; and no bare word in a
// colour prop (fill, stroke, color, background or any name ending in one of
// them), however its value is written. The scan reads strings, not code, so
// a function call such as color(dataKey) passes and comments don't count;
// kitTheme.js names each token's hex value in one. A template's part made at
// run time after "#" and up to two hex digits fails as a hex value, even one
// that makes none, such as `#${id}-data` for an in-page link or
// `Rank #${rank}`. A "#" that opens a url() reference names an element, not a
// colour, so url(#abc) and `url(#a${id})` pass.
//
// It guards against chart code written in ordinary ways and reviewed in a
// pull request, not code written to evade it. It doesn't read a CSS escape
// or comment outside var(), such as \72 ed for red or "/**/red", which
// changes how CSS reads the string; a fallback in a CSS function other than
// var(), such as env(); a named colour or colour key split across a
// template's literal parts, such as `whi${"te"}`, since only the hex and CSS
// function checks read a template whole; a tagged template's raw text where
// the language reads its escapes, as String.raw`var(--a\)1, red)` keeps the
// backslash the scan reads as gone; a colour prop set by assigning to a
// member, such as mark.fill = "Canvas"; or a keyword with a hyphen in a
// colour prop, such as -webkit-link or context-fill, since the bare-word
// rule takes words of letters alone.
//
// A <style> element fails, whatever it holds. Chart code takes its colours
// from kitTheme.js and has no use for a stylesheet of its own, and no scan of
// CSS text can find every colour a stylesheet paints: a filter, an initial
// value or one of the browser's own colour keywords paints without naming a
// colour. The rule takes any tag whose name lowercases to style, since an HTML
// page reads <sTyle> as <style>. Other routes to a stylesheet go unread: a tag
// held in a variable, a member tag and createElement() (#64), and
// dangerouslySetInnerHTML on another element or a stylesheet <link>. No chart
// file uses any of them.

const ROOT = process.cwd();
const SRC = join(ROOT, "src");
const APP = join(ROOT, "app");

// CSS allows no space between a function's name and its parenthesis, so
// prose such as "The Budget Lab (2026)" names no colour. A var() takes a
// fallback after its first comma; a CSS comment inside it, as in
// var(--chart-1/* first series, kit */), holds no comma CSS reads. A
// backslash in a string's value inside one fails too, since a CSS escape
// such as \) can move where its name ends. A "#" that opens url(, as in
// url(#abc) or url("#abc"), starts an element's id, not a hex value.
const COLOUR_LITERAL =
  /(?<!\burl\(\s*["']?)#[0-9a-f]{3,8}\b|\b(?:color-mix|light-dark|rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(|\bvar\((?:[^,()/\\]|\/(?!\*)|\/\*(?:[^*]|\*(?!\/))*\*\/)*[,\\]/gi;
// A prop that takes a colour: fill, stroke, color, background and any name
// ending in one of them, such as stopColor, textFill or backgroundColor.
const COLOUR_PROP = /(?:fill|stroke|colou?r|background)$/i;
// The CSS named colours (CSS Color 4, as the color-name package lists them).
const NAMED_COLOURS = new Set(
  `aliceblue antiquewhite aqua aquamarine azure beige bisque black
  blanchedalmond blue blueviolet brown burlywood cadetblue chartreuse
  chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan
  darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta
  darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen
  darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink
  deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen
  fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey
  honeydew hotpink indianred indigo ivory khaki lavender lavenderblush
  lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow
  lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen
  lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime
  limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid
  mediumpurple mediumseagreen mediumslateblue mediumspringgreen
  mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin
  navajowhite navy oldlace olive olivedrab orange orangered orchid
  palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff
  peru pink plum powderblue purple rebeccapurple red rosybrown royalblue
  saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue
  slateblue slategray slategrey snow springgreen steelblue tan teal thistle
  tomato turquoise violet wheat white whitesmoke yellow yellowgreen`.split(
    /\s+/,
  ),
);
// Values a colour prop may take that name no colour.
const KEYWORDS = new Set([
  "none",
  "transparent",
  "currentcolor",
  "inherit",
  "initial",
  "unset",
]);

// Every colour literal in a module, as "line: text", in line order.
export function colourLiterals(source) {
  const ast = parseModule(source);
  const found = [];
  // Each string in the code: string literals and the fixed parts of
  // template literals.
  const strings = (root) => {
    const out = [];
    walk(root, (node) => {
      if (node.type === "Literal" && typeof node.value === "string") {
        out.push([node, node.value]);
      }
      if (node.type === "TemplateElement") {
        out.push([node, node.value.cooked ?? node.value.raw]);
      }
    });
    return out;
  };
  const reported = new Set();
  // A bare word anywhere in a colour prop's value names a colour, whether the
  // value is a literal, a conditional or a fallback.
  const colourProp = (value, prop) => {
    if (typeof prop !== "string" || !COLOUR_PROP.test(prop)) return;
    for (const [node, text] of strings(value)) {
      const word = text.trim();
      if (/^[a-z]+$/i.test(word) && !KEYWORDS.has(word.toLowerCase())) {
        found.push([node.loc.start.line, `${prop}="${word}"`]);
        reported.add(node);
      }
    }
  };
  walk(ast, (node) => {
    // A string literal, JSX attribute values included.
    if (node.type === "Literal" && typeof node.value === "string") {
      for (const match of node.value.matchAll(COLOUR_LITERAL)) {
        found.push([node.loc.start.line, match[0]]);
      }
    }
    // A template literal, read whole: fill in its literal parts and the
    // templates inside it, and treat any other part after "#" and up to two
    // hex digits as finishing a hex value at run time. A part the language can't read as an escape, legal
    // in a tagged template, reads as written.
    if (node.type === "TemplateLiteral") {
      const read = (template, before = "") => {
        let text = before;
        template.quasis.forEach((quasi, i) => {
          text += quasi.value.cooked ?? quasi.value.raw;
          const part = template.expressions[i];
          if (!part) return;
          if (part.type === "Literal") {
            text += String(part.value);
          } else if (part.type === "TemplateLiteral") {
            text = read(part, text);
          } else {
            // Up to two hex digits after "#" leave a value the part could
            // finish; three or more already match as a hex value below. A
            // "#" that opens url( starts an id, which the part can't make a
            // colour.
            if (/(?<!\burl\(\s*["']?)#[0-9a-f]{0,2}$/i.test(text)) {
              found.push([node.loc.start.line, "#${…}"]);
            }
            text += " ";
          }
        });
        return text;
      };
      const text = read(node);
      for (const match of text.matchAll(COLOUR_LITERAL)) {
        found.push([node.loc.start.line, `\`${match[0]}\``]);
      }
    }
    // A <style> element, however its tag is spelled.
    if (
      node.type === "JSXOpeningElement" &&
      node.name.type === "JSXIdentifier" &&
      node.name.name.toLowerCase() === "style"
    ) {
      found.push([node.loc.start.line, `<${node.name.name}> element`]);
    }
    if (node.type === "JSXAttribute") colourProp(node.value, node.name.name);
    // A key written as a name or a string, ["fill"] included.
    if (node.type === "Property") {
      const key = !node.computed
        ? (node.key.name ?? node.key.value)
        : node.key.type === "Literal"
          ? node.key.value
          : node.key.type === "TemplateLiteral" &&
              node.key.expressions.length === 0
            ? (node.key.quasis[0].value.cooked ?? node.key.quasis[0].value.raw)
            : null;
      colourProp(node.value, key);
    }
  });
  // A CSS named colour anywhere, as a whole string.
  for (const [node, text] of strings(ast)) {
    const word = text.trim().toLowerCase();
    if (!reported.has(node) && NAMED_COLOURS.has(word)) {
      found.push([node.loc.start.line, `"${text.trim()}"`]);
    }
  }
  // Sort is stable, so finds on one line keep the order the scan made them.
  return found
    .sort(([a], [b]) => a - b)
    .map(([line, text]) => `${line}: ${text}`);
}

const importsRecharts = (source) =>
  /from\s+["']recharts["']/.test(source) ||
  /require\(\s*["']recharts["']\s*\)/.test(source);

const CHART_FILES = [...sourceFiles(SRC), ...sourceFiles(APP)].filter(
  (path) =>
    importsRecharts(readFileSync(path, "utf8")) ||
    path === join(SRC, "utils", "chartStyles.js") ||
    path.startsWith(join(SRC, "charts")),
);

test("the scan finds each kind of colour literal and skips code comments", () => {
  const sample = [
    "// #ffffff in a comment",
    "/* rgb(0, 0, 0) in a comment */",
    'const a = "#227773";',
    "const b = { color: 'rgba(0, 0, 0, 0.5)' };",
    'const c = "hsl(180 50% 40%)";',
    'const d = <Line stroke="white" fill="none" />;',
    "const e = { fill: 'orange', stroke: 'var(--chart-1)' };",
    'const f = "https://example.org/#about";',
    'const g = <Bar fill={x ? "red" : "green"} />;',
    'const h = { fill: x || "Canvas" };',
    'const i = <Line stroke={`#${"227773"}`} />;',
    "const j = `#${hex}`;",
    'const k = { textFill: "red", labelColor: "blue" };',
    'const l = ["teal", "Navy"];',
    'const m = { label: "Teal gains, gray loses.", fill: TEXT.primary };',
    'const n = <Line stroke="oklch(60% 0.2 30)" />;',
    'const o = <Line stroke="var(--chart-1, red)" />;',
    'const p = { color: "color(display-p3 1 0 0)", fill: `lab(${l} 0 0)` };',
    'const q = { stroke: "var(--chart-1)", text: getColor(x), label: y };',
    'const r = <Line stroke="color-mix(in srgb, red, blue)" />;',
    'const s = <Line stroke="light-dark(red, blue)" />;',
    "const t = <Line stroke={color(dataKey)} fill={rgb(x)} />;",
    'const u = { note: "The Budget Lab (2026)", fill: SERIES[0] };',
    "const v = `#fff`;",
  ].join("\n");
  expect(colourLiterals(sample)).toEqual([
    "3: #227773",
    "4: rgba(",
    "5: hsl(",
    '6: stroke="white"',
    '7: fill="orange"',
    '9: fill="red"',
    '9: fill="green"',
    '10: fill="Canvas"',
    "11: `#227773`",
    "12: #${…}",
    '13: textFill="red"',
    '13: labelColor="blue"',
    '14: "teal"',
    '14: "Navy"',
    "16: oklch(",
    "17: var(--chart-1,",
    "18: color(",
    "18: `lab(`",
    "20: color-mix(",
    "21: light-dark(",
    "24: `#fff`",
  ]);
});

// CSS drops a comment before it reads a var()'s comma, so a comma inside one
// names no fallback and a comma after one does. Round 3 of #61's review
// found the first failing.
test("the scan reads a var() fallback past a CSS comment", () => {
  const sample = [
    'const a = <Line stroke="var(--chart-1/* first series, kit */)" />;',
    'const b = <Line stroke="var(--chart-1/**/, red)" />;',
    'const c = <Line stroke="var(--chart-1 /* a */ /* b, c */)" />;',
    'const d = <Line stroke="var(--chart-1/* unclosed, red)" />;',
    'const e = "var(--chart\\uFEFF1, red)";',
    'const f = <Line stroke="var(--chart-1/* a */ x */, red)" />;',
  ].join("\n");
  expect(colourLiterals(sample)).toEqual([
    "2: var(--chart-1/**/,",
    "5: var(--chart﻿1,",
    "6: var(--chart-1/* a */ x */,",
  ]);
});

// var( counts only as a whole name: a spreadsheet's COVAR( is no var().
test("the scan reads var() only under its own name", () => {
  const sample = [
    'const a = "Spreadsheet check: COVAR(A2:A9, B2:B9)";',
    'const b = <Line stroke="var(--chart-1, red)" />;',
  ].join("\n");
  expect(colourLiterals(sample)).toEqual(["2: var(--chart-1,"]);
});

// A check before round 4 of #61's review found three forms the scan missed.
test("the scan reads a template inside a template, a computed colour key and an escape inside var()", () => {
  const sample = [
    "const a = `${`#`}c00`;",
    "const b = `${`rgb`}(200 0 0)`;",
    'const c = { value: "Mark", ["fill"]: "Canvas" };',
    'const d = <Line stroke="var(--chart\\)1, red)" />;',
  ].join("\n");
  expect(colourLiterals(sample)).toEqual([
    "1: `#c00`",
    "2: `rgb(`",
    '3: fill="Canvas"',
    "4: var(--chart\\",
  ]);
});

// A part made at run time stays after "#" inside a nested template, and a
// tagged template's part that holds no escape the language reads, such as
// \u alone, reads as written.
test("the scan reads a nested run-time part after # and a tagged template's raw text", () => {
  const sample = [
    "const a = `#${`${hex}`}`;",
    "const b = String.raw`#c00\\u`.slice(0, 4);",
    "const c = `#${`00${last}`}`;",
    "const d = `#00${last}`;",
    "const e = `#${`c`}${x}`;",
    "const f = `#${`c0`}${`${x}`}`;",
    "const g = `#c00${x}`;",
    "const h = `#${`zz`}`;",
    "const i = `#section-${id}`;",
  ].join("\n");
  expect(colourLiterals(sample)).toEqual([
    "1: #${…}",
    "2: `#c00`",
    "3: #${…}",
    "4: #${…}",
    "5: #${…}",
    "6: #${…}",
    "7: `#c00`",
  ]);
});

// A "#" that opens a url() reference names an element, so the hex value and
// the run-time part after it pass; a "#" outside url() still fails, in the
// same string or alone.
test("the scan passes a url() reference to an element's id", () => {
  const sample = [
    "const a = <g clipPath={`url(#a${id})`} />;",
    "const b = <g clipPath={`url(#${id})`} />;",
    'const c = <rect fill="url(#abc)" />;',
    "const d = <g mask={`URL( '#ab${id}' )`} />;",
    "const e = <line stroke={`#a${id}`} />;",
    "const f = <line stroke={`url(#a) #0${x}`} />;",
    'const g = <line stroke="url(#abc) #abc" />;',
  ].join("\n");
  expect(colourLiterals(sample)).toEqual(["5: #${…}", "6: #${…}", "7: #abc"]);
});

// Each fails once, at its tag. #60's case comes first; then a stylesheet
// with no colour at all; then the forms rounds 1 and 2 of #61's review used
// to hide a colour from the CSS scan this rule replaced.
test("the scan fails every <style> element, whatever it holds", () => {
  const sample = [
    "const a = <style>.series &#123; stroke: #227773; &#125;</style>;",
    'const b = <style>{".a { opacity: 1 }"}</style>;',
    "const c = <sTyle>.a &#123; color: red &#125;</sTyle>;",
    'const d = <style ref={(node) => { if (node) node.textContent = ".a { color: red }"; }} />;',
    'const e = <style children={".a { color: red }"} />;',
    "const f = <style dangerouslySetInnerHTML={{ __html: css }} />;",
    "const g = <style {...props} />;",
    "const h = (",
    "  <style>",
    "    .a &#123; color: re",
    '    {"d }"}',
    "  </style>",
    ");",
    'const i = <style>{".a { background: url(/a/*) } .b { color: red }"}</style>;',
    'const j = <style>{".a { content: \\"x\\\\\\r\\n\\"; color: red }"}</style>;',
    'const k = <style>{".a { background: url(/a\\\\)/*); color: red }"}</style>;',
    'const l = <style>{".b { color: #f00 }"}</style>;',
  ].join("\n");
  expect(colourLiterals(sample)).toEqual([
    "1: <style> element",
    "2: <style> element",
    "3: <sTyle> element",
    "4: <style> element",
    "5: <style> element",
    "6: <style> element",
    "7: <style> element",
    "9: <style> element",
    "14: <style> element",
    "15: <style> element",
    "16: <style> element",
    "17: <style> element",
    "17: #f00",
  ]);
});

test("the scan covers every file that draws a chart", () => {
  const names = CHART_FILES.map((path) => relative(ROOT, path));
  expect(names).toContain("src/components/ShiftSweep.jsx");
  expect(names).toContain("src/components/AIScenarios.jsx");
  expect(names).toContain("src/components/IncomeDistributionBreakdown.jsx");
  expect(names).toContain("src/utils/chartStyles.js");
  expect(names).toContain("src/charts/kitTheme.js");
  // The app/ directory draws no chart today; the scan reads it all the same,
  // so a chart added there is checked.
  expect(sourceFiles(APP).length).toBeGreaterThan(0);
});

test.each(CHART_FILES.map((path) => [relative(ROOT, path), path]))(
  "%s holds no colour literal",
  (_name, path) => {
    expect(colourLiterals(readFileSync(path, "utf8"))).toEqual([]);
  },
);
