import { readFileSync } from "node:fs";

import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import Papa from "papaparse";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { withBasePath } from "../utils/basePath";
import {
  POLICYENGINE_US_SNAPSHOT,
  formatReleaseMonth,
  policyengineUsSourceUrl,
} from "../utils/policyengineUsSource";
import { FORMULA_MODULE, formulaSteps } from "../utils/upratingTable";
import UpratingViewer from "./UpratingViewer";

const csv = readFileSync("public/data/uprating_analysis.csv", "utf8");
const rows = Papa.parse(csv, { header: true, skipEmptyLines: true }).data;
const urlByPath = new Map(
  rows.map((row) => [row.path, policyengineUsSourceUrl(row)]),
);
const rowByPath = new Map(rows.map((row) => [row.path, row]));
const listedFiles = new Set(
  readFileSync("tests/fixtures/policyengine-us-files.txt", "utf8")
    .split("\n")
    .filter((line) => line && !line.startsWith("#")),
);
const blobPrefix = `https://github.com/PolicyEngine/policyengine-us/blob/${POLICYENGINE_US_SNAPSHOT.commit}/`;
const formulaLines = JSON.parse(
  readFileSync("src/data/upratingFormulaLines.json", "utf8"),
).lines;
// An open card lists this many of its items; search reaches the rest.
const SHOWN_PER_CARD = 50;
// The viewer asks for the table under the bundle's commit, so a cached table
// from another release misses; the stub refuses any other URL.
const CSV_URL = withBasePath(
  `/data/uprating_analysis.csv?commit=${POLICYENGINE_US_SNAPSHOT.commit}`,
);
// The page the explorer sits on. Each test runs there, so a request relative
// to the page resolves where a browser on /research would send it.
const PAGE_PATH = withBasePath("/research");

// A request as the browser would send it: a string, URL or Request, resolved
// against the page's address, so the table's relative and absolute URLs match
// alike.
const resolved = (request) =>
  new URL(String(request?.url ?? request), window.location.href).href;
const TABLE_URL = new URL(CSV_URL, window.location.origin).href;

// What each category's card should show: how many parameters and variables the
// CSV gives it, and its parameters, then its variables, in CSV order, up to
// SHOWN_PER_CARD.
const expectedByCategory = (() => {
  const byCategory = new Map();
  for (const row of rows) {
    const category = row.uprating_category || "Unknown";
    if (!byCategory.has(category)) {
      byCategory.set(category, { parameters: [], variables: [] });
    }
    if (row.type === "parameter") byCategory.get(category).parameters.push(row);
    if (row.type === "variable") byCategory.get(category).variables.push(row);
  }
  return new Map(
    [...byCategory].map(([category, { parameters, variables }]) => [
      category,
      {
        parameters: parameters.length,
        variables: variables.length,
        paths: [...parameters, ...variables]
          .slice(0, SHOWN_PER_CARD)
          .map((row) => row.path),
      },
    ]),
  );
})();

const cards = () => [...document.querySelectorAll(".grid > .card")];
// The category a card's heading names, and the counts beside it, as in
// "214p 0v".
const categoryOf = (card) =>
  card.querySelector("h3 > span:first-child")?.textContent;
const countsOf = (card) =>
  card
    .querySelector("h3 > span:nth-child(2) > span:first-child")
    ?.textContent.match(/^(\d+)p (\d+)v$/);

const sourceLinks = (container = document.body) =>
  within(container).queryAllByRole("link", { name: /view source/i });

// Each URL the viewer fetches, resolved when it calls fetch.
let requests;

beforeEach(() => {
  window.history.replaceState(null, "", PAGE_PATH);
  requests = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request) => {
      const url = resolved(request);
      requests.push(url);
      if (url !== TABLE_URL) throw new Error(`unexpected fetch: ${url}`);
      return { ok: true, status: 200, text: async () => csv };
    }),
  );
});

// The viewer fetches nothing but the table, and the table at most once, even
// when it catches the error that the stub throws for anything else. It
// unmounts first, with the stub still in place, so a fetch it makes as it
// unmounts counts too, and a failed check here can't leave it mounted for the
// next test. The stub sees fetch alone, and nothing called after the unmount.
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
  expect(requests.filter((url) => url !== TABLE_URL)).toEqual([]);
  expect(requests.length).toBeLessThanOrEqual(1);
});

test("fetches the table once, under the pinned commit, and nothing else", async () => {
  render(<UpratingViewer />);
  await screen.findByText(/grows over time/);
  expect(requests).toEqual([TABLE_URL]);
});

test("names the release its links open", async () => {
  render(<UpratingViewer />);
  const intro = await screen.findByText(/grows over time/);
  const parameters = rows.filter((row) => row.type === "parameter").length;
  const variables = rows.filter((row) => row.type === "variable").length;
  expect(intro).toHaveTextContent(
    `Explore the values that PolicyEngine-US ${POLICYENGINE_US_SNAPSHOT.version} (${formatReleaseMonth(POLICYENGINE_US_SNAPSHOT.date)}) grows over time with indexes and projections, in ${parameters} parameter files and ${variables} input variables.`,
  );
});

test("counts what a search finds, in the singular for one", async () => {
  render(<UpratingViewer />);
  await screen.findByText(/grows over time/);
  const parameters = rows.filter((row) => row.type === "parameter").length;
  const variables = rows.filter((row) => row.type === "variable").length;
  expect(screen.getByText(/^Showing/)).toHaveTextContent(
    `Showing ${rows.length} items (${parameters} parameter files, ${variables} variables)`,
  );

  // The search reads each row's path, description and uprating, and the
  // payroll tax cap's path also appears in the wage base's uprating.
  const path = "gov.ssa.social_security.wage_base";
  const searched = (row) =>
    [row.path, row.description, row.uprating].some((text) =>
      text?.toLowerCase().includes(path),
    );
  expect(rows.filter(searched)).toHaveLength(1);
  fireEvent.change(screen.getByPlaceholderText(/search/i), {
    target: { value: path },
  });
  expect(screen.getByText(/^Showing/)).toHaveTextContent(
    `Showing 1 item (1 parameter file, 0 variables) matching "${path}"`,
  );
});

test("shows each category's card with the CSV's counts and rows, and links every item it shows to its own file, and each formula row to its lines, at the pinned commit", async () => {
  render(<UpratingViewer />);
  await screen.findByText(/grows over time/);
  expect(urlByPath.size).toBe(rows.length);

  // One card for each category, which its heading names, whatever their order.
  expect(cards().map(categoryOf).sort()).toEqual(
    [...expectedByCategory.keys()].sort(),
  );
  const cardsFor = (category) =>
    cards().filter((card) => categoryOf(card) === category);

  const problems = [];
  const seen = [];
  let itemsInCards = 0;
  for (const [category, expected] of expectedByCategory) {
    // The test finds each card by its heading before and after opening it,
    // so a card that moves when it opens is still the one it checks.
    const closed = cardsFor(category);
    const counts = closed.length === 1 ? countsOf(closed[0]) : null;
    if (!counts) {
      problems.push(`${category}: ${closed.length} cards, or no counts`);
      continue;
    }
    const [, parameters, variables] = counts;
    const items = Number(parameters) + Number(variables);
    itemsInCards += items;
    if (
      Number(parameters) !== expected.parameters ||
      Number(variables) !== expected.variables
    ) {
      problems.push(
        `${category}: counts ${parameters}p ${variables}v, not ${expected.parameters}p ${expected.variables}v`,
      );
    }

    fireEvent.click(closed[0]);
    const open = cardsFor(category);
    if (open.length !== 1) {
      problems.push(`${category}: ${open.length} cards after opening`);
      continue;
    }
    const [card] = open;
    const shown = [...card.querySelectorAll("[data-uprating-item]")];
    const shownPaths = shown.map((item) => item.dataset.upratingItem);
    if (shown.length !== Math.min(SHOWN_PER_CARD, items)) {
      problems.push(`${category}: shows ${shown.length} of ${items} items`);
    }
    if (shownPaths.join("\n") !== expected.paths.join("\n")) {
      problems.push(`${category}: shows other rows than its category's`);
    }
    // Every link in the card, whatever its text, sits in an item's block. Each
    // block holds one "View source" link, to its own file, and the block of a
    // row that a formula grows also holds one "View formula" link, to the
    // formula's lines.
    const grownByFormula = (item) =>
      formulaSteps(rowByPath.get(item.dataset.upratingItem)).length > 0;
    const expectedLinks = shown.length + shown.filter(grownByFormula).length;
    const links = card.querySelectorAll("a");
    if (links.length !== expectedLinks) {
      problems.push(
        `${category}: ${links.length} links for ${shown.length} items, not ${expectedLinks}`,
      );
    }
    for (const item of shown) {
      const path = item.dataset.upratingItem;
      const name = item.querySelector("strong")?.textContent;
      if (name !== path) problems.push(`${path}: block shows ${name}`);
      const itemLinks = [...item.querySelectorAll("a")];
      const source = sourceLinks(item);
      const formula = within(item).queryAllByRole("link", {
        name: /view formula/i,
      });
      const formulas = grownByFormula(item) ? 1 : 0;
      // Each named link must be its own anchor among the ones counted, so an
      // element that only takes the link role can't stand in for one.
      const named = new Set([...source, ...formula]);
      if (
        source.length !== 1 ||
        formula.length !== formulas ||
        itemLinks.length !== 1 + formulas ||
        named.size !== 1 + formulas ||
        ![...named].every((link) => itemLinks.includes(link))
      ) {
        problems.push(
          `${path}: ${itemLinks.length} links, ${source.length} to its source and ${formula.length} to a formula`,
        );
        continue;
      }
      const href = source[0].getAttribute("href");
      if (href !== urlByPath.get(path)) problems.push(`${path}: ${href}`);
      seen.push(href);
      if (formulas) {
        const formulaHref = formula[0].getAttribute("href");
        const expected = `${blobPrefix}${FORMULA_MODULE}#${formulaLines[path]}`;
        if (formulaHref !== expected) {
          problems.push(`${path}: formula link ${formulaHref}`);
        }
      }
    }
  }

  expect(problems).toEqual([]);
  expect(itemsInCards).toBe(rows.length);
  const outside = seen.filter(
    (href) =>
      !href.startsWith(blobPrefix) ||
      !listedFiles.has(href.slice(blobPrefix.length)),
  );
  expect(outside).toEqual([]);
});

test("links a variable to its Python file, not the parameters folder", async () => {
  render(<UpratingViewer />);
  await screen.findByText(/grows over time/);

  fireEvent.change(screen.getByPlaceholderText(/search/i), {
    target: { value: "household_weight" },
  });
  fireEvent.click(document.querySelector(".grid > .card"));

  expect(sourceLinks().map((link) => link.getAttribute("href"))).toEqual([
    `${blobPrefix}policyengine_us/variables/household/demographic/weights/household_weight.py`,
  ]);
});

// The committed line ranges come from the generator, whose --check rebuilds
// them from the pinned source; this test checks the links the page builds.
test("links each formula-grown parameter to its committed line range", async () => {
  const formulaRows = rows.filter((row) => formulaSteps(row).length);
  expect(formulaRows.length).toBeGreaterThan(0);
  expect(listedFiles.has(FORMULA_MODULE)).toBe(true);

  render(<UpratingViewer />);
  await screen.findByText(/grows over time/);
  const search = screen.getByPlaceholderText(/search/i);
  const problems = [];
  for (const row of formulaRows) {
    fireEvent.change(search, { target: { value: row.path } });
    const card = cards().find(
      (element) => categoryOf(element) === row.uprating_category,
    );
    if (!card) {
      problems.push(`${row.path}: no ${row.uprating_category} card`);
      continue;
    }
    if (!card.classList.contains("expanded")) fireEvent.click(card);
    // Each link sits in its item's block, beside the item's name.
    const hrefs = within(card)
      .queryAllByRole("link", { name: /view formula/i })
      .filter(
        (link) =>
          link.parentElement.querySelector("strong").textContent === row.path,
      )
      .map((link) => link.getAttribute("href"));
    const expected = `${blobPrefix}${FORMULA_MODULE}#${formulaLines[row.path]}`;
    if (!formulaLines[row.path] || hrefs.join() !== expected) {
      problems.push(`${row.path}: ${hrefs.join(", ") || "no formula link"}`);
    }
  }
  expect(problems).toEqual([]);
});

test("shows a table its parent hands it, without a fetch of its own", () => {
  render(<UpratingViewer table={{ rows, loading: false, error: null }} />);
  expect(screen.getByText(/grows over time/)).toBeTruthy();
  expect(screen.getByText(/^Showing/)).toHaveTextContent(
    `Showing ${rows.length} items`,
  );
  expect(fetch).not.toHaveBeenCalled();
});
