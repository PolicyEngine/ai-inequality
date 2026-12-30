// Link-preview tags for the pages a post may link. The site is a static
// export of a client-rendered app, so a crawler reads these tags and little
// else. policyengine.org rewrites /uk/ai-inequality to the same HTML with
// ?country=uk, so no tag assumes the reader's country. The policy-analysis
// tags name the US and carry US figures: vercel.json sends that page's UK
// request to the copy at uk/policy-analysis, which gets no tags of its own
// here and so keeps the layout's. The income-shift tags quote no figures and
// name no country, so both countries share them.
import sweepData from "../data/shiftSweepData.json";
import { countsHealthTanf } from "./sweepRevenue";

export const SITE_URL = "https://www.policyengine.org/us/ai-inequality";

// scripts/make_og_card.py draws this card from src/data/shiftSweepData.json
// and stamps the year and amounts it drew into the PNG, which
// routeMetadata.test.js checks against the data and the description.
export const POLICY_ANALYSIS_CARD = {
  path: "/images/og/policy-analysis.png",
  width: 1200,
  height: 630,
};

function revenueAt(data, shift) {
  const row = data.scenarios.find((scenario) => scenario.shift_pct === shift);
  if (!row || !Number.isFinite(row.revenue_change_b)) {
    throw new Error(`The sweep has no revenue change at a ${shift}% shift.`);
  }
  return row.revenue_change_b;
}

// Whole billions, halves away from zero, as scripts/make_og_card.py rounds the
// card's callout.
export function wholeBillions(value) {
  return Math.round(Math.abs(value));
}

// "$195 billion", "$2,011 billion": whole billions, the sign left to the words.
function billions(value) {
  return `$${wholeBillions(value).toLocaleString("en-US")} billion`;
}

export function policyAnalysisDescription(data = sweepData) {
  const year = data.metadata?.year ?? data.year;
  const value = revenueAt(data, 10);
  // Only an exact zero breaks even; a change that rounds to $0 billion is
  // still a loss or a gain.
  const amount =
    wholeBillions(value) === 0 ? "less than $0.5 billion" : billions(value);
  const outcome =
    value === 0
      ? "would break even"
      : `would come out ${amount} ${value < 0 ? "behind" : "ahead"}`;
  return `If AI shifted 10% of US wages and 10% of most self-employment income to capital income in ${year}, with households' total market income unchanged, we estimate federal, state and local governments ${outcome}, leaving aside corporate taxes.`;
}

// The card's scope, as scripts/make_og_card.py words it from the same test.
function cardScope(data) {
  return countsHealthTanf(data)
    ? "counting health coverage and excluding corporate taxes"
    : "excluding health coverage and corporate taxes";
}

export function policyAnalysisCardAlt(data = sweepData) {
  const year = data.metadata?.year ?? data.year;
  const amounts = [10, 50, 100].map((shift) => {
    const value = revenueAt(data, shift);
    const verb =
      wholeBillions(value) === 0 ? "stays" : value < 0 ? "falls" : "rises";
    return { shift, value, verb };
  });
  const [ten, fifty, hundred] = amounts;
  // The card draws every shift, so a fall that bottoms out between 50% and
  // 100% shows on it as a dip. Take the last shift at the deepest amount as
  // printed, as the page's revenue summary does, so a flat bottom runs to its
  // end. Only a line that falls at 10%, 50% and 100% and bottoms out between
  // 50% and 100% names its low point here; the page's summary words the other
  // shapes.
  const shown = (value) => Math.sign(value) * wholeBillions(value);
  const low = data.scenarios
    .map(({ shift_pct: shift }) => ({ shift, value: revenueAt(data, shift) }))
    .reduce((found, point) =>
      shown(point.value) <= shown(found.value) ? point : found,
    );
  let list;
  const allFall = amounts.every(({ verb }) => verb === "falls");
  if (allFall && low.shift > 50 && low.shift < 100) {
    list = `falls ${billions(ten.value)} at a 10% shift, ${billions(fifty.value)} at 50% and ${billions(low.value)} at ${low.shift}%, its low point. At 100%, the fall narrows to ${billions(hundred.value)}`;
  } else if (
    ten.verb !== "stays" &&
    amounts.every(({ verb }) => verb === ten.verb)
  ) {
    list = `${ten.verb} ${billions(ten.value)} at a 10% shift, ${billions(fifty.value)} at 50% and ${billions(hundred.value)} at 100%`;
  } else {
    const clauses = amounts.map(({ shift, value, verb }) =>
      verb === "stays"
        ? `changes by less than $0.5 billion at ${shift}%`
        : `${verb} ${billions(value)} at ${shift}%`,
    );
    list = `${clauses.slice(0, -1).join(", ")} and ${clauses.at(-1)}`;
  }
  return `Line chart of the change in US federal, state and local net revenue in ${year} by share of wages and most self-employment income shifted to capital income, ${cardScope(data)}. We estimate it ${list}.`;
}

const POLICY_ANALYSIS_TITLE = "What if AI shifts income from labor to capital?";

// Next's metadata for one route of the catch-all page. Routes without their
// own preview keep the layout's title and description.
export function routeMetadata(route, data = sweepData) {
  if (route === "income-shift") return incomeShiftMetadata();
  if (route !== "policy-analysis") return {};
  const description = policyAnalysisDescription(data);
  const image = {
    url: `${SITE_URL}${POLICY_ANALYSIS_CARD.path}`,
    width: POLICY_ANALYSIS_CARD.width,
    height: POLICY_ANALYSIS_CARD.height,
    alt: policyAnalysisCardAlt(data),
  };
  return {
    title: `${POLICY_ANALYSIS_TITLE} | PolicyEngine`,
    description,
    openGraph: {
      type: "website",
      siteName: "PolicyEngine",
      title: POLICY_ANALYSIS_TITLE,
      description,
      images: [image],
    },
    twitter: {
      card: "summary_large_image",
      title: POLICY_ANALYSIS_TITLE,
      description,
      images: [image],
    },
  };
}

// Drawn by scripts/income-shift-card.html, whose heading is the page's own
// with "work" for "labor", which the UK page spells "labour".
export const INCOME_SHIFT_CARD = {
  path: "/images/og/income-shift.png",
  width: 1200,
  height: 630,
};

// True of the US and UK pages alike: both shift income in steps, estimate
// these four outcomes and model no behavioral responses.
function incomeShiftMetadata() {
  const title =
    "How taxes and benefits respond if income shifts from work to capital";
  const description =
    "For our study of AI and inequality, we shift income from work to capital in steps. We estimate how taxes, benefits, household incomes and inequality change under current law, leaving out how people might respond.";
  const image = {
    url: `${SITE_URL}${INCOME_SHIFT_CARD.path}`,
    width: INCOME_SHIFT_CARD.width,
    height: INCOME_SHIFT_CARD.height,
    alt: "What if income shifts from work to capital? A staircase splits a band in two. With each step, income from capital takes up more of the band and income from work takes up less.",
  };
  return {
    title: `${title} | PolicyEngine`,
    description,
    openGraph: {
      type: "website",
      siteName: "PolicyEngine",
      title,
      description,
      images: [image],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
      images: [image],
    },
  };
}
