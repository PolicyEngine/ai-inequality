import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";

// The page takes its colours from @policyengine/ui-kit. Tailwind writes a
// theme variable such as --color-teal-500 into the built CSS only when
// something uses it, and a var() naming a missing token draws nothing. So
// check that each exported page links CSS defining, at the document root and
// outside dark mode, every custom property the page's own styles and inline
// styles name. kitTheme.test.js makes a looser check for chart tokens.

const ROOT = process.cwd();

function filesUnder(dir, keep) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return filesUnder(path, keep);
    return keep(path) ? [path] : [];
  });
}

// The site's own sources: stylesheets, components and the app shell. Tests
// are left out; they style nothing.
const SOURCES = [
  ...filesUnder(join(ROOT, "src"), () => true),
  ...filesUnder(join(ROOT, "app"), () => true),
]
  .filter((path) => /\.(css|jsx?|mjs)$/.test(path))
  .filter((path) => !/\.test\.jsx?$/.test(path))
  .map((path) => ({
    path: relative(ROOT, path),
    text: readFileSync(path, "utf8"),
  }));

// Comments can name a token without using it, so drop them before scanning.
// Strings stay, since a comment marker inside one is text. CSS has only block
// comments; JavaScript has // comments and template strings too.
const CSS_COMMENTS =
  /("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|\/\*[\s\S]*?\*\//g;
const JS_COMMENTS =
  /("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|\/\*[\s\S]*?\*\/|\/\/[^\n]*/g;

function withoutComments(text, path) {
  const comments = path.endsWith(".css") ? CSS_COMMENTS : JS_COMMENTS;
  return text.replace(comments, (match, string) => string ?? "");
}

function tokensNamed() {
  const found = new Map();
  for (const { path, text } of SOURCES) {
    // var(--x), and Tailwind's shorthand for it in class names, bg-(--x).
    for (const [, name] of withoutComments(text, path).matchAll(
      /(?:\bvar|\w-)\(\s*(--[\w-]+)/g,
    )) {
      if (!found.has(name)) found.set(name, path);
    }
  }
  return found;
}

const OUT = join(ROOT, "out");

// The newest modification time of a file, or of any file under a directory:
// an edit inside a directory doesn't touch the directory's own time.
function newestChange(path) {
  const stat = statSync(path);
  if (!stat.isDirectory()) return stat.mtimeMs;
  return Math.max(
    stat.mtimeMs,
    ...readdirSync(path).map((name) => newestChange(join(path, name))),
  );
}

// Each exported page and the stylesheets it links. A token counts as defined
// for a page only if a stylesheet that page links defines it, so a definition
// in an unlinked or leftover chunk doesn't count.
function exportedPages() {
  if (!existsSync(OUT)) return null;
  return readdirSync(OUT)
    .filter((name) => name.endsWith(".html"))
    .map((name) => {
      const html = readFileSync(join(OUT, name), "utf8");
      // Only <link rel="stylesheet">: a preload or another link to a .css
      // file applies nothing.
      const sheets = [...html.matchAll(/<link\b[^>]*>/gi)]
        .map(([tag]) => tag)
        .filter((tag) =>
          (/\brel=["']([^"']*)["']/i.exec(tag)?.[1] ?? "")
            .toLowerCase()
            .split(/\s+/)
            .includes("stylesheet"),
        )
        .map(
          (tag) =>
            /\bhref=["'][^"']*?(\/_next\/[^"']+\.css)["']/.exec(tag)?.[1],
        )
        .filter(Boolean)
        .map((href) => join(OUT, href))
        .filter((path, i, all) => all.indexOf(path) === i);
      return { name, sheets };
    })
    .filter(({ sheets }) => sheets.length > 0);
}

// A rule defines page-wide tokens when one of its selectors is the document
// root as such: :root, html or body, with nothing added. That leaves out the
// kit's dark theme (:root.dark, .dark), which nothing on the site turns on,
// guarded selectors such as html:not(...), :host, and component scopes.
function rootRule(prelude) {
  return prelude
    .split(",")
    .some((part) => /^(:root|html|body)$/.test(part.trim()));
}

// Custom properties a stylesheet defines page-wide, with every value each one
// is given: in a root rule wrapped in nothing but @layer. @media, @supports
// and the like make a definition conditional, so it doesn't count.
function rootDefinitions(css) {
  const defined = new Map();
  const open = [];
  let text = "";
  for (let i = 0; i < css.length; i++) {
    const ch = css[i];
    if (ch === "\\") {
      text += ch + (css[i + 1] ?? "");
      i++;
    } else if (ch === "/" && css[i + 1] === "*") {
      const end = css.indexOf("*/", i + 2);
      i = end < 0 ? css.length : end + 1;
    } else if (ch === '"' || ch === "'") {
      let j = i + 1;
      while (j < css.length && css[j] !== ch) j += css[j] === "\\" ? 2 : 1;
      text += css.slice(i, j + 1);
      i = j;
    } else if (ch === "{") {
      open.push(text.trim());
      text = "";
    } else if (ch === ";" || ch === "}") {
      const [, name, value] =
        /^(--[\w-]+)\s*:([\s\S]*)$/.exec(text.trim()) ?? [];
      const wrappers = open.slice(0, -1);
      if (
        name &&
        open.length > 0 &&
        rootRule(open[open.length - 1]) &&
        wrappers.every((prelude) => prelude.startsWith("@layer"))
      )
        defined.set(name, [...(defined.get(name) ?? []), value]);
      if (ch === "}") open.pop();
      text = "";
    } else {
      text += ch;
    }
  }
  return defined;
}

// Tokens that resolve to a value. A definition that reads another token
// through var() with no fallback resolves only if that token does; so does
// every other definition of the same name, since any of them could win.
function definedTokens(css) {
  const definitions = rootDefinitions(css);
  const state = new Map();
  const resolves = (name) => {
    if (state.has(name)) return state.get(name) === true;
    state.set(name, "visiting");
    const values = definitions.get(name) ?? [];
    const ok =
      values.length > 0 &&
      values.every((value) =>
        [...value.matchAll(/var\(\s*(--[\w-]+)\s*(,)?/g)].every(
          ([, ref, fallback]) => fallback || resolves(ref),
        ),
      );
    state.set(name, ok);
    return ok;
  };
  return new Set([...definitions.keys()].filter(resolves));
}

const RETIRED_PALETTE = /--pe-[\w-]+/;

test("the site's sources name no --pe-* colour", () => {
  const left = SOURCES.filter(({ text }) => RETIRED_PALETTE.test(text)).map(
    ({ path }) => path,
  );
  expect(left).toEqual([]);
});

test("the page names kit tokens, which the scan finds", () => {
  const tokens = tokensNamed();
  for (const token of [
    "--foreground",
    "--muted-foreground",
    "--primary",
    "--border",
    "--color-teal-500",
  ]) {
    expect(tokens.has(token), token).toBe(true);
  }
});

test("the site's sources build no custom property name at runtime", () => {
  // The scan below reads var() names from the source text, so it can't see a
  // name assembled at runtime: a var( whose name breaks off into an
  // interpolation or the end of a string.
  const built = SOURCES.filter(({ path, text }) =>
    /var\(\s*(--[\w-]*)?(\$\{|["'`])/.test(withoutComments(text, path)),
  ).map(({ path }) => path);
  expect(built).toEqual([]);
});

const PAGES = exportedPages();

describe.skipIf(!PAGES && !process.env.CI)("the export", () => {
  test("exists and is newer than what it was built from", () => {
    expect(PAGES, "build the export (bun run build) first").not.toBeNull();
    const built = statSync(join(OUT, "index.html")).mtimeMs;
    // The sources that name tokens, the kit and the build's own config.
    const inputs = [
      ...SOURCES.filter(({ text }) => /\bvar\(|\w-\(--/.test(text)).map(
        ({ path }) => path,
      ),
      "app/globals.css",
      "package.json",
      "bun.lock",
      "node_modules/@policyengine/ui-kit",
      ...readdirSync(ROOT).filter((name) =>
        /^(next|postcss)\.config\.[cm]?js$/.test(name),
      ),
    ].filter((path) => existsSync(join(ROOT, path)));
    const newer = inputs.filter(
      (path) => newestChange(join(ROOT, path)) > built,
    );
    expect(newer, "rebuild the export (bun run build)").toEqual([]);
  });

  test("links CSS from every page", () => {
    const names = PAGES.map(({ name }) => name);
    for (const page of [
      "index.html",
      "research.html",
      "policy-analysis.html",
      "income-shift.html",
      "references.html",
      "budget-lab.html",
      "changelog.html",
    ]) {
      expect(names, page).toContain(page);
    }
  });

  test("defines, on every page, each token the page's styles use", () => {
    const tokens = [...tokensNamed()];
    const problems = PAGES.flatMap(({ name, sheets }) => {
      const css = sheets.map((path) => readFileSync(path, "utf8")).join("\n");
      const defined = definedTokens(css);
      return [
        ...(RETIRED_PALETTE.test(css) ? [`${name}: --pe-* in its CSS`] : []),
        ...tokens
          .filter(([token]) => !defined.has(token))
          .map(([token, path]) => `${name}: ${token} (${path})`),
      ];
    });
    expect(problems).toEqual([]);
  });
});
