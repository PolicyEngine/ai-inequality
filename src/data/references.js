/**
 * References database for the AI inequality site.
 *
 * This is the single source of truth for both the /references page and the
 * topic-organized cards on the Research page. The overview also links
 * to entries here through cite(id). Each entry has:
 *   - id:       unique identifier (LastnameYYYY / LastnameLastnameYYYY style)
 *   - type:     BibTeX-style type (article, techreport, misc, book, ...)
 *   - author, title: required
 *   - year:    optional for undated sources
 *   - label:   optional short name for the overview, omitted from BibTeX
 *   - journal/volume/number/pages/institution/note: when applicable
 *   - url:      canonical link (prefer DOI url > publisher > working paper PDF)
 *   - doi:      optional, used for the citation link if present
 *   - topics:   array of topic slugs from `TOPICS` below — drives Research.jsx
 *   - summary:  one- or two-sentence takeaway in plain text, for Research cards
 *
 * Topics are tags, not exclusive categories — most papers carry 2-3.
 */

export const TOPICS = {
  productivity_empirical: {
    title: "Empirical evidence on AI productivity",
    blurb:
      "Experiments and observational studies of how generative AI changes workers' output and quality and how the gains differ by experience, plus estimates of AI's aggregate productivity potential and of how productivity statistics capture new technologies.",
  },
  labor_markets: {
    title: "AI and labor markets",
    blurb:
      "How AI could change employment, wages and the mix of jobs. Autor (2024) argues, as a possibility rather than a forecast, that AI used well could help rebuild middle-skill jobs; Liu et al. (2025) project from almost two centuries of patent data that AI will shift relative labor demand toward occupations with less education and lower pay, the reverse of earlier technologies.",
  },
  exposure_measurement: {
    title: "Occupational exposure measurement",
    blurb:
      "Methods for measuring how exposed occupations, industries, places and skills are to AI. Projections such as PWBM's (2025) start from these measures; PWBM sorts tasks with Eloundou et al.'s (2024) classification.",
  },
  ai_adoption: {
    title: "AI adoption and diffusion",
    blurb:
      "Surveys of workers and employers, and data on how people use one AI system (Claude), showing who uses AI at work, for which tasks, and what employers expect it to change.",
  },
  growth_theory: {
    title: "Growth, productivity, and macro modeling",
    blurb:
      "Models and estimates of how AI and automation could affect productivity, GDP and long-run growth, with the earlier growth theory they build on and industry estimates of AI's economic potential.",
  },
  capital_labor: {
    title: "Capital, labor, and the Piketty debate",
    blurb:
      "Whether AI tilts income shares toward capital, and what that implies for taxation, ownership, and political economy.",
  },
  inequality_distribution: {
    title: "Inequality and distribution",
    blurb:
      "Research on how AI could affect wage and wealth inequality, the labor share and the spread of gains across countries, mostly from models and simulations, with a few early empirical estimates.",
  },
  tax_policy: {
    title: "Tax policy in the age of AI",
    blurb:
      "Tax and regulatory responses to AI: capital, consumption and automation taxes, limits on the pace of adoption, and the risk that AI erodes the labor-income tax base.",
  },
  ubi_transfers: {
    title: "Income support and transfers",
    blurb:
      "Proposals for distributing income if AI lowers the value of work, through benefits or wider capital ownership.",
  },
  microsimulation: {
    title: "Tax-benefit microsimulation",
    blurb:
      "Models that compute how tax and benefit rules, and reforms to them, change household incomes and their distribution.",
  },
  general_equilibrium: {
    title: "Dynamic OLG and general equilibrium",
    blurb:
      "Overlapping-generations and broader GE models that capture intergenerational, savings, and capital-accumulation responses.",
  },
  stochastic_forecasting: {
    title: "Stochastic economic forecasting",
    blurb:
      "Ways to describe uncertainty in macroeconomic inputs: growth-at-risk models of the full distribution of future GDP growth, CBO's Bayesian vector autoregression for uncertainty around its economic forecast, and how CBO treats uncertainty in cost estimates.",
  },
  transformative_ai: {
    title: "Transformative AI and explosive growth",
    blurb:
      "Models and arguments about whether AI could drive qualitative shifts in the growth rate, R&D dynamics, or industrial output.",
  },
  scenarios: {
    title: "AI scenarios and futures",
    blurb:
      "Scenario sets and arguments about how AI's economic effects could unfold, usable as inputs to analysis of how taxes and transfers would change the outcome.",
  },
  existential_risk: {
    title: "Long-run, existential, and welfare framing",
    blurb:
      "Frameworks for weighing growth against catastrophic and existential risk and for valuing the far future, some written about AI and some about technology or catastrophe in general.",
  },
  uk: {
    title: "United Kingdom evidence",
    blurb:
      "UK studies of AI exposure, projected AI jobs and pay premiums for AI skills, a model of AI's effects on UK inequality, and the government units set up to build evidence on AI's labour-market effects.",
  },
};

export const references = [
  // -------------------------------------------------------------------------
  // Empirical AI productivity field studies
  // -------------------------------------------------------------------------
  {
    id: "BrynjolfssonLiRaymond2025",
    type: "article",
    author: "Brynjolfsson, Erik and Li, Danielle and Raymond, Lindsey R.",
    title: "Generative AI at Work",
    year: 2025,
    journal: "Quarterly Journal of Economics",
    volume: 140,
    number: 2,
    pages: "889-942",
    doi: "10.1093/qje/qjae044",
    url: "https://academic.oup.com/qje/article/140/2/889/7990658",
    topics: ["productivity_empirical"],
    summary:
      "Studying the staggered rollout of a generative AI assistant to 5,172 customer-support agents, the authors find access raised issues resolved per hour by 15% on average. Less skilled and less experienced agents resolved 30% more issues per hour and improved on every productivity measure, while the most experienced and highest-skilled agents saw small gains in speed and small declines in quality.",
  },
  {
    id: "NoyandZhang2023",
    type: "article",
    author: "Noy, Shakked and Zhang, Whitney",
    title:
      "Experimental Evidence on the Productivity Effects of Generative Artificial Intelligence",
    year: 2023,
    journal: "Science",
    volume: 381,
    number: 6654,
    pages: "187-192",
    doi: "10.1126/science.adh2586",
    url: "https://www.science.org/doi/10.1126/science.adh2586",
    topics: ["productivity_empirical"],
    summary:
      "In a preregistered online experiment, 453 college-educated professionals did occupation-specific midlevel writing tasks; those randomly given ChatGPT took 40% less time on average and produced output rated 18% higher in quality, and inequality between workers decreased.",
  },
  {
    id: "Pengetal2023",
    type: "misc",
    author:
      "Peng, Sida and Kalliamvakou, Eirini and Cihon, Peter and Demirer, Mert",
    title:
      "The Impact of AI on Developer Productivity: Evidence from GitHub Copilot",
    year: 2023,
    note: "arXiv preprint 2302.06590",
    url: "https://arxiv.org/abs/2302.06590",
    topics: ["productivity_empirical"],
    summary:
      "In a controlled experiment, 95 developers recruited through Upwork were randomly assigned to get GitHub Copilot (45) or not (50); among those who completed the task, the Copilot group implemented an HTTP server in JavaScript 55.8% faster (95% CI 21% to 89%). The authors report suggestive evidence that less experienced developers, developers aged 25 to 44 and those who code more hours a day gained more.",
  },
  {
    id: "DellAcquaetal2023",
    type: "techreport",
    author:
      "Dell'Acqua, Fabrizio and McFowland III, Edward and Mollick, Ethan and Lifshitz-Assaf, Hila and Kellogg, Katherine C. and Rajendran, Saran and Krayer, Lisa and Candelon, François and Lakhani, Karim R.",
    title:
      "Navigating the Jagged Technological Frontier: Field Experimental Evidence of the Effects of Artificial Intelligence on Knowledge Worker Productivity and Quality",
    year: 2023,
    institution: "Harvard Business School",
    number: "24-013",
    url: "https://www.hbs.edu/faculty/Pages/item.aspx?num=64700",
    topics: ["productivity_empirical"],
    summary:
      "In a preregistered experiment with 758 Boston Consulting Group consultants, those given GPT-4 completed 12.2% more of 18 realistic tasks inside AI's capability frontier, worked about 25% faster and produced higher-quality work. On one complex task outside the frontier, they were 19 percentage points less likely to reach a correct solution.",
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
    topics: ["ai_adoption"],
    summary:
      "Surveys Danish workers in occupations exposed to ChatGPT to measure adoption and the barriers to using it at work.",
  },

  // -------------------------------------------------------------------------
  // Occupational exposure measurement
  // -------------------------------------------------------------------------
  {
    id: "Eloundouetal2024",
    type: "article",
    author:
      "Eloundou, Tyna and Manning, Sam and Mishkin, Pamela and Rock, Daniel",
    title: "GPTs are GPTs: Labor Market Impact Potential of LLMs",
    year: 2024,
    journal: "Science",
    volume: 384,
    number: 6702,
    pages: "1306-1308",
    doi: "10.1126/science.adj0998",
    url: "https://www.science.org/doi/10.1126/science.adj0998",
    topics: ["exposure_measurement"],
    summary:
      "Eloundou, Manning, Mishkin and Rock estimate that about 80% of US workers hold jobs with at least 10% of tasks exposed to LLMs, and 18.5% hold jobs with more than half exposed. A task is exposed if an LLM could halve the time it takes at the same quality; it counts half if that needs additional software. Higher-wage jobs are more exposed.",
  },
  {
    id: "FeltenRajSeamans2021",
    type: "article",
    author: "Felten, Edward W. and Raj, Manav and Seamans, Robert",
    title:
      "Occupational, Industry, and Geographic Exposure to Artificial Intelligence: A Novel Dataset and Its Potential Uses",
    year: 2021,
    journal: "Strategic Management Journal",
    volume: 42,
    number: 12,
    pages: "2195-2217",
    doi: "10.1002/smj.3286",
    url: "https://onlinelibrary.wiley.com/doi/10.1002/smj.3286",
    topics: ["exposure_measurement"],
    summary:
      "Felten, Raj and Seamans create and validate the AI Occupational Exposure (AIOE) measure and use it to build industry-level (AIIE) and county-level (AIGE) measures of exposure to AI.",
  },
  {
    id: "Webb2020",
    type: "techreport",
    author: "Webb, Michael",
    title: "The Impact of Artificial Intelligence on the Labor Market",
    year: 2020,
    institution: "SSRN",
    url: "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3482150",
    topics: ["exposure_measurement"],
    summary:
      "Webb measures occupations' exposure to a technology by the overlap between patent text and job-task descriptions and finds that, unlike software and robots, AI is directed at high-skilled tasks; if past substitution patterns hold, the paper estimates AI will reduce 90:10 wage inequality but not affect the top 1%.",
  },
  {
    id: "Zakeriniaetal2024",
    type: "techreport",
    author: "Chen, Wilbur Xinyuan and Srinivasan, Suraj and Zakerinia, Saleh",
    title:
      "Displacement or Complementarity? The Labor Market Impact of Generative AI",
    year: 2024,
    institution: "Harvard Business School",
    number: "25-039",
    note: "December 2024",
    url: "https://www.hbs.edu/faculty/Pages/item.aspx?num=67045",
    topics: ["exposure_measurement"],
  },

  // -------------------------------------------------------------------------
  // AI adoption
  // -------------------------------------------------------------------------
  {
    id: "BickBlandinDeming2024",
    type: "techreport",
    author: "Bick, Alexander and Blandin, Adam and Deming, David J.",
    title: "The Rapid Adoption of Generative AI",
    year: 2024,
    institution: "NBER",
    number: "32966",
    url: "https://www.nber.org/papers/w32966",
    topics: ["ai_adoption"],
    summary:
      "In a series of nationally representative US surveys, nearly 40% of people aged 18 to 64 used generative AI as of late 2024, and 23% of employed respondents had used it for work in the previous week. Measured from each technology's first mass-market product, work adoption has matched the PC's pace and overall adoption has outpaced the PC and the internet.",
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
    topics: ["ai_adoption"],
    summary:
      "Claude conversations through February 2026 involved at least a quarter of listed tasks for about 49% of occupations. From February 5 to 12, 53% of the sampled Claude.ai conversations followed augmentation patterns and 44% followed automation patterns.",
  },

  // -------------------------------------------------------------------------
  // AI and labor markets — debate and evidence
  // -------------------------------------------------------------------------
  {
    id: "Autor2024",
    type: "techreport",
    author: "Autor, David H.",
    title: "Applying AI to Rebuild Middle Class Jobs",
    year: 2024,
    institution: "NBER",
    number: "32140",
    url: "https://www.nber.org/papers/w32140",
    topics: ["labor_markets"],
    summary:
      "Autor argues that AI, if used well, could let more workers with complementary knowledge take on decision-making tasks now reserved for elite experts, helping restore the middle-skill, middle-class jobs that automation and globalization hollowed out, and presents this as an argument about what is possible, not a forecast.",
  },
  {
    id: "AutorandThompson2025",
    type: "techreport",
    author: "Autor, David H. and Thompson, Neil",
    title: "Expertise",
    year: 2025,
    institution: "NBER",
    number: "33941",
    url: "https://www.nber.org/papers/w33941",
    topics: ["labor_markets"],
    summary:
      "Autor and Thompson argue that automation raises wages but reduces employment in occupations where it removes inexpert tasks, and does the reverse where it removes expert tasks, and they document both patterns in occupational data over four decades.",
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
    url: "https://www.nber.org/papers/w34386",
    topics: ["labor_markets"],
    summary:
      "Using patent texts spanning almost two centuries and census occupation data, the authors find that twentieth-century technology raised labor demand for occupations with higher education requirements, higher pay and more female workers; their calibrated model projects that AI will reverse this pattern, favoring lower-educated, lower-paid and more male-dominated occupations.",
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
    topics: ["labor_markets"],
    summary:
      "In US payroll data for a panel of ADP client firms, from November 2022 to June 2026, full-time employment among workers aged 22–25 in the two most AI-exposed quintiles of occupations ended 19% below where it would be had it kept pace with full-time employment of same-age workers in the three least-exposed quintiles.",
  },
  {
    id: "Bessen2018",
    type: "techreport",
    author: "Bessen, James",
    title: "AI and Jobs: The Role of Demand",
    year: 2018,
    institution: "NBER",
    number: "24235",
    url: "https://www.nber.org/papers/w24235",
    topics: ["labor_markets"],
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
    topics: ["labor_markets", "exposure_measurement"],
    summary:
      "The index estimates that AI can technically perform skills worth 11.7% of US wage value, about $1.2 trillion. It measures exposure, not job loss.",
  },

  // -------------------------------------------------------------------------
  // Growth and productivity
  // -------------------------------------------------------------------------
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
    topics: ["growth_theory"],
    summary:
      "Using a task-based model with existing estimates of AI exposure and task-level cost savings, Acemoglu predicts that AI will raise total factor productivity by no more than 0.66% over 10 years, and by less than 0.53% once harder-to-learn tasks are taken into account.",
  },
  {
    id: "Aghion2019",
    type: "incollection",
    author: "Aghion, Philippe and Jones, Benjamin F. and Jones, Charles I.",
    title: "Artificial Intelligence and Economic Growth",
    year: 2019,
    editor: "Agrawal, Ajay and Gans, Joshua and Goldfarb, Avi",
    booktitle: "The Economics of Artificial Intelligence: An Agenda",
    publisher: "University of Chicago Press",
    url: "https://web.stanford.edu/~chadj/AJJ-AIandGrowth.pdf",
    topics: ["growth_theory", "transformative_ai"],
    summary:
      "Aghion, Jones and Jones treat AI as the latest form of automation and ask how it will affect economic growth and the division of income between labor and capital, drawing on Baumol's cost disease to argue that growth may be held back by tasks that are essential but hard to improve.",
  },
  {
    id: "AghionandBunel2024",
    type: "misc",
    author: "Aghion, Philippe and Bunel, Simon",
    title: "AI and Growth: Where Do We Stand?",
    year: 2024,
    note: "Unpublished manuscript, June 2024",
    url: "https://www.frbsf.org/wp-content/uploads/AI-and-Growth-Aghion-Bunel.pdf",
    topics: ["growth_theory"],
  },
  {
    id: "Brynjolfsson2021",
    type: "article",
    author: "Brynjolfsson, Erik and Rock, Daniel and Syverson, Chad",
    title:
      "The Productivity J-Curve: How Intangibles Complement General Purpose Technologies",
    year: 2021,
    journal: "American Economic Journal: Macroeconomics",
    volume: 13,
    number: 1,
    pages: "333-372",
    doi: "10.1257/mac.20180386",
    url: "https://pubs.aeaweb.org/doi/10.1257/mac.20180386",
    topics: ["growth_theory", "productivity_empirical"],
  },
  {
    id: "ErdilandBesiroglu2023",
    type: "misc",
    author: "Erdil, Ege and Besiroglu, Tamay",
    title: "Explosive Growth from AI Automation: A Review of the Arguments",
    year: 2023,
    note: "arXiv preprint 2309.11690, version 3 (July 15, 2024)",
    url: "https://arxiv.org/abs/2309.11690",
    topics: ["growth_theory", "transformative_ai"],
    summary:
      "Erdil and Besiroglu review arguments that AI able to substitute broadly for human labor could push world economic growth above 30% a year, weigh nine counterarguments, and conclude that explosive growth is plausible but that high confidence in it is not yet warranted.",
  },
  {
    id: "BesiroglEmeryXuThompson2024",
    type: "article",
    author: "Besiroglu, Tamay and Emery-Xu, Nicholas and Thompson, Neil",
    title: "Economic Impacts of AI-Augmented R&D",
    year: 2024,
    journal: "Research Policy",
    volume: 53,
    number: 7,
    pages: "105037",
    doi: "10.1016/j.respol.2024.105037",
    url: "https://doi.org/10.1016/j.respol.2024.105037",
    topics: ["growth_theory", "transformative_ai"],
  },
  {
    id: "ThompsonGeManso2022",
    type: "misc",
    author: "Thompson, Neil C. and Ge, Shuning and Manso, Gabriel F.",
    title: "The Importance of (Exponentially More) Computing Power",
    year: 2022,
    note: "arXiv preprint 2206.14007",
    url: "https://arxiv.org/abs/2206.14007",
    topics: ["growth_theory"],
  },
  {
    id: "Villalobos2023",
    type: "misc",
    author: "Villalobos, Pablo",
    title: "Scaling Laws Literature Review",
    year: 2023,
    note: "Epoch AI",
    url: "https://epoch.ai/publications/scaling-laws-literature-review",
    topics: ["growth_theory"],
  },
  {
    id: "Halperinetal2025",
    type: "techreport",
    author:
      "Davidson, Tom and Halperin, Basil and Houlden, Thomas and Korinek, Anton",
    title:
      "When Does Automating AI Research Produce Explosive Growth? Feedback Loops in Innovation Networks",
    year: 2026,
    institution: "NBER",
    number: "35155",
    url: "https://www.nber.org/papers/w35155",
    topics: ["growth_theory", "transformative_ai"],
  },
  {
    id: "EthandDavidson2025",
    type: "misc",
    author: "Eth, Daniel and Davidson, Tom",
    title: "Will AI R&D Automation Cause a Software Intelligence Explosion?",
    year: 2025,
    note: "Forethought Research",
    url: "https://www.forethought.org/research/will-ai-r-and-d-automation-cause-a-software-intelligence-explosion",
    topics: ["transformative_ai", "scenarios"],
  },
  {
    id: "DavidsonandHoulden2025",
    type: "misc",
    author: "Davidson, Tom and Houlden, Tom",
    title: "How Quick and Big Would a Software Intelligence Explosion Be?",
    year: 2025,
    note: "Forethought Research",
    url: "https://www.forethought.org/research/how-quick-and-big-would-a-software-intelligence-explosion-be",
    topics: ["transformative_ai", "scenarios"],
  },
  {
    id: "DavidsonandHadshar2025",
    type: "misc",
    author: "Davidson, Tom and Hadshar, Rose",
    title: "The Industrial Explosion",
    year: 2025,
    note: "Forethought Research",
    url: "https://www.forethought.org/research/the-industrial-explosion",
    topics: ["transformative_ai", "scenarios"],
  },
  {
    id: "ErdilandBarnett2025",
    type: "misc",
    author: "Erdil, Ege and Barnett, Matthew",
    title: "Most AI Value Will Come From Broad Automation, Not from R&D",
    year: 2025,
    note: "Epoch AI Gradient Updates",
    url: "https://epoch.ai/gradient-updates/most-ai-value-will-come-from-broad-automation-not-from-r-d",
    topics: ["growth_theory", "scenarios"],
  },
  {
    id: "Davidson2021",
    type: "misc",
    author: "Davidson, Tom",
    title: "Could Advanced AI Drive Explosive Economic Growth?",
    year: 2021,
    institution: "Open Philanthropy",
    url: "https://www.openphilanthropy.org/research/could-advanced-ai-drive-explosive-economic-growth/",
    topics: ["transformative_ai", "growth_theory"],
  },
  {
    id: "Roodman2020",
    type: "misc",
    author: "Roodman, David",
    title: "Modeling the Human Trajectory",
    year: 2020,
    institution: "Open Philanthropy",
    url: "https://www.openphilanthropy.org/research/modeling-the-human-trajectory/",
    topics: ["growth_theory", "transformative_ai"],
  },
  {
    id: "Hanson2001",
    type: "misc",
    author: "Hanson, Robin",
    title: "Economic Growth Given Machine Intelligence",
    year: 1998,
    url: "https://mason.gmu.edu/~rhanson/aigrow.pdf",
    topics: ["growth_theory", "transformative_ai"],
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
    url: "https://www.aeaweb.org/articles?id=10.1257/mac.20170105",
    topics: ["growth_theory", "transformative_ai"],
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
    topics: ["growth_theory"],
  },
  {
    id: "Zeira1998",
    type: "article",
    author: "Zeira, Joseph",
    title: "Workers, Machines, and Economic Growth",
    year: 1998,
    journal: "Quarterly Journal of Economics",
    url: "https://josephzeira.weebly.com/uploads/5/7/3/4/57342721/98_qje.pdf",
    topics: ["growth_theory", "capital_labor"],
  },
  {
    id: "Acemoglu2003",
    type: "article",
    author: "Acemoglu, Daron",
    title: "Labor- and Capital-Augmenting Technical Change",
    year: 2003,
    journal: "Journal of the European Economic Association",
    volume: 1,
    number: 1,
    pages: "1-37",
    url: "https://economics.mit.edu/sites/default/files/publications/labor-and-capital-augmenting.pdf",
    topics: ["capital_labor", "growth_theory"],
  },
  {
    id: "Nordhaus2004",
    type: "techreport",
    author: "Nordhaus, William D.",
    title:
      "Schumpeterian Profits in the American Economy: Theory and Measurement",
    year: 2004,
    institution: "NBER",
    number: "10433",
    url: "https://www.nber.org/papers/w10433",
    topics: ["growth_theory"],
  },
  {
    id: "Agrawal2019",
    type: "article",
    author: "Agrawal, Ajay and Gans, Joshua S. and Goldfarb, Avi",
    title:
      "Exploring the Impact of Artificial Intelligence: Prediction versus Judgment",
    year: 2019,
    journal: "Information Economics and Policy",
    volume: 47,
    pages: "1-6",
    doi: "10.1016/j.infoecopol.2019.05.001",
    url: "https://doi.org/10.1016/j.infoecopol.2019.05.001",
    topics: ["labor_markets"],
  },
  {
    id: "PWBM2025",
    type: "techreport",
    author: "Arnon, Alexander",
    title:
      "The Projected Impact of Generative AI on Future Productivity Growth",
    year: 2025,
    institution: "Penn Wharton Budget Model",
    note: "September 8, 2025",
    label: "Penn Wharton Budget Model",
    url: "https://budgetmodel.wharton.upenn.edu/p/2025-09-08-the-projected-impact-of-generative-ai-on-future-productivity-growth/",
    topics: ["growth_theory"],
    summary:
      "PWBM estimates generative AI will raise the level of US productivity and GDP by 1.5% by 2035 and nearly 3% by 2055, relative to a path without AI. It estimates generative AI could substantially affect 40% of current GDP; because only some exposed tasks will pay to automate, it expects AI to affect just under 10% of current GDP over time, rising to about 15% within two decades.",
  },
  {
    id: "GoldmanSachs2023",
    type: "techreport",
    author: "Briggs, Joseph and Kodnani, Devesh",
    title:
      "The Potentially Large Effects of Artificial Intelligence on Economic Growth",
    year: 2023,
    institution: "Goldman Sachs Economic Research",
    note: "Global Economics Analyst, March 26, 2023",
    url: "https://www.gspublishing.com/content/research/en/reports/2023/03/27/d64e052b-0f6e-45d7-967b-d7be35fabd16.html",
    topics: ["growth_theory"],
    summary:
      "Goldman Sachs economists estimate that widespread adoption of generative AI could eventually raise annual global GDP by 7% over a 10-year period, and that it could substitute up to one-fourth of current work in the US and Europe. They leave the estimate out of their baseline forecast because its timing and size are uncertain.",
  },
  {
    id: "WEF2025",
    type: "techreport",
    author: "World Economic Forum",
    title: "Future of Jobs Report 2025",
    year: 2025,
    institution: "World Economic Forum",
    url: "https://www.weforum.org/publications/the-future-of-jobs-report-2025/",
    topics: ["ai_adoption", "labor_markets"],
    summary:
      "The World Economic Forum surveyed more than 1,000 employers in 55 economies. Across the formal jobs its analysis covers, it projects that economic and technological changes will create 170 million jobs and displace 92 million from 2025 to 2030, together 22% of those jobs. Of these employers, 86% expect advances in AI and information processing to transform their business by 2030.",
  },
  {
    id: "McKinsey2023",
    type: "techreport",
    author:
      "Chui, Michael and Hazan, Eric and Roberts, Roger and Singla, Alex and Smaje, Kate and Sukharevsky, Alex and Yee, Lareina and Zemmel, Rodney",
    title:
      "The Economic Potential of Generative AI: The Next Productivity Frontier",
    year: 2023,
    institution: "McKinsey & Company",
    note: "June 14, 2023",
    url: "https://www.mckinsey.com/capabilities/tech-and-ai/our-insights/the-economic-potential-of-generative-ai-the-next-productivity-frontier",
    topics: ["growth_theory", "productivity_empirical"],
    summary:
      "McKinsey estimates that generative AI could add the equivalent of $2.6 trillion to $4.4 trillion a year across the 63 use cases it analyzed, which span 16 business functions.",
  },

  // -------------------------------------------------------------------------
  // Capital, labor, Piketty debate
  // -------------------------------------------------------------------------
  {
    id: "TrammellandPatel2025",
    type: "misc",
    author: "Trammell, Philip and Patel, Dwarkesh",
    title: "Capital in the 22nd Century",
    year: 2025,
    note: "Trammell Substack, December 29, 2025",
    url: "https://philiptrammell.substack.com/p/capital-in-the-22nd-century",
    topics: ["capital_labor", "tax_policy", "scenarios"],
    summary:
      "Trammell and Patel argue that advanced AI and robotics will likely make capital a substitute for labor, so that without strong redistribution inequality will grow through the generations, as Piketty predicted. Under full automation, they argue, keeping inequality from growing extreme would likely take a global, highly progressive tax on capital or capital income, and taxing natural resources alone would fall short.",
  },
  {
    id: "TrammellandKorinek2023",
    type: "article",
    author: "Trammell, Philip and Korinek, Anton",
    title: "Economic Growth under Transformative AI",
    year: 2026,
    journal: "Annual Review of Economics",
    volume: 18,
    number: 1,
    pages: "589-611",
    doi: "10.1146/annurev-economics-051624-061002",
    url: "https://doi.org/10.1146/annurev-economics-051624-061002",
    topics: ["growth_theory", "transformative_ai", "capital_labor"],
    summary:
      "Trammell and Korinek review growth models in which AI can automate essentially all work. Fully automating production would sharply raise growth and lower the labor share; automating research would speed this up but may not produce it alone; and wages may rise or fall depending on returns to scale, natural resources, tastes and the direction of technical change.",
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
    topics: ["capital_labor", "growth_theory"],
  },
  {
    id: "SachsandKotlikoff2012",
    type: "techreport",
    author: "Sachs, Jeffrey D. and Kotlikoff, Laurence J.",
    title: "Smart Machines and Long-Term Misery",
    year: 2012,
    institution: "NBER",
    number: "18629",
    url: "https://www.nber.org/papers/w18629",
    topics: ["capital_labor", "general_equilibrium", "inequality_distribution"],
    summary:
      "In a stylized two-period overlapping-generations model, smart machines substitute for young unskilled workers and complement older skilled ones. Lower wages cut what the young save and invest in skills and capital, so each new generation can end up worse off than the last; the authors show that generational policy can make every generation better off.",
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
    topics: ["capital_labor", "inequality_distribution"],
    summary:
      "Examines how AI and related technologies may change comparative advantage and discusses policy responses for developing economies.",
  },
  {
    id: "KorinekandJuelfs2024",
    type: "techreport",
    author: "Korinek, Anton and Juelfs, Megan",
    title: "Preparing for the (Non-Existent?) Future of Work",
    year: 2022,
    institution: "NBER",
    number: "30172",
    url: "https://www.nber.org/papers/w30172",
    topics: ["capital_labor", "ubi_transfers"],
    summary:
      "Korinek and Juelfs model how a utilitarian planner would allocate work and income as autonomous machines substitute for labor and drive down wages. The planner phases out work, starting with workers who have low productivity and job satisfaction. If wages fall sharply, avoiding widespread hardship takes broadly distributed capital income or benefits.",
  },
  {
    id: "KorinekandSuh2024",
    type: "techreport",
    author: "Korinek, Anton and Suh, Donghyun",
    title: "Scenarios for the Transition to AGI",
    year: 2024,
    institution: "NBER",
    number: "32255",
    url: "https://www.nber.org/papers/w32255",
    topics: ["scenarios", "growth_theory", "capital_labor"],
    summary:
      "Korinek and Suh model work as tasks of differing complexity and compare scenarios in which automation may culminate in AGI. Wages depend on a race between automation and capital accumulation: they may rise indefinitely if automation proceeds slowly enough, but collapse if the tasks humans can do are bounded in complexity and full automation is reached.",
  },
  {
    id: "Jones2024",
    type: "article",
    author: "Jones, Charles I.",
    title: "The AI Dilemma: Growth versus Existential Risk",
    year: 2024,
    journal: "American Economic Review: Insights",
    volume: 6,
    number: 4,
    pages: "575-590",
    doi: "10.1257/aeri.20230570",
    url: "https://www.aeaweb.org/articles?id=10.1257/aeri.20230570",
    topics: ["growth_theory", "existential_risk"],
  },
  {
    id: "TrammellandAschenbrenner2025",
    type: "misc",
    author: "Trammell, Philip and Aschenbrenner, Leopold",
    title: "Existential Risk and Growth",
    year: 2026,
    note: "Working paper, January 5, 2026",
    url: "https://philiptrammell.com/static/Existential_Risk_and_Growth.pdf",
    topics: ["growth_theory", "existential_risk"],
  },
  {
    id: "AcemogluandLensman2024",
    type: "article",
    author: "Acemoglu, Daron and Lensman, Todd",
    title: "Regulating Transformative Technologies",
    year: 2024,
    journal: "American Economic Review: Insights",
    volume: 6,
    number: 3,
    pages: "359-376",
    doi: "10.1257/aeri.20230353",
    url: "https://economics.mit.edu/sites/default/files/2024-10/Regulating%20Transformative%20Technologies.pdf",
    topics: ["existential_risk", "tax_policy"],
  },
  {
    id: "Sotala2012",
    type: "article",
    author: "Sotala, Kaj",
    title: "Advantages of Artificial Intelligences, Uploads, and Digital Minds",
    year: 2012,
    journal: "International Journal of Machine Consciousness",
    volume: 4,
    number: 1,
    pages: "275-291",
    url: "https://intelligence.org/files/AdvantagesOfAIs.pdf",
    topics: ["existential_risk"],
  },
  {
    id: "Bostrom2003",
    type: "article",
    author: "Bostrom, Nick",
    title:
      "Astronomical Waste: The Opportunity Cost of Delayed Technological Development",
    year: 2003,
    journal: "Utilitas",
    volume: 15,
    number: 3,
    pages: "308-314",
    url: "https://nickbostrom.com/papers/astronomical-waste/",
    topics: ["existential_risk"],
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
    topics: ["existential_risk"],
  },
  {
    id: "Beckstead2013",
    type: "misc",
    author: "Beckstead, Nick",
    title: "On the Overwhelming Importance of Shaping the Far Future",
    year: 2013,
    note: "Doctoral dissertation, Rutgers University",
    url: "https://80000hours.org/wp-content/uploads/2022/01/Beckstead-Nick-On-the-Overwhelming-Importance-of-Shaping-the-Far-Future-better-formatting.pdf",
    topics: ["existential_risk"],
  },
  {
    id: "GreavesandMacAskill2021",
    type: "techreport",
    author: "Greaves, Hilary and MacAskill, William",
    title: "The Case for Strong Longtermism",
    year: 2021,
    institution: "Global Priorities Institute",
    number: "5-2021",
    url: "https://globalprioritiesinstitute.org/wp-content/uploads/The-Case-for-Strong-Longtermism-GPI-Working-Paper-June-2021-2-2.pdf",
    topics: ["existential_risk"],
  },

  // -------------------------------------------------------------------------
  // Inequality and distribution
  // -------------------------------------------------------------------------
  {
    id: "Rockalletal2025",
    type: "techreport",
    author: "Rockall, Emma and Mendes Tavares, Marina and Pizzinelli, Carlo",
    title: "AI Adoption and Inequality",
    year: 2025,
    institution: "IMF",
    number: "WP/25/68",
    label: "IMF Working Paper",
    url: "https://www.imf.org/en/Publications/WP/Issues/2025/04/04/AI-Adoption-and-Inequality-565729",
    topics: ["inequality_distribution", "capital_labor", "uk"],
    summary:
      "In a model calibrated to UK household data, AI could reduce wage inequality by displacing high-income workers, unlike earlier waves of automation. Wealth inequality rises in each AI scenario in its main results, most when firms choose how much AI to adopt.",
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
    topics: ["capital_labor", "inequality_distribution"],
  },
  {
    id: "CazzanigaIMF2024",
    type: "techreport",
    author:
      "Cazzaniga, Mauro and Jaumotte, Florence and Li, Longji and Melina, Giovanni and Panton, Augustus J. and Pizzinelli, Carlo and Rockall, Emma and Mendes Tavares, Marina",
    title: "Gen-AI: Artificial Intelligence and the Future of Work",
    year: 2024,
    institution: "IMF",
    note: "Staff Discussion Note SDN/2024/001, January 2024",
    url: "https://www.imf.org/en/Publications/Staff-Discussion-Notes/Issues/2024/01/14/Gen-AI-Artificial-Intelligence-and-the-Future-of-Work-542379",
    topics: ["inequality_distribution"],
    summary:
      "Applying an occupational AI-exposure index to employment data for 142 countries, IMF staff find almost 40% of global employment and about 60% of jobs in advanced economies exposed to AI. Of exposed jobs in advanced economies, they find about half may be negatively affected by AI and the rest could benefit from higher productivity.",
  },
  {
    id: "OECD2024",
    type: "techreport",
    author: "OECD",
    title: "What Impact Has AI Had on Wage Inequality?",
    year: 2024,
    institution: "OECD",
    url: "https://www.oecd.org/en/publications/what-impact-has-ai-had-on-wage-inequality_7fb21f59-en.html",
    topics: ["inequality_distribution"],
  },
  {
    id: "Ghazanchyanetal2024",
    type: "techreport",
    author: "Ghazanchyan, Manuk and Goumilevski, Alexei and Mourmouras, Alex",
    title: "Automation and Welfare: The Role of Bequests and Education",
    year: 2024,
    institution: "IMF",
    number: "WP/24/11",
    url: "https://www.imf.org/en/Publications/WP/Issues/2024/01/12/Automation-and-Welfare-The-Role-of-Bequests-and-Education-543706",
    topics: ["general_equilibrium"],
  },
  {
    id: "BenzellKotlikoffYe2025",
    type: "misc",
    author: "Benzell, Seth G. and Ye, Victor Yifan",
    title:
      "Simulating the Global Effect of Transformative AI: Growth, Welfare, Economic Power, and Policy Responses",
    year: 2024,
    note: "Stanford Digital Economy Lab, March 2024",
    url: "https://digitalcommons.chapman.edu/economics_articles/288/",
    topics: ["general_equilibrium", "inequality_distribution"],
  },

  // -------------------------------------------------------------------------
  // Tax policy and UBI
  // -------------------------------------------------------------------------
  {
    id: "KorinekandLockwood2026",
    type: "misc",
    author: "Korinek, Anton and Lockwood, Lee M.",
    title:
      "The Future of Tax Policy: A Public Finance Framework for the Age of AI",
    year: 2026,
    note: "Brookings Institution, January 8, 2026",
    label: "Brookings",
    url: "https://www.brookings.edu/articles/future-tax-policy-a-public-finance-framework-for-the-age-of-ai/",
    topics: ["tax_policy"],
    summary:
      "Citing a congressional report's 2023 data, Korinek and Lockwood note that about three quarters of US federal tax revenue came from labor. They recommend shifting the main revenue base from labor to consumption, and find that some reforms make sense now, while others would be counterproductive until AI systems become far more autonomous.",
  },
  {
    id: "AcemogluManeraRestrepo2020",
    type: "article",
    author: "Acemoglu, Daron and Manera, Andrea and Restrepo, Pascual",
    title: "Does the U.S. Tax Code Favor Automation?",
    year: 2020,
    journal: "Brookings Papers on Economic Activity",
    volume: "2020",
    number: 1,
    pages: "231-300",
    note: "Spring 2020",
    url: "https://www.brookings.edu/wp-content/uploads/2020/12/Acemoglu-FINAL-WEB.pdf",
    topics: ["tax_policy", "capital_labor"],
    summary:
      "Acemoglu, Manera and Restrepo argue that the US tax system is biased against labor and in favor of capital, more so in recent years, and that this has promoted more automation than is socially desirable.",
  },
  {
    id: "RAND2025",
    type: "techreport",
    author: "Sytsma, Tobias",
    title:
      "Managing AI's Economic Future: Strategic Automation Policy in an Era of Global Competition",
    year: 2025,
    institution: "RAND",
    note: "Research Report RR-A3764-1, May 2025",
    doi: "10.7249/RRA3764-1",
    url: "https://www.rand.org/pubs/research_reports/RRA3764-1.html",
    topics: ["tax_policy", "scenarios"],
    summary:
      "Simulating thousands of scenarios for 81 policy packages, the report suggests policymakers consider an asymmetric approach that strongly incentivizes vertical automation (enhancing existing automated processes) while moderately constraining horizontal automation (displacing human labor), particularly if the goal is to at least maintain historical growth patterns while managing inequality.",
  },

  // -------------------------------------------------------------------------
  // Microsimulation methodology
  // -------------------------------------------------------------------------
  {
    id: "PolicyEngineUS",
    type: "misc",
    author: "PolicyEngine",
    title: "PolicyEngine US Model Documentation",
    url: "https://policyengine.github.io/policyengine-us/",
    topics: ["microsimulation"],
  },
  {
    id: "TaxPolicyCenterModel",
    type: "misc",
    author: "Tax Policy Center",
    title: "Brief Description of the Tax Model",
    year: 2026,
    note: "Updated July 31, 2026",
    url: "https://taxpolicycenter.org/resources/tax-model-resources/brief-description-tax-model",
    topics: ["microsimulation"],
  },
  {
    id: "BourguignonandSpadaro2006",
    type: "article",
    author: "Bourguignon, François and Spadaro, Amedeo",
    title: "Microsimulation as a Tool for Evaluating Redistribution Policies",
    year: 2006,
    journal: "Journal of Economic Inequality",
    volume: 4,
    number: 1,
    pages: "77-106",
    doi: "10.1007/s10888-005-9012-6",
    url: "https://link.springer.com/article/10.1007/s10888-005-9012-6",
    topics: ["microsimulation"],
    summary:
      "Bourguignon and Spadaro discuss microsimulation techniques and their theoretical background as tools for public-policy analysis, with emphasis on tax incidence, redistribution and poverty, and point to the limits of present approaches.",
  },
  {
    id: "SutherlandandFigari2013",
    type: "article",
    author: "Sutherland, Holly and Figari, Francesco",
    title: "EUROMOD: The European Union Tax-Benefit Microsimulation Model",
    year: 2013,
    journal: "International Journal of Microsimulation",
    volume: 6,
    number: 1,
    pages: "4-26",
    url: "https://www.microsimulation.pub/articles/00075",
    topics: ["microsimulation"],
    summary:
      "Sutherland and Figari introduce EUROMOD, the multi-country tax-benefit microsimulation model for the European Union: why it was built, how it is organized, the policies it simulates, its input data and validation, and its applications.",
  },

  // -------------------------------------------------------------------------
  // Stochastic forecasting methodology
  // -------------------------------------------------------------------------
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
    topics: ["stochastic_forecasting"],
  },
  {
    id: "AdrianBoyarchenkoGiannone2019",
    type: "article",
    author: "Adrian, Tobias and Boyarchenko, Nina and Giannone, Domenico",
    title: "Vulnerable Growth",
    year: 2019,
    journal: "American Economic Review",
    volume: 109,
    number: 4,
    pages: "1263-1289",
    doi: "10.1257/aer.20161923",
    url: "https://www.aeaweb.org/articles?id=10.1257/aer.20161923",
    topics: ["stochastic_forecasting"],
    summary:
      "Adrian, Boyarchenko and Giannone use quantile regressions to model the whole distribution of future GDP growth, not just its mean, and find that downside risks rise as financial conditions tighten while the upper quantiles stay stable; the New York Fed's Outlook-at-Risk measures build on this work.",
  },

  // -------------------------------------------------------------------------
  // UK evidence
  // -------------------------------------------------------------------------
  {
    id: "JungandSrinivasaDesikan2024",
    type: "techreport",
    author: "Jung, Carsten and Srinivasa Desikan, Bhargav",
    title:
      "Transformed by AI: How Generative Artificial Intelligence Could Affect Work in the UK – and How to Manage It",
    year: 2024,
    institution: "IPPR",
    note: "March 27, 2024",
    label: "IPPR",
    url: "https://www.ippr.org/articles/transformed-by-ai",
    topics: ["uk"],
    summary:
      "IPPR estimates existing generative AI exposes tasks that make up 11% of UK hours worked, rising to 59% with deeper integration. Its central integrated-AI scenario displaces 4.4 million jobs and raises GDP by £144bn.",
  },
  {
    id: "DfE2023",
    type: "techreport",
    author: "Unit for Future Skills, Department for Education",
    bibtexAuthor: "{Unit for Future Skills, Department for Education}",
    title: "The Impact of AI on UK Jobs and Training",
    year: 2023,
    institution: "Department for Education",
    note: "November 2023",
    label: "DfE Unit for Future Skills",
    url: "https://assets.publishing.service.gov.uk/media/656856b8cc1ec500138eef49/Gov.UK_Impact_of_AI_on_UK_Jobs_and_Training.pdf",
    topics: ["uk", "exposure_measurement"],
    summary:
      "The Department for Education's AI exposure study finds professional occupations, finance and insurance, information and communication, public administration, education, London and the South East relatively more exposed to AI, with a very similar pattern for large language models.",
  },
  {
    id: "WarwickIER2026",
    type: "techreport",
    author: "Bosworth, Derek and Cárdenas-Rubio, Jeisson",
    title: "AI Skills for Life and Work: Labour Market and Skills Projections",
    year: 2026,
    institution:
      "Department for Culture, Media and Sport and Department for Science, Innovation and Technology",
    note: "Warwick Institute for Employment Research, January 28, 2026",
    label: "GOV.UK AI skills projections",
    url: "https://www.gov.uk/government/publications/ai-skills-for-life-and-work-labour-market-and-skills-projections/ai-skills-for-life-and-work-labour-market-and-skills-projections",
    topics: ["uk"],
    summary:
      "An experimental adjustment of the Technological Opportunities scenario projects UK jobs directly involving AI activities rising from 158,000 in 2024 to 3.9 million by 2035.",
  },
  {
    id: "DSIT2026",
    type: "techreport",
    author: "Department for Science, Innovation and Technology",
    bibtexAuthor: "{Department for Science, Innovation and Technology}",
    title: "AI Opportunities Action Plan: One Year On",
    year: 2026,
    institution: "Department for Science, Innovation and Technology",
    note: "January 29, 2026",
    label: "GOV.UK AI Opportunities Action Plan",
    url: "https://www.gov.uk/government/publications/ai-opportunities-action-plan-one-year-on/ai-opportunities-action-plan-one-year-on",
    topics: ["uk"],
    summary:
      "Reports on the UK's Future of Work Unit and progress toward upskilling 10M workers in AI by 2030.",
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
    topics: ["uk"],
    summary:
      "PwC's analysis of UK job adverts finds an average wage premium of 34.2% for specialist AI skills in 2025, up from 11% in 2024.",
  },
  {
    id: "HMTDSIT2026",
    type: "techreport",
    author: "HM Treasury and Department for Science, Innovation and Technology",
    bibtexAuthor:
      "{HM Treasury} and {Department for Science, Innovation and Technology}",
    title: "Introducing the AI Economics Institute",
    year: 2026,
    institution: "HM Treasury",
    note: "June 8, 2026",
    label: "AI Economics Institute",
    url: "https://www.gov.uk/government/publications/introducing-the-ai-economics-institute",
    topics: ["uk"],
  },

  // -------------------------------------------------------------------------
  // Scenarios and meta
  // -------------------------------------------------------------------------
  {
    id: "ConvergenceAnalysis2025",
    type: "techreport",
    author: "Convergence Analysis",
    title: "Threshold 2030: Comprehensive Summary",
    year: 2025,
    institution: "Convergence Analysis",
    url: "https://www.convergenceanalysis.org/threshold-2030/comprehensive-summary",
    topics: ["scenarios"],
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
    topics: ["growth_theory", "inequality_distribution"],
    summary:
      "Sets out research priorities for transformative AI, including scenario planning and the distribution of gains between labor and capital.",
  },
  {
    id: "TrammellandMazlish2025",
    type: "misc",
    author: "Trammell, Philip and Mazlish, Zach",
    title: "Economics of Transformative AI Course Materials",
    year: 2025,
    note: "Two-week summer program hosted at the Stanford Digital Economy Lab, August 16-29, 2025",
    url: "https://docs.google.com/document/d/1hS-Pu0gq22IwB9mWeig8Ui9kvUITgHj9eH3ik2zNVpo",
    topics: ["transformative_ai", "growth_theory"],
  },

  // -------------------------------------------------------------------------
  // Sources main's Research cards linked, restored as records
  // -------------------------------------------------------------------------
  {
    id: "Gimbeletal2025",
    type: "techreport",
    author:
      "Gimbel, Martha and Kinder, Molly and Kendall, Joshua and Lee, Maddie",
    title:
      "Evaluating the Impact of AI on the Labor Market: Current State of Affairs",
    year: 2025,
    institution: "The Budget Lab at Yale",
    note: "October 1, 2025",
    url: "https://budgetlab.yale.edu/research/evaluating-impact-ai-labor-market-current-state-affairs",
    topics: ["labor_markets"],
  },
  {
    id: "OzkanandSullivan2025",
    type: "misc",
    author: "Ozkan, Serdar and Sullivan, Nicholas",
    title:
      "Is AI Contributing to Rising Unemployment? Evidence from Occupational Variation",
    year: 2025,
    note: "Federal Reserve Bank of St. Louis, On the Economy blog, August 26, 2025",
    url: "https://www.stlouisfed.org/on-the-economy/2025/aug/is-ai-contributing-unemployment-evidence-occupational-variation",
    topics: ["labor_markets"],
  },
  {
    id: "Machovecetal2025",
    type: "article",
    author: "Machovec, Christine and Rieley, Michael J. and Rolen, Emily",
    title:
      "Incorporating AI impacts in BLS employment projections: occupational case studies",
    year: 2025,
    journal: "Monthly Labor Review",
    note: "February 2025",
    doi: "10.21916/mlr.2025.1",
    url: "https://www.bls.gov/opub/mlr/2025/article/incorporating-ai-impacts-in-bls-employment-projections.htm",
    topics: ["labor_markets"],
  },
  {
    id: "Mayeretal2025",
    type: "techreport",
    author:
      "Mayer, Hannah and Yee, Lareina and Chui, Michael and Roberts, Roger",
    title:
      "Superagency in the workplace: Empowering people to unlock AI's full potential",
    year: 2025,
    institution: "McKinsey & Company",
    note: "January 28, 2025",
    url: "https://www.mckinsey.com/capabilities/tech-and-ai/our-insights/superagency-in-the-workplace-empowering-people-to-unlock-ais-full-potential-at-work",
    topics: ["ai_adoption"],
  },
  {
    id: "Ceruttietal2025",
    type: "techreport",
    author:
      "Cerutti, Eugenio M. and Garcia Pascual, Antonio I. and Kido, Yosuke and Li, Longji and Melina, Giovanni and Mendes Tavares, Marina and Wingender, Philippe",
    title: "The Global Impact of AI: Mind the Gap",
    year: 2025,
    institution: "IMF",
    number: "WP/25/76",
    doi: "10.5089/9798229008570.001",
    url: "https://www.imf.org/en/Publications/WP/Issues/2025/04/11/The-Global-Impact-of-AI-Mind-the-Gap-566129",
    topics: ["inequality_distribution"],
  },
  {
    id: "Franketal2025",
    type: "article",
    author: "Frank, Morgan R. and Ahn, Yong-Yeol and Moro, Esteban",
    title:
      "AI exposure predicts unemployment risk: A new approach to technology-driven job loss",
    year: 2025,
    journal: "PNAS Nexus",
    volume: 4,
    number: 4,
    pages: "pgaf107",
    doi: "10.1093/pnasnexus/pgaf107",
    url: "https://academic.oup.com/pnasnexus/article/4/4/pgaf107/8104152",
    topics: ["exposure_measurement", "labor_markets"],
  },
  {
    id: "Septiandrietal2025",
    type: "article",
    author: "Septiandri, Ali and Constantinides, Marios and Quercia, Daniele",
    title:
      "AI and the economic divide: How Artificial Intelligence could widen the divide in the U.S.",
    year: 2025,
    journal: "EPJ Data Science",
    volume: 14,
    number: 1,
    pages: "33",
    doi: "10.1140/epjds/s13688-025-00547-9",
    url: "https://link.springer.com/article/10.1140/epjds/s13688-025-00547-9",
    topics: ["inequality_distribution"],
  },
  {
    id: "SchellekensandSkilling2024",
    type: "misc",
    author: "Schellekens, Philip and Skilling, David",
    title: "Three Reasons Why AI May Widen Global Inequality",
    year: 2024,
    note: "Center for Global Development blog, October 17, 2024",
    url: "https://www.cgdev.org/blog/three-reasons-why-ai-may-widen-global-inequality",
    topics: ["inequality_distribution"],
  },
  {
    id: "Manning2024",
    type: "misc",
    author: "Manning, Sam",
    title: "AI's impact on income inequality in the US",
    year: 2024,
    note: "Brookings Institution commentary, July 3, 2024",
    url: "https://www.brookings.edu/articles/ais-impact-on-income-inequality-in-the-us/",
    topics: ["inequality_distribution"],
  },
  {
    id: "Thompson2026",
    type: "misc",
    author: "Thompson, Ben",
    title: "AI and the Human Condition",
    year: 2026,
    note: "Stratechery, January 5, 2026",
    url: "https://stratechery.com/2026/ai-and-the-human-condition/",
    topics: ["capital_labor"],
  },
  {
    id: "Mowshowitz2026",
    type: "misc",
    author: "Mowshowitz, Zvi",
    title: "Dos Capital",
    year: 2026,
    note: "Don't Worry About the Vase (Substack), January 5, 2026",
    url: "https://thezvi.substack.com/p/dos-capital",
    topics: ["capital_labor"],
  },
  {
    id: "Piketty2014",
    type: "book",
    author: "Piketty, Thomas",
    title: "Capital in the Twenty-First Century",
    year: 2014,
    publisher: "Belknap Press of Harvard University Press",
    note: "Translated by Arthur Goldhammer",
    url: "https://www.hup.harvard.edu/books/9780674430006",
    topics: ["capital_labor"],
  },
  {
    id: "PWBMDynamicOLG",
    type: "misc",
    author: "Penn Wharton Budget Model",
    title: "Dynamic OLG",
    label: "PWBM Dynamic OLG model",
    url: "https://budgetmodel.wharton.upenn.edu/model/dynamic-olg/",
    topics: ["general_equilibrium"],
  },
  {
    id: "OGUSA",
    type: "misc",
    author: "DeBacker, Jason and Evans, Richard W.",
    title: "OG-USA: Overlapping-Generations Model for the United States",
    label: "OG-USA",
    url: "https://pslmodels.github.io/OG-USA/content/intro/intro.html",
    topics: ["general_equilibrium"],
  },

  // -------------------------------------------------------------------------
  // Model documentation and forecasting sources for the Research cards
  // -------------------------------------------------------------------------
  {
    id: "PolicyEngineUK",
    type: "misc",
    author: "PolicyEngine",
    title: "PolicyEngine UK Model Documentation",
    url: "https://policyengine.github.io/policyengine-uk/",
    topics: ["microsimulation"],
  },
  {
    id: "PhiladelphiaFedSPF",
    type: "misc",
    author: "Federal Reserve Bank of Philadelphia",
    title: "Survey of Professional Forecasters",
    url: "https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/survey-of-professional-forecasters",
    topics: ["stochastic_forecasting"],
  },
  {
    id: "NewYorkFedOutlookAtRisk",
    type: "misc",
    author: "Federal Reserve Bank of New York",
    title: "Outlook-at-Risk",
    url: "https://www.newyorkfed.org/research/policy/outlook-at-risk",
    topics: ["stochastic_forecasting"],
  },
  {
    id: "CBO2023",
    type: "misc",
    author: "Congressional Budget Office",
    title:
      "Estimating the Uncertainty of the Economic Forecast Using CBO's Bayesian Vector Autoregression Model",
    year: 2023,
    note: "Presentation, January 19, 2023",
    url: "https://www.cbo.gov/publication/58883",
    topics: ["stochastic_forecasting"],
    summary:
      "CBO describes how it used a Bayesian vector autoregression, conditioned on 100 joint simulations of unemployment, inflation and interest rates, to estimate the uncertainty around its November 2022 economic forecast.",
  },
];

/**
 * Get reference by ID.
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
 * Get references for a topic, in display order (year desc, then author).
 */
export function getReferencesByTopic(topic) {
  return getAllReferences().filter((ref) => (ref.topics ?? []).includes(topic));
}

/**
 * Get all references sorted by year (desc, undated last) then author.
 */
export function getAllReferences() {
  return [...references].sort((a, b) => {
    const yearOrder = (b.year ?? 0) - (a.year ?? 0);
    return yearOrder || a.author.localeCompare(b.author);
  });
}

/**
 * Get references by BibTeX-style type.
 */
export function getReferencesByType(type) {
  return references.filter((ref) => ref.type === type);
}

/**
 * Format author names for display (passthrough today, but a single
 * formatting hook lets the call sites stay simple).
 */
export function formatAuthors(authorString) {
  return authorString;
}

// End a citation part with a period unless it already ends with one, a
// question mark or an exclamation mark ("Is It Enough?", "the U.S.").
function sentence(text) {
  return /[.?!]$/.test(text) ? text : `${text}.`;
}

/**
 * Generate an APA-style citation string. HTML-safe except for the journal and
 * book names, which are emitted in <em>...</em>.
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
    editor,
    booktitle,
    publisher,
    note,
  } = reference;

  let citation = `${author} (${year ?? "n.d."}).`;

  if (title) {
    citation += ` ${sentence(title)}`;
  }

  if (journal) {
    citation += ` <em>${journal}</em>`;
    if (volume) citation += `, ${volume}`;
    if (number) citation += `(${number})`;
    if (pages) citation += `, ${pages}`;
    citation += ".";
  }

  if (booktitle) {
    citation += ` In ${editor} (Eds.), <em>${booktitle}</em>.`;
  }

  if (publisher) {
    citation += ` ${sentence(publisher)}`;
  }

  // The publisher of a work outside a journal. APA leaves it out when it
  // repeats the author, as for a government agency's own report.
  if (institution && !journal) {
    const source =
      reference.type === "techreport" && reference.number
        ? `${institution} Working Paper ${reference.number}`
        : institution;
    if (source !== author) citation += ` ${sentence(source)}`;
  }

  if (note) {
    citation += ` ${sentence(note)}`;
  }

  return citation;
}

// BibTeX reads "First Last" and "and" in a name. Braces keep an organization's
// name whole; people are "Last, First" and need none.
function bibtexAuthors({ author, bibtexAuthor }) {
  return bibtexAuthor ?? (author.includes(",") ? author : `{${author}}`);
}

/**
 * Generate a BibTeX entry. Text fields escape the ampersand, which LaTeX
 * would read as a column break.
 */
export function formatBibTeX(reference) {
  const {
    id,
    type,
    title,
    year,
    journal,
    volume,
    number,
    pages,
    institution,
    editor,
    booktitle,
    publisher,
    note,
    doi,
    url,
  } = reference;

  const fields = {
    author: bibtexAuthors(reference),
    title,
    journal,
    editor,
    booktitle,
    publisher,
    institution,
    year,
    volume,
    number,
    pages,
    note,
  };
  let bibtex = `@${type}{${id},\n`;
  for (const [name, value] of Object.entries(fields)) {
    if (value) {
      bibtex += `  ${name} = {${String(value).replaceAll("&", "\\&")}},\n`;
    }
  }
  if (doi) bibtex += `  doi = {${doi}},\n`;
  if (url) bibtex += `  url = {${url}},\n`;
  bibtex += "}";

  return bibtex;
}
