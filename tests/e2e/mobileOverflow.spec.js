import { test, expect } from "@playwright/test";
import { appUrl } from "./basePath";
import { UK_PATH, serveUkStudyPath } from "./ukStudyRoute";

// On a 375px phone the policy-analysis and income-shift pages, at their US and
// UK addresses, are never wider than the screen. The test measures each page:
// - on load, and with the benchmark tables open;
// - in every combination of the income breakdown's concept and view, and of
//   the AI-scenario pickers;
// - under each sweep measure, in every combination of the sweep's own options;
// - for each jurisdiction in the revenue view.
// On a 320px phone it measures the US income-shift page on load and in every
// combination of the AI-scenario pickers, whose stat tiles and table are the
// widest things on it.
const WIDTH = 375;
const HEIGHT = 812;

// A phone, not a narrow desktop window. Chromium then lays the page out at the
// screen's width only because the page's viewport tag asks it to, as a phone
// does. Playwright Test has no `screen` option and gives the page a screen the
// size of the viewport; contextOptions makes that portrait phone screen
// explicit.
function phone(width, height) {
  return {
    viewport: { width, height },
    contextOptions: { screen: { width, height } },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 2,
  };
}
test.use(phone(WIDTH, HEIGHT));

// Every tab and radio group outside the sweep's measure picker. Each group is
// named by its role, its label and its number of options.
const GROUPS = "[role=radiogroup]:not([aria-label='Measure']), [role=tablist]";

// The groups each version draws, in page order. The income breakdown sits
// outside the sweep and draws the same groups under every measure. The test
// checks the groups and the measures against these, so a group, an option or
// a measure that stops rendering fails it instead of shrinking it.
const BREAKDOWN = ["tablist Income concept 2", "tablist View 3"];
// The income-shift page's country toggle, which the test doesn't click: it
// loads the other country's page, which has a version of its own.
const COUNTRY = "radiogroup Country 2";
const AI_PICKERS = [
  "radiogroup AI adoption scenario 3",
  "radiogroup Wage inequality variant 3",
];
const INEQUALITY = { groups: ["radiogroup Income concept 2"] };
// Federal, then the 50 states and DC, in the order the picker lists them.
const US_JURISDICTIONS = [
  "federal",
  ..."AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY".split(
    " ",
  ),
];
// Both pages draw the same sweep.
const US_MEASURES = {
  "Gini coefficient": INEQUALITY,
  "Top 10% share": INEQUALITY,
  "Top 1% share": INEQUALITY,
  "Top 0.1% share": INEQUALITY,
  "SPM poverty rate": { groups: [] },
  // The decile chart's shift, then the state exposure chart's.
  "Net government revenue change": {
    groups: ["radiogroup Shift percentage 5", "radiogroup Shift percentage 5"],
    jurisdictions: US_JURISDICTIONS,
  },
};
const UK_MEASURES = {
  "Gini coefficient": INEQUALITY,
  "Top 10% share": INEQUALITY,
  "Top 1% share": INEQUALITY,
  "Top 0.1% share": INEQUALITY,
  "Net government revenue change": {
    groups: ["radiogroup Units 2", "radiogroup Shift percentage 5"],
    charts: ["UK revenue decomposition"],
  },
};
// The UK versions load the address policyengine.org serves the UK view at.
// Only the US income-shift page draws the AI scenarios.
const VERSIONS = [
  {
    name: "US",
    page: "policy-analysis",
    url: appUrl("/policy-analysis"),
    benchmarks: true,
    aiScenarios: false,
    outside: BREAKDOWN,
    measures: US_MEASURES,
  },
  {
    name: "UK",
    page: "policy-analysis",
    url: `${UK_PATH}/policy-analysis`,
    benchmarks: false,
    aiScenarios: false,
    outside: [],
    measures: UK_MEASURES,
  },
  {
    name: "US",
    page: "income-shift",
    url: appUrl("/income-shift"),
    benchmarks: false,
    aiScenarios: true,
    outside: [COUNTRY, ...AI_PICKERS],
    measures: US_MEASURES,
  },
  {
    name: "UK",
    page: "income-shift",
    url: `${UK_PATH}/income-shift`,
    benchmarks: false,
    aiScenarios: false,
    outside: [COUNTRY],
    measures: UK_MEASURES,
  },
];

// The decomposition charts each US jurisdiction draws.
function jurisdictionCharts(value) {
  return value === "federal"
    ? ["Federal revenue decomposition", "Federal income tax decomposition"]
    : [`${value} state revenue decomposition`];
}

// How wide the page is once React and Recharts have drawn the current state,
// and whether any AI-scenario stat tile's text runs past the tile's padding.
// The tiles' grid columns can shrink below their text (minmax(0, 1fr)), so a
// spill stays inside the page and the width check alone wouldn't see it.
async function expectFits(page, state) {
  const { width } = page.viewportSize();
  const { innerWidth, scrollWidth, clientWidth, spills } = await page.evaluate(
    async () => {
      const frame = () =>
        new Promise((resolve) => requestAnimationFrame(resolve));
      await frame();
      await frame();
      const root = document.documentElement;
      const spills = [...document.querySelectorAll(".ai-scenarios-stat")]
        .flatMap((tile, index) => {
          const box = tile.getBoundingClientRect();
          const style = getComputedStyle(tile);
          const left =
            box.left +
            parseFloat(style.borderLeftWidth) +
            parseFloat(style.paddingLeft);
          const right =
            box.right -
            parseFloat(style.borderRightWidth) -
            parseFloat(style.paddingRight);
          // Each line of text, measured by its glyphs rather than its block.
          return [...tile.children].map((line) => {
            if (line.textContent.trim() === "") return null;
            const range = document.createRange();
            range.selectNodeContents(line);
            const text = range.getBoundingClientRect();
            const past = Math.max(left - text.left, text.right - right);
            return past > 0.5
              ? `tile ${index + 1}'s "${line.textContent.trim()}" runs ${Math.round(past)}px past its padding`
              : null;
          });
        })
        .filter(Boolean);
      return {
        innerWidth: window.innerWidth,
        scrollWidth: root.scrollWidth,
        clientWidth: root.clientWidth,
        spills,
      };
    },
  );
  // Soft, so one run lists every failing state.
  expect
    .soft(innerWidth, `${state}: the page lays out ${innerWidth}px wide`)
    .toBe(width);
  expect
    .soft(
      scrollWidth,
      `${state}: the page is ${scrollWidth}px wide on a ${clientWidth}px screen`,
    )
    .toBeLessThanOrEqual(clientWidth);
  expect
    .soft(spills, `${state}: a stat tile's text runs out of it`)
    .toEqual([]);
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

// The AI-scenario section has drawn its four stat tiles and its capital-scope
// table's three scenario rows, or, on a page without it, none of them. A
// section that fails to draw would leave the page narrower.
async function expectAiScenarios(page, drawn) {
  await expect(page.locator(".ai-scenarios-stat")).toHaveCount(drawn ? 4 : 0);
  const table = page.locator("table.ai-scenarios-scope-table");
  await expect(table.locator("tbody tr")).toHaveCount(drawn ? 3 : 0);
  if (drawn) await expect(table).toBeVisible();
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
  test(`the ${version.name} ${version.page} page fits a 375px phone with every chart option`, async ({
    page,
  }) => {
    // About 100 states on a US page.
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
    await expectAiScenarios(page, version.aiScenarios);
    await expectFits(page, "On load");

    // Open the benchmark tables, which only the US policy-analysis page has.
    const benchmarks = page.locator("details.income-benchmark-disclosure");
    await expect(benchmarks).toHaveCount(version.benchmarks ? 1 : 0);
    if (version.benchmarks) {
      await benchmarks.locator("summary").click();
      await expect(benchmarks).toHaveAttribute("open", "");
      await expect(page.locator("table.income-benchmark-table")).toBeVisible();
      await expectFits(page, "Benchmarks open");
    }

    // The groups outside the sweep, once, all but the country toggle. With
    // none, the page is still in its on-load state, already measured.
    const outside = (await readGroups(page)).filter((group) => !group.sweep);
    expectGroups(outside, version.outside);
    const walked = outside.filter((group) => group.name !== COUNTRY);
    if (walked.length > 0) {
      await visitEveryCombination(page, walked, "Outside the sweep");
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

// A 320px phone, the narrowest in common use, such as the first iPhone SE.
test.describe("on a 320px phone", () => {
  test.use(phone(320, 568));

  test("the US income-shift page fits with every AI-scenario option", async ({
    page,
  }) => {
    await page.goto(appUrl("/income-shift"));
    await expect(
      page.locator("#shift-sweep svg.recharts-surface").first(),
    ).toBeVisible();
    await expectAiScenarios(page, true);
    await expectFits(page, "On load");

    const pickers = (await readGroups(page)).filter((group) =>
      AI_PICKERS.includes(group.name),
    );
    expectGroups(pickers, AI_PICKERS);
    await visitEveryCombination(page, pickers, "AI scenarios");
  });
});
