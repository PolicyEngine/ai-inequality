import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Home from "./Home";
import References from "./References";
import {
  cite,
  formatBibTeX,
  getAllReferences,
  references,
} from "../data/references";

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

// The one card of a kind whose name matches: a challenge card by its heading,
// an evidence card by the source it names, a hero stat by its value, an
// Ecosystem card by its organisation.
const CARDS = {
  challenge: [".mechanism-card", (card) => card.querySelector("h3")],
  evidence: [".evidence-card", (card) => card.querySelector(".evidence-source")],
  hero: [".hero-stats a.stat-box", (card) => card.querySelector(".stat-value")],
  ecosystem: [
    ".ecosystem-org-card",
    (card) => card.querySelector(".ecosystem-org-name"),
  ],
};

function cardsNamed(kind, name) {
  const [selector, nameOf] = CARDS[kind];
  return [...document.querySelectorAll(selector)].filter(
    (card) => sourceName(nameOf(card).textContent) === name,
  );
}

function cardText(kind, name) {
  const cards = cardsNamed(kind, name);
  expect(cards, `${kind} card "${name}"`).toHaveLength(1);
  return cards[0].textContent.replace(/\s+/g, " ");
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
  /\b52%[\s\S]{0,60}\b45%/,
  // Anthropic counts tasks that appear in conversations, not tasks Claude
  // performed.
  /performed using Claude/i,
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

// Qualifiers each card must keep, because its figure overstates its source
// without them: [kind of card, its name, what it must say, what it must not].
const QUALIFIERS = {
  US: [
    [
      "challenge",
      "Wage inequality",
      [
        /In payroll data for a panel of ADP client firms/,
        /full-time employment among workers aged 22–25/,
        /two most AI-exposed quintiles of occupations/,
        /19% below where it would be had it kept pace/,
      ],
    ],
    [
      "evidence",
      "Stanford DEL",
      [
        /a panel of ADP client firms/,
        /full-time employment among workers aged 22–25/,
        /two most AI-exposed quintiles of occupations/,
        /19% below where it would be had it kept pace/,
        /From 2022 to 2024, the American Community Survey showed a smaller/,
      ],
      [/more pronounced in this sample/],
    ],
    ["challenge", "Capital-labor shift", [/calibrates its model to UK data/]],
    ["challenge", "Labor displacement", [/measures exposure, not job loss/]],
    [
      "evidence",
      "MIT Iceberg Index",
      [/measures technical exposure, not job loss/],
    ],
    [
      "evidence",
      "Anthropic Economic Index",
      [
        /conversations have involved at least a quarter of the listed tasks/,
        /53% of Claude\.ai conversations followed augmentation patterns and 44%/,
      ],
      [/\b52%/, /\b45%/],
    ],
    ["evidence", "Brookings", [/2023 data/, /came from labor\./]],
  ],
  UK: [
    [
      "challenge",
      "Wage inequality",
      [/analyses job adverts/, /34\.2% for specialist AI skills/],
    ],
    [
      "evidence",
      "PwC UK",
      [/analyses job adverts/, /34\.2% for specialist AI skills/],
    ],
    [
      "challenge",
      "Capital-labour shift",
      [/in their baseline/, /from 2014 to 2048/, /positive labour income/],
    ],
    [
      "challenge",
      "Labour displacement",
      [/illustrative full-displacement scenario/],
    ],
    [
      "evidence",
      "GOV.UK AI skills projections",
      [/experimental AI adjustment of the Technological Opportunities scenario/],
    ],
    ["hero", "3.9m", [/experimental AI-adjusted projection/]],
  ],
};

// Headings that must carry their own qualifier, since the detail under them
// would otherwise supply it: [kind of card, its name, what its heading says].
const HEADINGS = {
  US: [],
  UK: [["evidence", "PwC UK", /specialist AI skills/]],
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
    const cited = [
      ...new Set(citationLinks().map((link) => link.getAttribute("href"))),
    ].map((href) => [href, recordFor(href)]);
    cleanup();
    render(
      <MemoryRouter>
        <References />
      </MemoryRouter>,
    );
    // The References list renders getAllReferences() in order, one link each.
    const listed = getAllReferences();
    const anchors = [
      ...document.querySelectorAll(".reference-item a.reference-citation-link"),
    ];
    expect(anchors).toHaveLength(listed.length);
    for (const [href, ref] of cited) {
      const anchor = anchors[listed.indexOf(ref)];
      expect(anchor.textContent, ref.id).toContain(ref.year.toString());
      expect(anchor.getAttribute("href"), ref.id).toBe(href);
    }
  });

  test("keeps the qualifiers each card's figure needs", () => {
    renderOverview(entry);
    for (const [kind, name, required, retired = []] of QUALIFIERS[country]) {
      const text = cardText(kind, name);
      for (const pattern of required) {
        expect(text, `${name}: ${pattern}`).toMatch(pattern);
      }
      for (const pattern of retired) {
        expect(text, `${name}: ${pattern}`).not.toMatch(pattern);
      }
    }
    for (const [kind, name, pattern] of HEADINGS[country]) {
      const [card] = cardsNamed(kind, name);
      expect(card.querySelector("h3").textContent, `${name} heading`).toMatch(
        pattern,
      );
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
    // The Ecosystem section lists Project Iceberg once, at the project's site.
    const [project] = cardsNamed("ecosystem", "Project Iceberg (MIT Media Lab)");
    expect(
      cardsNamed("ecosystem", "Project Iceberg (MIT Media Lab)"),
    ).toHaveLength(1);
    expect(project.getAttribute("href")).toBe("https://iceberg.mit.edu/");
    // Every other link that names the index opens the paper.
    const others = [...document.querySelectorAll("a")].filter(
      (link) => link !== project && /iceberg/i.test(link.textContent ?? ""),
    );
    for (const link of others) {
      expect(link.getAttribute("href"), link.textContent).toBe(
        cite("Chopraetal2025").url,
      );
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
