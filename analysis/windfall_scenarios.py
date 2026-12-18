"""Windfall Trust and Partnership on AI's 2030 scenarios, as AI scenario inputs.

"AI Economic Scenarios for 2030" (Windfall Trust and Partnership on AI) sets out
three main scenarios and gives illustrative United States ranges for 2030 for
growth, jobs, pay and distribution. This module maps two of those ranges -- average annual real GDP
growth and the workers' share of business income -- onto the two inputs the
study's scenario machinery takes (`AIScenario.annual_gdp_growth` and
`AIScenario.target_labor_share`), so the scenarios can run through
`ai_scenarios.apply_ai_scenario` unchanged.

It builds `AIScenario` objects directly and never touches `SCENARIO_INPUTS`,
so the site's Slow / Moderate / Rapid scenario set is unaffected.

The mapping's choices, all stated in `analysis/WINDFALL_SCENARIOS.md`:

Growth window. Windfall's key-indicators table "cover[s] 2026-2030", and its
note says the totals are "cumulative changes over the four-year period,
calculated by compounding the average annual rate"; the GDP chart is labelled
"Change from Q2 2026". The study's `g_Y = (1 + r)^5 / G_CBO - 1` compounds five
years from 2025 against CBO's five-year factor. Plugging Windfall's annual rate
into that formula would compound five years from 2025 rather than four from
2026. So the mapping matches Windfall's four-year total against CBO's growth
over the same four years, and leaves 2026 itself on CBO's path:

    g_Y = (1 + r_W)^4 / (G_CBO / (1 + g_CBO,2026)) - 1

CBO's February 2026 projections put real GDP growth at 2.2% in 2026 (fourth
quarter to fourth quarter) and about 1.8% a year after. Rounded to four
decimal places, 1.022 x 1.018^4 = 1.0976 reproduces the study's July G_CBO.
Windfall keeps that four-decimal value and expresses g_Y as the equivalent
five-year `annual_gdp_growth`.

Labor share. Windfall's measure is wages and benefits as a share of nonfarm
business income (BLS, 53.0% in Q3 2026). The study's is labor's share of
factor income, 55.5% before the shock. The mapping applies Windfall's change
from Q3 2026 in points, not its level.

Capital scope. The study reports its scenarios with and without taxable
pension and IRA distributions in the capital-income set
(`ai_scenarios.RETIREMENT_INCOME_VARS`); the Windfall centres run both ways.
"""

from __future__ import annotations

from dataclasses import dataclass

from .ai_scenarios import (
    BASELINE_LABOR_SHARE,
    CAPITAL_INCOME_VARS,
    CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
    CBO_GROWTH_2026,
    HORIZON_YEARS,
    JULY_CBO_GROWTH_FACTOR,
    JULY_TARGET_LABOR_SHARES,
    AIScenario,
)

# Windfall is a study of record on the July inputs. Later changes to the
# main study's inputs do not change Windfall's cells or comparison scenarios.

WINDFALL_URL = "https://scenarios-2030.windfalltrust.org/scenariosreport5/compare"
WINDFALL_METHODOLOGY_URL = (
    "https://scenarios-2030.windfalltrust.org/scenariosreport5/methodology"
)
WINDFALL_RETRIEVED = "2026-12-01"

#: Years over which Windfall compounds its average annual rates: "Totals for
#: 2026-2030 are cumulative changes over the four-year period, calculated by
#: compounding the average annual rate."
WINDFALL_HORIZON_YEARS = 4

#: CBO's growth over Windfall's four years, 2026 to 2030, on the study's
#: five-year factor. CBO's quarterly path gives 1.0744 from Q2 2026 to Q2 2030
#: and 1.0732 from Q4 2026 to Q4 2030; this is 1.0740.
CBO_GROWTH_2026_2030 = JULY_CBO_GROWTH_FACTOR / (1 + CBO_GROWTH_2026)

#: "Latest" column of Windfall's key-indicators table, except the top 1%
#: share: the table rounds it to 21, and the page's own Top 1% chart reads
#: 20.7% for 2024.
WINDFALL_LATEST = {
    "gdp_growth_annual": 0.023,  # real GDP, 2025 annual (BEA)
    "labor_share": 0.530,  # nonfarm business, Q3 2026 (BLS)
    "unemployment_rate": 0.041,  # October 2026 (BLS)
    "top_1_share": 0.207,  # pre-tax national income, adults, 2024 (WID)
}

#: Windfall's three main scenarios, "illustrative U.S. figures for 2030", as
#: (low, high) ranges from its key-indicators table. Shares and rates are
#: fractions. Totals are cumulative over 2026-2030.
WINDFALL_SCENARIOS = {
    "Slow Uptake": {
        "gdp_growth_annual": (0.015, 0.025),
        "gdp_growth_total": (0.06, 0.10),
        "labor_share": (0.50, 0.52),
        "unemployment_rate": (0.04, 0.05),
        "top_1_share": (0.21, 0.23),
        "median_real_wage_total": (0.01, 0.03),
    },
    "Few Winners": {
        "gdp_growth_annual": (0.04, 0.06),
        "gdp_growth_total": (0.17, 0.26),
        "labor_share": (0.42, 0.46),
        "unemployment_rate": (0.08, 0.10),
        "top_1_share": (0.25, 0.27),
        "median_real_wage_total": (-0.03, 0.01),
    },
    "Open Competition": {
        "gdp_growth_annual": (0.04, 0.06),
        "gdp_growth_total": (0.17, 0.26),
        "labor_share": (0.48, 0.51),
        "unemployment_rate": (0.055, 0.075),
        "top_1_share": (0.20, 0.22),
        "median_real_wage_total": (0.03, 0.08),
    },
}

#: Short keys for checkpoint and branch names.
SCENARIO_KEYS = {
    "Slow Uptake": "slow_uptake",
    "Few Winners": "few_winners",
    "Open Competition": "open_competition",
}

POINTS = ("low", "mid", "high")

#: How Windfall's annual growth rate enters g_Y. "windfall_total" matches
#: Windfall's four-year total (the mapping used for every headline result);
#: "plug_in" puts the annual rate straight into the study's five-year formula,
#: kept as a sensitivity.
GROWTH_MAPPINGS = ("windfall_total", "plug_in")

#: Which capital-income set the capital shock scales: the study's default, or
#: the default without taxable pension and IRA distributions.
CAPITAL_SCOPES = {
    "all": CAPITAL_INCOME_VARS,
    "excl_retirement": CAPITAL_INCOME_VARS_EXCL_RETIREMENT,
}


def range_point(bounds: tuple[float, float], point: str) -> float:
    """The low end, midpoint or high end of a (low, high) range."""
    low, high = bounds
    if point == "low":
        return low
    if point == "high":
        return high
    if point == "mid":
        return (low + high) / 2
    raise ValueError(f"point must be one of {POINTS}, got {point!r}")


def windfall_total_growth(annual_growth: float) -> float:
    """Windfall's cumulative 2026-2030 growth from its average annual rate."""
    return (1 + annual_growth) ** WINDFALL_HORIZON_YEARS - 1


def excess_growth(annual_growth: float, mapping: str = "windfall_total") -> float:
    """g_Y: cumulative 2030 output in excess of CBO's path.

    "windfall_total": Windfall's four-year total over CBO's growth across the
    same four years, with 2026 itself on CBO's path.
    "plug_in": the study's own formula with Windfall's rate as r.
    """
    if mapping == "windfall_total":
        return (1 + windfall_total_growth(annual_growth)) / CBO_GROWTH_2026_2030 - 1
    if mapping == "plug_in":
        return (1 + annual_growth) ** HORIZON_YEARS / JULY_CBO_GROWTH_FACTOR - 1
    raise ValueError(f"mapping must be one of {GROWTH_MAPPINGS}, got {mapping!r}")


def equivalent_annual_growth(
    annual_growth: float, mapping: str = "windfall_total"
) -> float:
    """The `annual_gdp_growth` that makes `AIScenario.gdp_growth` hit g_Y.

    Inverts g_Y = (1 + r)^5 / G_CBO - 1 for the study's five-year horizon.
    """
    g_y = excess_growth(annual_growth, mapping)
    return ((1 + g_y) * JULY_CBO_GROWTH_FACTOR) ** (1 / HORIZON_YEARS) - 1


def labor_share_change(windfall_share: float) -> float:
    """Windfall's 2030 labor share less its Q3 2026 figure, as a fraction."""
    return windfall_share - WINDFALL_LATEST["labor_share"]


def mapped_labor_share(windfall_share: float) -> float:
    """The study's 2030 labor share: its 55.5% base plus Windfall's change."""
    return BASELINE_LABOR_SHARE + labor_share_change(windfall_share)


@dataclass(frozen=True)
class WindfallCell:
    """One run: a Windfall scenario at a growth point and a labor-share point."""

    scenario: str
    gdp_point: str = "mid"
    share_point: str = "mid"
    inequality: str = "proportional"
    growth_mapping: str = "windfall_total"
    capital_scope: str = "all"
    family: str = "grid"

    def __post_init__(self):
        if self.scenario not in WINDFALL_SCENARIOS:
            raise KeyError(
                f"Unknown Windfall scenario {self.scenario!r}; expected one of "
                f"{list(WINDFALL_SCENARIOS)}"
            )
        for point in (self.gdp_point, self.share_point):
            if point not in POINTS:
                raise ValueError(f"point must be one of {POINTS}, got {point!r}")
        if self.growth_mapping not in GROWTH_MAPPINGS:
            raise ValueError(
                f"growth_mapping must be one of {GROWTH_MAPPINGS}, "
                f"got {self.growth_mapping!r}"
            )
        if self.capital_scope not in CAPITAL_SCOPES:
            raise ValueError(
                f"capital_scope must be one of {list(CAPITAL_SCOPES)}, "
                f"got {self.capital_scope!r}"
            )

    @property
    def inputs(self) -> dict:
        return WINDFALL_SCENARIOS[self.scenario]

    @property
    def windfall_gdp_growth(self) -> float:
        return range_point(self.inputs["gdp_growth_annual"], self.gdp_point)

    @property
    def windfall_labor_share(self) -> float:
        return range_point(self.inputs["labor_share"], self.share_point)

    @property
    def key(self) -> str:
        parts = [
            SCENARIO_KEYS[self.scenario],
            f"gdp_{self.gdp_point}",
            f"ls_{self.share_point}",
        ]
        if self.inequality != "proportional":
            parts.append(self.inequality)
        if self.growth_mapping != "windfall_total":
            parts.append(self.growth_mapping)
        if self.capital_scope != "all":
            parts.append(self.capital_scope)
        return "-".join(parts)

    @property
    def capital_income_vars(self) -> tuple[str, ...]:
        return CAPITAL_SCOPES[self.capital_scope]

    def ai_scenario(self) -> AIScenario:
        return AIScenario(
            name=self.key,
            annual_gdp_growth=equivalent_annual_growth(
                self.windfall_gdp_growth, self.growth_mapping
            ),
            target_labor_share=mapped_labor_share(self.windfall_labor_share),
            cbo_growth_factor=JULY_CBO_GROWTH_FACTOR,
            inequality=self.inequality,
        )

    def to_dict(self) -> dict:
        scenario = self.ai_scenario()
        return {
            "key": self.key,
            "family": self.family,
            "windfall_scenario": self.scenario,
            "gdp_point": self.gdp_point,
            "share_point": self.share_point,
            "inequality": self.inequality,
            "growth_mapping": self.growth_mapping,
            "capital_scope": self.capital_scope,
            "windfall_gdp_growth_annual": self.windfall_gdp_growth,
            "windfall_gdp_growth_total": windfall_total_growth(
                self.windfall_gdp_growth
            ),
            "windfall_labor_share": self.windfall_labor_share,
            "labor_share_change": labor_share_change(self.windfall_labor_share),
            "model_annual_gdp_growth": scenario.annual_gdp_growth,
            "model_target_labor_share": scenario.target_labor_share,
            "gdp_growth": scenario.gdp_growth,
            "labor_growth": scenario.labor_growth,
            "capital_growth": scenario.capital_growth,
            "inequality_lambda": scenario.inequality_lambda,
        }


def centre_cells() -> list[WindfallCell]:
    """Each Windfall scenario at the midpoint of both ranges."""
    return [WindfallCell(name, family="centre") for name in WINDFALL_SCENARIOS]


def edge_cells() -> list[WindfallCell]:
    """One input at its low or high end, the other at its midpoint."""
    cells = []
    for name in WINDFALL_SCENARIOS:
        for point in ("low", "high"):
            cells.append(WindfallCell(name, gdp_point=point, family="edge"))
            cells.append(WindfallCell(name, share_point=point, family="edge"))
    return cells


def corner_cells() -> list[WindfallCell]:
    """Both inputs at an end of their ranges."""
    return [
        WindfallCell(name, gdp_point=gdp, share_point=share, family="corner")
        for name in WINDFALL_SCENARIOS
        for gdp in ("low", "high")
        for share in ("low", "high")
    ]


def plug_in_cells() -> list[WindfallCell]:
    """Centres with Windfall's annual rate put straight into the study's g_Y."""
    return [
        WindfallCell(name, growth_mapping="plug_in", family="plug_in")
        for name in WINDFALL_SCENARIOS
    ]


def wage_spread_cells() -> list[WindfallCell]:
    """Compressive and expansive wage spreads at the two fast-adoption centres.

    Slow Uptake is left out: its centre puts g_Y near zero, so lambda = 1 +/- g_Y
    barely moves from 1.
    """
    return [
        WindfallCell(name, inequality=variant, family="wage_spread")
        for name in ("Few Winners", "Open Competition")
        for variant in ("compressive", "expansive")
    ]


def capital_scope_cells() -> list[WindfallCell]:
    """Centres without taxable pension and IRA distributions in the capital set."""
    return [
        WindfallCell(name, capital_scope="excl_retirement", family="capital_scope")
        for name in WINDFALL_SCENARIOS
    ]


def windfall_cells() -> list[WindfallCell]:
    """Every Windfall run, in the order the runner queues them."""
    return (
        centre_cells()
        + edge_cells()
        + corner_cells()
        + plug_in_cells()
        + wage_spread_cells()
        + capital_scope_cells()
    )


#: The study's own scenarios, rerun in the same process so the comparison sits
#: on one run and the rerun can be checked against the committed output.
STUDY_ANNUAL_GDP_GROWTH = {"Slow": 0.020, "Moderate": 0.026, "Rapid": 0.033}
STUDY_SCENARIOS = tuple(STUDY_ANNUAL_GDP_GROWTH)


#: The study scenario rerun without retirement distributions, to check that
#: path against the committed `capital_scope_excluding_retirement` sensitivity.
STUDY_CAPITAL_SCOPE_RERUN = "Rapid"


def study_scenarios() -> list[AIScenario]:
    return [
        AIScenario(
            name=name,
            annual_gdp_growth=STUDY_ANNUAL_GDP_GROWTH[name],
            target_labor_share=JULY_TARGET_LABOR_SHARES[name],
            cbo_growth_factor=JULY_CBO_GROWTH_FACTOR,
            inequality="proportional",
        )
        for name in STUDY_SCENARIOS
    ]
