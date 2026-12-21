import { readFileSync, readdirSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";

import { parse } from "espree";
import postcss from "postcss";

// The page takes its colours from @policyengine/ui-kit tokens, as the charts
// do. This guard reads the site's own stylesheets, components and data under
// src/ and app/, and fails on a colour that doesn't come from the kit:
//
// - a hex value; a colour function such as rgb(), hsl() or oklch(); or a
//   named, system or -webkit- colour such as white, Canvas or -webkit-link.
// - a --color-* name that neither the kit's tokens.css nor the site's
//   stylesheets define. Tailwind keeps its default palette beside the kit's,
//   so var(--color-red-500), theme(--color-white), @apply bg-red-500 and
//   className="text-white" all paint colours the kit doesn't have.
// - a stock Tailwind shadow, such as shadow-md, var(--shadow-2xl) or
//   theme(--shadow-2xl), which draws black at an alpha. The site's own
//   --shadow-* variables pass: var(--shadow-md), or shadow-(--shadow-md) in
//   a class.
// - a data: SVG or stylesheet, which paints colours of its own; a <style>
//   element; and a keyword that resets a colour to the browser's default,
//   such as color: initial.
//
// color-mix(), light-dark() and relative colours pass when every colour they
// take is a token, transparent or currentColor: color-mix(in srgb,
// var(--background) 92%, transparent) is the kit's page white at 92%.
//
// A literal may stay only on one of the allowlists below, with its reason.
//
// The guard stops an honest edit, not a determined one. KNOWN LIMITS, at the
// end of this file, lists what it can't see.
//
// noHex.test.js holds the chart files to stricter rules of their own.
// public/ai-inequality.html, the talk deck, keeps its own palette and isn't
// read here.

const ROOT = process.cwd();
const read = (path) => readFileSync(join(ROOT, path), "utf8");

// ---------------------------------------------------------------------------
// Colour words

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
// Chromium takes these vendor keywords as colours too. -webkit-text, the
// element's own colour, passes as currentColor does.
const VENDOR_COLOURS = new Set([
  "-webkit-link",
  "-webkit-activelink",
  "-webkit-focus-ring-color",
]);
// System colours that are also everyday names: a transition lists
// "background", an animation may be called "highlight", a grid line "menu".
// In a custom property these count only as the whole value or when written
// with a capital, as Canvas or Highlight; CanvasText and the other compound
// names always count.
const PLAIN_SYSTEM_WORDS = new Set([
  "background",
  "canvas",
  "field",
  "highlight",
  "mark",
  "menu",
  "scrollbar",
  "window",
]);
const isColourWord = (word) => {
  const lower = word.toLowerCase();
  return (
    NAMED_COLOURS.has(lower) ||
    SYSTEM_COLOURS.has(lower) ||
    VENDOR_COLOURS.has(lower)
  );
};

// Properties whose words are names, never colours: a font, an animation, a
// grid line or area, a counter.
const NAME_ONLY =
  /^(font|font-family|font-feature-settings|font-variation-settings|font-palette|src|transition|transition-property|transition-behavior|animation|animation-name|animation-timeline|will-change|quotes|counter-reset|counter-increment|counter-set|list-style-type|grid|grid-area|grid-template|grid-template-areas|grid-template-columns|grid-template-rows|grid-row|grid-row-start|grid-row-end|grid-column|grid-column-start|grid-column-end|container|container-name|view-transition-name|view-transition-class|anchor-name|position-anchor|timeline-scope|scroll-timeline|scroll-timeline-name|view-timeline|view-timeline-name|page)$/i;

// A property set to one of these keywords takes the browser's default
// colour, black or white whatever the kit's theme says.
const BROWSER_DEFAULT =
  /^(color|fill|stop-color|flood-color|lighting-color|-webkit-tap-highlight-color|all)$/i;
const NOT_INHERITED = /^(stop-color|flood-color|lighting-color)$/i;

// A function that makes a colour. CSS allows no space before the
// parenthesis, so prose such as "The Budget Lab (2026)" names none.
const COLOUR_FUNCTION =
  /(?<![\w-])(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix|light-dark|device-cmyk|contrast-color|alpha)\(/gi;

// ---------------------------------------------------------------------------
// The files, and the kit's colour names

function filesUnder(dir, keep) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return filesUnder(path, keep);
    return keep(path) ? [path] : [];
  });
}

const SCANNED = ["src", "app"]
  .flatMap((dir) =>
    filesUnder(join(ROOT, dir), (path) => /\.(css|[cm]?jsx?|json)$/.test(path)),
  )
  .filter((path) => !/\.test\.jsx?$/.test(path))
  .map((path) => relative(ROOT, path))
  .sort();
const STYLESHEETS = SCANNED.filter((path) => path.endsWith(".css"));
const COMPONENTS = SCANNED.filter((path) => /\.[cm]?jsx?$/.test(path));
const DATA = SCANNED.filter((path) => path.endsWith(".json"));

// Every --color-* name a stylesheet defines.
const colourNames = (css) =>
  new Set(
    [...css.matchAll(/(?<![\w-])(--color-[\w-]+)\s*:/g)].map(([, n]) => n),
  );
const KIT_COLOURS = colourNames(
  read("node_modules/@policyengine/ui-kit/src/theme/tokens.css"),
);
const TAILWIND_COLOURS = colourNames(
  read("node_modules/tailwindcss/theme.css"),
);
const SITE_COLOURS = new Set(
  STYLESHEETS.flatMap((file) => [...colourNames(read(file))]),
);
// A --color-* name that neither the kit nor the site defines, such as
// Tailwind's --color-red-500.
const foreignColour = (name) =>
  name.startsWith("--color-") &&
  !KIT_COLOURS.has(name) &&
  !SITE_COLOURS.has(name);

// Every custom property a stylesheet defines, and those its @theme blocks
// define, which are all Tailwind's theme() and utilities read.
const propertyNames = (css) =>
  new Set([...css.matchAll(/(?<![\w-])(--[\w-]+)\s*:/g)].map(([, n]) => n));
function themeNames(css) {
  const names = new Set();
  postcss
    .parse(css)
    .walkAtRules("theme", (rule) =>
      rule.walkDecls((decl) => names.add(decl.prop)),
    );
  return names;
}
// Tailwind's stock shadows, such as --shadow-2xl, draw black at an alpha
// (tailwindcss/theme.css). The site's own neutral shadows sit on the
// allowlist one declaration at a time, so a stock one counts as a literal
// unless the kit or the site defines it: anywhere for var(), and in @theme
// for theme() and the shadow utilities, which read only the theme.
const STOCK_SHADOWS = new Set(
  [
    ...read("node_modules/tailwindcss/theme.css").matchAll(
      /(?<![\w-])(--(?:inset-|drop-|text-)?shadow(?:-[\w-]+)?)\s*:/g,
    ),
  ].map(([, n]) => n),
);
const KIT_NAMES = propertyNames(
  read("node_modules/@policyengine/ui-kit/src/theme/tokens.css"),
);
const SITE_NAMES = new Set(
  STYLESHEETS.flatMap((file) => [...propertyNames(read(file))]),
);
const SITE_THEME_NAMES = new Set(
  STYLESHEETS.flatMap((file) => [...themeNames(read(file))]),
);
const foreignShadow = (name, inTheme) =>
  STOCK_SHADOWS.has(name) &&
  !KIT_NAMES.has(name) &&
  !(inTheme ? SITE_THEME_NAMES : SITE_NAMES).has(name);

// ---------------------------------------------------------------------------
// CSS values

// Decode CSS escapes outside strings, so \72 ed reads as "red". As in CSS,
// zero, a surrogate or a code point past U+10FFFF reads as U+FFFD.
function unescapeCss(text) {
  return text.replace(
    /\\(?:([0-9a-f]{1,6})[ \t\n]?|([^\n]))/gi,
    (_m, hex, ch) => {
      if (!hex) return ch;
      const code = parseInt(hex, 16);
      const valid =
        code > 0 && code <= 0x10ffff && !(code >= 0xd800 && code <= 0xdfff);
      return String.fromCodePoint(valid ? code : 0xfffd);
    },
  );
}

// The index just past the end of the string that opens at i.
function stringEnd(text, i) {
  const quote = text[i];
  let j = i + 1;
  while (j < text.length && text[j] !== quote && text[j] !== "\n") {
    j += text[j] === "\\" ? 2 : 1;
  }
  return Math.min(text[j] === quote ? j + 1 : j, text.length);
}

// Blank what can't name a colour: comments, strings and the inside of
// url(), in one pass that reads them as CSS does. An escape is never a
// delimiter, so \" opens no string and "/*" inside url() opens no comment.
// Lengths stay, so positions still line up. Returns the blanked text and
// what each url() held.
const ESCAPE = /\\(?:[0-9a-f]{1,6}[ \t\n]?|[\s\S])/iy;
function blankNonColour(text) {
  const blank = (s) => s.replace(/[^\n]/g, " ");
  const urls = [];
  let out = "";
  let i = 0;
  while (i < text.length) {
    ESCAPE.lastIndex = i;
    const escape = ESCAPE.exec(text);
    if (escape) {
      out += escape[0];
      i += escape[0].length;
      continue;
    }
    if (text.startsWith("/*", i)) {
      const close = text.indexOf("*/", i + 2);
      const end = close === -1 ? text.length : close + 2;
      out += blank(text.slice(i, end));
      i = end;
      continue;
    }
    if (text[i] === '"' || text[i] === "'") {
      const end = stringEnd(text, i);
      out += blank(text.slice(i, end));
      i = end;
      continue;
    }
    if (
      text.slice(i, i + 4).toLowerCase() === "url(" &&
      !/[\w-]/.test(text[i - 1] ?? "")
    ) {
      let j = i + 4;
      while (/\s/.test(text[j] ?? "")) j++;
      if (text[j] === '"' || text[j] === "'") j = stringEnd(text, j);
      while (j < text.length && text[j] !== ")") j += text[j] === "\\" ? 2 : 1;
      j = Math.min(j, text.length);
      urls.push(text.slice(i + 4, j));
      out += "url(" + blank(text.slice(i + 4, j));
      i = j;
      continue;
    }
    out += text[i];
    i += 1;
  }
  return { text: out, urls };
}

// The text with each comment blanked to spaces. Strings, url() and escapes
// stay as they are, and a "/*" inside them opens no comment.
function blankComments(text) {
  let out = "";
  let i = 0;
  while (i < text.length) {
    ESCAPE.lastIndex = i;
    const escape = ESCAPE.exec(text);
    let end = escape ? i + escape[0].length : i + 1;
    if (!escape && text.startsWith("/*", i)) {
      const close = text.indexOf("*/", i + 2);
      end = close === -1 ? text.length : close + 2;
      out += text.slice(i, end).replace(/[^\n]/g, " ");
      i = end;
      continue;
    }
    if (!escape && (text[i] === '"' || text[i] === "'"))
      end = stringEnd(text, i);
    else if (
      !escape &&
      text.slice(i, i + 4).toLowerCase() === "url(" &&
      !/[\w-]/.test(text[i - 1] ?? "")
    ) {
      end = i + 4;
      while (/\s/.test(text[end] ?? "")) end++;
      if (text[end] === '"' || text[end] === "'") end = stringEnd(text, end);
      while (end < text.length && text[end] !== ")")
        end += text[end] === "\\" ? 2 : 1;
      end = Math.min(end, text.length);
    }
    out += text.slice(i, end);
    i = end;
  }
  return out;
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

// The index of the parenthesis that closes the one at open, or -1 if none
// does.
function matchingParen(text, open) {
  const close = closingParen(text, open);
  let depth = 0;
  for (let i = open; i < close; i++) {
    if (text[i] === "(") depth++;
    else if (text[i] === ")") depth--;
  }
  return depth === 0 ? close - 1 : -1;
}

// text split where sep matches outside parentheses.
function splitTop(text, sep) {
  const parts = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "(") depth++;
    else if (text[i] === ")") depth--;
    else if (depth === 0 && sep.test(text[i])) {
      parts.push(text.slice(start, i));
      start = i + 1;
    }
  }
  parts.push(text.slice(start));
  return parts.map((part) => part.trim()).filter(Boolean);
}

// The words a relative colour's channels may use, as in rgb(from var(--x)
// r g b / 50%).
const CHANNEL_WORDS = new Set(
  `r g b h s l w c a x y z alpha none calc min max clamp round mod rem abs
  sign sin cos tan pi e infinity srgb srgb-linear display-p3 a98-rgb
  prophoto-rgb rec2020 xyz xyz-d50 xyz-d65 deg grad rad turn`.split(/\s+/),
);

// A colour made only from tokens: var() naming a custom property that isn't
// a foreign --color-*, with any fallback made only of tokens too;
// transparent; currentColor; or color-mix(), light-dark() or a relative
// colour made of those.
function tokenColour(expr) {
  const text = expr.trim();
  if (/^(transparent|currentcolor)$/i.test(text)) return true;
  const fn = /^([\w-]+)\(/.exec(text);
  if (!fn || closingParen(text, fn[0].length - 1) !== text.length) return false;
  const name = fn[1].toLowerCase();
  const inner = text.slice(fn[0].length, -1).trim();
  if (name === "var") {
    const [property, ...fallback] = splitTop(inner, /,/);
    return (
      /^--[\w-]+$/.test(property ?? "") &&
      !foreignColour(property) &&
      (!fallback.length || tokenColour(fallback.join(", ")))
    );
  }
  if (name === "color-mix") {
    const [space, ...colours] = splitTop(inner, /,/);
    // A colour may carry an amount: 40%; a calc(), min(), max(), clamp() or
    // round() that names no colour, as in calc(var(--k) * 1%); or var(--k), whose
    // fallback is an amount too, as in var(--k, 30%). Each must be the whole
    // amount, so var(--k, calc(80%), white) slips in no second colour.
    const amount = (part) => {
      if (/^[\d.]+%$/.test(part)) return true;
      const fn = /^(calc|min|max|clamp|round|var)\(/i.exec(part);
      if (!fn || closingParen(part, fn[0].length - 1) !== part.length)
        return false;
      if (fn[1].toLowerCase() !== "var")
        return (
          !part.includes("#") &&
          [...part.matchAll(/var\(\s*(--[\w-]+)/gi)].every(
            ([, name]) => !foreignColour(name),
          )
        );
      const [property, ...fallback] = splitTop(part.slice(4, -1), /,/);
      return (
        /^--[\w-]+$/.test(property ?? "") &&
        !foreignColour(property) &&
        (!fallback.length || amount(fallback.join(", ")))
      );
    };
    return (
      /^in\s+[\w-]+(\s+(shorter|longer|increasing|decreasing)\s+hue)?$/i.test(
        space ?? "",
      ) &&
      colours.length >= 1 &&
      colours.every((colour) => {
        const parts = splitTop(colour, /\s/);
        if (parts.length === 1) return tokenColour(parts[0]);
        const [a, b] = parts;
        return (
          parts.length === 2 &&
          ((amount(a) && tokenColour(b)) || (tokenColour(a) && amount(b)))
        );
      })
    );
  }
  if (name === "light-dark") {
    const colours = splitTop(inner, /,/);
    return colours.length === 2 && colours.every(tokenColour);
  }
  if (/^from\s/i.test(inner)) {
    const [origin, ...channels] = splitTop(inner.slice(5), /\s/);
    const rest = channels.join(" ");
    // A channel may read a custom property, as in r g b / var(--alpha), but
    // not a foreign --color-*; a var() fallback's words are still checked.
    const VAR = /var\(\s*(--[\w-]+)/gi;
    return (
      tokenColour(origin) &&
      !rest.includes("#") &&
      [...rest.matchAll(VAR)].every(([, name]) => !foreignColour(name)) &&
      [...rest.replace(VAR, "(").matchAll(/[a-z][\w-]*/gi)].every(([word]) =>
        CHANNEL_WORDS.has(word.toLowerCase()),
      )
    );
  }
  return false;
}

// Tailwind's legacy theme keys that read the palette, as in
// theme(backgroundColor.red.500) (tailwindcss/dist/default-theme.js).
const THEME_COLOUR_KEYS = new Set(
  `colors accentColor backgroundColor borderColor boxShadowColor caretColor
  divideColor fill gradientColorStops outlineColor placeholderColor ringColor
  ringOffsetColor stroke textColor textDecorationColor`.split(/\s+/),
);

// Tailwind's names for its other legacy keys, as in theme(boxShadow.2xl),
// which reads --shadow-2xl (Uo in tailwindcss/dist/lib.js).
const THEME_KEY_NAMES = {
  animation: "animate",
  aspectRatio: "aspect",
  borderRadius: "radius",
  boxShadow: "shadow",
  containers: "container",
  fontFamily: "font",
  fontSize: "text",
  letterSpacing: "tracking",
  lineHeight: "leading",
  maxWidth: "container",
  screens: "breakpoint",
  transitionTimingFunction: "ease",
};
// Legacy keys whose bare name, or DEFAULT, is currentColor.
const CURRENT_COLOUR_KEYS = new Set([
  "borderColor",
  "divideColor",
  "ringColor",
]);

// The theme variable a theme() path names, as Tailwind 4.3 reads it:
// --color-red-500 for --color-red-500, colors.red.500, "colors.red.500",
// colors[red][500], backgroundColor.red.500, colorRed.500 or color-red-500,
// with an opacity modifier (/ 50%) and a last DEFAULT dropped, so
// colors.primary.DEFAULT reads --color-primary. A legacy colour key such as
// borderColor reads the palette; borderColor, divideColor and ringColor on
// their own are currentColor, as is stroke.none none, and read as a keyword.
// Any other key reads as Tailwind names it, its first word in kebab case.
// Null for a path it can't read. The path comes with comments blanked,
// escapes decoded, --theme()'s inline dropped and spaces removed.
function themeVariable(path) {
  const bare = (/^(["'])(.*)\1$/.exec(path)?.[2] ?? path).replace(/\/.*$/, "");
  if (bare.startsWith("--")) return /^--[\w-]+$/.test(bare) ? bare : null;
  const dotted = bare.replace(/\[(["']?)([\w.%-]+)\1\]/g, ".$2");
  if (!/^[\w%-]+(\.[\w%-]+)*$/.test(dotted)) return null;
  const [key, ...segments] = dotted.split(".");
  const rest = segments.at(-1) === "DEFAULT" ? segments.slice(0, -1) : segments;
  if (THEME_COLOUR_KEYS.has(key)) {
    if (!rest.length) return CURRENT_COLOUR_KEYS.has(key) ? "--keyword" : null;
    if (key === "stroke" && rest.join(".") === "none") return "--keyword";
    return `--color-${rest.join("-")}`;
  }
  const first = (
    Object.hasOwn(THEME_KEY_NAMES, key) ? THEME_KEY_NAMES[key] : key
  ).replace(/([a-z])([A-Z])/g, (_, a, b) => `${a}-${b.toLowerCase()}`);
  return `--${[first, ...rest].join("-")}`;
}

// Tailwind's theme() and --theme(), read at build time. Each call whose path
// reaches a colour the kit doesn't define or a stock shadow, or that can't
// be read, adds a literal to found. In prose, as for a string in a component,
// a call it can't read is left alone, so "ggplot2::theme()" and a bare
// "theme(" pass. Calls are found inside strings too, so a class in an HTML
// string counts. The value comes back with each call rewritten, at the
// same length, as var(--…) with its fallback kept: the theme value then
// reads as a token, and the fallback, which paints when the theme value is
// missing, goes through the scans like any other value.
function readTheme(raw, found, prose) {
  const text = blankComments(raw);
  // In a stylesheet, as in Tailwind, theme( inside a string or url() is text,
  // not a call. A component's string may hold HTML whose class attribute is
  // quoted, so there a call counts wherever it sits.
  const calls = prose ? text : blankNonColour(raw).text;
  let out = raw;
  let rewritten = 0;
  for (const match of calls.matchAll(/(?<![\w-])(?:--)?theme\(/gi)) {
    // A call inside a path already rewritten went with that path.
    if (match.index < rewritten) continue;
    const open = match.index + match[0].length - 1;
    const close = matchingParen(text, open);
    // CSS closes a call left open at the end of a value. No class holds an
    // unclosed call, so prose leaves one alone.
    if (close === -1 && prose) continue;
    const end = close === -1 ? text.length : close;
    let comma = end;
    for (let i = open + 1, depth = 0; i < end; i++) {
      if (text[i] === "(") depth++;
      else if (text[i] === ")") depth--;
      else if (depth === 0 && text[i] === ",") {
        comma = i;
        break;
      }
    }
    const written = unescapeCss(text.slice(open + 1, comma));
    const path = written.replace(/\s+inline\s*$/i, "").replace(/\s+/g, "");
    const name = themeVariable(path);
    if (name === null && prose) continue;
    // --theme(--shadow-md) writes var(--shadow-md), which the site's :root
    // sets; theme() and --theme(… inline) write the theme's own value.
    const themeValue =
      !match[0].startsWith("--") || /\s+inline\s*$/i.test(written);
    // Prose reports only a name Tailwind's theme defines, so a script's
    // theme(colorScheme) passes.
    const foreign =
      name !== null &&
      ((foreignColour(name) && (!prose || TAILWIND_COLOURS.has(name))) ||
        foreignShadow(name, themeValue));
    if (name === null || foreign)
      found.push([
        match.index,
        `theme(${path.replace(/^(["'])(.*)\1$/, "$2")})`,
      ]);
    if (comma === open + 1) continue;
    out =
      out.slice(0, match.index) +
      " ".repeat(match[0].length - 6) +
      "var(--" +
      "_".repeat(comma - open - 1) +
      out.slice(comma);
    rewritten = comma;
  }
  return out;
}

// Every colour literal in a CSS value, in order. With a property, hex values
// and colour words count too (white, Canvas), unless the property only holds
// names. Without one, as for a string in a component that may be prose, only
// colour functions, --color-* names, theme() and data: URLs do.
export function valueLiterals(value, property, { forcedColors = false } = {}) {
  const prop = property?.toLowerCase();
  const found = [];
  // theme(colors.teal.500) reads as a token from here on; see readTheme().
  const raw = readTheme(
    value.replace(/\r\n?|\f/g, "\n"),
    found,
    prop === undefined,
  );
  const { text: blanked, urls } = blankNonColour(raw);
  const text = unescapeCss(blanked);
  const taken = [];
  const outside = (i) => !taken.some(([a, b]) => i >= a && i < b);

  // A data: SVG or stylesheet paints colours that no token reaches.
  for (const url of urls) {
    const data = /^\s*["']?\s*data:(image\/svg\+xml|text\/css)/i.exec(url);
    if (data) found.push([0, `url(data:${data[1].toLowerCase()}…)`]);
  }
  for (const match of text.matchAll(COLOUR_FUNCTION)) {
    const start = match.index;
    if (!outside(start)) continue;
    const end = closingParen(text, start + match[0].length - 1);
    taken.push([start, end]);
    const fn = text.slice(start, end);
    if (!tokenColour(fn)) found.push([start, fn.replace(/\s+/g, " ")]);
  }
  for (const match of text.matchAll(/(?<![\w-])var\(\s*(--[\w-]+)/gi)) {
    if (
      outside(match.index) &&
      (foreignColour(match[1]) || foreignShadow(match[1], false))
    )
      found.push([match.index, `var(${match[1]})`]);
  }
  // attr() typed as a colour takes its colour from markup.
  for (const match of text.matchAll(/(?<![\w-])attr\([^)]*type\(\s*<color>/gi))
    found.push([match.index, "attr(… type(<color>))"]);

  if (prop !== undefined) {
    // In a CSS value any "#" outside a string or url() is a colour.
    for (const match of text.matchAll(/#[\w-]*/g)) {
      if (outside(match.index)) found.push([match.index, match[0]]);
    }
    const bare = prop.replace(/^-(moz|ms|o)-/, "");
    if (!NAME_ONLY.test(bare)) {
      const custom = prop.startsWith("--");
      // Words in square brackets name grid lines.
      const lineNames = [...text.matchAll(/\[[^\]]*\]/g)].map((m) => [
        m.index,
        m.index + m[0].length,
      ]);
      for (const match of text.matchAll(
        /(?<![\w-])-?[a-z_][\w-]*(?![\w(-])/gi,
      )) {
        const word = match[0].toLowerCase();
        if (!outside(match.index)) continue;
        if (lineNames.some(([a, b]) => match.index >= a && match.index < b))
          continue;
        if (NAMED_COLOURS.has(word) || VENDOR_COLOURS.has(word)) {
          found.push([match.index, match[0]]);
        } else if (SYSTEM_COLOURS.has(word)) {
          // Forced-colours mode asks for system colours.
          if (forcedColors) continue;
          if (
            custom &&
            PLAIN_SYSTEM_WORDS.has(word) &&
            match[0] === word &&
            text.trim().toLowerCase() !== word
          )
            continue;
          found.push([match.index, match[0]]);
        }
      }
    }
    // The keyword may stand alone or as a var() or theme() fallback, as in
    // var(--x, initial), which paints it when --x is missing.
    const reset = (keyword) =>
      /^(initial|revert|revert-layer)$/.test(keyword) ||
      (NOT_INHERITED.test(prop) && keyword === "unset");
    if (BROWSER_DEFAULT.test(prop)) {
      const keyword = text.trim().toLowerCase();
      if (reset(keyword)) found.push([0, keyword]);
      for (const match of text.matchAll(/(?<![\w-])var\(/gi)) {
        if (!outside(match.index)) continue;
        const end = closingParen(text, match.index + 3);
        const [, ...fallback] = splitTop(
          text.slice(match.index + 4, end - 1),
          /,/,
        );
        const word = fallback.join(",").trim().toLowerCase();
        if (reset(word)) found.push([match.index, word]);
      }
    }
  }
  return found.sort(([a], [b]) => a - b).map(([, literal]) => literal);
}

// A Tailwind utility that sets a colour from outside the kit: bg-red-500,
// hover:text-white/80, bg-red-500!, border-x-[#fff], text-[color:#db2777],
// fill-(--color-white), bg-(--tag,#db2777), text-(color:--color-red-500), a
// gradient such as bg-linear-[to_bottom,#fff,transparent], a mask stop such
// as mask-linear-to-[#fafafa] or mask-[linear-gradient(#fff,transparent)],
// a stock shadow such as shadow-2xl, or an arbitrary property such as
// [color:rebeccapurple]. The kit's own names (bg-primary, text-teal-700)
// pass.
//
// COLOUR_UTILITIES lists Tailwind 4.3's utilities that take a palette
// colour; a self-test checks it against Tailwind's own list. mask, filter
// and backdrop-filter take colours only in an arbitrary value.
const COLOUR_UTILITIES = `accent bg border border-b border-be border-bs
  border-e border-l border-r border-s border-t border-x border-y caret
  decoration divide drop-shadow fill from inset-ring inset-shadow mask-b-from
  mask-b-to mask-conic-from mask-conic-to mask-l-from mask-l-to
  mask-linear-from mask-linear-to mask-r-from mask-r-to mask-radial-from
  mask-radial-to mask-t-from mask-t-to mask-x-from mask-x-to mask-y-from
  mask-y-to outline placeholder ring ring-offset scrollbar-thumb
  scrollbar-track shadow stroke text text-shadow to via`.split(/\s+/);
// Longest first, so text-shadow-lg isn't read as text- and shadow-lg.
const UTILITY = new RegExp(
  `^(${[...COLOUR_UTILITIES, "mask", "filter", "backdrop-filter"]
    .sort((a, b) => b.length - a.length)
    .join("|")})-(.+)$`,
);
// The property a utility's colour lands in, for reading an arbitrary value.
function utilityProperty(utility) {
  if (utility === "bg") return "background-color";
  if (/^(text|placeholder)$/.test(utility)) return "color";
  if (/^(border|divide)/.test(utility)) return "border-color";
  if (utility === "outline") return "outline-color";
  if (/^(ring|ring-offset|inset-ring|shadow|inset-shadow)$/.test(utility))
    return "box-shadow";
  if (utility === "text-shadow") return "text-shadow";
  if (/^(drop-shadow|filter|backdrop-filter)$/.test(utility)) return "filter";
  if (utility === "decoration") return "text-decoration-color";
  if (/^(accent|caret)$/.test(utility)) return `${utility}-color`;
  if (/^(fill|stroke)$/.test(utility)) return utility;
  if (/^(from|via|to)$/.test(utility)) return "background-image";
  if (utility.startsWith("mask")) return "mask-image";
  return "scrollbar-color";
}
// The type hints each colour utility honours, which send its value to a
// property other than the colour: text-[length:2rem] sets font-size. Any
// other hint, as in fill-[url:…] or text-[number:red], still lands in the
// colour. Tailwind 4.3's rules; a self-test checks them against Tailwind.
const HONOURED_HINTS = {
  bg: "length percentage url position bg-size image size",
  border: "length line-width",
  decoration: "length percentage",
  from: "length percentage",
  via: "length percentage",
  to: "length percentage",
  ring: "length",
  "inset-ring": "length",
  "ring-offset": "length",
  outline: "length percentage number",
  stroke: "length percentage number",
  text: "length percentage absolute-size relative-size size",
};
const honoursHint = (utility, hint) => {
  const key = /^border-/.test(utility) ? "border" : utility;
  return (
    Object.hasOwn(HONOURED_HINTS, key) &&
    HONOURED_HINTS[key].split(" ").includes(hint)
  );
};
// A hint never hides a literal. One the utility honours sends the value to
// a size, width or position, where a reset keyword paints no colour.
const RESET_WORD = /^(initial|inherit|unset|revert|revert-layer)$/i;
const hintedLiterals = (css, property, honoured) =>
  valueLiterals(css, property).filter(
    (literal) => !(honoured && RESET_WORD.test(literal)),
  );
// An opacity modifier: /50, /[15%] or /(--alpha).
const MODIFIER = /\/(?:\[[^\]]*\]|\([^)]*\)|[\w.%-]+)$/;
// A shadow utility's stock theme variable: shadow-2xl reads --shadow-2xl,
// and shadow alone reads --shadow.
const SHADOW_UTILITY =
  /^(shadow|inset-shadow|drop-shadow|text-shadow)(?:-([\w.-]+))?$/;
// The utility after any variants: md:hover:text-white is text-white, and
// [&:hover]:text-[color:red] is text-[color:red]. Colons inside brackets or
// parentheses belong to the utility.
function lastSegment(token) {
  let depth = 0;
  let start = 0;
  for (let i = 0; i < token.length; i++) {
    if ("[(".includes(token[i])) depth++;
    else if ("])".includes(token[i])) depth--;
    else if (token[i] === ":" && depth === 0) start = i + 1;
  }
  return token.slice(start);
}
// The utilities in a class list. A string that may be prose (loose) skips
// bare shadow and drop-shadow, which read like the English word, as in "the
// shadow price of capital"; @apply reads them.
export function utilityLiterals(text, { loose = false } = {}) {
  const found = [];
  for (const token of text.split(/\s+/)) {
    const utility = lastSegment(token).replace(/^!|!$/g, "").replace(/^-/, "");
    if (loose && /^(drop-)?shadow$/.test(utility)) continue;
    const property = /^\[(-{0,2}[a-z][\w-]*):(.+)\](?:\/\S+)?$/i.exec(utility);
    // A bracketed link, as in [https://example.org/#2024], isn't a property.
    if (property && !property[2].startsWith("//")) {
      const value = property[2].replace(/_/g, " ");
      if (valueLiterals(value, property[1].toLowerCase()).length)
        found.push(token);
      continue;
    }
    const shadow = SHADOW_UTILITY.exec(utility.replace(MODIFIER, ""));
    if (shadow) {
      const name = `--${shadow[1]}${shadow[2] ? `-${shadow[2]}` : ""}`;
      if (foreignShadow(name, true)) {
        found.push(token);
        continue;
      }
    }
    const match = UTILITY.exec(utility);
    if (!match) continue;
    const prop = utilityProperty(match[1]);
    const arbitrary = /^\[(.*)\](?:\/\S+)?$/.exec(match[2]);
    const variable = /^\((?:([a-z-]+):)?(--[\w-]+)(?:,(.*))?\)(?:\/\S+)?$/.exec(
      match[2],
    );
    // bg-linear-[…], or bg-linear-(--x,…), whose fallback paints when --x
    // is missing.
    const gradient =
      /^(?:linear|radial|conic)-(?:\[(.*)\]|\((--[\w-]+(?:,.*)?)\))(?:\/\S+)?$/.exec(
        match[2],
      );
    if (gradient) {
      const css =
        gradient[1] === undefined
          ? `var(${gradient[2].replace(/_/g, " ")})`
          : gradient[1].replace(/_/g, " ");
      if (valueLiterals(css, "background-image").length) found.push(token);
    } else if (arbitrary) {
      let css = arbitrary[1].replace(/_/g, " ");
      const hint = /^([a-z-]+):([\s\S]*)$/i.exec(css);
      if (hint) css = hint[2];
      const honoured = hint && honoursHint(match[1], hint[1].toLowerCase());
      if (hintedLiterals(css, prop, honoured).length) found.push(token);
    } else if (variable) {
      const [, type, name, fallback] = variable;
      const css =
        fallback === undefined
          ? `var(${name})`
          : `var(${name}, ${fallback.replace(/_/g, " ")})`;
      const honoured = type && honoursHint(match[1], type.toLowerCase());
      if (hintedLiterals(css, prop, honoured).length) found.push(token);
    } else {
      const name = `--color-${match[2].replace(/\/\S+$/, "")}`;
      if (TAILWIND_COLOURS.has(name) && !KIT_COLOURS.has(name))
        found.push(token);
    }
  }
  return found;
}

// Where a node sits: its rule's selector inside any at-rules.
function where(node) {
  const parts = [];
  for (let p = node.parent; p && p.type !== "root"; p = p.parent) {
    if (p.type === "rule") parts.unshift(p.selector.replace(/\s+/g, " "));
    else if (p.type === "atrule")
      parts.unshift(`@${p.name} ${p.params}`.replace(/\s+/g, " ").trim());
  }
  return parts.join(" ");
}

// Inside @media (forced-colors: active), where system colours are the
// point. Every query in a non-empty list must require forced colours: a
// top-level (forced-colors: active), or a top-level group that requires it,
// with no not or or beside it. not (forced-colors: active), not print and
// (forced-colors: active), (forced-colors: active) or (hover), a list that
// adds print, and an empty or commented-out list all apply without them.
// Inside a group, as in (forced-colors: active) and ((pointer: coarse) or
// (hover)), an or doesn't matter, and ((forced-colors: active)) still
// requires them.
function requiresForcedColors(condition) {
  let depth = 0;
  let start = 0;
  let outer = "";
  const groups = [];
  for (let i = 0; i < condition.length; i++) {
    if (condition[i] === "(") {
      if (depth++ === 0) start = i + 1;
    } else if (condition[i] === ")") {
      if (--depth === 0) {
        groups.push(condition.slice(start, i));
        outer += " () ";
      }
    } else if (depth === 0) outer += condition[i];
  }
  return (
    depth === 0 &&
    !/\b(not|or)\b/i.test(outer) &&
    groups.some(
      (group) =>
        /^\s*forced-colors\s*:\s*active\s*$/i.test(group) ||
        requiresForcedColors(group),
    )
  );
}
// postcss drops comments from an at-rule's params, so a commented-out
// list reads as empty.
const inForcedColors = (node) => {
  for (let p = node.parent; p; p = p.parent) {
    if (p.type !== "atrule" || p.name !== "media") continue;
    const queries = splitTop(p.params, /,/);
    if (queries.length && queries.every(requiresForcedColors)) return true;
  }
  return false;
};

// The packages globals.css may import: Tailwind, its own parts (the theme,
// preflight and utilities that "tailwindcss" loads) and the kit's theme. Any
// other import must stay inside src/ and app/, where this guard reads it.
const PACKAGE_IMPORTS = new Set([
  "tailwindcss",
  ...["index", "theme", "preflight", "utilities"].flatMap((part) => [
    `tailwindcss/${part}`,
    `tailwindcss/${part}.css`,
  ]),
  "@policyengine/ui-kit/theme.css",
]);
function importLiterals(params, file) {
  const target = /^\s*(?:url\(\s*)?(["']?)([^"')\s]+)/i.exec(params)?.[2] ?? "";
  if (PACKAGE_IMPORTS.has(target)) return [];
  if (/^(data:|[a-z]+:|\/\/)/i.test(target))
    return [`@import ${target.slice(0, 40)}`];
  if (!/^\.{0,2}\//.test(target)) return [`@import ${target}`];
  if (!file) return [];
  const path = relative(ROOT, resolve(ROOT, dirname(file), target));
  return /^(src|app)\//.test(path) ? [] : [`@import ${target}`];
}

// Every colour literal in a stylesheet: { line, selector, property, value,
// literals }, one per declaration, @apply or @import that holds any. file,
// relative to the repo, lets an @import be checked.
export function cssColourLiterals(css, file = null) {
  const found = [];
  const report = (node, property, value, literals) => {
    if (literals.length)
      found.push({
        line: node.source.start.line,
        selector: where(node),
        property,
        value: value.replace(/\s+/g, " ").trim(),
        important: Boolean(node.important),
        literals,
      });
  };
  postcss.parse(css).walk((node) => {
    if (node.type === "decl") {
      const value = node.raws.value?.raw ?? node.value;
      const literals = valueLiterals(value, node.prop.toLowerCase(), {
        forcedColors: inForcedColors(node),
      });
      report(node, node.prop, value, literals);
    } else if (node.type === "atrule" && node.name === "apply") {
      report(node, "@apply", node.params, utilityLiterals(node.params));
    } else if (node.type === "atrule" && node.name === "import") {
      report(node, "@import", node.params, importLiterals(node.params, file));
    }
  });
  return found;
}

// ---------------------------------------------------------------------------
// Components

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
// WebkitMask is -webkit-mask. A custom property (--ring) stays as it is.
const kebab = (key) =>
  key.startsWith("--")
    ? key
    : key
        .replace(
          /^(Webkit|Moz|ms|O)(?=[A-Z])/,
          (prefix) => `-${prefix.toLowerCase()}`,
        )
        .replace(/[A-Z]/g, (ch) => `-${ch.toLowerCase()}`);

// A CSS property, in kebab case, that takes a colour, a legacy bgcolor, or a
// custom property, which may hold one.
const COLOUR_PROPERTY =
  /^(?:-webkit-)?(?:color|background(?:-color|-image)?|border(?:-(?:top|right|bottom|left|block|inline)(?:-(?:start|end))?)?(?:-color)?|border-image(?:-source)?|outline(?:-color)?|box-shadow|text-shadow|fill|stroke|caret-color|accent-color|text-decoration(?:-color)?|column-rule(?:-color)?|stop-color|flood-color|lighting-color|text-emphasis(?:-color)?|scrollbar-color|filter|backdrop-filter|text-stroke(?:-color)?|text-fill-color|tap-highlight-color|list-style(?:-image)?|bg-?color)$|^--/i;

// Where a "#" starts a link fragment or a selector, not a colour.
const URL_ATTRIBUTE =
  /^(href|src|srcSet|id|htmlFor|xlinkHref|action|formAction|poster|key|aria-[\w-]+)$/;
// A key that holds a link, a fragment or an id, judged by its last word:
// href, url, sourceUrl, anchors, sectionId, slug. A label with spaces
// ("Baseline path") and a word that only ends in one ("Missouri") don't
// count, and neither do path, link, src or to, which also name colour
// roles (a series path, a theme's link colour, a gradient's end). A fragment
// made only of hex digits (#2030, #fed) anywhere else reads as a colour:
// write it in place, as href="#2030", or under one of these keys.
const LINK_WORD = /^(?:href|url|uri|anchor|fragment|hash|slug|id)s?$/i;
const linkKey = (key) =>
  Boolean(key) &&
  !/\s/.test(key) &&
  LINK_WORD.test(
    key
      .split(/[_-]+|(?<=[a-z0-9])(?=[A-Z])/)
      .filter(Boolean)
      .at(-1) ?? "",
  );
// Keys that a literal fragment in a component may also sit under. Data
// files and constants don't get these.
const LEGACY_LINK_KEY = /^(?:link|to|src|path|key)$/;
// Where a constant's use navigates or selects: these attributes on any
// element, to= on a Link, and these calls (push and replace only on a
// router, history or location).
const LINK_ATTRIBUTE = /^(href|xlinkHref|htmlFor|id|aria-[\w-]+)$/;
const LINK_CALL =
  /^(querySelector|querySelectorAll|getElementById|closest|matches|pushState|replaceState|navigate|open|scrollTo)$/;
const NAVIGATOR = /^(router|history|navigation|location)$/i;
const SELECTOR_CALL =
  /^(querySelector|querySelectorAll|getElementById|closest|matches|push|replace|pushState|replaceState|navigate|open|fetch|scrollTo)$/;
const COMPARISON = /^(===|!==|==|!=)$/;
// A member that probably holds a colour read from data, as component.color.
const DATA_COLOUR = /^(colou?r|fill|stroke|hex|background(colou?r)?)$/i;
// HTML's legacy colour attributes, which read any text as a colour
// ("chucknorris" paints red) and can't take a token: by element, or any.
const LEGACY_COLOUR = {
  "*": /^(bgcolor|bordercolor)$/i,
  font: /^color$/i,
  basefont: /^color$/i,
  body: /^(text|link|vlink|alink)$/i,
};
const legacyColour = (element, attribute) =>
  LEGACY_COLOUR["*"].test(attribute) ||
  Boolean(LEGACY_COLOUR[element]?.test(attribute));
// SVG animation elements, whose values paint the attribute they animate.
const SMIL = /^(animate|set|animateColor)$/;
// Array methods whose callback takes each element first.
const ITERATORS =
  /^(map|flatMap|forEach|filter|find|findLast|some|every|sort|toSorted)$/;

// Words a CSS value may hold besides numbers, lengths, colours and names
// that start with "--". A string made only of these reads as CSS, not prose.
const CSS_WORDS = new Set(
  `none auto inherit initial unset revert revert-layer transparent
  currentcolor inset solid dashed dotted double groove ridge outset hidden
  medium thin thick to at from in top bottom left right center circle ellipse
  closest-side closest-corner farthest-side farthest-corner repeat no-repeat
  repeat-x repeat-y space round cover contain fixed scroll local border-box
  padding-box content-box text underline overline line-through wavy
  important srgb srgb-linear display-p3 hsl hwb lab lch oklab oklch shorter
  longer increasing decreasing hue normal`.split(/\s+/),
);
function cssShaped(text) {
  const tokens = text
    .replace(/(?<![\w-])url\([^)]*\)/gi, " ")
    .replace(/[\w-]+\(/g, " ")
    .split(/[\s,/()!]+/)
    .filter(Boolean);
  return (
    tokens.length > 0 &&
    tokens.every(
      (token) =>
        /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?[a-z%]*$/i.test(token) ||
        /^#[\w-]+$/.test(token) ||
        /^--[\w-]+$/.test(token) ||
        CSS_WORDS.has(token.toLowerCase()) ||
        isColourWord(token),
    )
  );
}

// Declarations written as text, as in a style attribute or cssText.
function declarationLiterals(text) {
  try {
    return cssColourLiterals(`x{${text}}`).flatMap(({ literals }) => literals);
  } catch {
    return [];
  }
}

// A string that holds markup: a <style> element, a style="" attribute or a
// legacy bgcolor.
function markupLiterals(text) {
  const found = [];
  if (/<style[\s>]/i.test(text)) found.push("<style>");
  if (/\sbgcolor\s*=/i.test(text)) found.push("bgcolor");
  for (const match of text.matchAll(/\sstyle\s*=\s*(["'])([\s\S]*?)\1/gi)) {
    found.push(...declarationLiterals(match[2]));
  }
  return found;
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
    range: true,
  });
  const parents = new Map();
  // Names imported from a router or link package, as in import { Link as
  // RouterLink } from "react-router-dom" or { HashLink } from
  // "react-router-hash-link". A file of the site's own (./LinkSwatch) isn't
  // a package.
  const routerImports = ast.body
    .filter(
      (node) =>
        node.type === "ImportDeclaration" &&
        !/^[./]/.test(node.source.value) &&
        /router|(^|[/-])link($|[/-])/i.test(node.source.value),
    )
    .flatMap((node) => node.specifiers);
  const routerNames = new Set(routerImports.map((s) => s.local.name));
  const routerSpaces = new Set(
    routerImports
      .filter((s) => s.type === "ImportNamespaceSpecifier")
      .map((s) => s.local.name),
  );
  // A name the file binds again, as in const R = … or function f(R),
  // shadows the import somewhere, so it no longer counts as the router's.
  const declared = new Set();
  const patternNames = (p) =>
    !p
      ? []
      : p.type === "Identifier"
        ? [p.name]
        : p.type === "ObjectPattern"
          ? p.properties.flatMap((q) =>
              patternNames(q.type === "RestElement" ? q.argument : q.value),
            )
          : p.type === "ArrayPattern"
            ? p.elements.flatMap(patternNames)
            : p.type === "RestElement"
              ? patternNames(p.argument)
              : p.type === "AssignmentPattern"
                ? patternNames(p.left)
                : [];
  const fromRouter = (names, name) => names.has(name) && !declared.has(name);
  // A router's link: Link, NavLink, HashLink, NavHashLink, a member such as
  // Nav.Link, one of those names on a router package's namespace
  // (Router.NavLink after import * as Router from "react-router-dom"), or a
  // name imported from a router or link package.
  const LINK_NAME = /^(?:Nav)?(?:Hash)?Link$/;
  const linkTag = (element) =>
    element?.type === "JSXMemberExpression"
      ? element.property.name === "Link" ||
        (fromRouter(routerSpaces, element.object?.name) &&
          LINK_NAME.test(element.property.name))
      : LINK_NAME.test(element?.name ?? "") ||
        fromRouter(routerNames, element?.name);
  const bound = new Map();
  const bind = (name, node) =>
    bound.set(name, [...(bound.get(name) ?? []), node]);
  walk(ast, (node, parent) => {
    parents.set(node, parent);
    for (const name of [
      ...(node.type === "VariableDeclarator" ? patternNames(node.id) : []),
      ...(node.type === "CatchClause" ? patternNames(node.param) : []),
      ...(/Function|Class/.test(node.type) && node.id ? [node.id.name] : []),
      ...(/Function/.test(node.type) ? node.params.flatMap(patternNames) : []),
    ])
      declared.add(name);
    if (
      node.type === "VariableDeclarator" &&
      node.id.type === "Identifier" &&
      node.init
    )
      bind(node.id.name, node.init);
    else if (node.type === "FunctionDeclaration" && node.id)
      bind(node.id.name, node);
    else if (
      node.type === "AssignmentExpression" &&
      node.operator === "=" &&
      node.left.type === "Identifier"
    )
      bind(node.left.name, node.right);
    // items.map((item) => …) binds item to each element of items.
    else if (
      node.type === "CallExpression" &&
      node.callee.type === "MemberExpression" &&
      !node.callee.computed &&
      ITERATORS.test(node.callee.property.name) &&
      /Function/.test(node.arguments[0]?.type ?? "") &&
      node.arguments[0].params[0]?.type === "Identifier"
    )
      bind(node.arguments[0].params[0].name, {
        type: "ElementOf",
        array: node.callee.object,
      });
  });

  const found = new Map();
  const add = (node, literal) =>
    found.set(`${node.loc.start.line}:${literal}`, [
      node.loc.start.line,
      literal,
    ]);

  const returns = (body) => {
    const out = [];
    walk(body, (node) => {
      if (node.type === "ReturnStatement" && node.argument)
        out.push(node.argument);
    });
    return out;
  };

  // The expressions a value may come from. A name bound in this file leads
  // to its value, a member to the object or array that holds it, and a call
  // to what its function returns. A name bound elsewhere (an import, a
  // parameter) leads nowhere, and a member of one comes back as itself.
  function* reach(node, seen = new Set()) {
    if (!node || seen.has(node)) return;
    seen.add(node);
    switch (node.type) {
      case "Identifier":
        for (const target of bound.get(node.name) ?? [])
          yield* reach(target, seen);
        return;
      case "ConditionalExpression":
        yield* reach(node.consequent, seen);
        yield* reach(node.alternate, seen);
        return;
      case "LogicalExpression":
        yield* reach(node.left, seen);
        yield* reach(node.right, seen);
        return;
      case "SequenceExpression":
        yield* reach(node.expressions.at(-1), seen);
        return;
      case "JSXExpressionContainer":
      case "ChainExpression":
        yield* reach(node.expression, seen);
        return;
      case "AwaitExpression":
        yield* reach(node.argument, seen);
        return;
      case "ElementOf":
        for (const holder of reach(node.array, seen)) {
          if (holder.type !== "ArrayExpression") continue;
          for (const item of holder.elements) {
            if (item?.type === "SpreadElement")
              yield* reach(item.argument, seen);
            else yield* reach(item, seen);
          }
        }
        return;
      case "FunctionDeclaration":
      case "FunctionExpression":
      case "ArrowFunctionExpression":
        if (node.body.type !== "BlockStatement") yield* reach(node.body, seen);
        else for (const value of returns(node.body)) yield* reach(value, seen);
        return;
      case "MemberExpression": {
        const holders = [...reach(node.object, seen)].filter((holder) =>
          ["ObjectExpression", "ArrayExpression"].includes(holder.type),
        );
        if (!holders.length) {
          yield node;
          return;
        }
        const key = node.computed
          ? node.property.type === "Literal"
            ? String(node.property.value)
            : null
          : node.property.name;
        for (const holder of holders) {
          const items =
            holder.type === "ArrayExpression"
              ? holder.elements
              : holder.properties.filter(
                  (item) =>
                    key === null ||
                    item.type !== "Property" ||
                    keyName(item.key) === key,
                );
          for (const item of items) {
            if (item?.type === "Property") yield* reach(item.value, seen);
            else if (item?.type === "SpreadElement")
              yield* reach(item.argument, seen);
            else yield* reach(item, seen);
          }
        }
        return;
      }
      case "CallExpression":
        if (node.callee.type === "Identifier" && bound.has(node.callee.name)) {
          yield* reach(node.callee, seen);
          return;
        }
        yield node;
        return;
      default:
        yield node;
    }
  }

  // The text a string expression always starts with, and whether that is all
  // of it: "#" + hex starts with "#", and ["#", "e53e3e"].join("") is all
  // "#e53e3e".
  function staticText(node, seen = new Set()) {
    const none = { text: "", whole: false };
    if (!node || seen.has(node)) return none;
    seen.add(node);
    const parts = (nodes, glue = "") => {
      let text = "";
      for (const [i, part] of nodes.entries()) {
        if (i) text += glue;
        const piece = staticText(part, seen);
        text += piece.text;
        if (!piece.whole) return { text, whole: false };
      }
      return { text, whole: true };
    };
    switch (node.type) {
      case "Literal":
        return ["string", "number"].includes(typeof node.value)
          ? { text: String(node.value), whole: true }
          : none;
      case "TemplateLiteral": {
        let text = "";
        for (let i = 0; i < node.quasis.length; i++) {
          text += node.quasis[i].value.cooked ?? "";
          if (i < node.expressions.length) {
            const piece = staticText(node.expressions[i], seen);
            text += piece.text;
            if (!piece.whole) return { text, whole: false };
          }
        }
        return { text, whole: true };
      }
      case "BinaryExpression":
        return node.operator === "+" ? parts([node.left, node.right]) : none;
      case "Identifier": {
        const targets = bound.get(node.name) ?? [];
        return targets.length === 1 ? staticText(targets[0], seen) : none;
      }
      case "CallExpression": {
        const callee = node.callee;
        if (callee.type !== "MemberExpression" || callee.computed) return none;
        const method = callee.property.name;
        const args = node.arguments;
        if (method === "join" && callee.object.type === "ArrayExpression") {
          const glue = args.length
            ? staticText(args[0], seen)
            : { text: ",", whole: true };
          return glue.whole ? parts(callee.object.elements, glue.text) : none;
        }
        if (method === "concat") return parts([callee.object, ...args]);
        if (
          method === "fromCharCode" &&
          args.every((a) => a.type === "Literal" && typeof a.value === "number")
        )
          return {
            text: String.fromCharCode(...args.map((a) => a.value)),
            whole: true,
          };
        if (
          method === "toString" &&
          callee.object.type === "Literal" &&
          typeof callee.object.value === "number"
        )
          return {
            text: callee.object.value.toString(args[0]?.value ?? 10),
            whole: true,
          };
        return none;
      }
      default:
        return none;
    }
  }

  // Each string literal and template in a subtree, as [node, text]. A
  // template reads whole, with each interpolation as a space.
  function strings(root) {
    const out = [];
    walk(root, (node, parent) => {
      if (node.type === "Literal" && typeof node.value === "string") {
        out.push([node, node.value]);
      } else if (node.type === "TemplateLiteral") {
        const tagged = parent?.type === "TaggedTemplateExpression";
        const quasis = node.quasis.map((q) =>
          tagged ? q.value.raw : (q.value.cooked ?? ""),
        );
        out.push([node, quasis.join(" ")]);
      }
    });
    return out;
  }

  // A value that sets a CSS property: every string it may hold, read as that
  // property's value. A hard sink (a style object, an attribute of an HTML
  // or SVG element, el.style) holds only CSS. A soft one (any other object
  // key or component prop named like a colour property) may hold prose, so
  // there colour words and hex values count only in a string shaped like
  // CSS.
  function sink(node, property, hard) {
    for (const leaf of reach(node)) {
      if (leaf.type === "MemberExpression") {
        const name = leaf.computed ? null : leaf.property.name;
        if (hard && name && DATA_COLOUR.test(name))
          add(leaf, source.slice(...leaf.range));
        continue;
      }
      if (leaf.type === "ObjectExpression") continue;
      const { text, whole } = staticText(leaf);
      const pieces = [text];
      if (!whole) {
        // A hex value made at run time: `#${hex}`, "#" + hex.
        if (/#\s*$/.test(text)) add(leaf, "#${…}");
        pieces.push(...strings(leaf).map(([, piece]) => piece));
      }
      for (const piece of pieces) {
        const shaped = hard || cssShaped(piece);
        for (const literal of valueLiterals(
          piece,
          shaped ? property : undefined,
        ))
          add(leaf, literal);
      }
    }
  }
  function styleObject(object, seen = new Set()) {
    if (seen.has(object)) return;
    seen.add(object);
    for (const item of object.properties) {
      if (item.type === "SpreadElement") {
        for (const leaf of reach(item.argument))
          if (leaf.type === "ObjectExpression") styleObject(leaf, seen);
        continue;
      }
      const name =
        keyName(item.key) ??
        (item.computed ? staticText(item.key).text || null : null);
      // A key computed at run time could name any property.
      sink(item.value, name ? kebab(name) : "color", true);
    }
  }
  const styleObjects = (node) => {
    for (const leaf of reach(node))
      if (leaf.type === "ObjectExpression") styleObject(leaf);
  };
  const memberName = (member) =>
    member.computed
      ? staticText(member.property).text || null
      : member.property.name;
  const isStyle = (node) =>
    node?.type === "MemberExpression" && memberName(node) === "style";
  const declarations = (node) => {
    for (const leaf of reach(node)) {
      const { text } = staticText(leaf);
      for (const piece of [text, ...strings(leaf).map(([, s]) => s)])
        for (const literal of declarationLiterals(piece)) add(leaf, literal);
    }
  };

  walk(ast, (node) => {
    if (node.type === "JSXAttribute" && node.name.type === "JSXIdentifier") {
      const name = node.name.name;
      const element = parents.get(node)?.name;
      const dom =
        element?.type === "JSXIdentifier" && /^[a-z]/.test(element.name);
      if (name === "style") styleObjects(node.value);
      else if (dom && legacyColour(element.name, name))
        add(node, `${element.name} ${name}`);
      else if (COLOUR_PROPERTY.test(kebab(name)) && !name.startsWith("--"))
        sink(node.value, kebab(name), dom);
    }
    if (node.type === "Property") {
      const name =
        node.computed && node.key.type !== "Literal" ? null : keyName(node.key);
      if (name && COLOUR_PROPERTY.test(kebab(name)))
        sink(node.value, kebab(name), false);
    }
    // el.style.color = …, el.style["background"] = …, el.style.cssText = …,
    // and a canvas's fill and stroke.
    if (
      node.type === "AssignmentExpression" &&
      node.left.type === "MemberExpression"
    ) {
      const name = memberName(node.left);
      if (isStyle(node.left.object)) {
        if (name === "cssText") declarations(node.right);
        else sink(node.right, name ? kebab(name) : "color", true);
      } else if (/^(fillStyle|strokeStyle|shadowColor)$/.test(name ?? "")) {
        sink(node.right, "color", true);
      }
    }
    if (node.type === "CallExpression") {
      const callee = node.callee;
      const method =
        callee.type === "MemberExpression" ? memberName(callee) : callee.name;
      const first = staticText(node.arguments[0]).text.toLowerCase();
      if (method === "setProperty" && isStyle(callee.object))
        sink(node.arguments[1], first || "color", true);
      if (method === "setAttribute" && first === "style")
        declarations(node.arguments[1]);
      if (method === "createElement" && first === "style") add(node, "<style>");
      if (
        method === "assign" &&
        callee.object?.name === "Object" &&
        isStyle(node.arguments[0])
      )
        node.arguments.slice(1).forEach(styleObjects);
    }
    // A <style> element, named or held in a variable, holds CSS this scan
    // doesn't read as CSS.
    if (
      node.type === "JSXOpeningElement" &&
      node.name.type === "JSXIdentifier"
    ) {
      const name = node.name.name;
      if (
        name.toLowerCase() === "style" ||
        staticText({ type: "Identifier", name }).text.toLowerCase() === "style"
      )
        add(node, "<style>");
      if (SMIL.test(name)) {
        const value = (key) => {
          const attribute = node.attributes.find(
            (a) => a.type === "JSXAttribute" && a.name.name === key,
          )?.value;
          return staticText(
            attribute?.type === "JSXExpressionContainer"
              ? attribute.expression
              : attribute,
          ).text;
        };
        const target = value("attributeName");
        if (target && COLOUR_PROPERTY.test(target) && !target.startsWith("--"))
          for (const key of ["values", "from", "to", "by"])
            for (const piece of value(key).split(";"))
              for (const literal of valueLiterals(piece.trim(), target))
                add(node, literal);
      }
    }
  });

  // Every use of a name bound in this file, other than where it is bound.
  const uses = (name) => {
    const out = [];
    walk(ast, (node, parent) => {
      if (node.type !== "Identifier" || node.name !== name) return;
      if (parent?.type === "VariableDeclarator" && parent.id === node) return;
      if (
        (parent?.type === "MemberExpression" &&
          parent.property === node &&
          !parent.computed) ||
        (parent?.type === "Property" && parent.key === node && !parent.computed)
      )
        return;
      out.push(node);
    });
    return out;
  };

  // Whether a string sits where "#" starts a link or a selector, or where
  // it is compared rather than painted. A constant counts as a link when at
  // least one use of it is a link and every other use is a comparison:
  // const fragment = "#2030" used as href={fragment}. Its uses are judged
  // strictly, so pushing it onto an array doesn't count. A to= counts only
  // on a router's link (linkTag), whether the value sits in place or in a
  // constant.
  function context(node, seen = new Set(), strict = false) {
    let child = node;
    for (let up = parents.get(node); up; child = up, up = parents.get(up)) {
      if (
        up.type === "VariableDeclarator" &&
        up.init === child &&
        up.id.type === "Identifier" &&
        !seen.has(up.id.name)
      ) {
        seen.add(up.id.name);
        const kinds = uses(up.id.name).map((ref) => context(ref, seen, true));
        return {
          link:
            kinds.some((kind) => kind.link) &&
            kinds.every((kind) => kind.link || kind.comparison),
        };
      }
      if (up.type === "JSXAttribute") {
        const name = up.name.name ?? "";
        // to= names a gradient's end as often as a route, so it is a link
        // only on a router's link.
        if (name === "to") return { link: linkTag(parents.get(up)?.name) };
        return {
          link: (strict ? LINK_ATTRIBUTE : URL_ATTRIBUTE).test(name),
        };
      }
      if (up.type === "Property" && up.value === child) {
        const key = keyName(up.key) ?? "";
        return { link: linkKey(key) || (!strict && LEGACY_LINK_KEY.test(key)) };
      }
      if (up.type === "CallExpression" && up.arguments.includes(child)) {
        const callee = up.callee;
        const name =
          callee.type === "MemberExpression" ? memberName(callee) : callee.name;
        if (!strict) return { link: SELECTOR_CALL.test(name ?? "") };
        const object =
          callee.type === "MemberExpression" ? callee.object : null;
        const on =
          object?.type === "Identifier"
            ? object.name
            : object?.type === "MemberExpression"
              ? memberName(object)
              : "";
        return {
          link:
            LINK_CALL.test(name ?? "") ||
            (/^(push|replace)$/.test(name ?? "") && NAVIGATOR.test(on ?? "")),
        };
      }
      if (
        up.type === "AssignmentExpression" &&
        up.left.type === "MemberExpression"
      )
        return { link: /^(hash|href)$/.test(memberName(up.left) ?? "") };
      if (up.type === "BinaryExpression" && COMPARISON.test(up.operator))
        return { comparison: true };
      if (up.type === "SwitchCase") return { comparison: up.test === child };
      if (
        ![
          "ConditionalExpression",
          "LogicalExpression",
          "TemplateLiteral",
          "BinaryExpression",
          "JSXExpressionContainer",
        ].includes(up.type)
      )
        break;
    }
    return {};
  }

  // Any string at all. Colour functions, --color-* names, Tailwind classes,
  // markup and data: URLs count wherever they sit. A hex value or a colour
  // name counts only in a string shaped like CSS, and a colour name only in
  // lower case, so "PR #742", an author named Brown and a link to #2030
  // pass.
  function loose(node, text) {
    for (const literal of [
      ...valueLiterals(text),
      ...utilityLiterals(text, { loose: true }),
      ...markupLiterals(text),
    ])
      add(node, literal);
    // A data: image, stylesheet or page, as an <img> or <link> takes it.
    const data = /data:(image\/svg\+xml|text\/css|text\/html)/i.exec(text);
    if (data && !/url\(\s*["']?\s*data:/i.test(text))
      add(node, `data:${data[1].toLowerCase()}…`);
    // Declarations written out, as in css`color: red`.
    for (const declaration of text.split(";")) {
      const match = /^\s*([a-z-]+)\s*:\s*(.+?)\s*$/.exec(declaration);
      if (
        match &&
        !match[1].startsWith("--") &&
        COLOUR_PROPERTY.test(match[1]) &&
        cssShaped(match[2])
      )
        for (const literal of valueLiterals(match[2], match[1]))
          add(node, literal);
    }
    if (!cssShaped(text)) return;
    const { link, comparison } = context(node);
    if (!link) {
      for (const match of text.matchAll(
        /(?<![\w&])#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})(?![\w-])/gi,
      ))
        add(node, match[0]);
    }
    if (!comparison) {
      for (const match of text.matchAll(/(?<![\w-])[a-z]+(?![\w(-])/g))
        if (NAMED_COLOURS.has(match[0])) add(node, match[0]);
    }
  }
  for (const [node, text] of strings(ast)) {
    const parent = parents.get(node);
    if (
      [
        "ImportDeclaration",
        "ExportNamedDeclaration",
        "ExportAllDeclaration",
        "ImportExpression",
      ].includes(parent?.type) ||
      (parent?.type === "Property" && parent.key === node && !parent.computed)
    )
      continue;
    loose(node, text);
  }
  // Strings joined in the source: "#" + "e53e3e", ["#", "0a0"].join("").
  const joined = (node) =>
    (node?.type === "BinaryExpression" && node.operator === "+") ||
    (node?.type === "CallExpression" &&
      node.callee.type === "MemberExpression" &&
      /^(join|concat|fromCharCode)$/.test(node.callee.property?.name ?? ""));
  walk(ast, (node, parent) => {
    if (!joined(node) || joined(parent)) return;
    const { text, whole } = staticText(node);
    if (whole) loose(node, text);
  });

  return [...found.values()]
    .sort(([a], [b]) => a - b)
    .map(([line, literal]) => `${line}: ${literal}`);
}

// ---------------------------------------------------------------------------
// Data

// Every colour literal in a JSON file's string values: a whole hex value, or
// anything valueLiterals finds without a property. The rest is prose.
// A string under a key that holds a link ({"url": "#2030"}, by linkKey) is a
// fragment, not a colour.
export function dataColourLiterals(json) {
  const found = [];
  const visit = (value, key = "") => {
    if (typeof value === "string") {
      if (/^\s*#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})\s*$/i.test(value)) {
        if (!linkKey(key)) found.push(value.trim());
      } else found.push(...valueLiterals(value));
    } else if (Array.isArray(value)) {
      value.forEach((item) => visit(item, key));
    } else if (value && typeof value === "object") {
      Object.entries(value).forEach(([k, v]) => visit(v, k));
    }
  };
  visit(JSON.parse(json));
  return found;
}

// ---------------------------------------------------------------------------
// Allowlists

const SHADOW =
  "a neutral shadow: the kit defines no shadow colour, and --foreground, the one neutral it has, would turn a shadow light under the kit's .dark theme";
const MASK =
  "a mask layer: only its alpha matters, and the colour never paints";

// Stylesheet declarations that keep a literal, with no kit token to take its
// place. Each entry names one declaration, by file, selector, property and
// whole value, so any edit to it, or a new literal beside it, fails until
// this list says why.
const ALLOWED = [
  {
    file: "src/views/Paper.css",
    selector: ".paper-reader iframe",
    property: "background",
    value: "#fff",
    why: "The embedded manuscript renders in a light theme only, so its frame stays white in dark mode too (the paper-embed pattern).",
  },
  {
    file: "src/App.css",
    selector: ".card::before",
    property: "-webkit-mask",
    value: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
    why: MASK,
  },
  {
    file: "src/App.css",
    selector: ".card::before",
    property: "mask",
    value: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
    why: MASK,
  },
  {
    file: "src/components/PolicyEngineCapabilities.css",
    selector: ".capability-link:hover",
    property: "box-shadow",
    value: "0 4px 12px rgba(0, 0, 0, 0.08)",
    why: SHADOW,
  },
  {
    file: "src/components/PolicyScenarios.css",
    selector: ".scenario-card",
    property: "box-shadow",
    value: "0 4px 12px rgba(0, 0, 0, 0.08)",
    why: SHADOW,
  },
  {
    file: "src/components/PolicyScenarios.css",
    selector: ".scenario-card:hover",
    property: "box-shadow",
    value: "0 12px 32px rgba(0, 0, 0, 0.15)",
    why: SHADOW,
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-sm",
    value: "0 1px 2px rgba(0, 0, 0, 0.05)",
    why: SHADOW,
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-md",
    value:
      "0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06)",
    why: SHADOW,
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-lg",
    value:
      "0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05)",
    why: SHADOW,
  },
  {
    file: "src/index.css",
    selector: ":root",
    property: "--shadow-xl",
    value:
      "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
    why: SHADOW,
  },
];

// Component literals that stay: file and literal, as the scan prints it.
const ALLOWED_IN_COMPONENTS = [];

// Data files whose colours stay: every literal the file holds, in order.
const ALLOWED_IN_DATA = [
  {
    file: "src/data/incomeDistributionData.json",
    literals: [
      "#2C7A7B",
      "#DD6B20",
      "#718096",
      "#2C7A7B",
      "#68D391",
      "#63B3ED",
      "#C53030",
    ],
    why: "written by analysis/income_distribution_breakdown.py, and nothing reads them: IncomeDistributionBreakdown.jsx colours its segments from SEGMENT_COLOURS",
  },
];

const allowed = (file, { selector, property, value, important }) =>
  ALLOWED.find(
    (entry) =>
      entry.file === file &&
      entry.selector === selector &&
      entry.property === property &&
      entry.value === value &&
      Boolean(entry.important) === important,
  );
// A stylesheet's literals that no allowlist entry covers. Each entry covers
// one declaration, so a copy of an allowed declaration fails too.
export function unallowedLiterals(file, css) {
  const used = new Set();
  return cssColourLiterals(css, file).filter((found) => {
    const entry = allowed(file, found);
    if (!entry || used.has(entry)) return true;
    used.add(entry);
    return false;
  });
}
const literalOf = (line) => line.replace(/^\d+: /, "");

// ---------------------------------------------------------------------------
// Tests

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
    .n { outline: 2px auto -webkit-focus-ring-color; color: -webkit-link; border-color: -webkit-text; }
    .o { color: var(--color-red-500); background: var(--color-teal-500); }
    .p { color: color-mix(in oklab, var(--color-white) 20%, transparent); }
    .q { @apply bg-red-500 text-primary text-white/80 [color:navy] hover:text-[color:#db2777]; }
    .r { background: url("data:image/svg+xml,%3Csvg fill='%23f00'/%3E"); }
    .s { background: url(/*) red; color: var(--y\\2f\\2a, rgb(255 0 0)); }
    .t { color: initial; fill: inherit; stop-color: unset; }
    .u { content: linear-gradient(gold, gold); src: local(Gold); }
    .v { grid-template-columns: [field] 1fr [menu] 2fr; --pulse: highlight 1s; --ring: Highlight; --edge: 0 0 1px CanvasText; --cols: [menu] 1fr; --fade: background 0.2s; }
    @media (forced-colors: active) { .w { color: ButtonText; border-color: red; } }
    .x { color: color-mix(in display-p3, currentColor calc(var(--k) * 1%), var(--primary)); }
    .y { color: rgb(from var(--primary) r g b / 12%); background: light-dark(var(--background), var(--foreground)); }
    .z { color: theme(--color-emerald-500); background: --theme(--color-primary); }
    .z2 { color: theme("colors.red.500"); fill: revert; stroke: revert-layer; stop-color: revert-layer; }
    .z3 { --surface: canvas; --edge2: 0 0 1px buttontext; --glow: 0 0 4px Highlight; }
    .z4 { color: rgb(from var(--primary) r g b / var(--alpha)); background: oklch(from var(--primary) calc(l + var(--lift)) c h); border: 1px /* white */ solid var(--border); }
    .z5 { color: rgb(from var(--primary) r g b / var(--color-red-500)); background: rgb(from var(--primary) r g var(--b, red)); }
    .z6 { @apply shadow-[0_0_0_1px_white] [box-shadow:0_0_0_1px_white] fill-(--color-white) text-(color:--color-red-500) bg-linear-[to_bottom,#e6fffa,transparent] text-teal-700; }
    .z7 { --cols: [tan] 1fr [navy] 2fr; border: 1px solid highlight; background: url("data:text/css,a"); }
    .z8 { color: attr(data-tone type(<color>), var(--primary)); background: \\" white; }
    .z9 { color: color-mix(in srgb, var(--color-teal-500, var(--primary)) 30%, transparent); background: color-mix(in srgb, var(--primary, #fff) 30%, transparent); stop-color: theme(colors[red][500]); fill: theme(colors[teal][500]); stroke: theme(colors[teal][500/* kit shade */]); }
    @media not (forced-colors: active) { .z10 { color: ButtonText; } }
    @media not print and (forced-colors: active) { .z10 { background-color: ButtonText; } }
    @media (forced-colors: active) or (hover) { .z10 { stroke: Highlight; } }
    @media print, (forced-colors: active) { .z10 { outline-color: Highlight; } }
    @media only screen and (forced-colors: active) { .z10 { border-color: ButtonText; } }
    @media (forced-colors: active) and ((pointer: coarse) or (max-width: 768px)) { .z10 { fill: ButtonText; } }
    @media screen and (forced-colors: active), print and (forced-colors: active) { .z10 { stop-color: ButtonText; } }
    @media (min-width: 1px) and ((forced-colors: active) or (hover)) { .z10 { caret-color: ButtonText; } }
    .z11 { @apply text-[color:initial] mask-linear-from-white/50 mask-linear-to-[#fafafa] mask-linear-from-50% mask-t-from-[10px] mask-radial-from-primary mask-[linear-gradient(#fff,transparent)] mask-[url(/m.svg)] mask-size-[10px]; }
    .z12 { background: url(/img/*.png), theme(--color-red-500) /* x */; stroke: theme(colors.teal.500); fill: theme(colors.gray.700 / 50%); outline-color: theme(colors[teal]/* x */[500]); caret-color: theme(colors[red]/* x */[500]); }
    .z13 { color: color-mix(in srgb, var(--primary) var(--alpha), transparent); background: color-mix(in srgb, var(--primary) var(--color-red-500), transparent); }
    @media { .z14 { color: ButtonText; } }
    @media /* (forced-colors: active) */ { .z14 { background-color: Canvas; } }
    @media ((forced-colors: active)) { .z14 { fill: ButtonText; } }
    @media screen and ((forced-colors: active) and (hover)) { .z14 { stroke: ButtonText; } }
    @media (forced-colors: active)) or (hover) { .z14 { outline-color: Highlight; } }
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
    ".n outline: -webkit-focus-ring-color",
    ".n color: -webkit-link",
    ".o color: var(--color-red-500)",
    ".p color: color-mix(in oklab, var(--color-white) 20%, transparent)",
    ".q @apply: bg-red-500 text-white/80 [color:navy] hover:text-[color:#db2777]",
    ".r background: url(data:image/svg+xml…)",
    ".s background: red",
    ".s color: rgb(255 0 0)",
    ".t color: initial",
    ".t stop-color: unset",
    ".u content: gold gold",
    ".v --ring: Highlight",
    ".v --edge: CanvasText",
    "@media (forced-colors: active) .w border-color: red",
    ".z color: theme(--color-emerald-500)",
    ".z2 color: theme(colors.red.500)",
    ".z2 fill: revert",
    ".z2 stop-color: revert-layer",
    ".z3 --surface: canvas",
    ".z3 --edge2: buttontext",
    ".z3 --glow: Highlight",
    ".z5 color: rgb(from var(--primary) r g b / var(--color-red-500))",
    ".z5 background: rgb(from var(--primary) r g var(--b, red))",
    ".z6 @apply: shadow-[0_0_0_1px_white] [box-shadow:0_0_0_1px_white] fill-(--color-white) text-(color:--color-red-500) bg-linear-[to_bottom,#e6fffa,transparent]",
    ".z7 border: highlight",
    ".z7 background: url(data:text/css…)",
    ".z8 color: attr(… type(<color>))",
    ".z8 background: white",
    ".z9 background: color-mix(in srgb, var(--primary, #fff) 30%, transparent)",
    ".z9 stop-color: theme(colors[red][500])",
    "@media not (forced-colors: active) .z10 color: ButtonText",
    "@media not print and (forced-colors: active) .z10 background-color: ButtonText",
    "@media (forced-colors: active) or (hover) .z10 stroke: Highlight",
    "@media print, (forced-colors: active) .z10 outline-color: Highlight",
    "@media (min-width: 1px) and ((forced-colors: active) or (hover)) .z10 caret-color: ButtonText",
    ".z11 @apply: text-[color:initial] mask-linear-from-white/50 mask-linear-to-[#fafafa] mask-[linear-gradient(#fff,transparent)]",
    ".z12 background: theme(--color-red-500)",
    ".z12 caret-color: theme(colors[red][500])",
    ".z13 background: color-mix(in srgb, var(--primary) var(--color-red-500), transparent)",
    "@media .z14 color: ButtonText",
    "@media .z14 background-color: Canvas",
    "@media (forced-colors: active)) or (hover) .z14 outline-color: Highlight",
  ]);
});

test("an @import must stay where the guard reads", () => {
  const sample = `
    @import "tailwindcss";
    @import "tailwindcss/theme.css" layer(theme);
    @import "tailwindcss/utilities" layer(utilities);
    @import "@policyengine/ui-kit/theme.css";
    @import "../src/index.css";
    @import "../vendor/legacy-theme.css";
    @import "some-package/theme.css";
    @import url("data:text/css,.x%7Bcolor:red%7D");
  `;
  expect(
    cssColourLiterals(sample, "app/globals.css").map(
      ({ literals }) => literals[0],
    ),
  ).toEqual([
    "@import ../vendor/legacy-theme.css",
    "@import some-package/theme.css",
    "@import data:text/css,.x%7Bcolor:red%7D",
  ]);
  // With no file to resolve against, a protocol-relative URL still fails.
  expect(
    cssColourLiterals('@import "//cdn.invalid/palette.css";').map(
      ({ literals }) => literals[0],
    ),
  ).toEqual(["@import //cdn.invalid/palette.css"]);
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
    "const g = { color: `#${hex}` };",
    'const h = { boxShadow: "0 4px 12px rgba(0, 0, 0, 0.08)" };',
    'const i = <style>{".x { color: red }"}</style>;',
    'const j = { background: "color-mix(in srgb, var(--background) 50%, transparent)" };',
    'const k = ["navy", "The Budget Lab (2026)", "https://example.org/#about"];',
    'const l = { outlineColor: "Canvas", transition: "color 0.2s" };',
    'const ring = "1px solid white"; const m = <p style={{ border: ring }} />;',
    'const n = <p className="text-white bg-primary hover:bg-red-500 border-[#fff]" />;',
    'const o = { background: "Black and Hispanic workers saw white-collar gains" };',
    'const p = <a href="#2030">PR #742, Working Paper #3125</a>;',
    "const q = <a href={`#${id}`}>{`Scenario #${i + 1}`}</a>;",
    'const r = [{ family: "Brown" }, { label: "Gold" }, s === "red"];',
    "const t = <p style={{ background: component.color, color: COLOURS[key] }} />;",
    'const u = <p style={{ color: "#" + "e53e3e", fill: ["#", "0a0"].join("") }} />;',
    'el.style.cssText = "--ring: Brown"; ctx.fillStyle = "Tan";',
    'const v = { "--ring": "0 0 0 2px white", filter: "drop-shadow(0 0 4px red)" };',
    'const w = { backgroundImage: "url(\\"data:image/svg+xml,%3Csvg/%3E\\")" };',
    'const x = { __html: "<span style=\\"color: tomato\\">a</span>" };',
    'document.querySelector("#add"); const y = "&#8212;";',
    'const z = { mask: "(###) ###-####", color: "var(--color-amber-600)" };',
    'const sc = [{ tone: "var(--chart-1)" }, { tone: "Brown" }]; sc.map((s) => <p style={{ color: s.tone }} />);',
    "props.items.map((it) => <p style={{ color: it.color }} />);",
    'const aa = <table bgColor="e53e3e"><tbody><tr><td><font color="chucknorris">y</font></td></tr></tbody></table>;',
    'const ab = <img src="data:image/svg+xml,%3Csvg/%3E" alt="" />;',
    "const ac = css`color: red; background: white;`;",
    'const ad = Object.fromEntries([["color", "#" + "e53e3e"]]);',
    'const ae = <rect><animate attributeName="fill" values="red;blue" dur="2s" /></rect>;',
    'const fragment = "#2030"; const af = <a href={fragment}>2030</a>; const ag = "#add"; paint(ag);',
    'const ah = <p className="[color:rebeccapurple] md:text-[color:#db2777] [&:hover]:bg-primary" />;',
    'const ai = <rect fill={datum.color} stroke="Tan" />;',
    'el.style.color = "Tan"; el.style.setProperty("--ring", "Peru"); ctx.strokeStyle = "Khaki"; ctx.shadowColor = "Plum";',
    "Object.assign(el.style, { background: item.color }); const base = { color: row.color }; const aj = <p style={{ ...base }} />;",
    'const ak = <link rel="stylesheet" href="data:text/css,.x%7Bcolor:red%7D" />;',
    'const nav = [{ label: "2030", href: "#2030", anchorId: "#add", sourceUrl: "#fed" }]; const hash = "#2030"; const al = <a href={hash}>x</a>; const on = location.hash === hash;',
    'const unused = "#e53e3e"; const mark = "#add"; const am = <a href={mark}>x</a>; paint(mark); const an = props.fragment; const ao = { fragment: 1 };',
    'const UK = "#DD6B20"; colours.push(UK); const DARK = "#234E52"; const ap = <GradientBar to={DARK} />; const to = "#2C7A7B"; const RAMP = { from, to };',
    'const aq = <p className="bg-red-500! text-(color:--color-red-500) bg-linear-[to_bottom,#e6fffa,transparent] text-teal-700 [https://example.org/#2024]" />;',
    'el.style.cssText = "transition: background 0.2s"; el.setAttribute("style", "--ring: Tan"); const ar = document.createElement("style");',
    'const as = <body link="e53e3e">x</body>; const at = <table borderColor="e53e3e" />; const au = <set attributeName="fill" to="Tan" />;',
    'const Tag = "style"; const av = <Tag>{css}</Tag>; const ax = { __html: "<td bgcolor=\\"e53e3e\\">x</td>" };',
    'location.hash = "#add"; switch (tone) { case "red": break; } const ay = "#".concat("e53e3e"); const az = String.fromCharCode(35, 102, 48, 48); const ba = "#" + (16711680).toString(16);',
    'const bb = flag ? "#add" : bc; const bc = bb;',
    'const aw = { __html: "<style>.a{}</style>" };',
    'const probe = "#2030"; const bd = <Link to={probe}>2030</Link>; const probe2 = "#fed"; const be = <Nav.Link to={probe2}>x</Nav.Link>; const probe3 = "#f00"; const bf = <GradientLink to={probe3} />;',
    'import { Link as RouterLink } from "react-router-dom"; import { HashLink } from "react-router-hash-link"; const p4 = "#add"; const bg = <RouterLink to={p4}>x</RouterLink>; const bh = <HashLink to="#fed">x</HashLink>; const bi = <GradientBar to="#234E52" from={dark ? "#2C7A7B" : bj} />;',
    'import LinkSwatch from "./link-swatch"; const bk = <LinkSwatch to="#e53e3e" />; const bm = <NavHashLink to="#fed">x</NavHashLink>; const bo = "#a0aec0"; const bp = <li key={bo} />;',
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
    "14: white",
    "15: text-white",
    "15: hover:bg-red-500",
    "15: border-[#fff]",
    "20: component.color",
    "21: #e53e3e",
    "21: #0a0",
    "22: Brown",
    "22: Tan",
    "23: white",
    "23: red",
    "24: url(data:image/svg+xml…)",
    "25: tomato",
    "27: var(--color-amber-600)",
    "28: Brown",
    "29: it.color",
    "30: table bgColor",
    "30: font color",
    "31: data:image/svg+xml…",
    "32: red",
    "32: white",
    "33: #e53e3e",
    "34: red",
    "34: blue",
    "35: #add",
    "36: [color:rebeccapurple]",
    "36: md:text-[color:#db2777]",
    "37: datum.color",
    "37: Tan",
    "38: Tan",
    "38: Peru",
    "38: Khaki",
    "38: Plum",
    "39: item.color",
    "39: row.color",
    "40: data:text/css…",
    "42: #e53e3e",
    "42: #add",
    "43: #DD6B20",
    "43: #234E52",
    "43: #2C7A7B",
    "44: bg-red-500!",
    "44: text-(color:--color-red-500)",
    "44: bg-linear-[to_bottom,#e6fffa,transparent]",
    "45: Tan",
    "45: <style>",
    "46: body link",
    "46: table borderColor",
    "46: Tan",
    "47: <style>",
    "47: bgcolor",
    "48: #e53e3e",
    "48: #f00",
    "48: #ff0000",
    "49: #add",
    "50: <style>",
    "51: #f00",
    "52: #234E52",
    "52: #2C7A7B",
    "53: #e53e3e",
    "53: #a0aec0",
  ]);
});

test("the data scan reads whole hex values and colour functions only", () => {
  const sample = JSON.stringify({
    groups: [{ name: "Wages", color: "#2C7A7B" }, { name: "Red states" }],
    note: "See PR #742; shaded rgba(0, 0, 0, 0.1)",
    links: [
      {
        url: "#2030",
        anchors: ["#add"],
        sourceUrl: "#fed",
        uri: "#add",
        fragment: "#2030",
        ids: ["#fed"],
      },
    ],
    series: {
      "Baseline path": "#DD6B20",
      "Wage growth_id": "#2F855A",
      baselinePath: "#C53030",
      Missouri: "#234E52",
    },
  });
  expect(dataColourLiterals(sample)).toEqual([
    "#2C7A7B",
    "rgba(0, 0, 0, 0.1)",
    "#DD6B20",
    "#2F855A",
    "#C53030",
    "#234E52",
  ]);
});

test("theme() reads each path as Tailwind does, and amounts, fallbacks and router namespaces as written", () => {
  const css = `
    .t1 { color: theme(--review74sample, #e53e3e); background-color: theme(backgroundColor.red.500); border-color: theme(colors./* old palette */red.500); }
    .t2 { fill: theme(colors.teal.500, var(--primary)); stroke: theme(colors.teal.500, rgb(255 0 0)); outline-color: theme(colors.\\72 ed.500); caret-color: theme("x" colors.red.500); }
    .t3 { color: color-mix(in srgb, var(--primary) var(--review74amount, 30%), transparent); background: color-mix(in srgb, var(--primary) var(--k, var(--j, 5%)), transparent); }
    .t4 { color: color-mix(in srgb, var(--primary) var(--k, var(--color-red-500)), transparent); border-color: color-mix(in srgb, var(--primary) var(--k, red), transparent); }
    .t5 { color: theme(backgroundColor.teal.500); fill: theme(textColor.gray.700); stroke: theme("backgroundColor.red.500"); stop-color: theme(backgroundColor[red][500]); flood-color: theme(textColor.slate.900); outline-color: theme(color-red-500); caret-color: theme(--color-/* old */red-500); }
    .t6 { color: theme(--badge, color-mix(in srgb, theme(colors.teal.500) 20%, transparent)); background: theme(--badge, light-dark(theme(colors.gray.700), theme(colors.gray.100))); fill: theme(--badge, initial); stop-color: var(--x, unset); border-color: --theme(--color-teal-500 inline); outline-color: theme(borderColor.DEFAULT); }
    .t8 { color: theme("colors.teal.500"); fill: theme('colors.blue.500 / 75%'); stroke: theme("--color-teal-500"); }
    .t7 { color: color-mix(in srgb, var(--primary) var(--mix, calc(100% - var(--weight, 20%)), var(--color-red-500))); background: color-mix(in srgb, currentColor var(--mix, calc(80%), white)); fill: color-mix(in srgb, var(--primary) clamp(0%, var(--opacity, 75%), 100%), transparent); stroke: color-mix(in srgb, var(--primary) calc(var(--color-red-500) * 1%), transparent); }
  `;
  expect(
    cssColourLiterals(css).map(
      ({ selector, property, literals }) =>
        `${selector} ${property}: ${literals.join(" ")}`,
    ),
  ).toEqual([
    ".t1 color: #e53e3e",
    ".t1 background-color: theme(backgroundColor.red.500)",
    ".t1 border-color: theme(colors.red.500)",
    ".t2 stroke: rgb(255 0 0)",
    ".t2 outline-color: theme(colors.red.500)",
    '.t2 caret-color: theme("x"colors.red.500)',
    ".t4 color: color-mix(in srgb, var(--primary) var(--k, var(--color-red-500)), transparent)",
    ".t4 border-color: color-mix(in srgb, var(--primary) var(--k, red), transparent)",
    ".t5 stroke: theme(backgroundColor.red.500)",
    ".t5 stop-color: theme(backgroundColor[red][500])",
    ".t5 flood-color: theme(textColor.slate.900)",
    ".t5 outline-color: theme(color-red-500)",
    ".t5 caret-color: theme(--color-red-500)",
    ".t6 fill: initial",
    ".t6 stop-color: unset",
    ".t7 color: color-mix(in srgb, var(--primary) var(--mix, calc(100% - var(--weight, 20%)), var(--color-red-500)))",
    ".t7 background: color-mix(in srgb, currentColor var(--mix, calc(80%), white))",
    ".t7 stroke: color-mix(in srgb, var(--primary) calc(var(--color-red-500) * 1%), transparent)",
  ]);
  const jsx = [
    'import * as R74 from "react-router-dom"; const a = <R74.NavLink to="#2030">x</R74.NavLink>; const h = "#2030"; const b = <R74.HashLink to={h}>x</R74.HashLink>;',
    'import * as Ui from "./ui"; const c = <Ui.NavLink to="#e53e3e" />; const d = <R74.Swatch to="#fed" />;',
    'import * as R from "react-router"; function Preview() { const R = { NavLink: () => null }; return <R.NavLink to="#e53e3e" />; }',
    'import Rd from "react-router-dom"; const e = <Rd.NavLink to="#fed" />;',
  ].join("\n");
  expect(jsColourLiterals(jsx)).toEqual([
    "2: #e53e3e",
    "2: #fed",
    "3: #e53e3e",
    "4: #fed",
  ]);
});

test("theme() paths, utilities and stock shadows read as Tailwind 4.3 reads them", () => {
  const css = `
    .u1 { border-color: theme(borderColor); outline-color: theme(ringColor); column-rule-color: theme(divideColor); color: theme(colors.primary.DEFAULT); fill: theme(colorTeal.500); stroke: theme(stroke.none); }
    .u2 { color: color-mix(in srgb, theme(colorRed.500) 25%, transparent); background: light-dark(theme(colorWhite), var(--foreground)); fill: theme(colors.DEFAULT); stroke: theme(fill.none); }
    .u3 { box-shadow: theme(--shadow-2xl); filter: theme(dropShadow.md); text-shadow: var(--shadow-2xl); outline-color: theme(boxShadow.2xl); }
    .u4 { @apply text-shadow-[#db2777] scrollbar-thumb-slate-400 border-bs-red-500 filter-[drop-shadow(0_1px_2px_red)] bg-(--tag,#db2777) shadow-2xl; }
    .u5 { @apply bg-(--tag,var(--primary)) shadow-(--shadow-md) shadow-none shadow-teal-700 text-shadow-none border-bs-2; box-shadow: var(--shadow-md); background: linear-gradient(var(--primary) theme(gradientColorStopPositions.50%), transparent); color: color-mix(in srgb, var(--primary) round(var(--k, 50%), 10%), transparent); }
    .u6 { content: "theme(colors.red.500)"; background: url("theme(colors.red.500).png"); font-family: "a theme( b", sans-serif; color: theme("colors.red.500"); }
  `;
  expect(
    cssColourLiterals(css).map(
      ({ selector, property, literals }) =>
        `${selector} ${property}: ${literals.join(" ")}`,
    ),
  ).toEqual([
    ".u2 color: theme(colorRed.500)",
    ".u2 background: theme(colorWhite)",
    ".u2 fill: theme(colors.DEFAULT)",
    ".u2 stroke: theme(fill.none)",
    ".u3 box-shadow: theme(--shadow-2xl)",
    ".u3 filter: theme(dropShadow.md)",
    ".u3 text-shadow: var(--shadow-2xl)",
    ".u3 outline-color: theme(boxShadow.2xl)",
    ".u4 @apply: text-shadow-[#db2777] scrollbar-thumb-slate-400 border-bs-red-500 filter-[drop-shadow(0_1px_2px_red)] bg-(--tag,#db2777) shadow-2xl",
    ".u6 color: theme(colors.red.500)",
  ]);
  const jsx = [
    'let c = ""; c += ` <em class="text-[theme(colors.slate.500)]">x</em>`;',
    'export const unresolved = (css) => css.includes("theme(");',
    'const memo = "The script uses ggplot2::theme() and theme(nonsense!) to style plots.";',
    'const x = <span className="text-[length:var(--size,initial)] bg-[var(--bg,initial)] shadow-[0_0_4px_var(--primary)] font-black" />;',
    'const y = <div className="scrollbar-thumb-slate-500" />; const z = <div className="shadow-md" />; const w = <div className="text-[var(--ink,initial)]" />;',
  ].join("\n");
  expect(jsColourLiterals(jsx)).toEqual([
    "1: theme(colors.slate.500)",
    "5: scrollbar-thumb-slate-500",
    "5: shadow-md",
    "5: text-[var(--ink,initial)]",
  ]);
  expect(
    dataColourLiterals(
      JSON.stringify({
        needle: "theme(",
        note: "ggplot2::theme()",
        html: "<em class='text-[theme(colors.slate.500)]'>x</em>",
      }),
    ),
  ).toEqual(["theme(colors.slate.500)"]);
  // In CSS, a call left open still reads, and an empty one is reported.
  expect(valueLiterals("theme(", "color")).toEqual(["theme()"]);
  expect(valueLiterals("theme(colors.red.500", "color")).toEqual([
    "theme(colors.red.500)",
  ]);
});

test("Tailwind doesn't build this file's sample classes into the site's CSS", () => {
  // Tailwind scans every source file for class names, so without this the
  // samples above, such as bg-red-500, would ship as rules.
  expect(read("app/globals.css")).toMatch(
    /^@source not "\.\.\/src\/pageColours\.test\.js";$/m,
  );
});

// Tailwind's own design system, with its default theme, to check the
// guard's tables against.
async function tailwind() {
  const { __unstable__loadDesignSystem } = await import("tailwindcss");
  const theme = read("node_modules/tailwindcss/theme.css");
  return __unstable__loadDesignSystem('@import "tailwindcss/theme.css";', {
    base: ROOT,
    loadStylesheet: async (id, base) => ({ path: id, base, content: theme }),
  });
}

test("COLOUR_UTILITIES lists every Tailwind utility that takes a palette colour", async () => {
  const system = await tailwind();
  const takesColour = [...system.utilities.keys("functional")].filter(
    (utility) =>
      system
        .candidatesToCss([`${utility}-red-500`])[0]
        ?.includes("--color-red-500"),
  );
  expect(takesColour.sort()).toEqual([...COLOUR_UTILITIES].sort());
});

test("HONOURED_HINTS lists the type hints Tailwind honours for each colour utility", async () => {
  const system = await tailwind();
  // The properties a candidate writes var(--probe) into, outside @property.
  const into = (candidate) => {
    const css = system.candidatesToCss([candidate])[0];
    if (!css) return null;
    const props = [];
    postcss.parse(css).walkDecls((decl) => {
      if (decl.parent.type === "rule" && decl.value.includes("var(--probe)"))
        props.push(decl.prop);
    });
    return props.join(" ");
  };
  const hints = `length percentage number integer url position bg-size
    line-width image family-name generic-name absolute-size relative-size
    vector angle size ratio`.split(/\s+/);
  // The mask stops take a position untyped, so no hint moves their value.
  for (const utility of COLOUR_UTILITIES.filter(
    (u) => !u.startsWith("mask-"),
  )) {
    const untyped = into(`${utility}-[var(--probe)]`);
    for (const hint of hints) {
      const typed = into(`${utility}-[${hint}:var(--probe)]`);
      expect([utility, hint, typed !== null && typed !== untyped]).toEqual([
        utility,
        hint,
        honoursHint(utility, hint),
      ]);
    }
  }
});

test("type hints, modifiers, shorthands and prose read as Tailwind 4.3 reads them", () => {
  const css = `
    .v1 { @apply shadow-2xl/[15%] inset-shadow-sm/(--opacity) [color:#db2777]/50 bg-(image:--hero,linear-gradient(#db2777,transparent)) bg-linear-(--gradient,135deg,#fff,transparent) fill-[url:var(--pattern,initial)] fill-(url:--pattern,initial) text-[number:red] shadow-[length:0_2px_4px_#0003]; }
    .v2 { @apply text-[size:var(--text-sm,initial)] text-(length:--size,initial) bg-[image:url(/hero.png)] border-[length:var(--hairline,initial)] bg-linear-(--gradient); box-shadow: --theme(--shadow-md); }
    .v3 { box-shadow: --theme(--shadow-md inline); text-shadow: theme(--shadow-md); }
    .v4 { --edge: \\110000 x; }
  `;
  expect(
    cssColourLiterals(css).map(
      ({ selector, property, literals }) =>
        `${selector} ${property}: ${literals.join(" ")}`,
    ),
  ).toEqual([
    ".v1 @apply: shadow-2xl/[15%] inset-shadow-sm/(--opacity) [color:#db2777]/50 bg-(image:--hero,linear-gradient(#db2777,transparent)) bg-linear-(--gradient,135deg,#fff,transparent) fill-[url:var(--pattern,initial)] fill-(url:--pattern,initial) text-[number:red] shadow-[length:0_2px_4px_#0003]",
    ".v3 box-shadow: theme(--shadow-md)",
    ".v3 text-shadow: theme(--shadow-md)",
  ]);
  const jsx = [
    'export const memo = "The shadow economy and the shadow price of capital rise.";',
    'const f = <filter id="shadow"><feDropShadow floodColor="currentColor" /></filter>;',
    'const s = <Script id="theme">{`function theme(colorScheme) { document.documentElement.dataset.theme = colorScheme; } theme("dark");`}</Script>;',
    'const n = ["theme(constructor)", "theme(toString)", "theme(boxShadow"];',
    'const t = <div className="text-[size:var(--text-sm,initial)] shadow-2xl/[15%] shadow-lg shadow-teal-700" />;',
  ].join("\n");
  expect(jsColourLiterals(jsx)).toEqual([
    "5: shadow-2xl/[15%]",
    "5: shadow-lg",
  ]);
  expect(
    dataColourLiterals(
      JSON.stringify({
        a: "theme(constructor)",
        b: "theme(\\ffffff)",
        c: "theme(boxShadow",
        d: "Call theme(colorScheme) to set it.",
      }),
    ),
  ).toEqual([]);
  // @apply reads a bare shadow, which a component's string skips.
  expect(utilityLiterals("shadow drop-shadow")).toEqual([
    "shadow",
    "drop-shadow",
  ]);
});

test("an allowlist entry covers one declaration, as written", () => {
  const css = `:root {
    --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.05);
    --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.05);
    --shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06) !important;
  }`;
  expect(
    unallowedLiterals("src/index.css", css).map(
      ({ line, property, important }) => `${line} ${property} ${important}`,
    ),
  ).toEqual(["3 --shadow-sm false", "4 --shadow-md true"]);
});

test("the scan reads every stylesheet the app imports, every component and the data", () => {
  const globals = read("app/globals.css");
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
  expect(DATA).toContain("src/data/incomeDistributionData.json");
});

test.each(STYLESHEETS)(
  "%s holds no colour literal off the allowlist",
  (file) => {
    const left = unallowedLiterals(file, read(file)).map(
      ({ line, selector, property, literals }) =>
        `${line}: ${selector} { ${property}: ${literals.join(" ")} }`,
    );
    expect(left).toEqual([]);
  },
);

test.each(COMPONENTS)(
  "%s holds no colour literal off the allowlist",
  (file) => {
    const left = jsColourLiterals(read(file)).filter(
      (line) =>
        !ALLOWED_IN_COMPONENTS.some(
          (entry) => entry.file === file && entry.literal === literalOf(line),
        ),
    );
    expect(left).toEqual([]);
  },
);

test.each(DATA)("%s holds no colour off the allowlist", (file) => {
  const entry = ALLOWED_IN_DATA.find((e) => e.file === file);
  expect(dataColourLiterals(read(file))).toEqual(entry?.literals ?? []);
});

test("each allowlist entry still names a literal, with a reason", () => {
  const stale = [
    ...ALLOWED.filter(
      (entry) =>
        !entry.why?.trim() ||
        !cssColourLiterals(read(entry.file), entry.file).some(
          (found) => allowed(entry.file, found) === entry,
        ),
    ).map(({ file, selector, property }) => `${file} ${selector} ${property}`),
    ...ALLOWED_IN_COMPONENTS.filter(
      (entry) =>
        !entry.why?.trim() ||
        !jsColourLiterals(read(entry.file)).some(
          (line) => literalOf(line) === entry.literal,
        ),
    ).map(({ file, literal }) => `${file} ${literal}`),
    ...ALLOWED_IN_DATA.filter(
      (entry) => !entry.why?.trim() || !entry.literals?.length,
    ).map(({ file }) => file),
  ];
  expect(stale).toEqual([]);
});

// KNOWN LIMITS. The guard reads source text, so it can't see:
// - a value imported from another file, or built at run time from pieces it
//   can't fold: a function's parameters, Object.fromEntries, a fetched CSV;
// - a colour derived from a token rather than written: filter: hue-rotate()
//   or invert(), mix-blend-mode, a groove or ridge border, an SVG
//   feColorMatrix;
// - a colour the browser or Tailwind picks: outline-style: auto,
//   color-scheme: dark, the white band ring-offset-2 draws without a
//   ring-offset colour;
// - a bare shadow or drop-shadow class in a component, which reads like the
//   English word (@apply reads them);
// - colour inside an image or a glyph: a raster image, an SVG file under
//   public/, an emoji in content;
// - a default in an @function prelude, a paint() worklet, a SMIL animation
//   whose attribute or values it can't fold;
// - files outside src/ and app/, and TypeScript.
