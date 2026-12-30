"""Shared constants for the analysis package."""

YEAR = 2026

CAPITAL_INCOME_VARS = [
    "long_term_capital_gains",
    "short_term_capital_gains",
    "taxable_interest_income",
    "qualified_dividend_income",
    "non_qualified_dividend_income",
    "rental_income",
]


def whole_percent(share):
    """A shift level as the whole percentage that names it: 0.29 gives 29.

    ``int(0.29 * 100)`` gives 28. Refuses a share between two percentages, whose
    rows and files would take another level's name.
    """
    percent = round(share * 100)
    if abs(share * 100 - percent) > 1e-6:
        raise ValueError(f"a shift level is a whole percentage, not {share * 100}%")
    return percent
