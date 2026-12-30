import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

import Research, { TOPIC_ORDER, UK_TOPIC_ORDER } from "./Research";
import ResearchPage from "../views/Research";
import Home from "../views/Home";
import References from "../views/References";
import {
  TOPICS,
  formatAPACitation,
  formatBibTeX,
  getReferenceById,
  getReferencesByTopic,
  references,
} from "../data/references";
import { localSpelling } from "../utils/countryConfig";

// The two US-only sections draw charts and read data files. Stand-ins are
// enough to see whether a page includes them.
vi.mock("./StochasticForecasting", async () => {
  const { createElement } = await import("react");
  return {
    default: () =>
      createElement("div", { "data-testid": "stochastic-forecasting" }),
  };
});
vi.mock("./TechnicalRequirements", async () => {
  const { createElement } = await import("react");
  return {
    default: () =>
      createElement("div", { "data-testid": "technical-requirements" }),
  };
});

function renderAt(entry, element) {
  return render(
    <MemoryRouter initialEntries={[entry]}>{element}</MemoryRouter>,
  );
}

test("every topic a record names has a card with references", () => {
  const slugs = Object.keys(TOPICS);
  for (const ref of references) {
    for (const topic of ref.topics ?? []) {
      expect(slugs, `${ref.id} names ${topic}`).toContain(topic);
    }
  }
  const shown = new Set([...TOPIC_ORDER, ...UK_TOPIC_ORDER]);
  for (const slug of slugs) {
    expect(shown.has(slug), `${slug} is in neither card order`).toBe(true);
  }
  for (const slug of shown) {
    expect(TOPICS[slug], slug).toBeDefined();
    expect(getReferencesByTopic(slug).length, slug).toBeGreaterThan(0);
  }
});

test("record ids are unique", () => {
  const ids = references.map((ref) => ref.id);
  expect(new Set(ids).size).toBe(ids.length);
});

test("citations close each part once and name a series once", () => {
  for (const ref of references) {
    const citation = formatAPACitation(ref);
    expect(citation, ref.id).not.toMatch(/[.?!]\.(\s|$)/);
    expect(citation, ref.id).not.toMatch(/Working Paper Working Paper/);
    expect(ref.pages ?? "", ref.id).not.toMatch(/--/);
  }
  expect(formatAPACitation(getReferenceById("Halperinetal2025"))).toMatch(
    /Explosive Growth\? Feedback Loops in Innovation Networks\. NBER Working Paper 35155\.$/,
  );
  // APA leaves out a publisher that is also the author.
  expect(formatAPACitation(getReferenceById("WEF2025"))).toBe(
    "World Economic Forum (2025). Future of Jobs Report 2025.",
  );
});

test("BibTeX entries hold their type's fields and names LaTeX can read", () => {
  const required = {
    article: ["journal"],
    techreport: ["institution"],
    incollection: ["booktitle", "publisher"],
    book: ["publisher"],
    misc: [],
  };
  for (const ref of references) {
    const entry = formatBibTeX(ref);
    for (const field of ["author", "title", ...required[ref.type]]) {
      expect(entry, ref.id).toContain(`  ${field} = {`);
    }
    expect(entry.replace(/^ {2}url = .*$/m, ""), ref.id).not.toMatch(
      /(?<!\\)&/,
    );
    const [, authors] = entry.match(/^ {2}author = \{(.*)\},$/m);
    if (!authors.includes("{")) {
      for (const name of authors.split(" and ")) {
        expect(name, ref.id).toMatch(/^[^,]+, [^,]+$/);
        // An organization's name with a comma would pass for a person's.
        expect(name, ref.id).not.toMatch(/\b(for|of|Department|Bank|Unit)\b/);
      }
    }
  }
  expect(formatBibTeX(getReferenceById("HMTDSIT2026"))).toContain(
    "author = {{HM Treasury} and {Department for Science, Innovation and Technology}}",
  );
  expect(formatBibTeX(getReferenceById("CBO2023"))).toContain(
    "author = {{Congressional Budget Office}}",
  );
});

test("DOIs are bare and none is an NBER DOI, which opens a PDF", () => {
  for (const ref of references.filter((r) => r.doi)) {
    expect(ref.doi, ref.id).toMatch(/^10\.\d{4,9}\/\S+$/);
    expect(ref.doi.startsWith("10.3386/"), ref.id).toBe(false);
  }
});

// Claims and links the source check found wrong. None may come back.
const RETIRED = [
  ["BrynjolfssonLiRaymond2025", /5,179|\b14%|\b34%|RCT/],
  ["NoyandZhang2023", /37%/],
  ["Pengetal2023", /RCT|Copilot users/],
  ["DellAcquaetal2023", /Below-median|Working Paper 24-013|19% less/],
  ["Liuetal2025", /200 years|first wave/],
  ["Halperinetal2025", /Ho, Benjamin|Is Automating AI Research Enough\?"/],
  ["KorinekandJuelfs2024", /annurev-economics-082423/],
  ["Agrawal2019", /w24541/],
  ["GoldmanSachs2023", /Hatzius|Pierdomenico/],
  ["TrammellandMazlish2025", /digitaleconomy\.stanford\.edu\/programs\//],
  ["AcemogluManeraRestrepo2020", /2020\/03\/Acemoglu-et-al-final-paper/],
];

test("retired claims and dead links stay out of the records", () => {
  for (const [id, pattern] of RETIRED) {
    const ref = getReferenceById(id);
    expect(ref, id).toBeDefined();
    expect(JSON.stringify(ref), id).not.toMatch(pattern);
  }
  expect(getReferenceById("DellAcquaetal2023").summary).toMatch(
    /19 percentage points less likely/,
  );
  expect(getReferenceById("Eloundouetal2024").summary).toMatch(/US workers/);
  // Sam Manning's Brookings commentary, which this record called "GovAI (2025)".
  expect(getReferenceById("GovAI2025")).toBeUndefined();
  expect(getReferenceById("Manning2024")).toBeDefined();
  expect(TOPICS.productivity_empirical.blurb).not.toMatch(/complementarity/);
  expect(TOPICS.labor_markets.blurb).not.toMatch(/high-skill displacement/);
  expect(TOPICS.ubi_transfers.blurb).not.toMatch(/sovereign|fiscally/);
  expect(TOPICS.stochastic_forecasting.blurb).not.toMatch(
    /joint distributions/,
  );
});

test("an opened card links each record's DOI, else its URL, with its summary", async () => {
  const user = userEvent.setup();
  renderAt("/research", <Research countryKey="us" />);
  await user.click(screen.getByText("Empirical evidence on AI productivity"));

  const noy = getReferenceById("NoyandZhang2023");
  expect(
    screen.getByRole("link", { name: /Productivity Effects of Generative/ }),
  ).toHaveAttribute("href", `https://doi.org/${noy.doi}`);
  expect(screen.getByText(noy.summary)).toBeInTheDocument();

  const peng = getReferenceById("Pengetal2023");
  expect(
    screen.getByRole("link", { name: /Evidence from GitHub Copilot/ }),
  ).toHaveAttribute("href", peng.url);
});

test("the keyboard opens and closes a card", async () => {
  const user = userEvent.setup();
  renderAt("/research", <Research countryKey="us" />);
  const toggle = screen.getByRole("button", { name: "AI and labor markets" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  toggle.focus();
  await user.keyboard("{Enter}");
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(
    screen.getByText(getReferenceById("Liuetal2025").summary),
  ).toBeInTheDocument();
  await user.keyboard(" ");
  expect(toggle).toHaveAttribute("aria-expanded", "false");
});

test("the References page keeps the country and its spelling", () => {
  renderAt("/references?country=uk", <References />);
  expect(
    screen.getByRole("link", { name: /Back to overview/ }),
  ).toHaveAttribute("href", "/?country=uk");
  expect(screen.getByText(/AI economics, labour markets/)).toBeInTheDocument();
});

test("the UK Research page keeps the country and leaves out US-only sections", () => {
  renderAt("/research?country=uk", <ResearchPage />);

  expect(screen.getByRole("link", { name: "references page" })).toHaveAttribute(
    "href",
    "/references?country=uk",
  );
  for (const back of screen.getAllByRole("link", {
    name: /Back to overview/,
  })) {
    expect(back).toHaveAttribute("href", "/?country=uk");
  }
  const titles = screen
    .getAllByRole("heading", { level: 3 })
    .map((heading) => heading.textContent);
  expect(titles[0]).toMatch(/^United Kingdom evidence/);
  expect(titles.join(" ")).toMatch(/AI and labour markets/);
  expect(document.body.textContent).not.toMatch(/\blabor/i);
  expect(screen.queryByTestId("stochastic-forecasting")).toBeNull();
  expect(screen.queryByTestId("technical-requirements")).toBeNull();
});

test("the US Research page shows the US-only sections", () => {
  renderAt("/research", <ResearchPage />);

  expect(screen.getByRole("link", { name: "references page" })).toHaveAttribute(
    "href",
    "/references",
  );
  expect(screen.getByText("AI and labor markets")).toBeInTheDocument();
  expect(screen.getByTestId("stochastic-forecasting")).toBeInTheDocument();
  expect(screen.getByTestId("technical-requirements")).toBeInTheDocument();
});

test("the UK overview links Research context and the UK model documentation", () => {
  renderAt("/?country=uk", <Home />);
  const hrefs = (name) =>
    screen.getAllByRole("link", { name }).map((a) => a.getAttribute("href"));

  expect(hrefs(/Research context/)).toContain("/research?country=uk");
  expect(hrefs(/UK model documentation/)).toContain(
    "https://www.policyengine.org/uk/model",
  );
});

test("the US overview has no UK model link", () => {
  renderAt("/", <Home />);
  expect(
    screen.queryByRole("link", { name: /UK model documentation/ }),
  ).toBeNull();
});

test("localSpelling gives UK visitors labour and leaves the rest alone", () => {
  expect(
    localSpelling("AI and labor markets; Labor share; labor-income", "uk"),
  ).toBe("AI and labour markets; Labour share; labour-income");
  expect(localSpelling("AI and labor markets", "us")).toBe(
    "AI and labor markets",
  );
  expect(localSpelling("collaboration", "uk")).toBe("collaboration");
});
