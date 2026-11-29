import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import fc from "fast-check";
import Papa from "papaparse";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { UPRATING_COLUMNS, parseUpratingTable } from "../utils/upratingTable";
import UpratingViewer from "./UpratingViewer";

// Category names that a plain object answers for before any row sets them:
// keys Object.prototype holds, its __proto__ accessor, and "all", which the
// category filter once used for its own "All categories" option.
const NAMES = [
  "constructor",
  "__proto__",
  "toString",
  "hasOwnProperty",
  "valueOf",
  "all",
];

const NAMED_PATHS = ["gov.test.named.amount", "named_test_income"];

// A table parseUpratingTable accepts: a parameter file and a variable in the
// named category, and a parameter file in a category of the committed table.
// Only the named category's rows contain "named".
function csvWith(category) {
  return Papa.unparse(
    [
      {
        type: "parameter",
        uprating_category: category,
        path: NAMED_PATHS[0],
        file_path: "gov/test/named/amount.yaml",
        uprating: "gov.bls.cpi.cpi_u",
        description: "An amount in the named category",
      },
      {
        type: "variable",
        uprating_category: category,
        path: NAMED_PATHS[1],
        file_path: "household/income/named_test_income.py",
        uprating: "gov.bls.cpi.cpi_u",
        description: "",
      },
      {
        type: "parameter",
        uprating_category: "CPI-U",
        path: "gov.test.other.amount",
        file_path: "gov/test/other/amount.yaml",
        uprating: "gov.bls.cpi.cpi_u",
        description: "An amount in another category",
      },
    ],
    { columns: UPRATING_COLUMNS },
  );
}

const cards = () => [...document.querySelectorAll(".grid > .card")];
const heading = (card) => card.querySelector("h3 > span").textContent;
// A card's header counts its parameter files and variables, as in "1p 1v".
const counts = (card) =>
  card.querySelector("h3 > span:nth-of-type(2) > span").textContent;
const cardNamed = (name) => cards().find((card) => heading(card) === name);
const showing = () => screen.getByText(/^Showing/).textContent;
const filter = () => screen.getByLabelText(/filter by category/i);

afterEach(() => {
  vi.unstubAllGlobals();
});

describe.each(NAMES)("a category named %s", (name) => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        text: async () => csvWith(name),
      })),
    );
  });

  test("is a category a valid table can hold", () => {
    const rows = parseUpratingTable(csvWith(name));
    expect(
      rows
        .filter((row) => row.uprating_category === name)
        .map((row) => row.path),
    ).toEqual(NAMED_PATHS);
  });

  test("gets its own card, which opens to its rows", async () => {
    render(<UpratingViewer />);
    await screen.findByText(/grows over time/);

    expect(cards().map(heading)).toEqual([name, "CPI-U"]);
    expect(counts(cardNamed(name))).toBe("1p 1v");
    expect(showing()).toBe("Showing 3 items (2 parameter files, 1 variable)");

    fireEvent.click(cardNamed(name));
    const items = [...cardNamed(name).querySelectorAll("[data-uprating-item]")];
    expect(items.map((item) => item.dataset.upratingItem)).toEqual(NAMED_PATHS);
  });

  test("is the only card its filter option shows", async () => {
    render(<UpratingViewer />);
    await screen.findByText(/grows over time/);

    const option = within(filter()).getByRole("option", {
      name: `${name} (2)`,
    });
    fireEvent.change(filter(), { target: { value: option.value } });
    expect(cards().map(heading)).toEqual([name]);
    expect(showing()).toBe("Showing 2 items (1 parameter file, 1 variable)");

    const all = within(filter()).getByRole("option", {
      name: "All categories (3 total)",
    });
    fireEvent.change(filter(), { target: { value: all.value } });
    expect(cards().map(heading)).toEqual([name, "CPI-U"]);
  });

  test("keeps its card when a search matches only its rows", async () => {
    render(<UpratingViewer />);
    await screen.findByText(/grows over time/);

    fireEvent.change(screen.getByPlaceholderText(/search/i), {
      target: { value: "named" },
    });
    expect(cards().map(heading)).toEqual([name]);
    expect(showing()).toBe(
      'Showing 2 items (1 parameter file, 1 variable) matching "named"',
    );
    expect(screen.queryByText(/matches your search/)).toBeNull();
  });
});

// Any category string a valid table can hold, the names above among them.
const categoryName = fc.oneof(
  fc.constantFrom(...NAMES, "Unknown", "CPI-U", "CBO employment income"),
  fc.string({ minLength: 1, maxLength: 12 }),
);

test("gives each category of a valid table one card that counts its rows", () => {
  fc.assert(
    fc.property(
      fc.uniqueArray(
        fc.record({
          category: categoryName,
          types: fc.array(fc.constantFrom("parameter", "variable"), {
            minLength: 1,
            maxLength: 3,
          }),
        }),
        { minLength: 1, maxLength: 4, selector: (group) => group.category },
      ),
      (groups) => {
        const table = groups.flatMap(({ category, types }, g) =>
          types.map((type, i) => ({
            type,
            uprating_category: category,
            path: `item_${g}_${i}`,
            file_path: `item_${g}_${i}.yaml`,
            uprating: "gov.bls.cpi.cpi_u",
            description: "",
          })),
        );
        // Through the CSV, so each row is one the page's parser accepts.
        const rows = parseUpratingTable(
          Papa.unparse(table, { columns: UPRATING_COLUMNS }),
        );
        try {
          render(
            <UpratingViewer table={{ rows, loading: false, error: null }} />,
          );
          expect(cards().map(heading)).toEqual(
            groups.map((group) => group.category),
          );
          groups.forEach(({ types }, g) => {
            const parameters = types.filter((t) => t === "parameter").length;
            expect(counts(cards()[g])).toBe(
              `${parameters}p ${types.length - parameters}v`,
            );
          });
          expect(within(filter()).getAllByRole("option")).toHaveLength(
            groups.length + 1,
          );
        } finally {
          cleanup();
        }
      },
    ),
    { numRuns: 60 },
  );
});
