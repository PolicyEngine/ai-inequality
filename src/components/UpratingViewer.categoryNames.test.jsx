import {
  act,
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

// A table parseUpratingTable accepts, with one row for each category given,
// in order, as a parameter file unless the type says otherwise.
function parsedTable(entries) {
  const table = entries.map((entry, i) => {
    const { category, type = "parameter" } =
      typeof entry === "string" ? { category: entry } : entry;
    return {
      type,
      uprating_category: category,
      path: `item_${i}`,
      file_path: `item_${i}.yaml`,
      uprating: "gov.bls.cpi.cpi_u",
      description: "",
    };
  });
  const rows = parseUpratingTable(
    Papa.unparse(table, { columns: UPRATING_COLUMNS }),
  );
  return { rows, loading: false, error: null };
}

// On a plain object, Object.keys lists integer-like keys first.
test("keeps the table's order for categories that look like numbers", () => {
  render(<UpratingViewer table={parsedTable(["CPI-U", "2024", "10"])} />);
  expect(cards().map(heading)).toEqual(["CPI-U", "2024", "10"]);

  fireEvent.change(screen.getByPlaceholderText(/search/i), {
    target: { value: "item_" },
  });
  expect(cards().map(heading)).toEqual(["CPI-U", "2024", "10"]);
});

test("goes back to all categories when a new table drops the selected one", () => {
  const { rerender } = render(
    <UpratingViewer table={parsedTable(["constructor", "CPI-U"])} />,
  );
  fireEvent.change(filter(), { target: { value: "constructor" } });
  expect(cards().map(heading)).toEqual(["constructor"]);

  rerender(<UpratingViewer table={parsedTable(["CPI-U", "SNAP (CPI-U)"])} />);
  expect(filter().selectedIndex).toBe(0);
  expect(cards().map(heading)).toEqual(["CPI-U", "SNAP (CPI-U)"]);

  // A later table that holds the category again leaves it unselected.
  rerender(<UpratingViewer table={parsedTable(["constructor", "CPI-U"])} />);
  expect(filter().selectedIndex).toBe(0);
  expect(cards().map(heading)).toEqual(["constructor", "CPI-U"]);
});

test("keeps the selected category while a new table loads", () => {
  const { rerender } = render(
    <UpratingViewer table={parsedTable(["constructor", "CPI-U"])} />,
  );
  fireEvent.change(filter(), { target: { value: "constructor" } });

  rerender(<UpratingViewer table={{ rows: [], loading: true, error: null }} />);
  expect(screen.getByText("Loading the uprating table…")).toBeTruthy();

  rerender(<UpratingViewer table={parsedTable(["CPI-U", "constructor"])} />);
  expect(filter().value).toBe("constructor");
  expect(cards().map(heading)).toEqual(["constructor"]);
});

// "CPI-U" also names a category, and " CPI-U " differs from it only in its
// spaces, so neither the "All categories" value nor a trimmed option value
// can stand in for a category.
test("shows only the card each option names, spaces included", () => {
  render(
    <UpratingViewer table={parsedTable(["CPI-U", " CPI-U ", " CPI-U "])} />,
  );
  const option = (value) =>
    [...filter().options].find((candidate) => candidate.value === value);

  for (const [name, tally] of [
    ["CPI-U", "1p 0v"],
    [" CPI-U ", "2p 0v"],
  ]) {
    expect(option(name)).toBeDefined();
    fireEvent.change(filter(), { target: { value: name } });
    expect(filter().value).toBe(name);
    expect(cards().map(heading)).toEqual([name]);
    expect(cards().map(counts)).toEqual([tally]);
  }
});

// A JavaScript string, and so a category, can hold half of a surrogate pair.
test("gives categories that are lone surrogates their own cards", () => {
  const names = ["\ud800", "CPI-U", "\udc00"];
  render(<UpratingViewer table={parsedTable(names)} />);
  expect(cards().map(heading)).toEqual(names);

  for (const name of names) {
    fireEvent.change(filter(), { target: { value: name } });
    expect(filter().value).toBe(name);
    expect(cards().map(heading)).toEqual([name]);
  }

  fireEvent.click(cardNamed("\udc00"));
  expect(
    [...cardNamed("\udc00").querySelectorAll("[data-uprating-item]")].map(
      (item) => item.dataset.upratingItem,
    ),
  ).toEqual(["item_2"]);
});

// When the parent stops handing over a table, the viewer fetches its own. The
// filter keeps its selection through the fetch.
test("keeps the selected category when the viewer starts its own fetch", async () => {
  let respond;
  vi.stubGlobal(
    "fetch",
    vi.fn(
      () =>
        new Promise((resolve) => {
          respond = resolve;
        }),
    ),
  );
  const { rerender } = render(
    <UpratingViewer table={parsedTable(["constructor", "CPI-U"])} />,
  );
  fireEvent.change(filter(), { target: { value: "constructor" } });
  expect(fetch).not.toHaveBeenCalled();

  rerender(<UpratingViewer />);
  expect(screen.getByText("Loading the uprating table…")).toBeTruthy();
  expect(fetch).toHaveBeenCalledTimes(1);

  await act(async () => {
    respond({ ok: true, status: 200, text: async () => csvWith("constructor") });
  });
  expect(filter().value).toBe("constructor");
  expect(cards().map(heading)).toEqual(["constructor"]);
});

// Each time the parent stops handing over a table, the viewer fetches again,
// and it shows loading until that fetch ends, not the table an earlier one
// loaded.
test("keeps the selected category through a second fetch of its own", async () => {
  const respond = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(
      () =>
        new Promise((resolve) => {
          respond.push(resolve);
        }),
    ),
  );
  const loaded = (category) => ({
    ok: true,
    status: 200,
    text: async () => csvWith(category),
  });

  const { rerender } = render(<UpratingViewer />);
  await act(async () => {
    respond[0](loaded("SNAP (CPI-U)"));
  });
  expect(cards().map(heading)).toEqual(["SNAP (CPI-U)", "CPI-U"]);

  rerender(<UpratingViewer table={parsedTable(["constructor", "CPI-U"])} />);
  fireEvent.change(filter(), { target: { value: "constructor" } });

  rerender(<UpratingViewer />);
  expect(screen.getByText("Loading the uprating table…")).toBeTruthy();
  expect(fetch).toHaveBeenCalledTimes(2);

  await act(async () => {
    respond[1](loaded("constructor"));
  });
  expect(filter().value).toBe("constructor");
  expect(cards().map(heading)).toEqual(["constructor"]);
});

// The grid keeps the table's order. The filter lists CBO income categories
// first, then the rest by row count, so its order here differs from the
// table's, from row count alone and from CBO categories first alone.
test("orders the filter's options by CBO income first, then row count", () => {
  render(
    <UpratingViewer
      table={parsedTable([
        "CPI-U",
        "CBO net capital gains",
        "SNAP (CPI-U)",
        { category: "SNAP (CPI-U)", type: "variable" },
        "CBO employment income",
        "CPI-U",
        { category: "SNAP (CPI-U)", type: "variable" },
        "CBO employment income",
      ])}
    />,
  );
  expect(cards().map(heading)).toEqual([
    "CPI-U",
    "CBO net capital gains",
    "SNAP (CPI-U)",
    "CBO employment income",
  ]);
  const [, ...options] = filter().options;
  expect(options.map((option) => option.textContent)).toEqual([
    "CBO employment income (2)",
    "CBO net capital gains (1)",
    "SNAP (CPI-U) (3)",
    "CPI-U (2)",
  ]);
});

// Category strings a valid table can hold: the names above, names that look
// like numbers, lone surrogates, and strings of printable ASCII or of any
// Unicode scalar value.
const categoryName = fc.oneof(
  fc.constantFrom(
    ...NAMES,
    "Unknown",
    "CPI-U",
    "CBO employment income",
    "0",
    "10",
    "2024",
    "\ud800",
    "\udc00",
  ),
  fc.string({ minLength: 1, maxLength: 12 }),
  fc.string({ unit: "binary", minLength: 1, maxLength: 12 }),
);

test("gives each category of a valid table its own card and filter option", () => {
  fc.assert(
    fc.property(
      fc.array(
        fc.record({
          category: categoryName,
          type: fc.constantFrom("parameter", "variable"),
        }),
        { minLength: 1, maxLength: 8 },
      ),
      (entries) => {
        const table = parsedTable(entries);
        // Each category's rows, in the order the table first names it.
        const expected = new Map();
        for (const row of table.rows) {
          const rows = expected.get(row.uprating_category) ?? [];
          expected.set(row.uprating_category, [...rows, row]);
        }
        const tally = (category) => {
          const rows = expected.get(category);
          const parameters = rows.filter((r) => r.type === "parameter").length;
          return `${parameters}p ${rows.length - parameters}v`;
        };
        const names = [...expected.keys()];
        // The filter lists CBO income categories first, then the rest by row
        // count, and a tie keeps the table's order.
        const isIncome = (category) => category.startsWith("CBO ");
        const optionOrder = [...names].sort(
          (a, b) =>
            isIncome(b) - isIncome(a) ||
            expected.get(b).length - expected.get(a).length,
        );
        try {
          render(<UpratingViewer table={table} />);
          expect(cards().map(heading)).toEqual(names);
          expect(cards().map(counts)).toEqual(names.map(tally));

          const [all, ...options] = filter().options;
          expect(all.textContent).toMatch(/^All categories/);
          expect(options.map((option) => option.value)).toEqual(optionOrder);
          for (const option of options) {
            fireEvent.change(filter(), { target: { value: option.value } });
            expect(cards().map(heading)).toEqual([option.value]);
            expect(cards().map(counts)).toEqual([tally(option.value)]);
          }
          fireEvent.change(filter(), { target: { value: all.value } });
          expect(cards().map(heading)).toEqual(names);
        } finally {
          cleanup();
        }
      },
    ),
    { numRuns: 60 },
  );
});
