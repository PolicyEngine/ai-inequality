import { test, expect } from "@playwright/test";
import Papa from "papaparse";
import { appUrl } from "./basePath";
import { UK_PATH, serveUkStudyPath } from "./ukStudyRoute";

// On a 375px phone the policy-analysis page, at its US and UK addresses, and
// the research page's uprating explorer are never wider than the screen. The
// policy-analysis test measures the page:
// - on load, and with the benchmark tables open;
// - in every combination of the income breakdown's concept and view;
// - under each sweep measure, in every combination of the sweep's own options;
// - for each jurisdiction in the revenue view.
const WIDTH = 375;
const HEIGHT = 812;

// A phone, not a narrow desktop window. Chromium then lays the page out at the
// screen's width only because the page's viewport tag asks it to, as a phone
// does. Playwright Test has no `screen` option and gives the page a screen the
// size of the viewport; contextOptions makes that portrait phone screen
// explicit.
test.use({
  viewport: { width: WIDTH, height: HEIGHT },
  contextOptions: { screen: { width: WIDTH, height: HEIGHT } },
  isMobile: true,
  hasTouch: true,
  deviceScaleFactor: 2,
});

// Every tab and radio group outside the sweep's measure picker. Each group is
// named by its role, its label and its number of options.
const GROUPS = "[role=radiogroup]:not([aria-label='Measure']), [role=tablist]";

// The groups each version draws, in page order. The income breakdown sits
// outside the sweep and draws the same groups under every measure. The test
// checks the groups and the measures against these, so a group, an option or
// a measure that stops rendering fails it instead of shrinking it.
const BREAKDOWN = ["tablist Income concept 2", "tablist View 3"];
const INEQUALITY = { groups: ["radiogroup Income concept 2"] };
// Federal, then the 50 states and DC, in the order the picker lists them.
const US_JURISDICTIONS = [
  "federal",
  ..."AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY".split(
    " ",
  ),
];
const VERSIONS = [
  {
    name: "US",
    url: appUrl("/policy-analysis"),
    benchmarks: true,
    outside: BREAKDOWN,
    measures: {
      "Gini coefficient": INEQUALITY,
      "Top 10% share": INEQUALITY,
      "Top 1% share": INEQUALITY,
      "Top 0.1% share": INEQUALITY,
      "SPM poverty rate": { groups: [] },
      // The decile chart's shift, then the state exposure chart's.
      "Net government revenue change": {
        groups: [
          "radiogroup Shift percentage 5",
          "radiogroup Shift percentage 5",
        ],
        jurisdictions: US_JURISDICTIONS,
      },
    },
  },
  {
    // The address policyengine.org serves the UK view at.
    name: "UK",
    url: `${UK_PATH}/policy-analysis`,
    benchmarks: false,
    outside: [],
    measures: {
      "Gini coefficient": INEQUALITY,
      "Top 10% share": INEQUALITY,
      "Top 1% share": INEQUALITY,
      "Top 0.1% share": INEQUALITY,
      "Net government revenue change": {
        groups: ["radiogroup Units 2", "radiogroup Shift percentage 5"],
        charts: ["UK revenue decomposition"],
      },
    },
  },
];

// The decomposition charts each US jurisdiction draws.
function jurisdictionCharts(value) {
  return value === "federal"
    ? ["Federal revenue decomposition", "Federal income tax decomposition"]
    : [`${value} state revenue decomposition`];
}

// How wide the page is once React and Recharts have drawn the current state.
async function expectFits(page, state) {
  const { innerWidth, scrollWidth, clientWidth } = await page.evaluate(
    async () => {
      const frame = () =>
        new Promise((resolve) => requestAnimationFrame(resolve));
      await frame();
      await frame();
      const root = document.documentElement;
      return {
        innerWidth: window.innerWidth,
        scrollWidth: root.scrollWidth,
        clientWidth: root.clientWidth,
      };
    },
  );
  // Soft, so one run lists every failing state.
  expect
    .soft(innerWidth, `${state}: the page lays out ${innerWidth}px wide`)
    .toBe(WIDTH);
  expect
    .soft(
      scrollWidth,
      `${state}: the page is ${scrollWidth}px wide on a ${clientWidth}px screen`,
    )
    .toBeLessThanOrEqual(clientWidth);
}

// The chart under this heading has drawn its plot. A chart that fails to draw
// would leave the page narrower, and the width check would still pass.
async function expectChartDrawn(page, title) {
  await expect
    .poll(
      () =>
        page.evaluate((title) => {
          const heading = [
            ...document.querySelectorAll("h3.analysis-chart-title"),
          ].find((node) => node.textContent.trim() === title);
          const plot = heading?.nextElementSibling?.querySelector(
            "svg.recharts-surface .recharts-cartesian-grid",
          );
          return plot ? plot.getBoundingClientRect().height : 0;
        }, title),
      { message: `${title}: no chart with a plot under the heading` },
    )
    .toBeGreaterThan(0);
}

// Each group on the page: its place among GROUPS, whether it sits in the
// sweep, its name and its options' labels.
async function readGroups(page) {
  return page.locator(GROUPS).evaluateAll((nodes) =>
    nodes.map((node, index) => {
      const options = [
        ...node.querySelectorAll("[role=radio], [role=tab]"),
      ].map((option) => option.textContent.trim());
      return {
        index,
        sweep: node.closest("#shift-sweep") !== null,
        name: [
          node.getAttribute("role"),
          node.getAttribute("aria-label"),
          options.length,
        ].join(" "),
        options,
      };
    }),
  );
}

// The groups are the ones expected, and no group shows an option twice in
// place of another.
function expectGroups(groups, expected) {
  expect(groups.map((group) => group.name)).toEqual(expected);
  for (const group of groups) {
    expect(group.options, `${group.name} repeats an option`).toEqual([
      ...new Set(group.options),
    ]);
  }
}

// Click through every combination of the groups' options, measuring the page
// at each.
async function visitEveryCombination(page, groups, state) {
  if (groups.length === 0) {
    await expectFits(page, state);
    return;
  }
  const [first, ...rest] = groups;
  const group = page.locator(GROUPS).nth(first.index);
  const label = await group.getAttribute("aria-label");
  const selected =
    (await group.getAttribute("role")) === "tablist"
      ? "aria-selected"
      : "aria-checked";
  const options = group.locator("[role=radio], [role=tab]");
  const count = await options.count();
  for (let o = 0; o < count; o += 1) {
    const option = options.nth(o);
    const text = (await option.textContent()).trim();
    await option.click();
    await expect(option).toHaveAttribute(selected, "true");
    await visitEveryCombination(page, rest, `${state} / ${label}: ${text}`);
  }
}

for (const version of VERSIONS) {
  test(`the ${version.name} policy-analysis page fits a 375px phone with every chart option`, async ({
    page,
  }) => {
    // About 100 states on the US page.
    test.setTimeout(150 * 1000);
    const upstreamFailures = [];
    await serveUkStudyPath(page, (upstream, response) => {
      if (![200, 304].includes(response.status())) {
        upstreamFailures.push(`${upstream.pathname}: ${response.status()}`);
      }
    });
    await page.goto(version.url);

    // The page has drawn: the sweep's measure picker, the baseline table and
    // a sweep chart. count() doesn't wait, so wait for the first measure
    // first.
    const measures = page.locator(
      "#shift-sweep [role=radiogroup][aria-label='Measure'] [role=radio]",
    );
    await expect(measures.first()).toBeVisible();
    expect(
      (await measures.allTextContents()).map((text) => text.trim()),
    ).toEqual(Object.keys(version.measures));
    await expect(
      page.locator("table.baseline-distribution-table"),
    ).toBeVisible();
    await expect(
      page.locator("#shift-sweep svg.recharts-surface").first(),
    ).toBeVisible();
    await expectFits(page, "On load");

    // Open the benchmark tables, which only the US page has.
    const benchmarks = page.locator("details.income-benchmark-disclosure");
    await expect(benchmarks).toHaveCount(version.benchmarks ? 1 : 0);
    if (version.benchmarks) {
      await benchmarks.locator("summary").click();
      await expect(benchmarks).toHaveAttribute("open", "");
      await expect(page.locator("table.income-benchmark-table")).toBeVisible();
      await expectFits(page, "Benchmarks open");
    }

    // The groups outside the sweep, once. With none, the page is still in its
    // on-load state, already measured.
    const outside = (await readGroups(page)).filter((group) => !group.sweep);
    expectGroups(outside, version.outside);
    if (outside.length > 0) {
      await visitEveryCombination(page, outside, "Outside the sweep");
    }

    const jurisdiction = page.locator("#jurisdiction-select");
    for (const [label, expected] of Object.entries(version.measures)) {
      const measure = page
        .locator("#shift-sweep")
        .getByRole("radiogroup", { name: "Measure", exact: true })
        .getByRole("radio", { name: label, exact: true });
      await measure.click();
      await expect(measure).toHaveAttribute("aria-checked", "true");
      await expect(
        page.locator("#shift-sweep svg.recharts-surface").first(),
      ).toBeVisible();
      for (const title of expected.charts ?? []) {
        await expectChartDrawn(page, title);
      }

      const groups = await readGroups(page);
      expectGroups(
        groups.filter((group) => !group.sweep),
        version.outside,
      );
      const sweep = groups.filter((group) => group.sweep);
      expectGroups(sweep, expected.groups);
      await visitEveryCombination(page, sweep, `Measure: ${label}`);

      await expect(jurisdiction).toHaveCount(expected.jurisdictions ? 1 : 0);
      if (!expected.jurisdictions) continue;
      const values = await jurisdiction
        .locator("option")
        .evaluateAll((nodes) => nodes.map((node) => node.value));
      expect(values).toEqual(expected.jurisdictions);
      for (const value of values) {
        await jurisdiction.selectOption(value);
        // Wait for the chosen jurisdiction's chart headings, each with a drawn
        // plot under it, so the check runs after the switch.
        for (const title of jurisdictionCharts(value)) {
          await expectChartDrawn(page, title);
        }
        await expectFits(page, `Measure: ${label} / Jurisdiction: ${value}`);
      }
      await jurisdiction.selectOption(values[0]);
    }

    expect(upstreamFailures).toEqual([]);
  });
}

// The research page's uprating explorer. An open card is a grid item, so its
// track grows to the card's widest unbreakable line, and the results summary
// repeats the search, so a long path or word in either widens the page. The
// test opens the ACA benchmark premium card, which took the page to 430px
// before its items' rows could wrap, then every card, then searches for the
// rows with the table's longest path, longest description word and longest
// uprating, opening each one's card, then for a long path that matches
// nothing. It reads the rows from the CSV the page fetches. Each open card's
// item list scrolls inside its own box, so the test also checks that every
// list fits its box, which the page's width can't show.
// Next's compiler, unlike the one Vitest uses, once dropped the space after
// the intro's variable count, so this checks the built page's words.
test("the research page's intro spaces its counts as written", async ({
  page,
}) => {
  const table = await page.request.get(appUrl("/data/uprating_analysis.csv"));
  expect(table.ok()).toBe(true);
  const { data: rows } = Papa.parse(await table.text(), {
    header: true,
    skipEmptyLines: true,
  });
  const count = (type) => rows.filter((row) => row.type === type).length;
  await page.goto(appUrl("/research"));
  await expect(page.locator("#stochastic-forecasting p").first()).toContainText(
    `PolicyEngine-US grows values in ${count("parameter")} parameter files and ${count("variable")} input variables over time`,
  );
});

test("the research page's uprating explorer fits a 375px phone", async ({
  page,
}) => {
  test.setTimeout(60 * 1000);
  const table = await page.request.get(appUrl("/data/uprating_analysis.csv"));
  expect(table.ok()).toBe(true);
  const { data: rows, errors } = Papa.parse(await table.text(), {
    header: true,
    skipEmptyLines: true,
  });
  expect(errors).toEqual([]);
  const longestWord = (text) =>
    text.split(/\s+/).reduce((a, b) => (b.length > a.length ? b : a), "");
  const longestBy = (length) =>
    rows.reduce((a, b) => (length(b) > length(a) ? b : a));
  const searches = [
    ["longest path", longestBy((row) => row.path.length)],
    [
      "longest description word",
      longestBy((row) => longestWord(row.description).length),
    ],
    ["longest uprating", longestBy((row) => longestWord(row.uprating).length)],
  ];
  const aca = rows.find(
    (row) => row.uprating_category === "ACA benchmark premium",
  );
  expect(aca, "the table has an ACA benchmark premium row").toBeTruthy();

  await page.goto(appUrl("/research"));
  await page
    .getByRole("button", { name: "Interactive uprating explorer" })
    .click();
  const explorer = page.locator("#uprating-viewer");
  const cards = explorer.locator(".grid > .card");
  const names = () => cards.locator("h3 > span:first-child").allTextContents();
  await expect(cards).toHaveCount(
    new Set(rows.map((row) => row.uprating_category)).size,
  );
  await expectFits(page, "Explorer open");

  // The page fits the screen, and each open card's item list fits its box.
  async function expectExplorerFits(state) {
    await expectFits(page, state);
    const lists = await explorer.evaluate((root) =>
      [
        ...new Set(
          [...root.querySelectorAll("[data-uprating-item]")].map(
            (item) => item.parentElement,
          ),
        ),
      ].map((list) => ({
        category: list.closest(".card")?.querySelector("h3 > span:first-child")
          ?.textContent,
        scrollWidth: list.scrollWidth,
        clientWidth: list.clientWidth,
      })),
    );
    for (const { category, scrollWidth, clientWidth } of lists) {
      expect
        .soft(
          scrollWidth,
          `${state}: the ${category} list is ${scrollWidth}px wide in a ${clientWidth}px box`,
        )
        .toBeLessThanOrEqual(clientWidth);
    }
  }

  // Opens the card for this category, unless it is open, and waits for its
  // items, or for this one.
  async function open(category, path) {
    const shown = await names();
    expect(shown, `no ${category} card`).toContain(category);
    const card = cards.nth(shown.indexOf(category));
    if (!(await card.evaluate((node) => node.classList.contains("expanded")))) {
      await card.locator("h3").click();
    }
    await expect(card).toHaveClass(/\bexpanded\b/);
    await expect(
      card
        .locator(
          path ? `[data-uprating-item="${path}"]` : "[data-uprating-item]",
        )
        .first(),
    ).toBeVisible();
  }

  await open(aca.uprating_category, aca.path);
  await expectExplorerFits(`Card open: ${aca.uprating_category}`);
  for (const category of await names()) {
    await open(category);
    await expectExplorerFits(`Card open: ${category}`);
  }

  const search = explorer.getByPlaceholder(
    "Search by parameter name, path, or description...",
  );
  const summary = explorer.locator("p").filter({ hasText: /^Showing \d/ });
  for (const [what, row] of searches) {
    await search.fill(row.path);
    await expect(summary).toContainText(`matching "${row.path}"`);
    await expectExplorerFits(`Search for the row with the ${what}`);
    await open(row.uprating_category, row.path);
    await expectExplorerFits(`Search for the row with the ${what}, card open`);
  }

  const nothing = `${searches[0][1].path}_none`;
  await search.fill(nothing);
  await expect(
    explorer.getByText("No parameter file or variable matches your search."),
  ).toBeVisible();
  await expect(summary).toContainText(`matching "${nothing}"`);
  await expectExplorerFits("Search that matches nothing");
});
