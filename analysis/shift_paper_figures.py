"""Render the income-shift paper's six figures from the published sweeps."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Rectangle
from matplotlib.ticker import StrMethodFormatter

if __package__:
    from . import shift_paper_values as values
else:
    import shift_paper_values as values

DATA, ESI, PAPER, SHIFTS = values.DATA, values.ESI, values.PAPER, values.SHIFTS
by_shift, load = values.by_shift, values.load

FIGURES = PAPER / "figures"

TEAL = "#227773"
NAVY = "#17354F"
GRAY = "#718096"
GRID = "#e2e8f0"
RUST = "#A04A2C"

STYLE = {
    "font.size": 9,
    "font.family": "DejaVu Sans",
    "text.color": NAVY,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.titlesize": 9,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.labelcolor": NAVY,
    "axes.edgecolor": GRAY,
    "axes.linewidth": 0.6,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.spines.left": False,
    "axes.axisbelow": True,
    "xtick.color": NAVY,
    "ytick.color": NAVY,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "svg.hashsalt": "policyengine-income-shift",
    # TrueType text in the PDF, so a reader's copy or extraction keeps the
    # minus signs.
    "pdf.fonttype": 42,
}


def save(fig, name):
    # Omit backend-generated timestamps from both vector formats.
    for ext, metadata in (
        ("svg", {"Date": None}),
        ("pdf", {"CreationDate": None, "ModDate": None}),
    ):
        fig.savefig(
            FIGURES / f"{name}.{ext}",
            metadata={"Creator": "PolicyEngine", **metadata},
        )
    plt.close(fig)


def sweep_axis(ax):
    ax.grid(axis="y")
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 20))
    ax.margins(y=0.13)


def series(ax, values, label, color, *, dy=0, linestyle="-", width=1.8):
    """Label each line just beyond its end, separating close endpoints."""
    ax.plot(SHIFTS, values, color=color, lw=width, ls=linestyle)
    ax.annotate(
        label,
        (100, values[-1]),
        (14, dy),
        textcoords="offset points",
        annotation_clip=False,
        va="center",
        color=color,
        arrowprops={"arrowstyle": "-", "lw": 0.8, "color": color},
    )


def fiscal_panels():
    # Keep smaller budget lines legible on a separate scale.
    fig, axes = plt.subplots(2, 1, figsize=(6.45, 4.15), layout="constrained", sharex=True)
    for ax in axes:
        sweep_axis(ax)
        ax.axhline(0, color=GRAY, lw=0.7)
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,g}"))
    axes[1].set_xlabel("Share of labor income shifted to capital (%)")
    return fig, axes


def revenue_by_government(rows, lines, payroll):
    def split(health):
        return [
            values.by_government(rows[p], lines[p], payroll[p]["national"], health)
            for p in SHIFTS
        ]

    counting, before = split(True), split(False)
    fig, (large, small) = fiscal_panels()
    large.set_title("National net revenue change ($ billion)")
    series(large, [rows[p]["total_rev_change_b"] for p in SHIFTS], "All governments", NAVY,
           dy=-7, width=2.2)
    series(large, [s["Federal"] for s in counting], "Federal", TEAL, dy=7)
    series(
        large, [rows[p]["total_rev_change_excluding_health_b"] for p in SHIFTS],
        "All before health", RUST, linestyle="--",
    )
    small.set_title("States and localities, net revenue change ($ billion)")
    series(small, [s["States"] for s in counting], "States", TEAL, dy=-4)
    series(small, [s["States"] for s in before], "States before\nhealth", TEAL, linestyle="--",
           dy=4)
    series(small, [s["Local"] for s in counting], "Localities", NAVY)
    save(fig, "revenue_by_government")


def signed(value, digits=1):
    return f"{value:+.{digits}f}".replace("-", "−")


def composition_10(row, n):
    employer_state = n[values.EMPLOYER_STATE] + n[values.EMPLOYER_MCTMT]
    components = {
        "Employee Social Security and Medicare": (
            row["employee_ss_tax_change_b"] + row["employee_medicare_tax_change_b"]
        ),
        "Employer federal payroll taxes": row["employer_payroll_change_b"] - employer_state,
        "Self-employment tax": row["self_employment_tax_change_b"],
        "Additional Medicare Tax": row["additional_medicare_tax_change_b"],
        "Workers' state payroll taxes": row["employee_state_payroll_tax_change_b"],
        "Employers' state payroll taxes": employer_state,
        "Federal income tax": values.fed_income_tax(row),
        "State income and use taxes": row["state_tax_before_refundable_credits_change_b"],
        "Local income and occupation taxes": (
            row["local_income_tax_before_refundable_credits_change_b"]
            + row["local_occupational_tax_change_b"]
        ),
        "Refundable credits other than\nthe premium tax credit": -row["refundable_credits_change_b"],
        "Benefits including TANF": -row["benefits_change_b"],
        "Federal health coverage": -row["federal_health_change_b"],
        "State health coverage": -row["state_health_change_b"],
        "Net revenue, all governments": row["total_rev_change_b"],
    }
    assert abs(sum(list(components.values())[:-1]) - row["total_rev_change_b"]) <= 1e-3
    fig, ax = plt.subplots(figsize=(6.45, 4.6), layout="constrained")
    total = len(components) - 1
    ax.grid(axis="x")
    ax.axvline(0, color=GRAY, lw=0.8)
    ax.axhline(total - 0.5, color=GRID, lw=1)
    for i, value in enumerate(components.values()):
        color = NAVY if i == total else (TEAL if value > 0 else RUST)
        ax.barh(i, value, height=0.58, color=color)
        ax.annotate(
            signed(value), (value, i), (3 if value > 0 else -3, 0),
            textcoords="offset points", ha="left" if value > 0 else "right",
            va="center", color=color,
        )
    ax.set_yticks(range(len(components)), list(components))
    ax.get_yticklabels()[-1].set_weight("bold")
    ax.set_ylim(total + 0.65, -0.55)
    ax.margins(x=0.2)
    ax.set_xlabel("Effect on net revenue ($ billion)")
    save(fig, "composition_10")


# West to east, with Alaska and Hawaii inset at the left.
TILES = [
    "AK .. .. .. .. .. .. .. .. .. .. ME",
    ".. .. .. .. .. .. .. .. .. VT NH ..",
    "WA ID MT ND MN WI .. MI .. NY MA ..",
    "OR NV WY SD IA IL IN OH PA NJ CT RI",
    "CA UT CO NE MO KY WV VA MD DE .. ..",
    ".. AZ NM KS AR TN .. NC DC .. .. ..",
    ".. .. .. OK LA MS AL GA SC .. .. ..",
    "HI .. .. TX .. .. .. FL .. .. .. ..",
]


def contrast(a, b):
    def luminance(color):
        def channel(c):
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b_ = (channel(c) for c in matplotlib.colors.to_rgb(color))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def state_map_10(changes):
    positions = {
        code: (x, y)
        for y, line in enumerate(TILES)
        for x, code in enumerate(line.split())
        if code != ".."
    }
    assert positions.keys() == changes.keys() and len(positions) == 51
    ranked = sorted(changes, key=changes.get)
    movers = set(ranked[:5] + ranked[-5:])

    # Stepped bins, saturating at ±$1 billion so California doesn't wash out the
    # smaller changes. Every bin's label passes 4.5:1 in white or navy. Neutral
    # gray marks exactly zero; any gain or loss takes a tint of its side.
    bounds = [-1, -0.5, -0.1, 0, 0.1, 0.5, 1]
    cmap = ListedColormap([
        "#8F3824", "#B5532F", "#E7A289", "#F6D9CE",
        "#D5EFEA", "#8FCFC6", "#24766F", "#13534F",
    ])
    scale = plt.cm.ScalarMappable(norm=BoundaryNorm(bounds, cmap.N, extend="both"), cmap=cmap)

    def fill(value):
        return "#F1F3F5" if value == 0 else scale.to_rgba(value)

    fig, ax = plt.subplots(figsize=(6.45, 4.3), layout="constrained")
    ax.set(xlim=(-0.5, 11.5), ylim=(7.5, -0.5), aspect="equal")
    ax.set_axis_off()
    for state, (x, y) in positions.items():
        value = changes[state]
        tile = fill(value)
        ax.add_patch(Rectangle((x - 0.47, y - 0.47), 0.94, 0.94, fc=tile))
        ink = max(("white", NAVY), key=lambda color: contrast(color, tile))
        assert contrast(ink, tile) >= 4.5, f"label contrast on {state}"
        label_y = y - 0.16 if state in movers else y
        ax.text(x, label_y, state, ha="center", va="center", color=ink, weight="bold")
        if state in movers:
            ax.text(x, y + 0.17, signed(value, 2), ha="center", va="center", color=ink)

    key = ax.inset_axes([0.20, 0.885, 0.45, 0.035])
    key.set_title("State net revenue change ($ billion)")
    bar = fig.colorbar(scale, cax=key, orientation="horizontal", extend="both", extendfrac=0.12)
    bar.set_ticks(bounds, labels=["−1", "−0.5", "−0.1", "0", "+0.1", "+0.5", "+1"])
    bar.outline.set_visible(False)
    bar.solids.set_rasterized(False)
    save(fig, "state_map_10")


def california_change(row, field):
    # The baseline has no state_deltas. By definition all its changes are zero.
    return row["state_deltas"]["CA"][field] if row["shift_pct"] else 0.0


def california(rows, payroll):
    def changes(*fields):
        return [sum(california_change(rows[p], field) for field in fields) for p in SHIFTS]

    def state_payroll(p):
        ca = payroll[p]["states"]["CA"]
        return sum(ca[key] for key in (
            values.WORKER_STATE, values.EMPLOYER_STATE, values.EMPLOYER_MCTMT
        ))

    fig, (revenue, spending) = fiscal_panels()
    revenue.set_title("California revenue change ($ billion)")
    series(
        revenue, changes("state_tax_before_refundable_credits_change_b"),
        "Income and use tax", TEAL,
    )
    series(revenue, [state_payroll(p) for p in SHIFTS], "Payroll taxes", RUST)
    series(
        revenue, [n + state_payroll(p) for p, n in zip(SHIFTS, changes("state_net_change_b"))],
        "Net revenue", NAVY, width=2.2,
    )
    spending.set_title("California spending change ($ billion)")
    series(spending, changes("state_health_change_b"), "Health coverage", TEAL)
    series(
        spending, changes("state_benefits_change_b", "tanf_state_charge_change_b"),
        "Benefits and TANF", NAVY,
    )
    series(spending, changes("state_refundable_credits_change_b"), "Refundable credits", RUST)
    save(fig, "california")


def distribution(rows, deciles):
    fig = plt.figure(figsize=(6.45, 4.2), layout="constrained")
    grid = fig.add_gridspec(2, 2, hspace=0.15)
    gini = fig.add_subplot(grid[0, 0])
    poverty = fig.add_subplot(grid[0, 1])
    for ax in (gini, poverty):
        sweep_axis(ax)
        ax.set_xlabel("Labor income shifted (%)")
    gini.set_title("Net income Gini")
    gini.plot(SHIFTS, [rows[p]["net_gini"] for p in SHIFTS], color=TEAL, lw=2)
    poverty.set_title("SPM poverty rate (%)")
    poverty.plot(SHIFTS, [100 * rows[p]["spm_poverty_rate"] for p in SHIFTS], color=NAVY, lw=2)

    ax = fig.add_subplot(grid[1, :])
    ax.set_title("Change in mean net income at a 10% shift (%)")
    ax.grid(axis="y")
    ax.axhline(0, color=GRAY, lw=0.8)
    for row in deciles:
        x, y = row["decile"], row["pct_change"]
        color = TEAL if y > 0 else RUST
        ax.bar(x, y, width=0.65, color=color)
        ax.annotate(
            signed(y), (x, y), (0, 2 if y > 0 else -2), textcoords="offset points",
            ha="center", va="bottom" if y > 0 else "top", color=color,
        )
    ax.set_xticks(range(1, 11))
    ax.set_xlabel("Baseline market income decile")
    ax.margins(x=0.02, y=0.2)
    save(fig, "distribution")


def esi_range(rows, full, summary, payroll):
    midpoint = {
        row["field"]: row["values"][summary["multipliers"].index(0.5)]
        for row in summary["table"]
    }

    def ca_payroll(p):
        ca = payroll[p]["states"]["CA"]
        return sum(ca[key] for key in (
            values.WORKER_STATE, values.EMPLOYER_STATE, values.EMPLOYER_MCTMT
        ))

    midpoint["state_deltas.CA.state_net_change_b"] += ca_payroll(summary["shift_pct"])
    fig, axes = plt.subplots(1, 2, figsize=(6.45, 2.95), layout="constrained")
    for ax, title, field in (
        (axes[0], "All governments", "total_rev_change_b"),
        (axes[1], "California", "state_deltas.CA.state_net_change_b"),
    ):
        def line_values(sweep):
            return [
                sweep[p][field] if field == "total_rev_change_b"
                else california_change(sweep[p], "state_net_change_b") + ca_payroll(p)
                for p in SHIFTS
            ]

        sweep_axis(ax)
        ax.set_title(f"{title} ($ billion)")
        ax.set_xlabel("Labor income shifted (%)")
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,g}"))
        low, high = line_values(rows), line_values(full)
        ax.fill_between(SHIFTS, low, high, color=TEAL, alpha=0.18)
        series(ax, low, "0.22", TEAL)
        series(ax, high, "1.00", NAVY)
        point = (summary["shift_pct"], midpoint[field])
        ax.plot(*point, marker="D", ms=5, mec="white", mew=0.7, color=RUST)
        ax.annotate(
            "0.50", point, (16, 12 if point[1] < 0 else -12), textcoords="offset points",
            color=RUST, va="center",
            arrowprops={"arrowstyle": "-", "lw": 0.8, "color": RUST},
        )
    save(fig, "esi_range")


def main():
    sweep = load(DATA / "shiftSweepData.json")
    lines = load(DATA / "revenueLines.json")
    full = load(ESI / "sweep_full_esi_1.00.json")
    summary = load(ESI / "summary.json")
    rows = by_shift(sweep["scenarios"])
    impacts = sweep["metadata"]["baseline_facts"]["decile_impacts"]
    payroll = by_shift(load(values.PAYROLL)["scenarios"])
    lines = by_shift(lines["lines"])
    values.check_payroll_run(payroll, rows, lines)
    FIGURES.mkdir(parents=True, exist_ok=True)
    with plt.rc_context(STYLE):
        revenue_by_government(rows, lines, payroll)
        composition_10(rows[10], payroll[10]["national"])
        state_map_10(values.levy_nets(rows[10], payroll[10]["states"]))
        california(rows, payroll)
        distribution(rows, by_shift(impacts["scenarios"])[10]["deciles"])
        esi_range(rows, by_shift(full["scenarios"]), summary, payroll)


if __name__ == "__main__":
    main()
