// The one formatter for amounts in billions on the page's charts: the
// health-coverage figures' titles, captions, footnotes, tooltips and axes, the
// shift sweep's and the income distribution chart's axes and tooltips, and the
// AI scenarios' revenue axes.
//
// By default it prints whole billions from $10 billion up and tenths below, as
// the revenue prose in ShiftSweep does, and rounds before it picks, so 9.96
// prints "$10". With a precision it prints that many decimals at every size.
// A signed amount takes a hyphen-minus or a plus before the currency symbol;
// the page prints negative dollars with a hyphen-minus elsewhere too. An
// amount that prints as zero takes no sign. grouping: false drops the
// thousands separator, as the sweep's axes and tooltips print amounts.
//
//   billions(47.95, { unit: "billion" })                  -> "$48 billion"
//   billions(-172.1, { sign: true })                      -> "-$172B"
//   billions(2.08, { sign: true })                        -> "+$2.1B"
//   billions(-2011.26, { sign: true, precision: 1,
//                        grouping: false })               -> "-$2011.3B"
//   billions(-9.5, { sign: true, currencySymbol: "£" })   -> "-£9.5B"
export function billions(
  value,
  {
    unit = "B",
    sign = false,
    precision,
    currencySymbol = "$",
    grouping = true,
  } = {},
) {
  if (!Number.isFinite(value)) {
    throw new Error(`billions: ${value} is not a finite number`);
  }
  const size = Math.abs(value);
  let amount;
  if (precision === undefined) {
    // The health-coverage figures' rounding, as at a98df0a: toLocaleString
    // rounds the shortest decimal form and never switches to exponents.
    const tenths = Math.round(size * 10) / 10;
    const shown = tenths >= 10 ? Math.round(size) : tenths;
    const digits = shown >= 10 || shown === 0 ? 0 : 1;
    amount = shown.toLocaleString("en-US", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
      useGrouping: grouping,
    });
  } else {
    // The sweep's rounding, as it always printed: toFixed rounds the exact
    // binary value, so 0.15 at one decimal prints 0.1, where toLocaleString
    // would print 0.2.
    const fixed = size.toFixed(precision);
    amount = grouping
      ? fixed.replace(/^\d+/, (whole) =>
          whole.replace(/\B(?=(\d{3})+(?!\d))/g, ","),
        )
      : fixed;
  }
  const suffix = unit === "billion" ? " billion" : "B";
  const printsZero = !/[1-9]/.test(amount);
  const prefix = !sign || printsZero ? "" : value < 0 ? "-" : "+";
  return `${prefix}${currencySymbol}${amount}${suffix}`;
}

export function moneyAxis(ticks, { currencySymbol = "$", grouping = false, plus = true } = {}) {
  const step = ticks.length > 1 ? Math.abs(ticks[1] - ticks[0]) : 1;
  // Remove subtraction noise at decimal boundaries.
  const spacing = Number(step.toPrecision(10));
  const precision = Math.max(0, -Math.floor(Math.log10(spacing)));
  return (value) =>
    billions(value, { sign: plus || value < 0, precision, currencySymbol, grouping });
}
