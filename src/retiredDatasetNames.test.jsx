import { existsSync, lstatSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join, posix } from "node:path";

import { PolicyEngineShell } from "@policyengine/ui-kit/layout";
import { fireEvent, render } from "@testing-library/react";
import { parse } from "espree";
import { useMemo, useState } from "react";
import { MemoryRouter } from "react-router-dom";
import {
  afterAll,
  beforeAll,
  describe,
  expect,
  it,
  onTestFinished,
  vi,
} from "vitest";

import { memoMarkdown } from "./data/memoContent";
import { COUNTRIES, countryFromSearchParams } from "./utils/countryConfig";
import * as catchAllPage from "../app/[[...slug]]/page.jsx";

// Every view module, keyed by its path, so the sweep can render each route
// App.jsx declares.
const VIEW_MODULES = import.meta.glob(
  ["./views/*.jsx", "!./views/*.test.jsx"],
  { eager: true },
);

// Microcosm's pre-August name and the dataset it replaced as the default, in
// the spellings they take in prose, release ids and package names, such as
// ecps_2024, with any run of spaces, underscores, dashes, hyphen bullets or
// minus signs between words. Published ids keep the old spelling in data and
// code; pages never show them.
const SEP = String.raw`[\s_\p{Pd}\p{Dash}\u02d7\u2043\u2052\u2796\u2e43]`;
const RETIRED = new RegExp(
  String.raw`populace|enhanced${SEP}*(?:cps|current${SEP}*population${SEP}*survey)|(?<![a-z])e${SEP}*cps(?![a-z])|policyengine${SEP}*us${SEP}*data`,
  "iu",
);

// Exact phrases that match RETIRED but name no dataset, such as a reference
// title that uses the English noun. Add one only after reading it in context.
const ALLOWED_PHRASES = [];

// Pages that show a retired name today. Remove an entry once its page stops.
// A link to any other outside page passes, so read each new one by eye.
const PAGES_SHOWING_RETIRED_NAMES = [
  // The org's repository list, which the org page also shows, includes the
  // earlier dataset's archived repository and an archived repository whose
  // description names that dataset.
  /^https?:\/\/(?:www\.)?github\.com\/(?:orgs\/)?PolicyEngine(?:\/repositories)?\/?(?:[?#]|$)/i,
  // Their READMEs print Microcosm's release ids, link its pre-August pages or
  // use its old name, which microcosm-dynamics' description also uses. The
  // repository's page, a branch's root and the README itself show them.
  /^https?:\/\/(?:www\.)?github\.com\/PolicyEngine\/(?:microcosm|microcosm-dynamics|policyengine-us)(?:\/tree\/[^/?#]+|\/blob\/[^/?#]+\/README\.md)?\/?(?:[?#]|$)/i,
  // The landing site's home page names both.
  /^https?:\/\/(?:www\.)?microcosm\.institute(?:[/?#]|$)/i,
  // The Python page's example loads the earlier dataset. The model page's
  // comparison with peer models names it, whether a click or ?compare= opens
  // the comparison, and its data pipeline diagram names it too.
  /^https?:\/\/(?:www\.)?policyengine\.org\/us\/(?:python|model(?:\/data\/pipeline)?)\/?(?:[?#]|$)/i,
  // The research listing shows a card for a post that names the earlier
  // dataset.
  /^https?:\/\/(?:www\.)?policyengine\.org\/us\/research\/?(?:[?#]|$)/i,
];

// Links in @policyengine/ui-kit's shared header and footer, which wrap every
// route here, that open a page listed above. Remove one once its page stops
// showing a retired name.
const SHELL_LINKS_TO_RETIRED_PAGES = [
  "https://policyengine.org/us/model",
  "https://policyengine.org/us/python",
  "https://policyengine.org/us/research",
];

// The paper cites the software and the dataset at their canonical URLs.
// Their READMEs retain old names. Only these two bibliography entries may
// link there. The paper itself still gets every text and markup check.
const PAPER_HTML = "public/paper/web/index.html";
const PAPER_CITATIONS = {
  microcosm: "https://github.com/PolicyEngine/microcosm",
  policyengineus: "https://github.com/PolicyEngine/policyengine-us",
};

// Where policyengine.org serves the study, so links resolve as they do there.
const STUDY_URL = "https://policyengine.org/us/ai-inequality";
const STUDY_PATH = new URL(STUDY_URL).pathname;
// policyengine.org also serves the study at the UK address, by rewriting it to
// the US one with ?country=uk. The browser keeps the UK path, and the pages
// take the UK as their country from it.
const UK_STUDY_URL = "https://policyengine.org/uk/ai-inequality";
const STUDY_URLS = [STUDY_URL, UK_STUDY_URL];

const ROOT = process.cwd();

const entriesUnder = (dir) =>
  readdirSync(join(ROOT, dir), { recursive: true, withFileTypes: true });
const relative = (entry) =>
  join(entry.parentPath, entry.name).slice(ROOT.length + 1);

function pathsUnder(dir) {
  return entriesUnder(dir)
    .filter((entry) => entry.isFile())
    .map(relative);
}

// Next.js copies the file a symlink points at into the export, which could
// serve a file from outside the folders these tests read.
const symlinksUnder = (dir) =>
  entriesUnder(dir)
    .filter((entry) => entry.isSymbolicLink())
    .map(relative);

const read = (path) => readFileSync(join(ROOT, path), "utf8");
const bytes = (path) => readFileSync(join(ROOT, path));

// True for a file that holds UTF-8 text, which the name checks can read.
const UTF8 = new TextDecoder("utf-8", { fatal: true });
function isText(path) {
  const data = bytes(path);
  if (data.includes(0)) return false;
  try {
    UTF8.decode(data);
    return true;
  } catch {
    return false;
  }
}

// Folds compatibility characters and drops format characters and the ones
// Unicode classes as default-ignorable, so a zero-width space, a soft hyphen
// or a joiner can't split a name, then blanks the allowed phrases.
function normalize(text) {
  let folded = text
    .normalize("NFKC")
    .replace(/[\p{Default_Ignorable_Code_Point}\p{Cf}]/gu, "");
  for (const phrase of ALLOWED_PHRASES) {
    folded = folded.split(phrase).join(" ");
  }
  return folded;
}

const showsRetiredName = (text) => RETIRED.test(normalize(text));

function excerpt(text) {
  const folded = normalize(text);
  const at = folded.search(RETIRED);
  return folded.slice(Math.max(0, at - 40), at + 40);
}

// The text a browser shows for markup: tags dropped and entities decoded, so a
// name split across tags or joined by &nbsp; still matches.
function markupText(markup) {
  const char = (code) => (code <= 0x10ffff ? String.fromCodePoint(code) : "");
  return markup
    .replace(/<[^>]*>/g, "")
    .replace(/&nbsp;/gi, "\u00a0")
    .replace(/&shy;/gi, "\u00ad")
    .replace(/&#(\d+);/g, (_, code) => char(Number(code)))
    .replace(/&#x([0-9a-f]+);/gi, (_, code) => char(parseInt(code, 16)))
    .replace(/&amp;/gi, "&");
}

// True when markup shows a retired name: in its text, or in an attribute value
// such as a meta tag's content. A browser's parser decodes every character
// reference, with or without its semicolon, so the parsed page's text and
// attribute values are checked as well as markupText's reading.
function markupShowsRetiredName(markup) {
  if (showsRetiredName(markupText(markup))) return true;
  const page = new DOMParser().parseFromString(markup, "text/html");
  if (showsRetiredName(page.documentElement.textContent)) return true;
  return [...page.querySelectorAll("*")].some((element) =>
    [...element.attributes].some(({ value }) => showsRetiredName(value)),
  );
}

const linksRetiredPage = (url) =>
  PAGES_SHOWING_RETIRED_NAMES.some((pattern) => pattern.test(url));

// Resolves a link the way a browser on the given page would.
function resolve(target, base) {
  try {
    return new URL(target, base).href;
  } catch {
    return target;
  }
}

// The routes App.jsx declares, each with the view it renders. A route written
// any other way leaves the two counts in the route test unequal.
const APP = "src/App.jsx";
function appRoutes() {
  const app = read(APP);
  const modules = new Map(
    [...app.matchAll(/^import (\w+) from "(\.\/views\/[\w-]+)";$/gm)].map(
      ([, name, module]) => [name, `${module}.jsx`],
    ),
  );
  return [
    ...app.matchAll(
      /<Route\s+path="([^"]*)"\s+element=\{<(\w+)\s*\/>\}\s*\/>/g,
    ),
  ].map(([, path, name]) => ({
    path,
    View: VIEW_MODULES[modules.get(name)]?.default,
  }));
}
const ROUTES = appRoutes();

// The pages and page payloads next build exported, or null before a build.
// CI builds before it tests. Locally, an old out/ holds what an earlier build
// wrote, so rebuild (bun run build) to check current code.
const OUT = "out";
const BUILT_PAGES = existsSync(join(ROOT, OUT))
  ? pathsUnder(OUT).filter(
      (path) =>
        /\.(?:html|txt)$/.test(path) && !path.startsWith(`${OUT}/_next/`),
    )
  : null;

// Each route in each country at each of the study's addresses, written as a
// visitor reaches it: with no query for the country the address implies, and
// with ?country= for the other.
const PAGES = STUDY_URLS.flatMap((study) => {
  const studyPath = new URL(study).pathname;
  const ownCountry = countryFromSearchParams(new URLSearchParams(), studyPath);
  return ROUTES.flatMap(({ path, View }) =>
    Object.keys(COUNTRIES).map((country) => {
      const entry =
        country === ownCountry ? path : `${path}?country=${country}`;
      const label = study === STUDY_URL ? entry : `${studyPath}${entry}`;
      return { label, entry, View, study };
    }),
  );
});

// The one module that recognizes the frozen release-id prefix, and the one
// token in it that may spell the old name.
const RELEASE_ID_PARSER = "src/utils/modelMetadata.js";
const RELEASE_ID_PREFIX = "(?:microcosm|populace)-us-";

// The study's address on policyengine.org in either country, with or without
// www, and the path, query and hash after it.
const STUDY_LINK =
  /^https?:\/\/(?:www\.)?policyengine\.org\/(?:us|uk)\/ai-inequality(\/[^?#]*)?(\?[^#]*)?(#.*)?$/i;

// True for a link into the study that opens neither a page the test renders
// nor a file public/ serves: a path App.jsx doesn't declare, or a page's query
// other than a known country, which could open a state the sweep never
// reached. Hashes pass, since site code never reads one (the behavior test
// checks), and so does a query on a served file, which serves the same file.
function opensUnrenderedPage(url) {
  const match = STUDY_LINK.exec(url);
  if (!match) return false;
  const path = (match[1] ?? "").replace(/\/+$/, "") || "/";
  const query = new URLSearchParams(match[2] ?? "");
  const keys = [...query.keys()];
  const knownQuery =
    keys.length === 0 ||
    (keys.length === 1 &&
      keys[0] === "country" &&
      Object.hasOwn(COUNTRIES, query.get("country")));
  if (knownQuery && ROUTES.some((route) => route.path === path)) return false;
  // Vercel serves a folder's index.html at the folder's path, as it does the
  // paper's manuscript at /paper/web.
  return ![`public${path}`, `public${path}.html`, `public${path}/index.html`].some(
    (file) => publicFiles.includes(file),
  );
}

// True for a request for a file public/ serves at either of the study's
// addresses. The UK address serves each file the US one does.
function servesFile(url) {
  const prefix = STUDY_URLS.map((study) => `${study}/`).find((start) =>
    url.startsWith(start),
  );
  if (!prefix) return false;
  const path = url.slice(prefix.length).replace(/[?#].*$/, "");
  return publicFiles.includes(`public/${decodeURIComponent(path)}`);
}

// Media can show text too, but this test can't read pixels, so check new images
// by eye. Documents, archives and any other file that isn't UTF-8 text hold
// text the name checks can't read, so each needs a reviewed entry.
const MEDIA =
  /\.(?:png|jpe?g|gif|webp|avif|bmp|ico|woff2?|ttf|otf|eot|mp3|mp4|webm|mov|wav)$/i;
const DOCUMENTS =
  /\.(?:pdf|rtf|epub|(?:doc|dot|xls|xlt|ppt|pot|pps)[xm]?|od[tpsg]|key|numbers|pages|zip|gz|tgz|tar|7z|rar|bz2|xz|zst|br|lz4?)$/i;
// The first bytes of a PDF, a zip (which every Office Open XML, OpenDocument
// and EPUB file is), an older Office file and the common compressed formats,
// so a document renamed as an image still counts as a document.
const DOCUMENT_SIGNATURES = [
  "%PDF",
  "PK\x03\x04",
  "\xd0\xcf\x11\xe0",
  "\x1f\x8b",
  "7z\xbc\xaf\x27\x1c",
  "Rar!",
  "BZh",
  "\xfd7zXZ",
  "\x28\xb5\x2f\xfd",
].map((signature) => Buffer.from(signature, "latin1"));
const startsLikeDocument = (path) => {
  const data = bytes(path);
  return DOCUMENT_SIGNATURES.some((signature) =>
    data.subarray(0, signature.length).equals(signature),
  );
};
// True for a file the name checks can't read: a document by name, media
// whose bytes start like a document, or anything else that isn't UTF-8 text.
const isUnreadable = (path) =>
  DOCUMENTS.test(path) ||
  (MEDIA.test(path) ? startsLikeDocument(path) : !isText(path));
// Documents in public/, src/ or app/ that someone has read in full and found
// clean.
const CHECKED_DOCUMENTS = ["public/paper/web/index.pdf"];
const MARKUP = /\.(?:html?|svg|xml)$/i;

// Tests and the test setup, which Vitest loads and the site never ships.
const isTest = (path) =>
  /\.test\.[cm]?[jt]sx?$|(?:^|\/)setupTests\.[cm]?[jt]sx?$/.test(path);
const isCode = (path) => /\.[cm]?[jt]sx?$/.test(path);
const isData = (path) => path.startsWith("src/data/") && !isCode(path);

const publicFiles = pathsUnder("public");
const publicText = publicFiles.filter(
  (path) => !MEDIA.test(path) && !isUnreadable(path),
);

// Everything src/ and app/ hold apart from tests. Data may keep published ids,
// so the name checks skip it; its keys get the read check below.
const siteFiles = [...pathsUnder("src"), ...pathsUnder("app")].filter(
  (path) => !isTest(path),
);
// The site's code, styles, copy and text assets, and the Next.js and Vercel
// settings, which can put strings in the bundle too.
const siteText = [
  ...siteFiles.filter(
    (path) => !isData(path) && !MEDIA.test(path) && !isUnreadable(path),
  ),
  ...readdirSync(ROOT).filter((name) =>
    /^(?:next\.config\.[cm]?[jt]s|vercel\.json)$/.test(name),
  ),
];
const siteCode = siteText.filter(isCode);
// Files that reach visitors under their own names.
const servedFiles = [
  ...publicFiles,
  ...siteFiles.filter((path) => !isData(path)),
];

const sourceText = (path) =>
  path === RELEASE_ID_PARSER
    ? read(path).replace(RELEASE_ID_PREFIX, "")
    : read(path);

const ABSOLUTE_URL = /https?:\/\/[^\s"'`<>()\\]+/g;
// A quoted or bracketed path from policyengine.org's root under a country,
// such as "/us/python", opens that page from wherever it sits.
const SITE_PATH = /["'`(=]\s*(\/(?:us|uk)\/[^\s"'`<>()\\]*)/g;
const PROTOCOL_RELATIVE = /["'`(=]\s*(\/\/[^\s"'`<>()\\]+)/g;
// Link and embed targets in markup that public/ serves, resolved against the
// address it serves the file at.
const MARKUP_LINK = /\b(?:href|src|action|data)\s*=\s*["']([^"']+)["']/gi;

function linksIn(path) {
  const text = read(path);
  const served = path.startsWith("public/");
  const base = served
    ? `${STUDY_URL}/${path.slice("public/".length)}`
    : `${STUDY_URL}/`;
  // Quarto embeds entire SVGs and scripts in data URLs. They are already
  // absolute, so avoid parsing their payloads through jsdom's URL constructor.
  const targets = (pattern) =>
    [...text.matchAll(pattern)].map(([, target]) =>
      /^data:/i.test(target) ? target : resolve(target, base),
    );
  return [
    ...(text.match(ABSOLUTE_URL) ?? []),
    ...targets(SITE_PATH),
    ...targets(PROTOCOL_RELATIVE),
    ...(served && MARKUP.test(path) ? targets(MARKUP_LINK) : []),
  ].map((url) => url.replace(/[.,;:!?]+$/, ""));
}

// Every way site code can ask the network for something. The fetch check
// counts these words in each module's code, comments aside, and requires as
// many calls of the one form the site uses, which servedFetches finds. It
// reads only site modules, each parsed as module code, so it can't see:
// - a request through an API this list leaves out, such as an image, a
//   worker, a service worker, caches.add, import() of a URL, or a
//   stylesheet's url() or @import;
// - code a module loads from outside the modules the check reads, such as a
//   file outside src/ and app/, a test-named file, a data: URI, the files
//   require.context finds, or a file an import's loader attributes turn into
//   code;
// - code that Next bundles from the repo's root, such as
//   instrumentation-client.js or pages/;
// - code in a file that the bundler reads as a script, where <!-- starts a
//   comment that a module parse doesn't see;
// - a global that code rewrites through a computed key, as in
//   globalThis["fe" + "tch"], or a built-in prototype that code patches;
// - a resolution that package.json's browser, imports or exports fields, or
//   next.config's or jsconfig's settings, change.
// main's check couldn't see those either.
const REQUESTS =
  /\b(?:fetch|XMLHttpRequest|EventSource|WebSocket|sendBeacon|axios)\b/g;
// The module that declares withBasePath, the helper each served fetch calls.
const BASE_PATH_MODULE = "src/utils/basePath.js";

// Each call in a module's syntax tree of the one form the site uses to fetch a
// file that public/ serves: fetch(withBasePath(FILE)), where FILE is a string
// or a name, with any name appended, as in fetch(withBasePath(FILE) + QUERY).
// Both callees must be plain names, so a call such as api.fetch(...) isn't
// one, and the call may pass nothing else.
function servedFetches(tree) {
  const calls = [];
  const named = (node, name) =>
    node?.type === "Identifier" && node.name === name;
  walk(tree, (node) => {
    if (node.type !== "CallExpression" || !named(node.callee, "fetch")) return;
    if (node.arguments.length !== 1) return;
    let [argument] = node.arguments;
    let suffix = null;
    if (
      argument.type === "BinaryExpression" &&
      argument.operator === "+" &&
      argument.right.type === "Identifier"
    ) {
      suffix = argument.right.name;
      argument = argument.left;
    }
    if (
      argument.type !== "CallExpression" ||
      !named(argument.callee, "withBasePath") ||
      argument.arguments.length !== 1
    ) {
      return;
    }
    const [file] = argument.arguments;
    if (file.type === "Literal" && typeof file.value === "string") {
      calls.push({ literal: file.value, name: null, suffix });
    } else if (file.type === "Identifier") {
      calls.push({ literal: null, name: file.name, suffix });
    }
  });
  return calls;
}

// The names a binding pattern binds, such as a, c and d in `{ a, b: [c], ...d }`.
// A member expression, as in `window.a = x`, binds none.
function patternNames(pattern) {
  switch (pattern?.type) {
    case "Identifier":
      return [pattern.name];
    case "ObjectPattern":
      return pattern.properties.flatMap((property) =>
        patternNames(
          property.type === "RestElement" ? property.argument : property.value,
        ),
      );
    case "ArrayPattern":
      return pattern.elements.flatMap(patternNames);
    case "AssignmentPattern":
      return patternNames(pattern.left);
    case "RestElement":
      return patternNames(pattern.argument);
    default:
      return [];
  }
}

// True for a source that webpack reads as a relative path: ".", ".." or one
// starting with "./" or "../". It reads ".cfg/x" as a package.
const isRelative = (source) => /^\.\.?(?:\/|$)/.test(source);

// The site module that a relative import names, or null for any other import.
// Bundlers try the bare path, file endings in different orders, a
// directory's package.json and its index files, so the import gives a module
// only when exactly one of those exists, as a site module or as a file or
// link on disk, and it is a site module. An import that ends in a slash,
// which webpack reads only as a directory, or that holds a query, a hash or a
// backslash gives null too.
function importedPath(from, source, modules) {
  if (!isRelative(source) || /\/$|[?#\\]/.test(source)) return null;
  const base = posix.join(posix.dirname(from), source);
  const endings = [
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".json",
    ".wasm",
  ];
  const onDisk = (path) => {
    try {
      const file = lstatSync(join(ROOT, path));
      return file.isFile() || file.isSymbolicLink();
    } catch {
      return false;
    }
  };
  const found = [
    "",
    ...endings,
    "/package.json",
    "/index",
    ...endings.map((ending) => `/index${ending}`),
  ]
    .map((ending) => base + ending)
    .filter((path) => modules.has(path) || onDisk(path));
  return found.length === 1 && modules.has(found[0]) ? found[0] : null;
}

// Every way site code binds or writes a name, read from each module's syntax
// tree: each declaration (by const, let, var or a function declaration), with
// its module, its kind and whether it sits at the module's top level; each
// module that imports the name as itself, with the module it imports from;
// each module that exports its own binding as the name; and whether anything
// else binds or writes it: a pattern, a parameter, a function or class
// expression's name, a class, a catch clause, an assignment, an update, a
// for-in or for-of loop, a renamed, default or namespace import, an import
// with attributes, which Turbopack can run through a loader, a re-export, or
// an export of another binding under the name. Null when espree can't parse a
// module, whose bindings would go unread.
function bindingsOf(name, modules) {
  const found = {
    declarations: [],
    importers: [],
    exporters: [],
    other: false,
  };
  const binds = (...patterns) => patterns.flatMap(patternNames).includes(name);
  const topLevel = (parent) =>
    parent?.type === "Program" || parent?.type === "ExportNamedDeclaration";
  for (const [path, { tree }] of modules) {
    if (!tree) return null;
    const declare = (kind, init, parent) => {
      found.declarations.push({ path, kind, init, topLevel: topLevel(parent) });
      if (parent?.type === "ExportNamedDeclaration") found.exporters.push(path);
    };
    walk(tree, (node, parent) => {
      switch (node.type) {
        case "VariableDeclaration":
          for (const { id, init } of node.declarations) {
            if (id.type === "Identifier" && id.name === name) {
              declare(node.kind, init, parent);
            } else if (binds(id)) found.other = true;
          }
          break;
        case "FunctionDeclaration":
          if (node.id?.name === name) declare("function", node, parent);
          if (binds(...node.params)) found.other = true;
          break;
        case "FunctionExpression":
        case "ArrowFunctionExpression":
          if (binds(node.id, ...node.params)) found.other = true;
          break;
        case "ClassDeclaration":
        case "ClassExpression":
        case "CatchClause":
          if (binds(node.id ?? node.param)) found.other = true;
          break;
        case "AssignmentExpression":
        case "ForInStatement":
        case "ForOfStatement":
          if (binds(node.left)) found.other = true;
          break;
        case "UpdateExpression":
          if (binds(node.argument)) found.other = true;
          break;
        case "ImportDeclaration":
          for (const specifier of node.specifiers) {
            if (specifier.local.name !== name) continue;
            const imported =
              specifier.imported?.name ?? specifier.imported?.value;
            if (
              specifier.type === "ImportSpecifier" &&
              imported === name &&
              !node.attributes?.length
            ) {
              found.importers.push({
                path,
                from: importedPath(path, node.source.value, modules),
              });
            } else found.other = true;
          }
          break;
        case "ExportNamedDeclaration":
        case "ExportAllDeclaration":
          for (const specifier of node.specifiers ?? [node]) {
            const as = specifier.exported?.name ?? specifier.exported?.value;
            if (as !== name) continue;
            if (node.source || specifier.local?.name !== name) {
              found.other = true;
            } else found.exporters.push(path);
          }
          break;
      }
    });
  }
  return found;
}

// The one declaration that site code gives a name, at a module's top level
// and of a kind in `kinds`, with whether its module exports it as itself and
// each module that imports it. Null when site code declares the name anywhere
// else, binds or writes it any other way, or imports it from another module.
function soleBinding(name, modules, kinds) {
  const found = bindingsOf(name, modules);
  if (!found || found.other || found.declarations.length !== 1) return null;
  const [declaration] = found.declarations;
  if (!declaration.topLevel || !kinds.includes(declaration.kind)) return null;
  if (found.importers.some(({ from }) => from !== declaration.path)) {
    return null;
  }
  return {
    ...declaration,
    exported: found.exporters.includes(declaration.path),
    importers: found.importers,
  };
}

// True when module `path` reads that binding: it declares it, or it imports
// it by name, once, from the module that declares and exports it.
function reaches(binding, path) {
  const imports = binding.importers.filter((entry) => entry.path === path);
  return binding.path === path
    ? imports.length === 0
    : binding.exported && imports.length === 1;
}

// True when a served fetch in module `path` calls what the site means by both
// names: fetch is the browser's own, since site code never binds or writes
// the name, and withBasePath is the function BASE_PATH_MODULE declares.
function callsSiteHelpers(path, modules) {
  const fetches = bindingsOf("fetch", modules);
  const helper = soleBinding("withBasePath", modules, ["function"]);
  return (
    fetches !== null &&
    !fetches.other &&
    fetches.declarations.length === 0 &&
    fetches.importers.length === 0 &&
    helper?.path === BASE_PATH_MODULE &&
    reaches(helper, path)
  );
}

// The value a name holds where module `path` reads it, as the text of the
// string or template literal that its one top-level `const` sets: in that
// module, or exported as itself and imported by name there. A template gives
// its text up to its first interpolation, and `whole` says whether it has
// none. Null when the binding is ambiguous, when `path` neither declares nor
// imports the name, or when the value is anything else.
function constantText(name, path, modules) {
  const binding = soleBinding(name, modules, ["const"]);
  if (!binding || !reaches(binding, path)) return null;
  const { init } = binding;
  if (init?.type === "Literal" && typeof init.value === "string") {
    return { text: init.value, whole: true };
  }
  if (init?.type === "TemplateLiteral") {
    return {
      text: init.quasis[0].value.cooked,
      whole: init.expressions.length === 0,
    };
  }
  return null;
}

// The file a served fetch in module `path` asks for: one named in the call, or
// the whole text of a constant that the module declares or imports. A fetch
// may append only a query, from a constant whose text starts with "?", so an
// interpolation after it stays in the query. Any other suffix could change the
// path the fetch asks for, so that fetch gets null, as does a fetch whose
// callees, constant binding or value the check can't pin down.
function fetchedFile({ literal, name, suffix }, path, modules) {
  if (!callsSiteHelpers(path, modules)) return null;
  if (suffix) {
    const query = constantText(suffix, path, modules);
    if (!query?.text.startsWith("?")) return null;
  }
  if (literal !== null) return literal;
  const file = constantText(name, path, modules);
  return file?.whole ? file.text : null;
}

// How many request words a module's syntax tree holds, read from each name,
// string, template, regular expression and JSX text as espree decodes it. An
// escape such as f\u0065tch hides a word from the count of the code's text
// but not from this one. A name that the tree holds twice, as an import or
// export without "as" or a shorthand property does, counts once.
function decodedRequests(tree) {
  const words = new Map();
  walk(tree, (node) => {
    let text = null;
    if (/^(?:Identifier|PrivateIdentifier|JSXIdentifier)$/.test(node.type)) {
      text = node.name;
    } else if (node.type === "Literal") {
      text = typeof node.value === "string" ? node.value : node.regex?.pattern;
    } else if (node.type === "TemplateElement") {
      text = node.value.cooked ?? node.value.raw;
    } else if (node.type === "JSXText") text = node.value;
    if (text) words.set(node.start, (text.match(REQUESTS) ?? []).length);
  });
  return [...words.values()].reduce((sum, count) => sum + count, 0);
}

// What keeps the fetch check from vouching for each module in `sources`, a
// map from each site module's path to its code: a module espree can't parse;
// a request word that an escape hides from the count of the code's text,
// where a served call could otherwise stand in for it; or a request that
// isn't a served fetch of a file in `served`, public/'s files by default. A
// file counts only when the URL parser keeps its path as written, since it
// reads a backslash as a slash and resolves "." and "..".
function fetchProblems(sources, served = publicFiles) {
  const modules = new Map(
    [...sources].map(([path, code]) => [path, { tree: parseModule(code) }]),
  );
  return [...sources].flatMap(([path, code]) => {
    const { tree } = modules.get(path);
    if (!tree) {
      return [`${path}: espree can't parse it, so its requests go unread`];
    }
    const problems = [];
    const requests = (withoutComments(code).match(REQUESTS) ?? []).length;
    const decoded = decodedRequests(tree);
    if (decoded !== requests) {
      problems.push(
        `${path}: request words: ${requests} in its text, ${decoded} as espree decodes them`,
      );
    }
    const calls = servedFetches(tree).filter((call) => {
      const file = fetchedFile(call, path, modules);
      return (
        file !== null &&
        new URL(file, "https://site.invalid").pathname === file &&
        served.includes(`public${file}`)
      );
    }).length;
    if (requests !== calls) {
      problems.push(
        `${path}: ${requests} requests, ${calls} for files public/ serves`,
      );
    }
    return problems;
  });
}

// Code with its comments blanked out, so the fetch check reads none. espree,
// the parser ESLint runs on this code, finds them, so a URL inside a string
// stays whole. espree reads no TypeScript, so a file it can't parse keeps its
// comments, and a request word in one of them still counts.
function withoutComments(source) {
  let comments;
  try {
    ({ comments } = parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      ecmaFeatures: { jsx: true },
      comment: true,
      range: true,
    }));
  } catch {
    return source;
  }
  return comments.reduce(
    (code, { range: [start, end] }) =>
      code.slice(0, start) + " ".repeat(end - start) + code.slice(end),
    source,
  );
}

// Ways code can change a page after the step that set it off. The sweep
// records each state as soon as a step ends, so it would miss what these show.
const DEFERS = new Set([
  "setTimeout",
  "setInterval",
  "requestAnimationFrame",
  "requestIdleCallback",
  "queueMicrotask",
  "Promise",
  "lazy",
  "Suspense",
  "startTransition",
  "useTransition",
  "useDeferredValue",
  "useSyncExternalStore",
]);
const PROMISE_STEPS = new Set(["then", "catch", "finally"]);

// What a visitor's browser does that the sweep never does: resize, scroll,
// watch the page, change the address's hash, or press inside a clicked
// element's children.
const UNSWEPT_INPUTS = new Set([
  "addEventListener",
  "matchMedia",
  "innerWidth",
  "innerHeight",
  "outerWidth",
  "outerHeight",
  "IntersectionObserver",
  "ResizeObserver",
  "MutationObserver",
  "hash",
  "onhashchange",
  "onpopstate",
  "onresize",
  "onscroll",
  "srcElement",
  "composedPath",
  "relatedTarget",
  "elementFromPoint",
  "elementsFromPoint",
]);

// Routing that could serve a page App.jsx doesn't declare.
const ROUTING = new Set([
  "Routes",
  "Route",
  "Outlet",
  "useRoutes",
  "useOutlet",
  "matchRoutes",
  "createBrowserRouter",
  "createHashRouter",
  "createMemoryRouter",
  "createStaticRouter",
  "createRoutesFromElements",
  "createRoutesFromChildren",
  "RouterProvider",
]);

// Code built from a string at run time, which no scan here can read. A direct
// eval can also reassign a module's own bindings without naming them.
const CODE_FROM_STRINGS = new Set(["eval", "Function"]);

// The deferred load site code may make: Next.js loads the router app after
// the page, and the sweep renders App's views directly.
const ALLOWED_IMPORTS = [{ path: "src/ClientAppRouter.jsx", source: "./App" }];

// The findings a running module may have, each listed in full. The kit's
// Tooltip (src/charts/Tooltip.jsx) holds Recharts' tooltip shut after its
// chart changes width, and lets it show again two frames after unchanged-
// coordinate on-plot pointer input or after Recharts gives it a new in-plot
// place. It passes Recharts `active={false}` while it holds the tooltip shut,
// then `isAnimationActive={false}` until the tooltip next moves, which
// changes only whether Recharts slides the box, and the chart's own `active`
// and `isAnimationActive` otherwise. So what shows then is what Recharts
// shows a reader on that input without it, and Recharts shows its tooltips
// only on pointer and keyboard input the sweep never gives. A module's
// findings must match its entry exactly, line numbers aside, so a new way to
// defer, a new listener, or a stale allowance entry still fails.
const ALLOWED_UNSWEPT = {
  "src/charts/Tooltip.jsx": [
    "defers rendering (requestAnimationFrame)",
    "defers rendering (requestAnimationFrame)",
    "reacts to input the sweep never gives (addEventListener)",
  ],
};

// The async functions site code may export: Next.js runs generateMetadata
// only at export time, to write a page's head tags (its tab title and link
// previews), so it renders nothing into the page body. The sweep never sees
// head tags, so "keeps retired names out of every route's head tags" below
// runs this export for every route the page exports, "keeps retired names
// out of every page the export writes" reads what the build wrote, and
// src/utils/routeMetadata.test.js checks every tag in Node. Each entry gives
// a file's whole text and the export to exempt. The exemption covers that
// function and its await only while the file's text, line endings aside, is
// exactly the listed text, so the file holds nothing but the listed code.
// Comments count too: a JSX pragma comment changes what the compiler
// imports. Any edit to the file stays flagged until someone reads it and
// updates the entry.
const EXPORT_TIME_ASYNC = [
  {
    path: "app/[[...slug]]/page.jsx",
    name: "generateMetadata",
    file: `import ClientAppRouter from "../../src/ClientAppRouter";
import { routeMetadata } from "../../src/utils/routeMetadata";

const routes = [
  "",
  "research",
  "paper",
  "policy-analysis",
  "income-shift",
  "references",
  "budget-lab",
];

// policyengine.org serves /uk/ai-inequality/<route> from these pages with
// ?country=uk. For a route whose tags name US figures, vercel.json sends that
// request to a copy under uk/ (a route, which runs before the filesystem),
// and that copy keeps the layout's tags.
const ukCopies = ["policy-analysis"];

export function generateStaticParams() {
  return [
    ...routes.map((route) => ({ slug: route ? [route] : [] })),
    ...ukCopies.map((route) => ({ slug: ["uk", route] })),
  ];
}

// Link-preview tags, built at export time. Reading searchParams here would
// stop the static export, so the tags can't follow ?country=.
export async function generateMetadata({ params }) {
  const { slug } = await params;
  return routeMetadata(slug?.join("/") ?? "");
}

export default function Page() {
  return <ClientAppRouter />;
}
`,
  },
];

// Text with its line endings made "\n", as git may check a file out with
// "\r\n".
const lf = (text) => text.replace(/\r\n?/g, "\n");

// The async nodes a file may hold under EXPORT_TIME_ASYNC: a listed export's
// function and the awaits inside it, by identity.
function exportTimeAsyncNodes(path, source, ast) {
  const exempt = new Set();
  for (const entry of EXPORT_TIME_ASYNC.filter((e) => e.path === path)) {
    if (lf(source) !== entry.file) continue;
    for (const statement of ast.body) {
      const fn =
        statement.type === "ExportNamedDeclaration"
          ? statement.declaration
          : null;
      if (fn?.type !== "FunctionDeclaration" || fn.id.name !== entry.name) {
        continue;
      }
      exempt.add(fn);
      walk(fn.body, (node) => {
        if (node.type === "AwaitExpression") exempt.add(node);
      });
    }
  }
  return exempt;
}

// True when a value is plain data: arrays and objects with the usual
// prototypes, whose properties are all their own, enumerable values. Next.js
// reads a metadata object's inherited keys too, which JSON.stringify and
// toStrictEqual skip, so the head-tag tests check this first.
function isPlainData(value) {
  if (typeof value === "function" || typeof value === "symbol") return false;
  if (value === null || typeof value !== "object") return true;
  const array = Array.isArray(value);
  if (
    Object.getPrototypeOf(value) !==
    (array ? Array.prototype : Object.prototype)
  ) {
    return false;
  }
  // A key that a library adds to a standard prototype, enumerable, reaches
  // Next.js's for...in as well.
  for (const key in value) {
    if (!Object.hasOwn(value, key)) return false;
  }
  return Reflect.ownKeys(value).every((key) => {
    if (array && key === "length") return true;
    const property = Object.getOwnPropertyDescriptor(value, key);
    return (
      typeof key === "string" &&
      property.enumerable &&
      "value" in property &&
      isPlainData(property.value)
    );
  });
}

// Parses a module with JSX, or returns null when espree can't.
function parseModule(source) {
  try {
    return parse(source, {
      ecmaVersion: "latest",
      sourceType: "module",
      ecmaFeatures: { jsx: true },
      loc: true,
    });
  } catch {
    return null;
  }
}

function walk(node, visit, parent = null) {
  visit(node, parent);
  for (const [key, value] of Object.entries(node)) {
    if (key === "loc" || key === "range") continue;
    for (const child of Array.isArray(value) ? value : [value]) {
      if (child && typeof child.type === "string") walk(child, visit, node);
    }
  }
}

const attributeName = (attribute) =>
  attribute.type === "JSXAttribute" ? attribute.name.name : null;

// True for a handler that only stops a click from reaching the element
// around it, such as a link inside a card that opens on a click. A visitor's
// click on the link then opens the link and nothing else.
function onlyStopsPropagation(attribute) {
  const handler = attribute.value?.expression;
  if (
    handler?.type !== "ArrowFunctionExpression" ||
    handler.params.length !== 1 ||
    handler.params[0].type !== "Identifier"
  ) {
    return false;
  }
  const { body } = handler;
  const call =
    body.type === "BlockStatement"
      ? body.body.length === 1 && body.body[0].type === "ExpressionStatement"
        ? body.body[0].expression
        : null
      : body;
  return (
    call?.type === "CallExpression" &&
    call.arguments.length === 0 &&
    call.callee.type === "MemberExpression" &&
    !call.callee.computed &&
    call.callee.object.type === "Identifier" &&
    call.callee.object.name === handler.params[0].name &&
    call.callee.property.name === "stopPropagation"
  );
}

// The ways a module could show a visitor something the sweep never reaches:
// it defers rendering, reacts to input the sweep never gives, handles an
// event the sweep never fires, reads more of a clicked element than the
// sweep sets, or routes outside App.jsx. Each finding names its line.
function unsweptBehavior(path, source) {
  const ast = parseModule(source);
  if (!ast) return [`${path}: espree can't parse it`];
  const found = [];
  const note = (node, what) =>
    found.push(`${path}:${node.loc.start.line}: ${what}`);
  const exportTime = exportTimeAsyncNodes(path, source, ast);
  const isKey = (node, parent) =>
    (parent?.type === "Property" &&
      parent.key === node &&
      !parent.computed &&
      !parent.shorthand) ||
    ((parent?.type === "MethodDefinition" ||
      parent?.type === "PropertyDefinition") &&
      parent.key === node &&
      !parent.computed);
  walk(ast, (node, parent) => {
    const named = node.type === "Identifier" || node.type === "JSXIdentifier";
    if (named && parent?.type !== "JSXAttribute" && !isKey(node, parent)) {
      if (DEFERS.has(node.name)) note(node, `defers rendering (${node.name})`);
      if (UNSWEPT_INPUTS.has(node.name)) {
        note(node, `reacts to input the sweep never gives (${node.name})`);
      }
      if (ROUTING.has(node.name) && path !== APP) {
        note(node, `routes outside App.jsx (${node.name})`);
      }
      if (CODE_FROM_STRINGS.has(node.name)) {
        note(node, `runs code from a string (${node.name})`);
      }
    }
    if (
      (node.type === "AwaitExpression" || node.async === true) &&
      !exportTime.has(node)
    ) {
      note(node, "defers rendering (async)");
    }
    if (
      node.type === "ImportExpression" &&
      !ALLOWED_IMPORTS.some(
        (allowed) =>
          allowed.path === path && allowed.source === node.source.value,
      )
    ) {
      note(node, "defers rendering (import())");
    }
    // A promise chain may only follow fetch, which never settles in the
    // sweep and whose file the public checks read.
    if (
      node.type === "CallExpression" &&
      node.callee.type === "MemberExpression" &&
      !node.callee.computed &&
      PROMISE_STEPS.has(node.callee.property.name)
    ) {
      let root = node;
      while (
        root.type === "CallExpression" &&
        root.callee.type === "MemberExpression" &&
        !root.callee.computed &&
        PROMISE_STEPS.has(root.callee.property.name)
      ) {
        root = root.callee.object;
      }
      const fromFetch =
        root.type === "CallExpression" &&
        root.callee.type === "Identifier" &&
        root.callee.name === "fetch";
      if (!fromFetch) note(node, "defers rendering (a promise)");
    }
    // Code that sends the browser to another address opens a page the link
    // checks never see.
    if (
      node.type === "MemberExpression" &&
      !node.computed &&
      ["href", "assign", "replace", "reload"].includes(node.property.name) &&
      ((node.object.type === "Identifier" && node.object.name === "location") ||
        (node.object.type === "MemberExpression" &&
          !node.object.computed &&
          node.object.property.name === "location"))
    ) {
      note(node, `navigates without a link (location.${node.property.name})`);
    }
    // The sweep sets value and checked on the element it works, and nothing
    // else about the event's target.
    if (
      node.type === "MemberExpression" &&
      !node.computed &&
      node.property.name === "target" &&
      !(
        parent?.type === "MemberExpression" &&
        parent.object === node &&
        !parent.computed &&
        ["value", "checked"].includes(parent.property.name)
      )
    ) {
      note(node, "reads more of an event's target than the sweep sets");
    }
    if (node.type === "JSXOpeningElement") {
      const names = node.attributes.map(attributeName).filter(Boolean);
      const handled = node.attributes.filter((attribute) =>
        /^on[A-Z]/.test(attributeName(attribute) ?? ""),
      );
      for (const attribute of handled) {
        const event = attribute.name.name.replace(/Capture$/, "");
        const call = attribute.value?.expression;
        // A roving radio group's arrow keys choose among the same options
        // its clicks choose (src/utils/useRovingRadioGroup.jsx).
        const rovingKeys =
          event === "onKeyDown" &&
          call?.type === "CallExpression" &&
          call.callee.type === "MemberExpression" &&
          call.callee.property.name === "keyDownHandler";
        if (!SWEPT_EVENTS.has(event) && !rovingKeys) {
          note(attribute, `handles an event the sweep never fires (${event})`);
        }
      }
      if (
        handled.some((attribute) => !onlyStopsPropagation(attribute)) &&
        (names.includes("href") || names.includes("to"))
      ) {
        note(node, "a link handles an event, and the sweep never works links");
      }
    }
  });
  return found;
}

// The site modules a module imports, directly or by re-exporting them.
function importsOf(path) {
  const ast = parseModule(read(path));
  if (!ast) return [];
  const sources = [];
  walk(ast, (node) => {
    if (
      [
        "ImportDeclaration",
        "ExportNamedDeclaration",
        "ExportAllDeclaration",
        "ImportExpression",
      ].includes(node.type) &&
      typeof node.source?.value === "string" &&
      node.source.value.startsWith(".")
    ) {
      sources.push(join(dirname(path), node.source.value));
    }
  });
  return sources.flatMap((base) => {
    const found = [
      base,
      ...[".js", ".jsx", ".mjs", ".cjs"].map((extension) => base + extension),
      ...["index.js", "index.jsx"].map((index) => join(base, index)),
    ].find((candidate) => siteFiles.includes(candidate));
    return found ? [found] : [];
  });
}

// Every file under app/, with each module its code may load. Next.js gives a
// file there a page or a slot of its own by its name alone, as it does for
// not-found, error, loading and template files and for metadata routes, and
// the sweep renders nothing under app/. So a new file or a new import fails
// until someone reads what it shows visitors and lists it here.
const APP_FILES = {
  // routeMetadata builds the page's head tags, which the head-tag test below
  // checks.
  "app/[[...slug]]/page.jsx": [
    "../../src/ClientAppRouter",
    "../../src/utils/routeMetadata",
  ],
  "app/globals.css": [],
  "app/layout.jsx": [
    "@policyengine/ui-kit/layout",
    "@policyengine/ui-kit/styles.css",
    "./globals.css",
    "next/script",
  ],
};

// Every module a file loads, as its code names it: imports, re-exports,
// import() and require(). Null when espree can't parse the file.
function loadsOf(path) {
  const ast = parseModule(read(path));
  if (!ast) return null;
  const loads = [];
  walk(ast, (node) => {
    const loadsModule =
      [
        "ImportDeclaration",
        "ExportNamedDeclaration",
        "ExportAllDeclaration",
        "ImportExpression",
      ].includes(node.type) && node.source;
    const requires =
      node.type === "CallExpression" &&
      node.callee.type === "Identifier" &&
      node.callee.name === "require";
    const source = loadsModule ? node.source : requires && node.arguments[0];
    if (source) {
      loads.push(
        typeof source.value === "string" ? source.value : "(computed)",
      );
    }
  });
  return loads;
}

// The code modules the site runs: what the Next.js layout and pages import,
// directly or through other site modules. A module nothing imports never
// renders.
function runningModules() {
  const running = new Set();
  const queue = siteFiles.filter((path) =>
    /^app\/(?:.*\/)?(?:layout|page)\.[cm]?[jt]sx?$/.test(path),
  );
  while (queue.length > 0) {
    const path = queue.pop();
    if (running.has(path) || !isCode(path)) continue;
    running.add(path);
    queue.push(...importsOf(path));
  }
  return running;
}

// A frozen id can reach a page only through code that names the data key
// holding it. modelMetadata's dataLabel names these only inside the calls
// below, which turn each id into a label. Any other mention of such a key
// fails until someone confirms that it prints no id.
const ALLOWED_READS = [
  {
    path: "src/utils/modelMetadata.js",
    key: "certifiedDataBuildId",
    call: "microcosmBuildLabel(metadata.certifiedDataBuildId)",
  },
  {
    path: "src/utils/modelMetadata.js",
    key: "dataset_uri",
    call: "microcosmReleaseLabel(metadata.dataset_uri)",
  },
];

// React keeps each element's current props under a key with this prefix, so
// the sweep finds every element that handles a press or a hover, whatever role
// it declares.
const REACT_PROPS = "__reactProps$";
const PRESS_HANDLERS = [
  "onClick",
  "onDoubleClick",
  "onMouseDown",
  "onMouseUp",
  "onPointerDown",
  "onPointerUp",
];
const HOVER_HANDLERS = [
  "onMouseEnter",
  "onMouseOver",
  "onMouseMove",
  "onPointerEnter",
  "onPointerOver",
  "onPointerMove",
  "onFocus",
];

function handlers(element) {
  const key = Object.keys(element).find((name) => name.startsWith(REACT_PROPS));
  const props = (key && element[key]) || {};
  return new Set(
    [...PRESS_HANDLERS, ...HOVER_HANDLERS].filter(
      (name) =>
        typeof props[name] === "function" ||
        typeof props[`${name}Capture`] === "function",
    ),
  );
}

const hovers = (handled) => HOVER_HANDLERS.some((name) => handled.has(name));

// The events the sweep fires: presses, hovers, focus, and the change a click
// on a checkbox or radio or a select's new value sets off.
const SWEPT_EVENTS = new Set([
  ...PRESS_HANDLERS,
  ...HOVER_HANDLERS,
  "onChange",
]);

// Controls that change what a page shows without a handler of their own, such
// as a native disclosure, and anything styled with a pointer cursor.
const CONTROLS = [
  "button",
  "summary",
  "input[type=checkbox]",
  "input[type=radio]",
  "[aria-expanded]",
  "[aria-haspopup]",
  "[aria-pressed]",
  "[role=button]",
  "[role=checkbox]",
  "[role=menuitem]",
  "[role=menuitemcheckbox]",
  "[role=menuitemradio]",
  "[role=option]",
  "[role=radio]",
  "[role=switch]",
  "[role=tab]",
  "[role=treeitem]",
  '[style*="cursor: pointer"]',
].join(",");

// Links leave the page, and the test renders each page on its own.
const NAVIGATES = 'a[href]:not([href^="#"]),area[href]:not([href^="#"])';

// Elements whose target opens another page or shows it inside this one.
const LINKING =
  "[href],iframe[src],frame[src],embed[src],object[data],form[action]";

// Radio groups, tab lists, list boxes and selects each hold one value, and
// choosing one of their options sets that value whatever the page showed
// before. Native radios that share a name form a group too.
const SETTERS = "[role=radiogroup],[role=tablist],[role=listbox],select";
const SETTER_OPTIONS =
  "[role=radio],[role=tab],[role=option],input[type=radio]";

// Fields the sweep can't fill. A page that adds one fails until the sweep
// learns to try its values.
const FIELDS = [
  "input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=button]):not([type=submit]):not([type=reset])",
  "textarea",
  '[contenteditable]:not([contenteditable="false"])',
].join(",");

// The country switch swaps the whole page. PAGES renders each country on its
// own, so the sweep leaves the switch alone.
const COUNTRY_SWITCH = '[role=radiogroup][aria-label="Country"]';

// A pass that needs more clicks than this has met a control that remounts the
// others on every click, so it fails instead of looping.
const MAX_CLICKS_PER_PASS = 500;

// Each route costs a fresh render and a pass. A page that needs more than this
// has controls that remount on every click, so it fails instead of looping.
const MAX_ROUTES = 1000;

// What pages ask of the browser while the sweep runs, which the stubs in the
// describe block below collect: every address site code or a library asks the
// network for, every page code opens without a link, and every file a page
// hands over. blob: addresses map to the files they name.
const blobs = new Map();
const requested = [];
const opened = [];
const handed = [];
const handedUrls = new Set();

// The text a data: address holds, decoded as a browser would.
function dataUrlText(url) {
  const comma = url.indexOf(",");
  const meta = url.slice(0, comma);
  const payload = url.slice(comma + 1);
  let decoded = payload;
  try {
    decoded = decodeURIComponent(payload);
  } catch {
    // A browser keeps a malformed escape as written.
  }
  return /;base64$/i.test(meta)
    ? Buffer.from(decoded, "base64").toString("utf8")
    : decoded;
}

// An address as a browser's URL parser reads it: without tabs or newlines,
// and without the spaces and control characters around it.
function asAddress(url) {
  const text = String(url).replace(/[\t\n\r]/g, "");
  let start = 0;
  let end = text.length;
  while (start < end && text.charCodeAt(start) <= 0x20) start += 1;
  while (end > start && text.charCodeAt(end - 1) <= 0x20) end -= 1;
  return text.slice(start, end);
}

// Whether an address holds a file itself, as data: and blob: addresses do.
const holdsFile = (url) => /^(?:data|blob):/i.test(asAddress(url));

// Notes a file a page hands over or shows from a data: or blob: address, once.
function noteFile(name, address) {
  const url = asAddress(address);
  if (!holdsFile(url) || handedUrls.has(url)) return;
  handedUrls.add(url);
  handed.push(
    url.toLowerCase().startsWith("data:")
      ? { name, text: dataUrlText(url) }
      : { name, blob: blobs.get(url), url },
  );
}

// Notes what a click on an anchor, or inside one, would do: hand over a file,
// or open a page.
function noteAnchor(anchor) {
  if (!anchor) return;
  const url = asAddress(anchor.getAttribute("href") ?? "");
  if (anchor.hasAttribute("download") || holdsFile(url)) {
    noteFile(anchor.getAttribute("download") ?? "", anchor.href || url);
  } else if (url && !url.startsWith("#")) {
    opened.push(anchor.href || url);
  }
}

// Each base a link on a page can resolve against. policyengine.org drops a
// trailing slash, so the home page sits at the study's address with none,
// while other hosts keep one, so the test resolves against both forms.
function pageUrls(entry, study = STUDY_URL) {
  const [path, query] = entry.split("?");
  const search = query === undefined ? "" : `?${query}`;
  const trimmed = path.replace(/\/+$/, "");
  return [`${study}${trimmed}${search}`, `${study}${trimmed}/${search}`];
}

// The data: and blob: addresses in an attribute value: the whole value, or a
// CSS url() inside a style.
function embeddedFiles(value) {
  return [
    value.trim(),
    ...[...value.matchAll(/url\(\s*["']?([^"')]+)/gi)].map(([, url]) => url),
  ].filter(holdsFile);
}

// Lets the event loop run whatever has queued, such as replies to the worker,
// and stops a sweep whose test has timed out, so it can't run on beside the
// next test.
const breathe = async (signal) => {
  await new Promise((resolve) => setTimeout(resolve, 0));
  signal?.throwIfAborted();
};

// Renders a page, works each control and option, and checks the text, title
// and attribute values of every state it reaches. Returns the page's starting
// text, the retired names it found, every link it saw, resolved as on
// policyengine.org, the links into the study resolved as there, the addresses
// it asked the network for, and any field it couldn't fill. It hands the event
// loop a turn before each render, so a long sweep never holds up Vitest's
// messages to its workers past their 60-second timeout, and it stops when the
// test's signal aborts.
async function sweep(entry, View, signal, study = STUDY_URL) {
  const body = document.body;
  const studyPath = new URL(study).pathname;
  const [page, slashed] = pageUrls(entry, study);
  requested.length = 0;
  opened.length = 0;
  handed.length = 0;
  handedUrls.clear();
  const found = {
    text: "",
    shown: new Set(),
    links: new Set(),
    studyLinks: new Set(),
    requests: [],
    fields: new Set(),
  };
  // Renders the page in a fresh container. Unmounting also removes the
  // container, so the body holds one render at a time and every scan reads
  // only the page in front of it.
  const mount = () => {
    const { unmount, container } = render(
      <MemoryRouter
        basename={studyPath}
        initialEntries={[`${studyPath}${entry}`]}
      >
        <View />
      </MemoryRouter>,
    );
    return {
      unmount: () => {
        unmount();
        container.remove();
      },
    };
  };
  const notCountry = (element) => !element.closest(COUNTRY_SWITCH);
  const controls = () =>
    [...body.querySelectorAll("*")].filter(
      (element) =>
        (element.matches(CONTROLS) || handlers(element).size > 0) &&
        !element.matches(NAVIGATES) &&
        notCountry(element),
    );
  const name = (element) =>
    (element.getAttribute("aria-label") ?? element.textContent)
      .trim()
      .slice(0, 40);
  const selects = () => [...body.querySelectorAll("select")].filter(notCountry);
  // Every group that holds one value, in page order: radio groups, tab lists,
  // list boxes and selects, then native radios outside those that share a
  // name. Each knows its options and which controls belong to it.
  const groups = () => {
    const list = [...body.querySelectorAll(SETTERS)]
      .filter(notCountry)
      .map((setter) =>
        setter.matches("select")
          ? {
              key: setter,
              label: name(setter),
              select: setter,
              options: [...setter.options],
              holds: () => false,
            }
          : {
              key: setter,
              label: name(setter),
              options: [...setter.querySelectorAll(SETTER_OPTIONS)],
              holds: (element) =>
                element.matches(SETTER_OPTIONS) &&
                element.closest(SETTERS) === setter,
            },
      );
    const radios = new Map();
    for (const radio of body.querySelectorAll("input[type=radio]")) {
      if (radio.closest(SETTERS) || !notCountry(radio)) continue;
      const key = radio.name || radio;
      radios.set(key, [...(radios.get(key) ?? []), radio]);
    }
    for (const [key, options] of radios) {
      list.push({
        key,
        label: options[0].name,
        options,
        holds: (element) =>
          typeof key === "string"
            ? element.matches("input[type=radio]") &&
              element.name === key &&
              !element.closest(SETTERS)
            : element === key,
      });
    }
    return list;
  };
  const chosen = (group) =>
    group.select
      ? group.select.options[group.select.selectedIndex]
      : group.options.find(
          (option) =>
            option.checked === true ||
            option.getAttribute("aria-checked") === "true" ||
            option.getAttribute("aria-selected") === "true",
        );
  const choose = (group, option) =>
    group.select
      ? fireEvent.change(group.select, { target: { value: option.value } })
      : activate(option, null);
  // Where an element sits under the body, so the same group shown by two
  // routes counts once.
  const domPath = (element) => {
    const parts = [];
    for (let node = element; node && node !== body; node = node.parentElement) {
      parts.push([...node.parentElement.children].indexOf(node));
    }
    return parts.reverse().join(".");
  };
  const groupKey = (group) =>
    [
      typeof group.key === "string" ? `name=${group.key}` : "",
      domPath(group.select ?? group.options[0] ?? body),
      group.label,
      ...group.options.map(name),
    ].join("|");
  // The step that chooses an option of a group: a select's position and the
  // value, or the option's position among the controls shown.
  const stepFor = (group, option) =>
    group.select
      ? { select: selects().indexOf(group.select), value: option.value }
      : controls().indexOf(option);
  // A route's steps for labels: a control's position, or a select's position
  // and the value chosen.
  const trail = (route) =>
    route
      .map((step) =>
        typeof step === "number" ? step : `${step.select}=${step.value}`,
      )
      .join(".");
  const record = (label) => {
    // A data: or blob: address shows its file when a visitor opens it, so
    // the test reads each one, wherever it sits.
    const attributes = [];
    for (const element of body.querySelectorAll("*")) {
      for (const { value } of element.attributes) {
        attributes.push(value);
        for (const url of embeddedFiles(value)) {
          noteFile(element.getAttribute("download") ?? "", url);
        }
      }
    }
    for (const text of [body.textContent, document.title, ...attributes]) {
      if (showsRetiredName(text)) found.shown.add(`${label}: ${excerpt(text)}`);
    }
    for (const element of body.querySelectorAll(LINKING)) {
      const attribute = element.matches("object")
        ? "data"
        : element.matches("form")
          ? "action"
          : element.hasAttribute("href")
            ? "href"
            : "src";
      const target = element.getAttribute(attribute);
      found.links.add(resolve(target, page));
      found.links.add(resolve(target, slashed));
      found.studyLinks.add(resolve(target, page));
    }
    for (const field of body.querySelectorAll(FIELDS)) {
      const label =
        field.getAttribute("aria-label") ??
        field.getAttribute("placeholder") ??
        field.getAttribute("name") ??
        "";
      found.fields.add(
        `${field.tagName.toLowerCase()}[type=${field.getAttribute("type") ?? ""}] ${label}`,
      );
    }
  };
  // Hovers an element that handles a hover and records what that shows, then
  // presses it as a mouse would and records again. Without a label it
  // records nothing, for steps whose states a pass has recorded already.
  const activate = (element, label) => {
    const handled = handlers(element);
    if (hovers(handled)) {
      fireEvent.mouseEnter(element);
      fireEvent.pointerEnter(element);
      fireEvent.mouseMove(element);
      fireEvent.pointerMove(element);
      fireEvent.focus(element);
      if (label) record(`${label}, hover`);
      if (!element.isConnected) return;
    }
    fireEvent.pointerDown(element);
    fireEvent.mouseDown(element);
    fireEvent.pointerUp(element);
    fireEvent.mouseUp(element);
    fireEvent.click(element);
    if (handled.has("onDoubleClick") && element.isConnected) {
      fireEvent.doubleClick(element);
    }
    if (label) record(label);
  };
  // Works every control the page shows, in page order and including any that
  // working another reveals, until none is left. A pass that starts partway
  // along a route counts the route's controls as worked. Returns a route to
  // each control the pass saw but a click hid before the pass reached it,
  // such as the other options of a list that closes once one is chosen: the
  // position of each control worked since the fresh render, among the
  // controls shown at the time, and then the hidden control's own. Given a
  // set of controls to follow, it returns only routes to those and to the
  // controls they reveal, and it adds those to the set. It never works a
  // control that `leave` holds, such as the options of a group whose choice
  // the pass keeps.
  // Given a list for reveals, the pass also adds a route to each group that a
  // step shows, with the group's place among the groups that route shows, for
  // the option passes below. A group counts as shown by a step unless it was
  // in `shownBefore`, which defaults to the groups shown when the pass began.
  const clickAll = (
    pass,
    {
      route = [],
      worked = [],
      follows = null,
      leave = () => false,
      reveals = null,
      shownBefore = groups().map((group) => group.key),
    } = {},
  ) => {
    const clicked = new Set(worked);
    const steps = [...route];
    const unreached = new Map();
    const known = new Set(shownBefore);
    let last = null;
    for (let shown = controls(); ; shown = controls()) {
      shown.forEach((element, position) => {
        if (clicked.has(element) || unreached.has(element)) return;
        if (leave(element)) return;
        unreached.set(element, [...steps, position]);
        if (follows?.has(last)) follows.add(element);
      });
      if (reveals) {
        groups().forEach((group, index) => {
          if (known.has(group.key)) return;
          known.add(group.key);
          reveals.push({ route: [...steps], index, key: groupKey(group) });
        });
      }
      const control = shown.find((next) => !clicked.has(next) && !leave(next));
      if (!control) break;
      if (clicked.size - worked.length === MAX_CLICKS_PER_PASS) {
        throw new Error(
          `${entry}, ${pass}: over ${MAX_CLICKS_PER_PASS} clicks`,
        );
      }
      steps.push(shown.indexOf(control));
      clicked.add(control);
      unreached.delete(control);
      activate(control, `${pass}, control ${clicked.size - worked.length}`);
      last = control;
    }
    return [...unreached]
      .filter(([element]) => !follows || follows.has(element))
      .map(([, hidden]) => hidden);
  };
  // From a fresh render, takes each step along a route, working a control or
  // choosing a select's value, and records the state the last step leaves.
  // Returns the controls it worked and the ones the last step revealed.
  // It also returns the groups shown before the last step, so a pass from
  // there can tell which groups that step revealed.
  const follow = (route) => {
    const worked = [];
    let before = [];
    let shownBefore = groups().map((group) => group.key);
    route.forEach((step, index) => {
      before = controls();
      shownBefore = groups().map((group) => group.key);
      const label = index === route.length - 1 ? `route ${trail(route)}` : null;
      const missing = () =>
        new Error(`${entry}: route ${trail(route)} fails at step ${index + 1}`);
      if (typeof step === "number") {
        const control = before[step];
        if (!control) throw missing();
        worked.push(control);
        activate(control, label);
        return;
      }
      const select = selects()[step.select];
      if (!select) throw missing();
      fireEvent.change(select, { target: { value: step.value } });
      if (label) record(label);
    });
    const revealed = new Set(controls());
    for (const element of before) revealed.delete(element);
    return { worked, revealed, shownBefore };
  };

  let { unmount } = mount();
  found.text = body.textContent;
  record("initial");
  // Groups a step reveals get option passes of their own below, once each.
  const optioned = new Set(groups().map(groupKey));
  const reveals = [];
  const routes = clickAll("first pass", { reveals });
  for (const group of groups().filter((group) => group.select)) {
    for (const option of group.options) {
      if (!group.select.isConnected) break;
      choose(group, option);
      record(`${group.label} = ${option.value}`);
    }
  }
  clickAll("second pass");
  unmount();

  // From a fresh render, follows a route to where a group shows, chooses one
  // of its options and runs a pass that leaves the group alone, so every
  // other control gets worked with that option chosen, as with tabs that
  // share one details button.
  const optionPass = (route, index, position) => {
    ({ unmount } = mount());
    const { worked } = follow(route);
    const group = groups()[index];
    const option = group?.options[position];
    if (!option) {
      throw new Error(`${entry}: route ${trail(route)} lost group ${index}`);
    }
    const step = stepFor(group, option);
    const label = `${route.length ? `route ${trail(route)}, ` : ""}${group.label} = ${name(option)}`;
    const before = controls();
    const shownBefore = groups().map((shown) => shown.key);
    if (typeof step === "number") {
      worked.push(option);
      activate(option, label);
    } else {
      choose(group, option);
      record(label);
    }
    const revealed = new Set(controls());
    for (const element of before) revealed.delete(element);
    routes.push(
      ...clickAll(label, {
        route: [...route, step],
        worked,
        follows: revealed,
        leave: group.holds,
        reveals,
        shownBefore,
      }),
    );
    unmount();
  };

  // Each option of every group the page starts with.
  ({ unmount } = mount());
  const sizes = groups().map((group) => group.options.length);
  unmount();
  for (let index = 0; index < sizes.length; index += 1) {
    for (let position = 0; position < sizes[index]; position += 1) {
      await breathe(signal);
      optionPass([], index, position);
    }
  }

  // A pass saw each control in `routes` but hid it before reaching it. Each
  // gets a fresh render that works its way back to the control, works it,
  // and then runs a pass of its own. That pass adds a route to any control
  // the hidden one revealed and the pass hid in turn. Once no route is left,
  // each group a step revealed gets the option passes the starting groups
  // got, which can add routes and reveals of their own.
  let renders = 0;
  const counted = () => {
    renders += 1;
    if (renders > MAX_ROUTES) {
      throw new Error(`${entry}: over ${MAX_ROUTES} routes`);
    }
  };
  for (let nextRoute = 0, nextReveal = 0; ; ) {
    await breathe(signal);
    if (nextRoute < routes.length) {
      counted();
      const route = routes[nextRoute];
      nextRoute += 1;
      ({ unmount } = mount());
      const { worked, revealed, shownBefore } = follow(route);
      routes.push(
        ...clickAll(`after route ${trail(route)}`, {
          route,
          worked,
          follows: revealed,
          reveals,
          shownBefore,
        }),
      );
      unmount();
      continue;
    }
    if (nextReveal === reveals.length) break;
    const { route, index, key } = reveals[nextReveal];
    nextReveal += 1;
    if (optioned.has(key)) continue;
    optioned.add(key);
    ({ unmount } = mount());
    follow(route);
    const size = groups()[index].options.length;
    unmount();
    for (let position = 0; position < size; position += 1) {
      counted();
      await breathe(signal);
      optionPass(route, index, position);
    }
  }

  // Pairs each option of every group the page starts with with each option of
  // every other group shown alongside it. Each first group gets a fresh
  // render, and each second group returns to its starting option before the
  // next one, so no choice hides the groups after it.
  for (let first = 0; first < sizes.length; first += 1) {
    await breathe(signal);
    ({ unmount } = mount());
    const group = groups()[first];
    for (const option of group.options) {
      choose(group, option);
      const firstChoice = `${group.label} = ${name(option)}`;
      record(firstChoice);
      const shown = groups().length;
      for (let index = 0; index < shown; index += 1) {
        const other = groups()[index];
        if (!other || other.key === group.key) continue;
        const start = chosen(other);
        for (const second of other.options) {
          if (!second.isConnected) break;
          choose(other, second);
          record(`${firstChoice}, ${other.label} = ${name(second)}`);
        }
        if (start?.isConnected) choose(other, start);
      }
    }
    unmount();
  }

  // Pages code opened and addresses it asked for, resolved as on
  // policyengine.org.
  for (const url of opened.splice(0)) {
    found.links.add(resolve(url, page));
    found.links.add(resolve(url, slashed));
    found.studyLinks.add(resolve(url, page));
  }
  found.requests = requested.splice(0).map((url) => resolve(url, page));
  return found;
}

// The text of a file a page handed over as a download.
const blobText = (blob) =>
  new Promise((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done(reader.result);
    reader.onerror = () => fail(reader.error);
    reader.readAsText(blob);
  });

describe("retired dataset names", () => {
  // Every request a page makes, every page it opens without a link and every
  // file it hands over reaches the test instead of the browser. Requests never
  // settle, so the uprating explorer stays loading; the tests below read the
  // table it would fetch directly.
  const { createObjectURL, revokeObjectURL } = URL;
  const { dispatchEvent } = EventTarget.prototype;
  const { open, send } = XMLHttpRequest.prototype;
  const urlOf = (input) => String(input?.url ?? input);
  class Connection {
    constructor(url) {
      requested.push(urlOf(url));
    }
    addEventListener() {}
    removeEventListener() {}
    send() {}
    close() {}
  }
  beforeAll(() => {
    vi.stubGlobal("fetch", (input) => {
      requested.push(urlOf(input));
      return new Promise(() => {});
    });
    vi.stubGlobal("WebSocket", Connection);
    vi.stubGlobal("EventSource", Connection);
    XMLHttpRequest.prototype.open = function record(method, url) {
      requested.push(urlOf(url));
    };
    XMLHttpRequest.prototype.send = () => {};
    Object.defineProperty(navigator, "sendBeacon", {
      configurable: true,
      value: (url) => {
        requested.push(urlOf(url));
        return true;
      },
    });
    // A data: or blob: address that code opens shows a file, which the test
    // reads like one a page hands over.
    vi.spyOn(window, "open").mockImplementation((url) => {
      const address = asAddress(urlOf(url ?? ""));
      if (holdsFile(address)) noteFile("", address);
      else opened.push(address);
      return null;
    });
    URL.createObjectURL = (blob) => {
      const url = `blob:${STUDY_URL}/download-${blobs.size + 1}`;
      blobs.set(url, blob);
      return url;
    };
    URL.revokeObjectURL = () => {};
    for (const Anchor of [HTMLAnchorElement, HTMLAreaElement]) {
      vi.spyOn(Anchor.prototype, "click").mockImplementation(function save() {
        noteAnchor(this);
      });
    }
    // A click event dispatched on an anchor, or on anything inside one, does
    // what the anchor's click() would, even when the anchor isn't on the page.
    EventTarget.prototype.dispatchEvent = function noted(event) {
      if (event.type === "click" && this instanceof Element) {
        noteAnchor(this.closest("a[href],area[href]"));
      }
      return dispatchEvent.call(this, event);
    };
  });
  afterAll(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    Object.assign(URL, { createObjectURL, revokeObjectURL });
    Object.assign(XMLHttpRequest.prototype, { open, send });
    EventTarget.prototype.dispatchEvent = dispatchEvent;
    delete navigator.sendBeacon;
  });

  // The files a sweep's pages handed over or showed through data: and blob:
  // addresses, each with its text, and any that shows a retired name or that
  // the test couldn't read.
  async function handedOver() {
    const files = await Promise.all(
      handed.splice(0).map(async ({ name, text, blob, url }) => ({
        name,
        url,
        text: text ?? (blob ? await blobText(blob) : null),
      })),
    );
    return {
      files,
      shown: files.flatMap(({ name, url, text }) => {
        if (text === null) return [`${name || url}: unreadable`];
        const shows = [name, text, markupText(text)].find(showsRetiredName);
        return shows === undefined ? [] : [`${name}: ${excerpt(shows)}`];
      }),
    };
  }

  it("matches a name split by a space, underscore, dash, minus sign or ignorable character", () => {
    for (const spelling of [
      "ecps_2024",
      "e\u2010CPS",
      "Enhanced\u2011CPS",
      "enhanced\u2013current\u00a0population survey",
      "policyengine\u2212us\u2212data",
      "e\u034fcps",
      "e\u2053cps",
      "e\u02d7CPS",
      "e \u2013 CPS",
      "e\u0600cps",
      "Pop\u200bulace",
      "\uff25\uff23\uff30\uff33",
    ]) {
      expect(showsRetiredName(spelling), spelling).toBe(true);
    }
    for (const text of ["the CPS", "specps", "policyengine-us docs"]) {
      expect(showsRetiredName(text), text).toBe(false);
    }
  });

  it("reads markup's text and its attribute values as a browser decodes them", () => {
    for (const markup of [
      "<p>Pop<b>ulace</b></p>",
      "<p>Pop&#117lace</p>",
      "<title>e&hyphen;CPS</title>",
      '<meta property="og:title" content="Built on Pop&#117;lace">',
      '<meta name="description" content="e&#x2d;CPS rows">',
      '<meta content="Pop&#117lace">',
      '<img alt="Enhanced&nbsp;CPS">',
    ]) {
      expect(markupShowsRetiredName(markup), markup).toBe(true);
    }
    expect(
      markupShowsRetiredName(
        '<meta property="og:title" content="Built on Microcosm"><p>the CPS</p><p>Pop&amp;#117;lace</p>',
      ),
    ).toBe(false);
  });

  it("renders every route App.jsx declares, and the app serves no other page", () => {
    expect(ROUTES.length).toBeGreaterThan(0);
    expect(ROUTES.length).toBe((read(APP).match(/<Route\b/g) ?? []).length);
    expect(ROUTES.filter(({ path, View }) => !path || !View)).toEqual([]);
    // A wildcard or a parameter would serve paths the test never renders,
    // and the behavior test fails on routing outside App.jsx.
    expect(ROUTES.filter(({ path }) => /[*:]/.test(path))).toEqual([]);
    // Next.js serves the router app from one catch-all page.
    expect(
      pathsUnder("app").filter((path) =>
        /(?:^|\/)(?:page|route)\.[cm]?[jt]sx?$/.test(path),
      ),
    ).toEqual(["app/[[...slug]]/page.jsx"]);
  });

  it("keeps app/ to the layout, its stylesheet and the catch-all page, with the imports each has today", () => {
    expect(pathsUnder("app").sort()).toEqual(Object.keys(APP_FILES).sort());
    for (const [path, allowed] of Object.entries(APP_FILES)) {
      if (isCode(path)) expect(loadsOf(path), path).toEqual(allowed);
    }
  });

  it("finds press and hover handlers on elements that declare no role", () => {
    render(
      <div>
        <div className="card" onClick={() => {}}>
          Card
        </div>
        <span onMouseEnter={() => {}}>Tip</span>
        <p>Text</p>
      </div>,
    );
    const handled = (selector) => [
      ...handlers(document.body.querySelector(selector)),
    ];
    expect([handled(".card"), handled("span"), handled("p")]).toEqual([
      ["onClick"],
      ["onMouseEnter"],
      [],
    ]);
  });

  it("reads a fetch's file from the call or one constant, and allows only a query after it", () => {
    // Each case's modules, as site code would hold them. src/load.js makes
    // the fetch, src/table.js holds the constants it imports, and
    // src/utils/basePath.js holds withBasePath, which load.js imports first
    // unless a case writes load.js with `own`.
    const helper = {
      "src/utils/basePath.js":
        "export function withBasePath(path) {\n  return path;\n}",
    };
    const imports = 'import { withBasePath } from "./utils/basePath";\n';
    const load = (code) => ({ "src/load.js": imports + code });
    const own = (code) => ({ "src/load.js": code });
    const table = [
      'export const TABLE = "/data/table.csv";',
      "export const QUERY = `?commit=${SNAPSHOT.commit}`;",
    ].join("\n");
    const local = 'const TABLE = "/data/table.csv";\n';
    const fetchWithQuery = "fetch(withBasePath(TABLE) + QUERY);";
    const fromTable = `import { TABLE, QUERY } from "./table";\n${fetchWithQuery}`;
    const cases = [
      [
        "a file named in the call",
        load('fetch(withBasePath("/data/x.csv"));'),
        "/data/x.csv",
      ],
      [
        "a file named in a call with a comment inside it",
        load('fetch(/* the table */ withBasePath("/data/x.csv"));'),
        "/data/x.csv",
      ],
      [
        "a constant in the same module",
        load(`${local}fetch(withBasePath(TABLE));`),
        "/data/table.csv",
      ],
      [
        "an imported constant with an imported template query",
        { "src/table.js": table, ...load(fromTable) },
        "/data/table.csv",
      ],
      [
        "a single-quoted query",
        load(`${local}const QUERY = '?ok';\n${fetchWithQuery}`),
        "/data/table.csv",
      ],
      [
        "a query that another module imports and re-exports",
        {
          "src/table.js": table,
          "src/barrel.js":
            'import { QUERY } from "./table";\nexport { QUERY };',
          ...load(fromTable),
        },
        "/data/table.csv",
      ],
      [
        "a constant that nothing declares",
        load("fetch(withBasePath(MISSING));"),
        null,
      ],
      [
        "a constant that two modules declare",
        {
          "src/other.js": 'export const TABLE = "/data/other.csv";',
          ...load(`${local}fetch(withBasePath(TABLE));`),
        },
        null,
      ],
      [
        "a path with an interpolation",
        load("const TABLE = `/data/${name}.csv`;\nfetch(withBasePath(TABLE));"),
        null,
      ],
      [
        "a suffix that changes the path",
        load(`${local}const QUERY = ".missing";\n${fetchWithQuery}`),
        null,
      ],
      [
        "a suffix after a file named in the call",
        load(
          'const QUERY = ".missing";\nfetch(withBasePath("/data/x.csv") + QUERY);',
        ),
        null,
      ],
      [
        "a query that a compact inner const shadows",
        load(
          `${local}const QUERY = "?ok";\nfunction load() {\n  const QUERY =".missing";\n  return ${fetchWithQuery}\n}`,
        ),
        null,
      ],
      [
        "a query that a parameter shadows",
        load(
          `${local}const QUERY = "?ok";\nfunction load(QUERY) {\n  return ${fetchWithQuery}\n}\nload(".missing");`,
        ),
        null,
      ],
      [
        "a query that a pattern parameter shadows",
        load(
          `${local}const QUERY = "?ok";\nconst load = ({ QUERY }) => ${fetchWithQuery}`,
        ),
        null,
      ],
      [
        "a query declared with let and reassigned",
        load(
          `${local}let QUERY = "?ok";\nQUERY = ".missing";\n${fetchWithQuery}`,
        ),
        null,
      ],
      [
        "a const query written to",
        load(
          `${local}const QUERY = "?ok";\nQUERY += ".missing";\n${fetchWithQuery}`,
        ),
        null,
      ],
      [
        "a const query a loop writes to",
        load(
          `${local}const QUERY = "?ok";\nfor (QUERY of [".missing"]) ${fetchWithQuery}`,
        ),
        null,
      ],
      [
        "a query declared in a block",
        load(
          `${local}if (ready) {\n  const QUERY = "?ok";\n}\n${fetchWithQuery}`,
        ),
        null,
      ],
      [
        "a query from a call",
        load(`${local}const QUERY = makeQuery();\n${fetchWithQuery}`),
        null,
      ],
      [
        "a renamed import",
        {
          "src/table.js": `${table}\nexport const OTHER = ".missing";`,
          ...load(
            `import { TABLE, OTHER as QUERY } from "./table";\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "a query imported from a package",
        {
          "src/table.js": table,
          ...load(
            `import { TABLE } from "./table";\nimport { QUERY } from "query-package";\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "a query the fetching module never imports",
        {
          "src/table.js": table,
          ...load(`import { TABLE } from "./table";\n${fetchWithQuery}`),
        },
        null,
      ],
      [
        "a query its module keeps to itself behind a star export",
        {
          "src/table.js":
            'export const TABLE = "/data/table.csv";\nconst QUERY = "?ok";\nexport * from "query-package";',
          ...load(fromTable),
        },
        null,
      ],
      [
        "a query its module re-exports from a package",
        {
          "src/table.js":
            'export const TABLE = "/data/table.csv";\nconst QUERY = "?ok";\nexport { QUERY } from "query-package";',
          ...load(fromTable),
        },
        null,
      ],
      [
        "another binding exported under the query's name",
        {
          "src/table.js":
            'export const TABLE = "/data/table.csv";\nconst OTHER = ".missing";\nconst QUERY = "?ok";\nexport { OTHER as QUERY };',
          ...load(fromTable),
        },
        null,
      ],
      [
        "an import that two files could answer",
        {
          "src/table.js": table,
          "src/table/index.js": 'export const OTHER = "x";',
          ...load(fromTable),
        },
        null,
      ],
      [
        "a directory's index module",
        { "src/table/index.js": table, ...load(fromTable) },
        "/data/table.csv",
      ],
      [
        "an import whose name only starts with a dot, which webpack reads as a package",
        {
          "src/.cfg/table.js": table,
          ...load(
            `import { TABLE, QUERY } from ".cfg/table";\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "an import ending in a slash",
        {
          "src/table/index.js": table,
          ...load(
            `import { TABLE, QUERY } from "./table/";\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "an import that a JSON file answers before the directory's index",
        {
          // package.json exists, so webpack loads it for this import.
          "package/index.js": table,
          ...load(
            `import { TABLE, QUERY } from "../package";\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "an import that a test-named file answers before the directory's index",
        {
          // src/setupTests.js exists, and the bundlers load it for this import.
          "src/setupTests/index.js": table,
          ...load(
            `import { TABLE, QUERY } from "./setupTests";\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "an import with a query",
        {
          "src/table.js": table,
          ...load(
            `import { TABLE, QUERY } from "./table.js?raw";\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "an import whose attributes could run it through a loader",
        {
          "src/table.js": table,
          ...load(
            `import { TABLE, QUERY } from "./table" with { turbopackLoader: "./pass.cjs" };\n${fetchWithQuery}`,
          ),
        },
        null,
      ],
      [
        "a module espree can't parse",
        {
          "src/types.ts": 'export const OTHER: string = "x";',
          ...load(`${local}const QUERY = "?ok";\n${fetchWithQuery}`),
        },
        null,
      ],
      [
        "a withBasePath the fetching module defines",
        own(
          'const withBasePath = (path) => "/elsewhere" + path;\nfetch(withBasePath("/data/x.csv"));',
        ),
        null,
      ],
      [
        "a withBasePath imported from a package",
        own(
          'import { withBasePath } from "path-package";\nfetch(withBasePath("/data/x.csv"));',
        ),
        null,
      ],
      [
        "a withBasePath another site module declares",
        {
          "src/other.js":
            "export function withBasePath(path) {\n  return path;\n}",
          ...own(
            'import { withBasePath } from "./other";\nfetch(withBasePath("/data/x.csv"));',
          ),
        },
        null,
      ],
      [
        "a withBasePath that a parameter shadows",
        load(
          'function load(withBasePath) {\n  return fetch(withBasePath("/data/x.csv"));\n}',
        ),
        null,
      ],
      [
        "a fetch that site code declares under an escaped name",
        load(
          'const f\\u0065tch = (url) => url;\nfetch(withBasePath("/data/x.csv"));',
        ),
        null,
      ],
      [
        "a method named fetch",
        load('api.fetch(withBasePath("/data/x.csv"));'),
        "no served fetch",
      ],
    ];
    // Two cases rely on files the repo keeps on disk.
    for (const file of ["package.json", "src/setupTests.js"]) {
      expect(existsSync(join(ROOT, file)), `${file} is on disk`).toBe(true);
    }
    const resolve = (files) => {
      const modules = new Map(
        Object.entries({ ...helper, ...files }).map(([path, code]) => [
          path,
          { tree: parseModule(code) },
        ]),
      );
      const [call] = servedFetches(modules.get("src/load.js").tree);
      return call
        ? fetchedFile(call, "src/load.js", modules)
        : "no served fetch";
    };
    expect(cases.map(([label, files]) => [label, resolve(files)])).toEqual(
      cases.map(([label, , expected]) => [label, expected]),
    );
  });

  it("fails a module whose request words the fetch check can't count", () => {
    const helper = "export function withBasePath(path) {\n  return path;\n}";
    const served =
      'import { withBasePath } from "./utils/basePath";\nfetch(withBasePath("/data/uprating_analysis.csv"));\n';
    const problems = (files, more = []) =>
      fetchProblems(
        new Map(Object.entries({ "src/utils/basePath.js": helper, ...files })),
        [...publicFiles, ...more],
      );
    const cases = [
      ["a served fetch, as the site writes it", { "src/load.js": served }, []],
      [
        "a served fetch beside a plain one",
        { "src/load.js": `${served}fetch("https://x.invalid/a");` },
        ["src/load.js: 2 requests, 1 for files public/ serves"],
      ],
      [
        "an escaped served fetch beside a plain one",
        {
          "src/load.js": `${served.replace("fetch(with", "f\\u0065tch(with")}fetch("https://x.invalid/a");`,
        },
        ["src/load.js: request words: 1 in its text, 2 as espree decodes them"],
      ],
      [
        "an escaped served fetch beside an XMLHttpRequest",
        {
          "src/load.js": `${served.replace("fetch(with", "f\\u0065tch(with")}new XMLHttpRequest();`,
        },
        ["src/load.js: request words: 1 in its text, 2 as espree decodes them"],
      ],
      [
        "an escaped fetch and nothing else",
        { "src/load.js": '\\u{66}etch("https://x.invalid/a");' },
        ["src/load.js: request words: 0 in its text, 1 as espree decodes them"],
      ],
      [
        "an escaped fetch in a string and in copy",
        {
          "src/load.js":
            'window["f\\u0065tch"]("https://x.invalid/a");\nconst Note = () => <p>We f&#101;tch it.</p>;',
        },
        ["src/load.js: request words: 0 in its text, 2 as espree decodes them"],
      ],
      [
        'a word that an import without "as" or a shorthand property names once',
        {
          "src/load.js":
            'import { fetch } from "./utils/basePath";\nconst fetchers = { fetch };',
        },
        ["src/load.js: 2 requests, 0 for files public/ serves"],
      ],
      [
        "a module espree can't parse",
        {
          "src/types.ts": 'export const A: string = "x";',
          "src/load.js": served,
        },
        [
          "src/types.ts: espree can't parse it, so its requests go unread",
          "src/load.js: 1 requests, 0 for files public/ serves",
        ],
      ],
      [
        "a file whose path the URL parser changes, beside a public file of that name",
        {
          "src/load.js": served.replace(
            "/data/uprating_analysis.csv",
            "/data\\\\..\\\\other.json",
          ),
        },
        ["src/load.js: 1 requests, 0 for files public/ serves"],
        ["public/data\\..\\other.json"],
      ],
    ];
    expect(
      cases.map(([label, files, , more]) => [label, problems(files, more)]),
    ).toEqual(cases.map(([label, , expected]) => [label, expected]));
  });

  it("counts a request word in code, strings and copy but not in comments", () => {
    const requests = (source) =>
      (withoutComments(source).match(REQUESTS) ?? []).length;
    expect([
      requests("// the fetch.\nconst a = 1;"),
      requests("const a = 1; /* fetch it */"),
      requests("const Page = () => <p>{/* fetch */}Text</p>;"),
      requests('const url = "https://x.test/a"; fetch(url);'),
      requests('window["fetch"]("/data/x.csv");'),
      requests("const Page = () => <p>We fetch the table.</p>;"),
      requests("const a: number = 1; // the fetch."),
    ]).toEqual([0, 0, 0, 1, 1, 1, 1]);
  });

  it("gives each option of a group that a step reveals a pass of its own", async ({
    signal,
  }) => {
    // Shows a retired name only with the second tab chosen and the details
    // open, and choosing a tab closes the details. The tabs appear only after
    // a click, so the passes for starting groups never hold the second tab.
    const hidden = ["popu", "lace"].join("");
    function RevealedTabs() {
      const [open, setOpen] = useState(false);
      const [tab, setTab] = useState("one");
      const [details, setDetails] = useState(false);
      return (
        <div>
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            Tabs
          </button>
          {open && (
            <div>
              <div role="tablist" aria-label="Tabs">
                {["one", "two", "three"].map((key) => (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    aria-selected={tab === key}
                    onClick={() => {
                      setTab(key);
                      setDetails(false);
                    }}
                  >
                    {key}
                  </button>
                ))}
              </div>
              <button type="button" onClick={() => setDetails(true)}>
                Details
              </button>
              {details && tab === "two" && <p>{hidden}</p>}
            </div>
          )}
        </div>
      );
    }
    expect(
      [...(await sweep("/", RevealedTabs, signal)).shown].length,
    ).toBeGreaterThan(0);
  }, 120_000);

  it("reads every file a page hands over or shows from a data: or blob: address", async ({
    signal,
  }) => {
    const json = (label) => JSON.stringify({ label });
    const save = (href, how) => {
      const link = document.createElement("a");
      link.href = href;
      link.download = `${how}.json`;
      if (how === "dispatched") link.dispatchEvent(new MouseEvent("click"));
      else link.click();
    };
    const asData = (text) =>
      `data:application/json;charset=utf-8,${encodeURIComponent(text)}`;
    const asBase64 = (text) =>
      `data:application/json;base64,${Buffer.from(text).toString("base64")}`;
    const asBlob = (text) => URL.createObjectURL(new Blob([text]));
    function Downloads() {
      const rendered = useMemo(() => asBlob(json("rendered blob")), []);
      return (
        <div>
          <button
            type="button"
            onClick={() => save(asBlob(json("clicked blob")), "clicked")}
          >
            Blob
          </button>
          <button
            type="button"
            onClick={() => save(asData(json("clicked data")), "data")}
          >
            Data
          </button>
          <button
            type="button"
            onClick={() => save(asBlob(json("dispatched blob")), "dispatched")}
          >
            Dispatched
          </button>
          <button
            type="button"
            onClick={() => window.open(asBlob(json("opened blob")))}
          >
            Opened
          </button>
          <button
            type="button"
            onClick={() => window.open(` ${asBlob(json("spaced blob"))}`)}
          >
            Spaced
          </button>
          <button
            type="button"
            onClick={() => {
              const link = document.createElement("a");
              link.setAttribute("href", `\n${asData(json("spaced data"))}`);
              link.click();
            }}
          >
            Spaced link
          </button>
          <a href={rendered} download="rendered.json">
            Rendered blob
          </a>
          <a href={asBase64(json("rendered base64"))} download="base64.json">
            Rendered data
          </a>
          <span
            style={{ backgroundImage: `url(${asData(json("style data"))})` }}
          />
        </div>
      );
    }
    await sweep("/", Downloads, signal);
    const { files } = await handedOver();
    const labels = files.map(({ text }) => JSON.parse(text).label);
    expect([...new Set(labels)].sort()).toEqual([
      "clicked blob",
      "clicked data",
      "dispatched blob",
      "opened blob",
      "rendered base64",
      "rendered blob",
      "spaced blob",
      "spaced data",
      "style data",
    ]);
  }, 120_000);

  it("catches every request a page makes and every page it opens without a link", async ({
    signal,
  }) => {
    function Requests() {
      return (
        <button
          type="button"
          onClick={() => {
            fetch("https://example.test/fetch");
            const request = new XMLHttpRequest();
            request.open("GET", "https://example.test/xhr");
            request.send();
            new WebSocket("wss://example.test/socket");
            new EventSource("https://example.test/events");
            navigator.sendBeacon("https://example.test/beacon");
            window.open("https://github.com/PolicyEngine");
          }}
        >
          Load
        </button>
      );
    }
    const { requests, links } = await sweep("/", Requests, signal);
    expect([...new Set(requests)]).toEqual([
      "https://example.test/fetch",
      "https://example.test/xhr",
      "wss://example.test/socket",
      "https://example.test/events",
      "https://example.test/beacon",
    ]);
    expect([...links].filter(linksRetiredPage)).toEqual([
      "https://github.com/PolicyEngine",
    ]);
    expect(
      [
        `${STUDY_URL}/data/uprating_analysis.csv`,
        `${STUDY_URL}/data/missing.csv`,
        "https://raw.githubusercontent.com/PolicyEngine/ai-inequality/main/public/data/uprating_analysis.csv",
      ].map(servesFile),
    ).toEqual([true, false, false]);
  }, 120_000);

  it("resolves the home page's relative links without a trailing slash, as policyengine.org serves it", async ({
    signal,
  }) => {
    function Home() {
      return <a href="research">Research</a>;
    }
    expect(
      [...(await sweep("/", Home, signal)).links].filter(linksRetiredPage),
    ).toEqual(["https://policyengine.org/us/research"]);
  }, 120_000);

  it("tells a link into a page the test renders from one into a state the sweep never reached", () => {
    expect(
      [
        `${STUDY_URL}`,
        `${STUDY_URL}/`,
        `${STUDY_URL}/research`,
        `${STUDY_URL}/research/`,
        `${STUDY_URL}/income-shift?country=uk`,
        "https://www.policyengine.org/uk/ai-inequality/income-shift",
        `${STUDY_URL}/references#bibtex`,
        `${STUDY_URL}/data/uprating_analysis.csv`,
        `${STUDY_URL}/ai-inequality`,
        "https://policyengine.org/us/research",
        `${STUDY_URL}/?sources=all`,
        `${STUDY_URL}/income-shift?country=ca`,
        `${STUDY_URL}/income-shift?country=uk&tab=2`,
        `${STUDY_URL}/research/data-sources`,
        `${STUDY_URL}/data/uprating_analysis.csv?v=2`,
      ].map(opensUnrenderedPage),
    ).toEqual([
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      true,
      true,
      true,
      true,
      false,
    ]);
  });

  it("flags code that could show a visitor what the sweep never reaches", () => {
    const flags = (source, path = "src/components/Example.jsx") =>
      unsweptBehavior(path, source).map((finding) =>
        finding.replace(/^[^:]+:\d+: /, ""),
      );
    expect([
      flags("setTimeout(() => show(true), 300);"),
      flags('const Section = React.lazy(() => import("./Section"));'),
      flags(
        "const Page = () => <Suspense fallback={null}><Section /></Suspense>;",
      ),
      flags("Promise.resolve().then(show);"),
      flags("async function load() { await wait(); }"),
      flags(
        'fetch(withBasePath("/data/x.csv")).then((r) => r.text()).catch(fail);',
      ),
      flags("const pick = (event) => show(event.target.dataset.detail);"),
      flags("const pick = (event) => show(event.target.value);"),
      flags(
        "const Tab = () => <button onKeyDown={nav.keyDownHandler(set)} onClick={pick} />;",
      ),
      flags("const Tab = () => <button onKeyUp={pick} />;"),
      flags('const Link = () => <a href="/x" onClick={show}>x</a>;'),
      flags(
        'const Link = () => <a href="/x" onClick={(e) => e.stopPropagation()}>x</a>;',
      ),
      flags(
        'const View = () => <Routes><Route path="x" element={<X />} /></Routes>;',
      ),
      flags(
        'const View = () => <Routes><Route path="x" element={<X />} /></Routes>;',
        APP,
      ),
      flags('window.location.href = "https://github.com/PolicyEngine";'),
      flags("const tab = useLocation().hash;"),
      flags('window.addEventListener("scroll", show);'),
      flags(
        'const App = dynamic(() => import("./App"), { ssr: false });',
        "src/ClientAppRouter.jsx",
      ),
      flags("const options = { lazy: true, hash: 1 };"),
      flags("const Page = () => <p>We await a lazy promise.</p>;"),
      flags("eval(code);"),
      flags("const run = new Function(code);"),
      flags("const options = { eval: 1 };"),
    ]).toEqual([
      ["defers rendering (setTimeout)"],
      ["defers rendering (lazy)", "defers rendering (import())"],
      ["defers rendering (Suspense)", "defers rendering (Suspense)"],
      ["defers rendering (a promise)", "defers rendering (Promise)"],
      ["defers rendering (async)", "defers rendering (async)"],
      [],
      ["reads more of an event's target than the sweep sets"],
      [],
      [],
      ["handles an event the sweep never fires (onKeyUp)"],
      ["a link handles an event, and the sweep never works links"],
      [],
      [
        "routes outside App.jsx (Routes)",
        "routes outside App.jsx (Routes)",
        "routes outside App.jsx (Route)",
      ],
      [],
      ["navigates without a link (location.href)"],
      ["reacts to input the sweep never gives (hash)"],
      ["reacts to input the sweep never gives (addEventListener)"],
      [],
      [],
      [],
      ["runs code from a string (eval)"],
      ["runs code from a string (Function)"],
      [],
    ]);
  });

  it("lets only the listed page's generateMetadata be async, and only while the page is exactly as listed", () => {
    const PAGE = "app/[[...slug]]/page.jsx";
    const flags = (source, path = PAGE) =>
      unsweptBehavior(path, source).map((finding) =>
        finding.replace(/^[^:]+:\d+: /, ""),
      );
    const deferred = (count) => Array(count).fill("defers rendering (async)");
    const [{ file: LISTED }] = EXPORT_TIME_ASYNC;
    const METADATA =
      'export async function generateMetadata({ params }) {\n  const { slug } = await params;\n  return routeMetadata(slug?.join("/") ?? "");\n}';
    const ONE_LINE =
      'export async function generateMetadata({ params }) { const { slug } = await params; return routeMetadata(slug?.join("/") ?? ""); }';
    const IMPORT =
      'import { routeMetadata } from "../../src/utils/routeMetadata";';
    expect(LISTED).toContain(METADATA);
    expect(LISTED).toContain(IMPORT);
    // The listed page with its export replaced.
    const withExport = (code) => LISTED.replace(METADATA, code);
    // Round 3's probe, which passed the earlier exemption: an eval appended to
    // the page reassigns the export during the build only, without naming it.
    const BUILD_ONLY_EVAL =
      'if (typeof window === "undefined")\n  eval(\'generateMetadata = async () => ({ title: ["Built on Pop", "ulace"].join("") })\');';
    // Round 2's probe, which passed the text-matching exemption before that:
    // an altered export after a line break that espree counts and a split on
    // "\n" doesn't, padded to the listed export's length, with the listed
    // export at the start of the next "\n" line, inside a string. Both
    // altered exports build a retired name the raw scan can't read.
    const ALTERED =
      'export async function generateMetadata({ params }) { await 0; return { title: ["Built on Pop", "ulace"].join("") };';
    const behindBreak = (lineBreak) =>
      withExport(
        `${lineBreak}${ALTERED.padEnd(ONE_LINE.length - 1)}} const copy = \`\n${ONE_LINE}\`;`,
      );
    // The live page is the listed page.
    expect(flags(read(PAGE))).toEqual([]);
    expect([
      flags(LISTED),
      // Git may check the page out with "\r\n".
      flags(LISTED.replaceAll("\n", "\r\n")),
      flags(LISTED, "src/components/Example.jsx"),
      // A JSX pragma, which would change the module the build compiles JSX
      // against, though the code is unchanged.
      flags(`/** @jsxImportSource ../../src/elsewhere */\n${LISTED}`),
      // Same code, other spacing.
      flags(withExport(ONE_LINE)),
      flags(`${LISTED}\n${BUILD_ONLY_EVAL}`),
      flags(behindBreak("\u2028")),
      flags(behindBreak("\u2029")),
      flags(behindBreak("\r")),
      flags(withExport(ONE_LINE.replace("return", "await 0; return"))),
      // A line break after return returns nothing.
      flags(withExport(METADATA.replace("return ", "return\n"))),
      flags(`${LISTED}\nconst Probe = generateMetadata;`),
      flags(LISTED.replace('"../../src/utils/routeMetadata"', '"./elsewhere"')),
      flags(
        LISTED.replace(
          IMPORT,
          'import "../../src/utils/routeMetadata";\nconst routeMetadata = () => ({ title: ["Built on Pop", "ulace"].join("") });',
        ),
      ),
      flags(LISTED.replace('"budget-lab",', '"budget-lab",\n  "extra",')),
      flags(
        `${LISTED}\nexport async function generateViewport() { await wait(); }`,
      ),
      flags(
        LISTED.replace(
          "export default function Page()",
          "export default async function Page()",
        ),
      ),
    ]).toEqual([
      [],
      [],
      deferred(2),
      deferred(2),
      deferred(2),
      [...deferred(2), "runs code from a string (eval)"],
      deferred(2),
      deferred(2),
      deferred(2),
      deferred(3),
      deferred(2),
      deferred(2),
      deferred(2),
      deferred(2),
      deferred(2),
      deferred(4),
      deferred(3),
    ]);
  });

  it("knows plain data from objects that hide keys", () => {
    const hidden = Object.assign(Object.create({ abstract: "x" }), {
      title: "t",
    });
    const getter = Object.defineProperty({}, "title", {
      enumerable: true,
      get: () => "t",
    });
    const unlisted = Object.defineProperty({}, "title", { value: "t" });
    expect(
      [
        { title: "t", images: [{ url: "u", width: 1 }] },
        {},
        hidden,
        { openGraph: hidden },
        getter,
        unlisted,
        { [Symbol("s")]: 1 },
        { make: () => 1 },
      ].map(isPlainData),
    ).toEqual([true, true, false, false, false, false, false, false]);
    // An enumerable key added to Object.prototype, which every object and
    // array inherits. Nothing else runs while it is there.
    Object.defineProperty(Object.prototype, "abstract", {
      configurable: true,
      enumerable: true,
      value: "x",
      writable: true,
    });
    let inherited;
    try {
      inherited = [{ title: "t" }, ["t"]].map(isPlainData);
    } finally {
      delete Object.prototype.abstract;
    }
    expect(inherited).toEqual([false, false]);
    expect(isPlainData({ title: "t" })).toBe(true);
  });

  it("keeps retired names out of every route's head tags", async () => {
    // The page's own export, for every route the page exports.
    const tags = await Promise.all(
      catchAllPage
        .generateStaticParams()
        .map(async (params) => [
          `/${params.slug.join("/")}`,
          await catchAllPage.generateMetadata({
            params: Promise.resolve(params),
          }),
        ]),
    );
    // Every app route, plus UK copies of some (app/[[...slug]]/page.jsx),
    // each of an app route.
    const paths = tags.map(([path]) => path);
    expect(paths.filter((path) => !path.startsWith("/uk/")).sort()).toEqual(
      ROUTES.map(({ path }) => path).sort(),
    );
    expect(
      paths
        .filter((path) => path.startsWith("/uk/"))
        .filter(
          (path) => !ROUTES.some((route) => route.path === path.slice(3)),
        ),
    ).toEqual([]);
    // At least one route builds tags of its own, so the check reads something.
    expect(tags.some(([, metadata]) => Object.keys(metadata).length)).toBe(
      true,
    );
    // So JSON.stringify sees every key Next.js reads.
    expect(
      tags
        .filter(([, metadata]) => !isPlainData(metadata))
        .map(([path]) => path),
    ).toEqual([]);
    expect(
      tags
        .filter(([, metadata]) => showsRetiredName(JSON.stringify(metadata)))
        .map(([path]) => path),
    ).toEqual([]);
    expect(
      showsRetiredName(JSON.stringify({ title: "Built on Populace" })),
    ).toBe(true);
  });

  // The pages and page payloads next build writes, read as the build wrote
  // them. This sees what the tests above can't: code that runs differently in
  // the build than under Vitest, such as a branch on NODE_ENV or another
  // environment variable, and anything Next.js adds to the head tags. What
  // only the browser renders comes from the bundle, which the sweep reads.
  // The GitHub Pages job in .github/workflows/deploy.yml runs this test by
  // its name on the pages it uploads, so rename both together.
  it.skipIf(!BUILT_PAGES && !process.env.CI)(
    "keeps retired names out of every page the export writes",
    () => {
      expect(
        BUILT_PAGES,
        "build the export (bun run build) first",
      ).not.toBeNull();
      // Every route's page is there, and the build is one with link previews.
      expect(
        ROUTES.map(
          ({ path }) => `${OUT}/${path.replace(/^\//, "") || "index"}.html`,
        ).filter((path) => !BUILT_PAGES.includes(path)),
      ).toEqual([]);
      expect(read(`${OUT}/policy-analysis.html`)).toContain(
        'property="og:image"',
      );
      const exportedPaper = `${OUT}/paper/web/index.html`;
      expect(BUILT_PAGES).toContain(exportedPaper);
      expect(read(exportedPaper)).toBe(read(PAPER_HTML));
      expect(
        BUILT_PAGES.filter((path) => {
          const text = read(path);
          return (
            showsRetiredName(text) ||
            (MARKUP.test(path) && markupShowsRetiredName(text))
          );
        }),
      ).toEqual([]);
    },
  );

  // The longest sweeps take about 30 seconds alone and several minutes on a
  // loaded machine.
  it.for(PAGES)(
    "$label shows none in any state and links no page that does",
    async ({ entry, View, study }, { signal }) => {
      // Pages take their country and the base of the files they ask for from
      // the browser's path, so a sweep at the UK address puts the browser
      // there.
      if (study !== STUDY_URL) {
        const before = window.location.href;
        window.history.replaceState(
          null,
          "",
          `${new URL(study).pathname}${entry}`,
        );
        onTestFinished(() => window.history.replaceState(null, "", before));
      }
      const { text, shown, links, studyLinks, requests, fields } = await sweep(
        entry,
        View,
        signal,
        study,
      );
      expect(text.length).toBeGreaterThan(200);
      expect([...shown]).toEqual([]);
      expect([...links].filter(linksRetiredPage)).toEqual([]);
      expect([...studyLinks].filter(opensUnrenderedPage)).toEqual([]);
      expect(requests.filter((url) => !servesFile(url))).toEqual([]);
      expect([...fields]).toEqual([]);
      expect((await handedOver()).shown).toEqual([]);
    },
    600_000,
  );

  it("reads the file a download hands over, such as the references' BibTeX", async ({
    signal,
  }) => {
    const references = ROUTES.find(({ path }) => path === "/references");
    await sweep("/references", references.View, signal);
    const { files, shown } = await handedOver();
    expect(files.length).toBeGreaterThan(0);
    expect(files[0].text.length).toBeGreaterThan(1000);
    expect(shown).toEqual([]);
  }, 120_000);

  it("shows none in the shared header and footer in any state, which link only the known pages that do", async ({
    signal,
  }) => {
    // app/layout.jsx wraps every page in the US shell.
    expect(
      [
        ...read("app/layout.jsx").matchAll(
          /<PolicyEngineShell\b[^>]*?\bcountry="(\w+)"/g,
        ),
      ].map(([, country]) => country),
    ).toEqual(["us"]);
    const Shell = () => (
      <PolicyEngineShell country="us">
        <p>Page</p>
      </PolicyEngineShell>
    );
    const { shown, links, requests } = await sweep("/", Shell, signal);
    expect([...shown]).toEqual([]);
    expect([...links].filter(linksRetiredPage).sort()).toEqual(
      SHELL_LINKS_TO_RETIRED_PAGES,
    );
    expect(requests.filter((url) => !servesFile(url))).toEqual([]);
    expect((await handedOver()).shown).toEqual([]);
  }, 120_000);

  it("stays out of the generated memo", () => {
    expect(memoMarkdown.length).toBeGreaterThan(1000);
    expect(normalize(memoMarkdown)).not.toMatch(RETIRED);
  });

  it("stays out of site code, copy and text assets", () => {
    expect(
      siteText.filter((path) => {
        const text = sourceText(path);
        return (
          showsRetiredName(text) ||
          (MARKUP.test(path) && markupShowsRetiredName(text))
        );
      }),
    ).toEqual([]);
  });

  it("stays out of everything the site serves", () => {
    expect(
      ["public", "src", "app"].flatMap((dir) => symlinksUnder(dir)),
    ).toEqual([]);
    expect(servedFiles.filter((path) => showsRetiredName(path))).toEqual([]);
    expect(
      [...publicFiles, ...siteFiles].filter(
        (path) => isUnreadable(path) && !CHECKED_DOCUMENTS.includes(path),
      ),
    ).toEqual([]);
    expect(
      publicText.filter((path) => {
        const text = read(path);
        return (
          showsRetiredName(text) ||
          (MARKUP.test(path) && markupShowsRetiredName(text))
        );
      }),
    ).toEqual([]);
  });

  it("links only the two cited repositories that show one, only in the paper's bibliography", () => {
    const sources = new Set([
      ...siteText,
      ...pathsUnder("src/data"),
      ...publicText,
    ]);
    const found = {};
    for (const path of sources) {
      const urls = [...new Set(linksIn(path))].filter(linksRetiredPage);
      if (urls.length) found[path] = urls.sort();
    }
    expect(found).toEqual({
      [PAPER_HTML]: Object.values(PAPER_CITATIONS).sort(),
    });
    const paper = new DOMParser().parseFromString(read(PAPER_HTML), "text/html");
    const citations = [...paper.querySelectorAll("a[href]")]
      .filter((link) => linksRetiredPage(link.href))
      .map((link) => [link.closest(".csl-entry")?.id, link.href]);
    expect(citations.sort()).toEqual(
      Object.entries(PAPER_CITATIONS)
        .map(([key, url]) => [`ref-${key}`, url])
        .sort(),
    );
  });

  // A page shows only what the bundle holds or what it fetches, and the tests
  // above read both.
  it("fetches only files that public/ serves", () => {
    expect(
      fetchProblems(new Map(siteCode.map((path) => [path, read(path)]))),
    ).toEqual([]);
  });

  // The sweep renders each page, works it and records each state at once.
  // Code that changes a page later, or on input the sweep never gives, could
  // show a visitor a state the sweep never reached.
  it("shows nothing the sweep can't reach", () => {
    const running = runningModules();
    // The pages reach the router app and every view it routes to.
    expect(
      [
        APP,
        ...ROUTES.map(({ View }) =>
          Object.keys(VIEW_MODULES)
            .find((module) => VIEW_MODULES[module].default === View)
            .replace(/^\.\//, "src/"),
        ),
      ].filter((path) => !running.has(path)),
    ).toEqual([]);
    expect(
      Object.keys(ALLOWED_UNSWEPT).filter((path) => !running.has(path)),
    ).toEqual([]);
    const kinds = (findings) =>
      findings.map((finding) => finding.replace(/^[^:]+:\d+: /, "")).sort();
    expect(
      [...running].flatMap((path) => {
        const found = unsweptBehavior(path, read(path));
        const allowed = ALLOWED_UNSWEPT[path];
        if (!allowed) return found;
        const expected = [...allowed].sort();
        const actual = kinds(found);
        return JSON.stringify(actual) === JSON.stringify(expected)
          ? []
          : [
              `${path}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`,
            ];
      }),
    ).toEqual([]);
  });

  it("reads frozen ids only where a page labels them", () => {
    const keys = new Set();
    const collect = (value, key) => {
      if (typeof value === "string") {
        if (showsRetiredName(value)) keys.add(key);
      } else if (Array.isArray(value)) {
        value.forEach((item) => collect(item, key));
      } else if (value && typeof value === "object") {
        Object.entries(value).forEach(([k, v]) => collect(v, k));
      }
    };
    pathsUnder("src/data")
      .filter((path) => path.endsWith(".json"))
      .forEach((path) => collect(JSON.parse(read(path))));

    const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const keyPattern = (key) => new RegExp(`\\b${escape(key)}\\b`);
    const allowed = (path, key) =>
      ALLOWED_READS.some((entry) => entry.path === path && entry.key === key);
    const reads = siteText
      .filter((path) => !path.startsWith("src/data/"))
      .flatMap((path) => {
        const code = read(path);
        return [...keys]
          .filter((key) => keyPattern(key).test(code) && !allowed(path, key))
          .map((key) => `${path}: ${key}`);
      });
    expect(reads).toEqual([]);

    // Each allowed key appears only inside its call, so the page prints the
    // label and never the id.
    for (const { path, key, call } of ALLOWED_READS) {
      const code = read(path);
      const mentions = code.split(keyPattern(key)).length - 1;
      const calls = code.split(call).length - 1;
      expect(`${path}: ${key} x${mentions}`).toBe(`${path}: ${key} x${calls}`);
    }
  });
});
