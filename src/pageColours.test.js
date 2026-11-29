import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";

import { parse } from "espree";
import postcss from "postcss";

// The page takes its colours from @policyengine/ui-kit tokens, as the charts
// do. This guard reads the site's own stylesheets and every string in its
// components, and fails on a colour literal: a hex value, a colour function
// such as rgb(), hsl() or oklch(), or a named or system colour such as white
// or Canvas. A literal may stay only on ALLOWED, below, with its reason.
//
// color-mix() passes when each colour it mixes is a token, a var() with no
// fallback, or transparent: color-mix(in srgb, var(--background) 92%,
// transparent) is the kit's page white at 92%.
//
// noHex.test.js holds the chart files to stricter rules of their own.
// public/ai-inequality.html, the talk deck, keeps its own palette and isn't
// read here.

const ROOT = process.cwd();

// The CSS named colours (CSS Color 4) and the system colours, current and
// deprecated. A system colour paints whatever the browser or OS chooses.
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
const SYSTEM_COLOURS = new Set(
  `accentcolor accentcolortext activetext buttonborder buttonface buttontext
  canvas canvastext field fieldtext graytext highlight highlighttext linktext
  mark marktext selecteditem selecteditemtext visitedtext activeborder
  activecaption appworkspace background buttonhighlight buttonshadow
  captiontext inactiveborder inactivecaption inactivecaptiontext
  infobackground infotext menu menutext scrollbar threeddarkshadow threedface
  threedhighlight threedlightshadow threedshadow window windowframe
  windowtext`.split(/\s+/),
);

// Properties whose words are names, never colours: a font, an animation, a
// grid area, generated content.
const NAME_ONLY =
  /^(font|font-family|font-feature-settings|font-variation-settings|font-palette|transition|transition-property|transition-behavior|animation|animation-name|animation-timeline|will-change|content|quotes|counter-reset|counter-increment|counter-set|list-style|list-style-type|grid|grid-area|grid-template|grid-template-areas|grid-row|grid-row-start|grid-row-end|grid-column|grid-column-start|grid-column-end|container|container-name|view-transition-name|view-transition-class|anchor-name|position-anchor|timeline-scope|scroll-timeline|scroll-timeline-name|view-timeline|view-timeline-name|page)$/i;

// A function that makes a colour. CSS allows no space before the
// parenthesis, so prose such as "The Budget Lab (2026)" names none.
const COLOUR_FUNCTION =
  /(?<![\w-])(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix|light-dark|device-cmyk|contrast-color)\(/gi;

// Decode CSS escapes outside strings, so \72 ed reads as "red".
function unescapeCss(text) {
  return text.replace(
    /\\(?:([0-9a-f]{1,6})[ \t\n\r\f]?|([^\n]))/gi,
    (_m, hex, ch) =>
      hex ? String.fromCodePoint(parseInt(hex, 16) || 0xfffd) : ch,
  );
}

// Blank what can't name a colour: comments, strings and the inside of an
// unquoted url(). Lengths stay, so positions still line up.
function blankNonColour(text) {
  const blank = (s) => s.replace(/[^\n]/g, " ");
  return text
    .replace(
      /\/\*[\s\S]*?(?:\*\/|$)|"(?:\\[\s\S]|[^"\\\n])*(?:"|$)|'(?:\\[\s\S]|[^'\\\n])*(?:'|$)/g,
      blank,
    )
    .replace(
      /(?<![\w-])(url\()([^)]*)(\))/gi,
      (_m, open, inner, close) => open + blank(inner) + close,
    );
}

// The index just past the parenthesis that closes the one at open.
function closingParen(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === "(") depth++;
    else if (text[i] === ")" && --depth === 0) return i + 1;
  }
  return text.length;
}

// color-mix(in <space>, <colour> [p%], <colour> [p%]) whose colours are all
// tokens or transparent.
function tokenMix(args) {
  const parts = args.split(",").map((part) => part.trim());
  if (parts.length !== 3 || !/^in\s+[a-z-]+(\s+[a-z]+\s+hue)?$/i.test(parts[0]))
    return false;
  return parts
    .slice(1)
    .every((part) =>
      /^(var\(\s*--[\w-]+\s*\)|transparent)(\s+[\d.]+%)?$|^[\d.]+%\s+(var\(\s*--[\w-]+\s*\)|transparent)$/i.test(
        part,
      ),
    );
}

// Every colour literal in a CSS value, in order. With a property, words count
// too (white, Canvas), unless the property only holds names; without one, as
// for a string in a component that styles nothing, only hex values and
// colour functions do.
export function valueLiterals(value, property) {
  const unescaped = unescapeCss(value);
  const text = blankNonColour(unescaped);
  const found = [];
  const taken = [];
  for (const match of text.matchAll(COLOUR_FUNCTION)) {
    const start = match.index;
    if (taken.some(([a, b]) => start >= a && start < b)) continue;
    const end = closingParen(text, start + match[0].length - 1);
    const name = match[1].toLowerCase();
    if (
      name === "color-mix" &&
      tokenMix(text.slice(start + match[0].length, end - 1))
    ) {
      taken.push([start, end]);
      continue;
    }
    found.push([start, unescaped.slice(start, end).replace(/\s+/g, " ")]);
    taken.push([start, end]);
  }
  const outside = (i) => !taken.some(([a, b]) => i >= a && i < b);
  // In a CSS value any "#" outside a string or url() is a colour. A string
  // that styles nothing may hold a link's #fragment, so there only a whole
  // hex value counts.
  const hex =
    property === undefined
      ? /#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})(?![\w-])/gi
      : /#[\w-]*/g;
  for (const match of text.matchAll(hex)) {
    if (outside(match.index)) found.push([match.index, match[0]]);
  }
  const prop = (property ?? "").replace(/^-(webkit|moz|ms|o)-/i, "");
  if (property !== undefined && !NAME_ONLY.test(prop)) {
    for (const match of text.matchAll(/(?<![\w-])[a-z_][\w-]*(?![\w-(])/gi)) {
      const word = match[0].toLowerCase();
      if (
        outside(match.index) &&
        (NAMED_COLOURS.has(word) || SYSTEM_COLOURS.has(word))
      )
        found.push([match.index, match[0]]);
    }
  }
  return found.sort(([a], [b]) => a - b).map(([, literal]) => literal);
}

// Where a declaration sits: its rule's selector inside any at-rules.
function where(node) {
  const parts = [];
  for (let p = node.parent; p && p.type !== "root"; p = p.parent) {
    if (p.type === "rule") parts.unshift(p.selector.replace(/\s+/g, " "));
    else if (p.type === "atrule")
      parts.unshift(`@${p.name} ${p.params}`.replace(/\s+/g, " ").trim());
  }
  return parts.join(" ");
}

// Every colour literal in a stylesheet: { line, selector, property, value,
// literals }, one per declaration that holds any.
export function cssColourLiterals(css) {
  const found = [];
  postcss.parse(css).walkDecls((decl) => {
    const value = decl.raws.value?.raw ?? decl.value;
    const literals = valueLiterals(value, decl.prop.toLowerCase());
    if (literals.length) {
      found.push({
        line: decl.source.start.line,
        selector: where(decl),
        property: decl.prop,
        value: value.replace(/\s+/g, " ").trim(),
        literals,
      });
    }
  });
  return found;
}

function walk(node, visit, parent = null) {
  if (!node || typeof node.type !== "string") return;
  visit(node, parent);
  for (const [key, value] of Object.entries(node)) {
    if (key === "loc" || key === "range") continue;
    if (Array.isArray(value))
      value.forEach((child) => walk(child, visit, node));
    else if (value && typeof value === "object") walk(value, visit, node);
  }
}

// A style key as a CSS property: backgroundColor is background-color,
// WebkitMask is -webkit-mask.
const kebab = (key) =>
  key
    .replace(
      /^(Webkit|Moz|ms|O)(?=[A-Z])/,
      (prefix) => `-${prefix.toLowerCase()}`,
    )
    .replace(/[A-Z]/g, (ch) => `-${ch.toLowerCase()}`);

// A property or attribute that takes a colour, in camel or kebab case.
const COLOUR_KEY =
  /^-?(?:webkit-|moz-|ms-)?(colou?r|background|border|outline|box-shadow|text-shadow|fill|stroke|caret|accent|text-decoration|column-rule|stop-color|flood-color|lighting-color|text-emphasis|scrollbar-color|mask)/i;

// Each string in an expression, as [node, text, built]: string literals, and
// template literals read whole, with any interpolation as a space. built is
// true when a "#" comes just before an interpolation, a hex value made at run
// time.
function strings(root) {
  const out = [];
  walk(root, (node, parent) => {
    if (node.type === "Literal" && typeof node.value === "string") {
      out.push([node, node.value, false]);
    }
    if (
      node.type === "TemplateLiteral" &&
      parent?.type !== "TaggedTemplateExpression"
    ) {
      let text = "";
      let built = false;
      node.quasis.forEach((quasi, i) => {
        text += quasi.value.cooked ?? quasi.value.raw;
        if (i < node.expressions.length) {
          built ||= text.endsWith("#");
          text += " ";
        }
      });
      out.push([node, text, built]);
    }
    if (node.type === "TaggedTemplateExpression") {
      const raw = node.quasi.quasis.map((q) => q.value.raw);
      const built = raw.slice(0, -1).some((part) => part.endsWith("#"));
      out.push([node, raw.join(" "), built]);
    }
  });
  return out;
}

const keyName = (key) =>
  key?.type === "Identifier"
    ? key.name
    : typeof key?.value === "string"
      ? key.value
      : null;

// Every colour literal in a component's source, as "line: literal".
export function jsColourLiterals(source) {
  const ast = parse(source, {
    ecmaVersion: "latest",
    sourceType: "module",
    ecmaFeatures: { jsx: true },
    loc: true,
  });
  const found = new Map();
  const add = (node, literal) =>
    found.set(`${node.loc.start.line}:${node.loc.start.column}:${literal}`, [
      node.loc.start.line,
      literal,
    ]);
  // A string anywhere: hex values, colour functions, or a whole string that
  // names a colour.
  for (const [node, text, built] of strings(ast)) {
    for (const literal of valueLiterals(text)) add(node, literal);
    if (NAMED_COLOURS.has(text.trim().toLowerCase())) add(node, text.trim());
    if (built) add(node, "#${…}");
  }
  // A string in a property or attribute that takes a colour, read as that
  // CSS property's value, so "2px solid white" names white.
  const asProperty = (value, key) => {
    if (typeof key !== "string" || !COLOUR_KEY.test(kebab(key))) return;
    for (const [node, text] of strings(value)) {
      for (const literal of valueLiterals(text, kebab(key))) add(node, literal);
    }
  };
  walk(ast, (node) => {
    if (node.type === "Property" && !node.computed) {
      asProperty(node.value, keyName(node.key));
    }
    if (node.type === "JSXAttribute" && node.name.type === "JSXIdentifier") {
      asProperty(node.value, node.name.name);
    }
    // A <style> element holds CSS this scan doesn't read as CSS.
    if (
      node.type === "JSXOpeningElement" &&
      node.name.type === "JSXIdentifier" &&
      node.name.name.toLowerCase() === "style"
    ) {
      add(node, "<style>");
    }
  });
  return [...found.values()]
    .sort(([a], [b]) => a - b)
    .map(([line, literal]) => `${line}: ${literal}`);
}

// Literals with no kit token to take their place. Each entry names one
// declaration, by file, selector, property and whole value, so any edit to
// it, or a new literal beside it, fails until this list says why.
const ALLOWED = [
  {
    file: "src/App.css",
    selector: ".card::before",
    property: "-webkit-mask",
    value: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
    why: "a mask layer: only its alpha matters, and the colour never paints",
  },
  {
    file: "src/App.css",
    selector: ".card::before",
    property: "mask",
    value: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
    why: "a mask layer: only its alpha matters, and the colour never paints",
  },
  {
    file: "src/components/PolicyEngineCapabilities.css",
    selector: ".capability-link:hover",
    property: "box-shadow",
    value: "0 4px 12px rgba(0, 0, 0, 0.08)",
    why: "a neutral shadow: the kit defines no shadow colour, and --foreground turns light in dark mode",
  },
  {
    file: "src/components/PolicyScenarios.css",
    selector: ".scenario-card",
    property: "box-shadow",
    value: "0 4px 12px rgba(0, 0, 0, 0.08)",
    why: "a neutral shadow: the kit defines no shadow colour, and --foreground turns light in dark mode",
  },
  {
    file: "src/components/PolicyScenarios.css",
    selector: ".scenario-card:hover",
    property: "box-shadow",
    value: "0 12px 32px rgba(0, 0, 0, 0.15)",
    why: "a neutral shadow: the kit defines no shadow colour, and --foreground turns light in dark mode",
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-sm",
    value: "0 1px 2px rgba(0, 0, 0, 0.05)",
    why: "a neutral shadow: the kit defines no shadow colour, and --foreground turns light in dark mode",
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-md",
    value:
      "0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06)",
    why: "a neutral shadow: the kit defines no shadow colour, and --foreground turns light in dark mode",
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-lg",
    value:
      "0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05)",
    why: "a neutral shadow: the kit defines no shadow colour, and --foreground turns light in dark mode",
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-xl",
    value:
      "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
    why: "a neutral shadow: the kit defines no shadow colour, and --foreground turns light in dark mode",
  },
];

function filesUnder(dir, keep) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return filesUnder(path, keep);
    return keep(path) ? [path] : [];
  });
}

const SCANNED = ["src", "app"]
  .flatMap((dir) =>
    filesUnder(join(ROOT, dir), (path) => /\.(css|jsx?|mjs)$/.test(path)),
  )
  .filter((path) => !/\.test\.jsx?$/.test(path))
  .map((path) => relative(ROOT, path))
  .sort();
const STYLESHEETS = SCANNED.filter((path) => path.endsWith(".css"));
const COMPONENTS = SCANNED.filter((path) => !path.endsWith(".css"));

const allowed = (file, { selector, property, value }) =>
  ALLOWED.find(
    (entry) =>
      entry.file === file &&
      entry.selector === selector &&
      entry.property === property &&
      entry.value === value,
  );

test("the CSS scan finds each kind of colour literal", () => {
  const sample = `
    .a { color: #227773; background: white; }
    .b { border: 1px solid rgba(0, 0, 0, 0.1); box-shadow: 0 1px hsl(0 0% 0%); }
    .c { color: var(--foreground); background: var(--x, red); }
    .d { background: url(#grad); content: "#fff white"; font-family: Gold, serif; }
    .e { transition: background 0.2s, color 0.2s; outline-color: Canvas; }
    .f { color: color-mix(in srgb, var(--background) 92%, transparent); }
    .g { color: color-mix(in srgb, #fff 92%, transparent); }
    .h { color: color-mix(in oklab, var(--a, red), var(--b)); }
    .i { color: \\72 ed; background: /* white */ var(--muted); }
    #fab .j { color: currentColor; fill: none; stroke: transparent; }
    .k { --shadow: 0 4px 14px rgba(57, 198, 192, 0.25); }
    @media (max-width: 768px) { .l { color: Teal; } }
    .m { mask: linear-gradient(#fff 0 0) content-box; color: light-dark(red, blue); }
  `;
  expect(
    cssColourLiterals(sample).map(
      ({ selector, property, literals }) =>
        `${selector} ${property}: ${literals.join(" ")}`,
    ),
  ).toEqual([
    ".a color: #227773",
    ".a background: white",
    ".b border: rgba(0, 0, 0, 0.1)",
    ".b box-shadow: hsl(0 0% 0%)",
    ".c background: red",
    ".e outline-color: Canvas",
    ".g color: color-mix(in srgb, #fff 92%, transparent)",
    ".h color: color-mix(in oklab, var(--a, red), var(--b))",
    ".i color: red",
    ".k --shadow: rgba(57, 198, 192, 0.25)",
    "@media (max-width: 768px) .l color: Teal",
    ".m mask: #fff",
    ".m color: light-dark(red, blue)",
  ]);
});

test("the component scan finds colour literals in strings and styles", () => {
  const sample = [
    "// #ffffff in a comment",
    'const a = <p style={{ color: "#e53e3e" }} />;',
    'const b = { border: "2px solid white", padding: "1rem" };',
    'const c = <div style={{ backgroundColor: x ? "#fff3cd" : undefined }} />;',
    'const d = { color: "var(--primary)", label: "Teal gains, gray loses." };',
    'const e = <Icon stroke={1.5} fill="white" />;',
    'const f = { "AI Research": "#7c3aed" };',
    "const g = `#${hex}`;",
    'const h = { boxShadow: "0 4px 12px rgba(0, 0, 0, 0.08)" };',
    'const i = <style>{".x { color: red }"}</style>;',
    'const j = { background: "color-mix(in srgb, var(--background) 50%, transparent)" };',
    'const k = ["navy", "The Budget Lab (2026)", "https://example.org/#about"];',
    'const l = { outlineColor: "Canvas", transition: "color 0.2s" };',
  ].join("\n");
  expect(jsColourLiterals(sample)).toEqual([
    "2: #e53e3e",
    "3: white",
    "4: #fff3cd",
    "6: white",
    "7: #7c3aed",
    "8: #${…}",
    "9: rgba(0, 0, 0, 0.08)",
    "10: <style>",
    "12: navy",
    "13: Canvas",
  ]);
});

test("the scan reads every stylesheet the app imports and every component", () => {
  const globals = readFileSync(join(ROOT, "app", "globals.css"), "utf8");
  const imported = [...globals.matchAll(/@import\s+"(\.\.\/[^"]+)"/g)].map(
    ([, path]) => relative(ROOT, join(ROOT, "app", path)),
  );
  expect(imported.length).toBeGreaterThan(20);
  for (const path of [...imported, "app/globals.css"]) {
    expect(STYLESHEETS, path).toContain(path);
  }
  for (const path of [
    "src/components/UpratingViewer.jsx",
    "src/components/StochasticForecasting.jsx",
    "src/views/References.jsx",
    "app/layout.jsx",
  ]) {
    expect(COMPONENTS, path).toContain(path);
  }
});

test.each(STYLESHEETS)(
  "%s holds no colour literal off the allowlist",
  (file) => {
    const css = readFileSync(join(ROOT, file), "utf8");
    const left = cssColourLiterals(css)
      .filter((found) => !allowed(file, found))
      .map(
        ({ line, selector, property, literals }) =>
          `${line}: ${selector} { ${property}: ${literals.join(" ")} }`,
      );
    expect(left).toEqual([]);
  },
);

test.each(COMPONENTS)("%s holds no colour literal", (file) => {
  expect(jsColourLiterals(readFileSync(join(ROOT, file), "utf8"))).toEqual([]);
});

test("each allowlist entry still names a literal, with a reason", () => {
  const stale = ALLOWED.filter(
    (entry) =>
      !entry.why?.trim() ||
      !cssColourLiterals(readFileSync(join(ROOT, entry.file), "utf8")).some(
        (found) => allowed(entry.file, found) === entry,
      ),
  ).map(({ file, selector, property }) => `${file} ${selector} ${property}`);
  expect(stale).toEqual([]);
});
