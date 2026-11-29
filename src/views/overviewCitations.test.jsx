import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Home from "./Home";
import { cite, formatBibTeX, references } from "../data/references";

const OVERVIEWS = [
  ["US", "/"],
  ["UK", "/?country=uk"],
];

function renderOverview(entry) {
  render(
    <MemoryRouter initialEntries={[entry]}>
      <Home />
    </MemoryRouter>,
  );
}

// Every link that cites evidence for a figure: the hero's stat cards, the
// challenge cards' inline sources and the evidence cards' source links.
function citationLinks() {
  return [
    ...document.querySelectorAll(
      [
        ".hero-stats a",
        ".challenge-section a.inline-source",
        ".evidence-section a.evidence-link",
      ].join(", "),
    ),
  ];
}

// The record whose document a link opens.
function recordFor(href) {
  return references.find((ref) => ref.url === href);
}

// The source a hero stat or evidence card names, without its year or arrow:
// "Stanford DEL 2026 →" and "Stanford DEL (2026)" both give "Stanford DEL".
function sourceName(text) {
  return text
    .replace("\u2192", "")
    .trim()
    .replace(/\(?\b\d{4}\)?$/, "")
    .trim();
}

// Each hero stat and evidence card as [the source it names, the page it opens].
function namedSourceLinks() {
  const hero = [...document.querySelectorAll(".hero-stats a.stat-box")].map(
    (link) => [
      sourceName(link.querySelector(".stat-source").textContent),
      link.getAttribute("href"),
    ],
  );
  const evidence = [...document.querySelectorAll(".evidence-card")].map(
    (card) => [
      sourceName(card.querySelector(".evidence-source").textContent),
      card.querySelector("a.evidence-link").getAttribute("href"),
    ],
  );
  return [...hero, ...evidence];
}

// Wording the overview used before its figures were checked against their
// current sources (November 2026). Each one overstated or outdated its source.
const RETIRED_CLAIMS = [
  // Canaries: 16% was the Nov 2025 firm-adjusted estimate; no version says
  // 6-12%; the Aug 2026 revision drops the software-developer figure.
  /\b16%/,
  /6[-\u2013]12%/,
  /software developers/i,
  // The 19% is a shortfall against the less-exposed group's growth, not a
  // gap in employment levels between the two groups.
  /compared with same-age workers/i,
  // Iceberg measures skills AI can technically perform, not automation.
  /automatable|currently automate|capable of automating/i,
  // The labor-share estimate is a percent change, from Minniti et al.
  /percentage points per doubling/i,
  // The IMF paper reports model scenarios; "always" is not its claim.
  /always increase/i,
  // The page cited no Metaculus question for this forecast. (The Ecosystem
  // section still lists Metaculus as an organisation, so match the claim.)
  /83\.5%|labor force participation dropping/i,
  // w34256 calls for scenario planning, not probabilistic analysis.
  /probabilistic policy analysis/i,
  // IPPR's report names neither scenario this way.
  /adverse scenario|second-wave|no net job loss/i,
  // The projections report's 12.4% measures a different group of jobs.
  /12\.4%/,
  // Anthropic's 52%/45% split is November 2025's; February 2026's is 53%/44%.
  /\b52%[^.]*\b45%/,
  // PwC's premium comes from its analysis of job adverts, not of workers' pay.
  /AI skills earn a premium|premium for workers with AI skills/i,
  // No public record shows FLI funding Windfall Trust.
  /FLI-funded|Funds Windfall Trust/i,
];

// The inline sources each country's challenge cards and callout cite, in
// page order, so no figure can open another figure's source.
const CHALLENGE_SOURCES = {
  US: [
    "BrynjolfssonChandarandChen2026",
    "Minnitietal2025",
    "Rockalletal2025",
    "Chopraetal2025",
    "CBO2025",
    "BrynjolfssonKorinekAgrawal2025",
  ],
  UK: [
    "PwCUK2026",
    "Rockalletal2025",
    "JungandSrinivasaDesikan2024",
    "DSIT2026",
    "HMTDSIT2026",
  ],
};

// Qualifiers each overview must keep, because the figure next to each one
// overstates its source without it.
const QUALIFIERS = {
  US: [
    /19% below where it would be had it kept pace/,
    /two most AI-exposed quintiles of occupations/,
    /measures exposure, not job loss/,
    /measures technical exposure, not job loss/,
    /calibrated to UK data/,
    /2023 congressional data/,
    /53% of Claude\.ai conversations followed augmentation patterns and 44%/,
  ],
  UK: [
    /analyses job adverts, finds an average UK wage premium of 34\.2%/,
    /in its baseline/,
    /positive labour income/,
    /illustrative full-displacement scenario/,
    /experimental AI adjustment of the Technological Opportunities scenario/,
    /experimental AI-adjusted projection/,
  ],
};

afterEach(cleanup);

test("reference ids are unique and every link is https", () => {
  const ids = references.map((ref) => ref.id);
  expect(new Set(ids).size).toBe(ids.length);
  for (const ref of references) {
    expect(ref.url, ref.id).toMatch(/^https:\/\//);
  }
});

test("cite resolves a record's label and link, and throws on a typo", () => {
  const ref = references.find((r) => r.label);
  expect(cite(ref.id)).toEqual({ ref, label: ref.label, url: ref.url });
  const unlabelled = references.find((r) => !r.label);
  expect(cite(unlabelled.id).label).toBe(unlabelled.author);
  expect(() => cite("NoSuchReference2026")).toThrow(
    "Unknown reference id: NoSuchReference2026",
  );
});

test("the BibTeX export leaves out the display label", () => {
  for (const ref of references.filter((r) => r.label)) {
    expect(formatBibTeX(ref), ref.id).not.toMatch(/^\s*label =/m);
  }
});

describe.each(OVERVIEWS)("the %s overview", (country, entry) => {
  test("links every figure to a record in the references database", () => {
    renderOverview(entry);
    const links = citationLinks();
    expect(links.length).toBeGreaterThanOrEqual(12);
    const unknown = links
      .map((link) => link.getAttribute("href"))
      .filter((href) => !recordFor(href));
    expect(unknown).toEqual([]);
  });

  test("cites each challenge figure's own source", () => {
    renderOverview(entry);
    const hrefs = [
      ...document.querySelectorAll(".challenge-section a.inline-source"),
    ].map((link) => link.getAttribute("href"));
    expect(hrefs).toEqual(CHALLENGE_SOURCES[country].map((id) => cite(id).url));
  });

  test("opens the same page from the overview and the References list", () => {
    renderOverview(entry);
    // References.jsx links a record's DOI when it has one, and its url if not.
    for (const link of citationLinks()) {
      const ref = recordFor(link.getAttribute("href"));
      if (ref?.doi) expect(ref.url, ref.id).toBe(`https://doi.org/${ref.doi}`);
    }
  });

  test("keeps the qualifiers its figures need", () => {
    renderOverview(entry);
    const text = document.body.textContent.replace(/\s+/g, " ");
    for (const qualifier of QUALIFIERS[country]) {
      expect(text, String(qualifier)).toMatch(qualifier);
    }
  });

  test("opens the named source's own record wherever a card names it", () => {
    renderOverview(entry);
    const pairs = namedSourceLinks();
    expect(pairs.length).toBeGreaterThanOrEqual(8);
    for (const [name, href] of pairs) {
      const named = references.filter((ref) => (ref.label ?? ref.author) === name);
      expect(named.map((ref) => ref.id), name).toHaveLength(1);
      expect(href, name).toBe(named[0].url);
    }
  });

  test("sends every Iceberg Index link to its authors, not MIT FutureTech", () => {
    renderOverview(entry);
    const iceberg = [...document.querySelectorAll("a")].filter((link) =>
      /iceberg/i.test(link.textContent ?? ""),
    );
    // The Ecosystem section lists Project Iceberg on both overviews.
    expect(iceberg.length).toBeGreaterThan(0);
    const authors = [cite("Chopraetal2025").url, "https://iceberg.mit.edu/"];
    for (const link of iceberg) {
      expect(authors, link.textContent).toContain(link.getAttribute("href"));
    }
  });

  test("states none of the figures its sources no longer support", () => {
    renderOverview(entry);
    const text = [
      ".hero-stats",
      ".challenge-section",
      ".evidence-section",
      ".ecosystem-section",
    ]
      .flatMap((selector) => [...document.querySelectorAll(selector)])
      .map((section) => section.textContent)
      .join("\n");
    expect(text.length).toBeGreaterThan(0);
    for (const claim of RETIRED_CLAIMS) {
      expect(text, String(claim)).not.toMatch(claim);
    }
  });
});
