import { readFileSync } from "node:fs";

import { fireEvent, render, screen, within } from "@testing-library/react";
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

// What each card should show, in card order: its category's parameters, then
// its variables, in CSV order, up to SHOWN_PER_CARD.
const expectedCards = (() => {
  const byCategory = new Map();
  for (const row of rows) {
    const category = row.uprating_category || "Unknown";
    if (!byCategory.has(category)) {
      byCategory.set(category, { parameters: [], variables: [] });
    }
    if (row.type === "parameter") byCategory.get(category).parameters.push(row);
    if (row.type === "variable") byCategory.get(category).variables.push(row);
  }
  return [...byCategory.values()].map(({ parameters, variables }) =>
    [...parameters, ...variables]
      .slice(0, SHOWN_PER_CARD)
      .map((row) => row.path),
  );
})();

const sourceLinks = (container = document.body) =>
  within(container).queryAllByRole("link", { name: /view source/i });

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) => {
      if (url !== CSV_URL) throw new Error(`unexpected fetch: ${url}`);
      return { ok: true, status: 200, text: async () => csv };
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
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

test("links every item it shows to its own file, and each formula row to its lines, at the pinned commit", async () => {
  render(<UpratingViewer />);
  await screen.findByText(/grows over time/);
  expect(urlByPath.size).toBe(rows.length);

  const cards = () => document.querySelectorAll(".grid > .card");
  expect(cards().length).toBe(expectedCards.length);

  const problems = [];
  const seen = [];
  let itemsInCards = 0;
  for (let index = 0; index < cards().length; index += 1) {
    // A card's header counts its parameters and variables, as in "214p 0v".
    const heading = cards()[index].querySelector("h3").textContent;
    const [, parameters, variables] = heading.match(/(\d+)p (\d+)v/);
    const items = Number(parameters) + Number(variables);
    itemsInCards += items;

    fireEvent.click(cards()[index]);
    const card = cards()[index];
    const shown = [...card.querySelectorAll("[data-uprating-item]")];
    const shownPaths = shown.map((item) => item.dataset.upratingItem);
    if (shown.length !== Math.min(SHOWN_PER_CARD, items)) {
      problems.push(`${heading}: shows ${shown.length} of ${items} items`);
    }
    if (shownPaths.join("\n") !== expectedCards[index].join("\n")) {
      problems.push(`${heading}: shows other rows than the CSV's`);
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
        `${heading}: ${links.length} links for ${shown.length} items, not ${expectedLinks}`,
      );
    }
    // Query each role once per card, then check each item's links.
    const sources = sourceLinks(card);
    const formulasInCard = within(card).queryAllByRole("link", {
      name: /view formula/i,
    });
    for (const item of shown) {
      const path = item.dataset.upratingItem;
      const name = item.querySelector("strong")?.textContent;
      if (name !== path) problems.push(`${path}: block shows ${name}`);
      const itemLinks = item.querySelectorAll("a");
      const source = sources.filter((link) => item.contains(link));
      const formula = formulasInCard.filter((link) => item.contains(link));
      const formulas = grownByFormula(item) ? 1 : 0;
      if (
        source.length !== 1 ||
        formula.length !== formulas ||
        itemLinks.length !== 1 + formulas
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
    const card = [...document.querySelectorAll(".grid > .card")].find(
      (element) =>
        element.querySelector("h3 > span").textContent ===
        row.uprating_category,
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
