/**
 * References database in BibTeX-inspired format
 * Extracted from "Economics of Transformative AI" course materials
 * by Phil Trammell and Zach Mazlish, Stanford Digital Economy Lab, 2025
 *
 * Each reference contains:
 * - id: Unique identifier (convention: LastnameYYYY or LastnameLastnameYYYY)
 * - type: article, book, inproceedings, techreport, misc, etc.
 * - Standard BibTeX fields: author, title, year, journal, etc.
 * - Optional: url, doi, abstract
 *
 * Entries the overview page cites also carry a display field, which the
 * BibTeX export leaves out:
 * - label: the short name the page shows beside a figure ("MIT Iceberg Index")
 *
 * The overview reaches each entry through cite(id), so every figure's label,
 * year and link come from one record here.
 */

export const references = [
  {
    id: "TrammellandMazlish2025",
    type: "misc",
    author: "Trammell, Philip and Mazlish, Zach",
    title: "Economics of Transformative AI Course Materials",
    year: 2025,
    note: "Two-week summer program hosted at the Stanford Digital Economy Lab, August 16-29, 2025",
    url: "https://docs.google.com/document/d/1hS-Pu0gq22IwB9mWeig8Ui9kvUITgHj9eH3ik2zNVpo",
  },
  {
    id: "Zeira1998",
    type: "article",
    author: "Zeira, Joseph",
    title: "Workers, Machines, and Economic Growth",
    year: 1998,
    journal: "Quarterly Journal of Economics",
    url: "https://josephzeira.weebly.com/uploads/5/7/3/4/57342721/98_qje.pdf",
  },
  {
    id: "Aghion2019",
    type: "article",
    author: "Aghion, Philippe and Jones, Benjamin F. and Jones, Charles I.",
    title: "Artificial Intelligence and Economic Growth",
    year: 2019,
    url: "https://web.stanford.edu/~chadj/AJJ-AIandGrowth.pdf",
  },
  {
    id: "Acemoglu2025",
    type: "article",
    author: "Acemoglu, Daron",
    title: "The Simple Macroeconomics of AI",
    year: 2025,
    journal: "Economic Policy",
    volume: 40,
    number: 121,
    pages: "13-58",
    doi: "10.1093/epolic/eiae042",
    url: "https://academic.oup.com/economicpolicy/article/40/121/13/7728473",
  },
  {
    id: "Autor2024",
    type: "techreport",
    author: "Autor, David H.",
    title: "Applying AI to Rebuild Middle Class Jobs",
    year: 2024,
    institution: "NBER",
    number: "32140",
    url: "https://www.nber.org/system/files/working_papers/w32140/w32140.pdf",
  },
  {
    id: "Brynjolfsson2021",
    type: "article",
    author: "Brynjolfsson, Erik and Rock, Daniel and Syverson, Chad",
    title:
      "The Productivity J-Curve: How Intangibles Complement General Purpose Technologies",
    year: 2021,
    journal: "American Economic Journal: Macroeconomics",
    url: "https://pubs.aeaweb.org/doi/pdfplus/10.1257/mac.20180386",
  },
  {
    id: "AghionandBunel2024",
    type: "article",
    author: "Aghion, Philippe and Bunel, Simon",
    title: "AI and Growth",
    year: 2024,
    url: "https://www.frbsf.org/wp-content/uploads/AI-and-Growth-Aghion-Bunel.pdf",
  },
  {
    id: "HumlumandVestergaard2024",
    type: "techreport",
    author: "Humlum, Anders and Vestergaard, Emilie",
    title: "The Adoption of ChatGPT",
    year: 2024,
    institution: "IZA",
    note: "Discussion Paper No. 16992, May 2024",
    url: "https://www.iza.org/publications/dp/16992",
  },
  {
    id: "BrynjolfssonChandarandChen2026",
    type: "techreport",
    author: "Brynjolfsson, Erik and Chandar, Bharat and Chen, Ruyu",
    title:
      "Canaries in the Coal Mine? Six Facts about the Recent Employment Effects of Artificial Intelligence",
    year: 2026,
    institution: "Stanford Digital Economy Lab",
    note: "Working paper, revised August 12, 2026",
    label: "Stanford DEL",
    url: "https://digitaleconomy.stanford.edu/publication/canaries-in-the-coal-mine-six-facts-about-the-recent-employment-effects-of-artificial-intelligence/",
  },
  {
    id: "Liuetal2025",
    type: "techreport",
    author:
      "Liu, Huben and Papanikolaou, Dimitris and Schmidt, Lawrence D. W. and Seegmiller, Bryan",
    title:
      "Technology and Labor Markets: Past, Present, and Future; Evidence from Two Centuries of Innovation",
    year: 2025,
    institution: "NBER",
    number: "34386",
    note: "Brookings Papers on Economic Activity, Fall 2025",
    url: "https://www.brookings.edu/wp-content/uploads/2025/09/4_Liu-et-al_unembargoed.pdf",
  },
  {
    id: "Hanson2001",
    type: "article",
    author: "Hanson, Robin",
    title: "Economic Growth Given Machine Intelligence",
    year: 2001,
    url: "https://mason.gmu.edu/~rhanson/aigrow.pdf",
  },
  {
    id: "Acemoglu2003",
    type: "article",
    author: "Acemoglu, Daron",
    title: "Labor- and Capital-Augmenting Technical Change",
    year: 2003,
    url: "https://economics.mit.edu/sites/default/files/publications/labor-and-capital-augmenting.pdf",
  },
  {
    id: "SachsandKotlikoff2012",
    type: "techreport",
    author: "Sachs, Jeffrey D. and Kotlikoff, Laurence J.",
    title: "Smart Machines and Long-Term Misery",
    year: 2012,
    institution: "NBER",
    number: "18629",
    url: "https://www.nber.org/system/files/working_papers/w18629/revisions/w18629.rev0.pdf",
  },
  {
    id: "Nordhaus2021",
    type: "article",
    author: "Nordhaus, William D.",
    title:
      "Are We Approaching an Economic Singularity? Information Technology and the Future of Economic Growth",
    journal: "American Economic Journal: Macroeconomics",
    volume: 13,
    number: 1,
    pages: "299-332",
    doi: "10.1257/mac.20170105",
    year: 2021,
    url: "https://williamnordhaus.com/files/williamdnordhaus/files/singularity-2021.pdf",
  },
  {
    id: "RayandMookherjee2022",
    type: "article",
    author: "Ray, Debraj and Mookherjee, Dilip",
    title: "Growth, Automation, and the Long-Run Share of Labor",
    year: 2022,
    journal: "Review of Economic Dynamics",
    volume: 46,
    pages: "1-26",
    doi: "10.1016/j.red.2021.09.003",
    url: "https://www.sciencedirect.com/science/article/pii/S1094202521000661",
  },
  {
    id: "Bessen2018",
    type: "techreport",
    author: "Bessen, James",
    title: "AI and Jobs: The Role of Demand",
    year: 2018,
    institution: "NBER",
    number: "24235",
    url: "https://www.nber.org/system/files/working_papers/w24235/w24235.pdf",
  },
  {
    id: "Sotala2012",
    type: "article",
    author: "Sotala, Kaj",
    title: "Advantages of Artificial Intelligences, Uploads, and Digital Minds",
    year: 2012,
    url: "https://intelligence.org/files/AdvantagesOfAIs.pdf",
  },
  {
    id: "Agrawal2019",
    type: "techreport",
    author: "Agrawal, Ajay and Gans, Joshua S. and Goldfarb, Avi",
    title:
      "Exploring the Impact of Artificial Intelligence: Prediction versus Judgment",
    year: 2019,
    institution: "NBER",
    number: "24541",
    url: "https://www.nber.org/system/files/working_papers/w24541/w24541.pdf",
  },
  {
    id: "EthandDavidson2025",
    type: "article",
    author: "Eth, Daniel and Davidson, Tom",
    title: "Will AI R&D Automation Cause a Software Intelligence Explosion?",
    year: 2025,
    url: "https://www.forethought.org/research/will-ai-r-and-d-automation-cause-a-software-intelligence-explosion",
  },
  {
    id: "DavidsonandHoulden2025",
    type: "article",
    author: "Davidson, Tom and Houlden, Tom",
    title: "How Quick and Big Would a Software Intelligence Explosion Be?",
    year: 2025,
    url: "https://www.forethought.org/research/how-quick-and-big-would-a-software-intelligence-explosion-be",
  },
  {
    id: "ErdilandBarnett2025",
    type: "article",
    author: "Erdil, Ege and Barnett, Megan",
    title: "Most AI Value Will Come From Broad Automation, Not from R&D",
    year: 2025,
    url: "https://epoch.ai/gradient-updates/most-ai-value-will-come-from-broad-automation-not-from-r-d",
  },
  {
    id: "Kremer1993",
    type: "article",
    author: "Kremer, Michael",
    title:
      "Population Growth and Technological Change: One Million B.C. to 1990",
    year: 1993,
    journal: "Quarterly Journal of Economics",
    url: "https://faculty.econ.ucdavis.edu/faculty/gclark/210a/readings/kremer1993.pdf",
  },
  {
    id: "Roodman2020",
    type: "article",
    author: "Roodman, David",
    title: "Modeling the Human Trajectory",
    year: 2020,
    url: "https://www.openphilanthropy.org/wp-content/uploads/Modeling-the-human-trajectory-2.pdf",
  },
  {
    id: "Davidson2021",
    type: "article",
    author: "Davidson, Tom",
    title: "Could Advanced AI Drive Explosive Economic Growth?",
    year: 2021,
    url: "https://www.openphilanthropy.org/research/could-advanced-ai-drive-explosive-economic-growth/",
  },
  {
    id: "DavidsonandHadshar2025",
    type: "article",
    author: "Davidson, Tom and Hadshar, Lukas",
    title: "The Industrial Explosion",
    year: 2025,
    url: "https://www.forethought.org/research/the-industrial-explosion",
  },
  {
    id: "Villalobos2023",
    type: "article",
    author: "Villalobos, Pablo",
    title: "Scaling Laws Literature Review",
    year: 2023,
    url: "https://epoch.ai/blog/scaling-laws-literature-review",
  },
  {
    id: "Nordhaus2004",
    type: "techreport",
    author: "Nordhaus, William D.",
    title: "Schumpeterian Profits in the American Economy",
    year: 2004,
    institution: "NBER",
    number: "10433",
    url: "https://www.nber.org/system/files/working_papers/w10433/w10433.pdf",
  },
  {
    id: "KorinekandStiglitz2021",
    type: "techreport",
    author: "Korinek, Anton and Stiglitz, Joseph E.",
    title:
      "Artificial Intelligence, Globalization, and Strategies for Economic Development",
    year: 2021,
    institution: "NBER",
    number: "28453",
    url: "https://www.nber.org/system/files/working_papers/w28453/w28453.pdf",
  },
  {
    id: "Bostrom2003",
    type: "article",
    author: "Bostrom, Nick",
    title:
      "Astronomical Waste: The Opportunity Cost of Delayed Technological Development",
    year: 2003,
    url: "https://nickbostrom.com/papers/astronomical-waste/",
  },
  {
    id: "Nordhaus2009",
    type: "techreport",
    author: "Nordhaus, William D.",
    title: "An Analysis of the Dismal Theorem",
    year: 2009,
    institution: "Cowles Foundation, Yale University",
    note: "Discussion Paper No. 1686",
    url: "https://elischolar.library.yale.edu/cowles-discussion-paper-series/2003/",
  },
  {
    id: "Beckstead2013",
    type: "article",
    author: "Beckstead, Nick",
    title: "On the Overwhelming Importance of Shaping the Far Future",
    year: 2013,
    url: "https://80000hours.org/wp-content/uploads/2022/01/Beckstead-Nick-On-the-Overwhelming-Importance-of-Shaping-the-Far-Future-better-formatting.pdf",
  },
  {
    id: "GreavesandMacAskill2021",
    type: "article",
    author: "Greaves, Hilary and MacAskill, William",
    title: "The Case for Strong Longtermism",
    year: 2021,
    url: "https://globalprioritiesinstitute.org/wp-content/uploads/The-Case-for-Strong-Longtermism-GPI-Working-Paper-June-2021-2-2.pdf",
  },
  {
    id: "Jones2024",
    type: "article",
    author: "Jones, Charles I.",
    title: "The AI Dilemma: Growth versus Existential Risk",
    year: 2024,
    journal: "American Economic Review: Insights",
    url: "https://www.aeaweb.org/articles?id=10.1257/aeri.20230570&from=f",
  },
  {
    id: "TrammellandAschenbrenner2025",
    type: "article",
    author: "Trammell, Philip and Aschenbrenner, Leopold",
    title: "Existential Risk and Growth",
    year: 2025,
    url: "https://philiptrammell.com/static/Existential_Risk_and_Growth.pdf",
  },
  {
    id: "AcemogluandLensman2024",
    type: "article",
    author: "Acemoglu, Daron and Lensman, Todd",
    title: "Regulating Transformative Technologies",
    year: 2024,
    url: "https://economics.mit.edu/sites/default/files/2024-10/Regulating%20Transformative%20Technologies.pdf",
  },
  {
    id: "Chopraetal2025",
    type: "misc",
    author:
      "Chopra, Ayush and Bhattacharya, Santanu and Salvador, DeAndrea and Paul, Ayan and Wright, Teddy and Garg, Aditi and Ahmad, Feroz and Schwarze, Alice C. and Raskar, Ramesh and Balaprakash, Prasanna",
    title:
      "The Iceberg Index: Measuring Skills-centered Exposure in the AI Economy",
    year: 2025,
    note: "arXiv preprint 2510.25137, version 2 (November 26, 2025)",
    label: "MIT Iceberg Index",
    url: "https://arxiv.org/abs/2510.25137",
  },
  {
    id: "Minnitietal2025",
    type: "article",
    author: "Minniti, Antonio and Prettner, Klaus and Venturini, Francesco",
    title: "AI Innovation and the Labor Share in European Regions",
    year: 2025,
    journal: "European Economic Review",
    volume: 177,
    pages: "105043",
    doi: "10.1016/j.euroecorev.2025.105043",
    label: "Minniti, Prettner and Venturini",
    url: "https://doi.org/10.1016/j.euroecorev.2025.105043",
  },
  {
    id: "Rockalletal2025",
    type: "techreport",
    author: "Rockall, Emma and Tavares, Marina M. and Pizzinelli, Carlo",
    title: "AI Adoption and Inequality",
    year: 2025,
    institution: "IMF",
    number: "WP/25/68",
    label: "IMF Working Paper",
    url: "https://www.imf.org/en/Publications/WP/Issues/2025/04/04/AI-Adoption-and-Inequality-565729",
  },
  {
    id: "AnthropicEconomicIndex2026",
    type: "techreport",
    author:
      "Massenkoff, Maxim and Lyubich, Eva and McCrory, Peter and Appel, Ruth and Heller, Ryan",
    title: "Anthropic Economic Index Report: Learning Curves",
    year: 2026,
    institution: "Anthropic",
    note: "March 24, 2026",
    label: "Anthropic Economic Index",
    url: "https://www.anthropic.com/research/economic-index-march-2026-report",
  },
  {
    id: "PWBM2025",
    type: "techreport",
    author: "Arnon, Alexander",
    title: "The Projected Impact of Generative AI on Future Productivity Growth",
    year: 2025,
    institution: "Penn Wharton Budget Model",
    note: "September 8, 2025",
    label: "Penn Wharton Budget Model",
    url: "https://budgetmodel.wharton.upenn.edu/p/2025-09-08-the-projected-impact-of-generative-ai-on-future-productivity-growth/",
  },
  {
    id: "KorinekandLockwood2026",
    type: "misc",
    author: "Korinek, Anton and Lockwood, Lee M.",
    title: "The Future of Tax Policy: A Public Finance Framework for the Age of AI",
    year: 2026,
    note: "Brookings Institution, January 8, 2026",
    label: "Brookings",
    url: "https://www.brookings.edu/articles/future-tax-policy-a-public-finance-framework-for-the-age-of-ai/",
  },
  {
    id: "BrynjolfssonKorinekAgrawal2025",
    type: "techreport",
    author: "Brynjolfsson, Erik and Korinek, Anton and Agrawal, Ajay K.",
    title: "A Research Agenda for the Economics of Transformative AI",
    year: 2025,
    institution: "NBER",
    number: "34256",
    url: "https://www.nber.org/papers/w34256",
  },
  {
    id: "CBO2025",
    type: "techreport",
    author: "Congressional Budget Office",
    title:
      "CBO Explains Common Sources of Uncertainty in Cost Estimates for Legislation",
    year: 2025,
    institution: "Congressional Budget Office",
    note: "Budget primer, February 2025",
    label: "CBO",
    url: "https://www.cbo.gov/publication/60984",
  },
  {
    id: "JungandSrinivasaDesikan2024",
    type: "techreport",
    author: "Jung, Carsten and Srinivasa Desikan, Bhargav",
    title:
      "Transformed by AI: How Generative Artificial Intelligence Could Affect Work in the UK, and How to Manage It",
    year: 2024,
    institution: "IPPR",
    note: "March 27, 2024",
    label: "IPPR",
    url: "https://www.ippr.org/articles/transformed-by-ai",
  },
  {
    id: "DfE2023",
    type: "techreport",
    author: "Unit for Future Skills, Department for Education",
    title: "The Impact of AI on UK Jobs and Training",
    year: 2023,
    institution: "Department for Education",
    note: "November 2023",
    label: "DfE Unit for Future Skills",
    url: "https://assets.publishing.service.gov.uk/media/656856b8cc1ec500138eef49/Gov.UK_Impact_of_AI_on_UK_Jobs_and_Training.pdf",
  },
  {
    id: "WarwickIER2026",
    type: "techreport",
    author: "Bosworth, Derek and Cárdenas-Rubio, Jeisson",
    title:
      "AI Skills for Life and Work: Labour Market and Skills Projections",
    year: 2026,
    institution: "Department for Culture, Media and Sport and Department for Science, Innovation and Technology",
    note: "Warwick Institute for Employment Research, January 28, 2026",
    label: "GOV.UK AI skills projections",
    url: "https://www.gov.uk/government/publications/ai-skills-for-life-and-work-labour-market-and-skills-projections/ai-skills-for-life-and-work-labour-market-and-skills-projections",
  },
  {
    id: "PwCUK2026",
    type: "misc",
    author: "PwC UK",
    title:
      "UK AI Hiring and Wages Surge as They Outpace Jobs Market: PwC AI Jobs Barometer",
    year: 2026,
    note: "Press release on the 2026 AI Jobs Barometer, June 15, 2026",
    label: "PwC UK",
    url: "https://www.pwc.co.uk/press-room/press-releases/research-commentary/2026/ai-jobs-barometer-2026.html",
  },
  {
    id: "DSIT2026",
    type: "techreport",
    author: "Department for Science, Innovation and Technology",
    title: "AI Opportunities Action Plan: One Year On",
    year: 2026,
    institution: "Department for Science, Innovation and Technology",
    note: "January 29, 2026",
    label: "GOV.UK AI Opportunities Action Plan",
    url: "https://www.gov.uk/government/publications/ai-opportunities-action-plan-one-year-on/ai-opportunities-action-plan-one-year-on",
  },
  {
    id: "HMTDSIT2026",
    type: "techreport",
    author:
      "HM Treasury and Department for Science, Innovation and Technology",
    title: "Introducing the AI Economics Institute",
    year: 2026,
    institution: "HM Treasury",
    note: "June 8, 2026",
    label: "AI Economics Institute",
    url: "https://www.gov.uk/government/publications/introducing-the-ai-economics-institute",
  },
  {
    id: "Halperinetal2025",
    type: "article",
    author:
      "Halperin, Basil and Ho, Benjamin and Srinivasan, Akhil and Tao, Siyuan",
    title: "Is Automating AI Research Enough?",
    year: 2025,
    url: "https://www.basilhalperin.com/papers/shs.pdf",
  },
  {
    id: "BenzellKotlikoffYe2025",
    type: "article",
    author: "Benzell, Seth G. and Kotlikoff, Laurence J. and Ye, Yifan",
    title: "The Future of Global Economic Power",
    year: 2025,
    journal: "Oxford Review of Economic Policy",
    url: "https://digitalcommons.chapman.edu/economics_articles/288/",
  },
  {
    id: "Zakeriniaetal2024",
    type: "article",
    author: "Zakerinia, Saeede and Chen, Jingyu and Srinivasan, Suraj",
    title:
      "Displacement or Complementarity? The Impact of AI on Occupational Tasks",
    year: 2024,
    url: "https://www.hbs.edu/faculty/Pages/item.aspx?num=67045",
  },
  {
    id: "OECD2024",
    type: "techreport",
    author: "OECD",
    title: "What Impact Has AI Had on Wage Inequality?",
    year: 2024,
    institution: "OECD",
    url: "https://www.oecd.org/en/publications/what-impact-has-ai-had-on-wage-inequality_7fb21f59-en.html",
  },
  {
    id: "GovAI2025",
    type: "techreport",
    author: "GovAI",
    title: "AI's Impact on Income Inequality in the US",
    year: 2025,
    institution: "GovAI",
    url: "https://www.governance.ai/research-paper/ais-impact-on-income-inequality-in-the-us",
  },
  {
    id: "ConvergenceAnalysis2025",
    type: "techreport",
    author: "Convergence Analysis",
    title: "Threshold 2030: Comprehensive Summary",
    year: 2025,
    institution: "Convergence Analysis",
    url: "https://www.convergenceanalysis.org/threshold-2030/comprehensive-summary",
  },
];

/**
 * Get reference by ID
 */
export function getReferenceById(id) {
  return references.find((ref) => ref.id === id);
}

/**
 * Resolve a reference for the overview: the label to show beside a figure,
 * the page to link, and the record. An unknown id throws, so a typo fails the
 * tests instead of shipping a dead link.
 */
export function cite(id) {
  const ref = getReferenceById(id);
  if (!ref) {
    throw new Error(`Unknown reference id: ${id}`);
  }
  return { ref, label: ref.label ?? ref.author, url: ref.url };
}

/**
 * Get all references sorted by year (descending) then author
 */
export function getAllReferences() {
  return [...references].sort((a, b) => {
    if (b.year !== a.year) {
      return b.year - a.year;
    }
    return a.author.localeCompare(b.author);
  });
}

/**
 * Get references by type
 */
export function getReferencesByType(type) {
  return references.filter((ref) => ref.type === type);
}

/**
 * Format author names for display
 */
export function formatAuthors(authorString) {
  return authorString;
}

/**
 * Generate APA-style citation
 */
export function formatAPACitation(reference) {
  const {
    author,
    year,
    title,
    journal,
    volume,
    number,
    pages,
    institution,
    note,
  } = reference;

  let citation = `${author} (${year}).`;

  if (title) {
    citation += ` ${title}.`;
  }

  if (journal) {
    citation += ` <em>${journal}</em>`;
    if (volume) citation += `, ${volume}`;
    if (number) citation += `(${number})`;
    if (pages) citation += `, ${pages}`;
    citation += ".";
  }

  if (institution && reference.type === "techreport") {
    citation += ` ${institution}`;
    if (reference.number) citation += ` Working Paper ${reference.number}`;
    citation += ".";
  }

  if (note) {
    citation += ` ${note}.`;
  }

  return citation;
}

/**
 * Generate BibTeX entry
 */
export function formatBibTeX(reference) {
  const {
    id,
    type,
    author,
    title,
    year,
    journal,
    volume,
    number,
    pages,
    institution,
    note,
    doi,
    url,
  } = reference;

  let bibtex = `@${type}{${id},\n`;
  if (author) bibtex += `  author = {${author}},\n`;
  if (title) bibtex += `  title = {${title}},\n`;
  if (journal) bibtex += `  journal = {${journal}},\n`;
  if (institution) bibtex += `  institution = {${institution}},\n`;
  if (year) bibtex += `  year = {${year}},\n`;
  if (volume) bibtex += `  volume = {${volume}},\n`;
  if (number) bibtex += `  number = {${number}},\n`;
  if (pages) bibtex += `  pages = {${pages}},\n`;
  if (note) bibtex += `  note = {${note}},\n`;
  if (doi) bibtex += `  doi = {${doi}},\n`;
  if (url) bibtex += `  url = {${url}},\n`;
  bibtex += "}";

  return bibtex;
}
