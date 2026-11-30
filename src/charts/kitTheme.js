// Chart styling for the study site, taken from @policyengine/ui-kit.
//
// Every colour here is a kit token, so charts carry no hex values of their
// own. Tailwind writes a theme variable into the built CSS only when something
// uses it, so kitTheme.test.js checks that the export defines every token
// below.
import {
  AXIS_STYLE,
  GRID_STYLE,
  LEGEND_STYLE,
  TOOLTIP_STYLE,
  chartLineColors,
  impactColors,
} from "@policyengine/ui-kit/charts";

export { AXIS_STYLE, GRID_STYLE, LEGEND_STYLE };

// Recharts' Tooltip takes these three as contentStyle, labelStyle and
// itemStyle.
export const TOOLTIP_CONTENT_STYLE = TOOLTIP_STYLE.contentStyle;
export const TOOLTIP_LABEL_STYLE = TOOLTIP_STYLE.labelStyle;
export const TOOLTIP_ITEM_STYLE = TOOLTIP_STYLE.itemStyle;

// Series colours in a fixed order. A chart with n series takes the first n,
// by position, and never cycles. This order keeps neighbours apart: the
// dataviz palette validator puts every adjacent pair at a ΔE (OKLab × 100) of
// at least 15.6 in normal vision and 15.5 under colour-vision deficiency, for
// the first 3, 4, 5 or all 6.
export const SERIES = [
  "var(--chart-1)", // #319795
  "var(--chart-3)", // #285e61
  "var(--chart-2)", // #0ea5e9
  "var(--chart-4)", // #026aa2
  "var(--color-gray-400)", // #94a3b8
  "var(--chart-5)", // #64748b
];

// Gains draw teal and losses gray, as the kit's impact charts draw them.
export const GAIN = impactColors.positive;
export const LOSS = impactColors.negative;

// For measures where a fall is good news, such as poverty. Read the inverted
// pair directly: getImpactColors(true) at kit 0.12.0 swaps it back.
export const FALL_IS_GOOD = {
  fall: impactColors.negativeInverted,
  rise: impactColors.positiveInverted,
};

// A figure's main line draws solid teal and its comparison line dashed gray.
export const LINE = {
  main: chartLineColors.reform,
  comparison: chartLineColors.baseline,
};
export const COMPARISON_DASH = "6 4";

// The zero line on charts of changes, drawn heavier than the kit's 1px
// gray-600 so gains and losses read against it.
export const ZERO_LINE = { stroke: "var(--foreground)", strokeWidth: 1.5 };

// The edge every stacked band and bar draws, in the page's background colour.
// Bands that touch need it: the kit has no four series colours that clear a
// ΔE of 15 against each other, and in a stack a band between two others can
// shrink to nothing and let them meet.
export const BAND_EDGE = { stroke: "var(--background)", strokeWidth: 1 };

// Text inside a chart: labels and values stay in ink, never a series colour.
export const TEXT = {
  primary: "var(--foreground)",
  muted: "var(--muted-foreground)",
};

// Spread onto every Recharts Legend, and onto every Tooltip through
// fitTooltipProps below. Recharts otherwise writes legend names and tooltip
// rows in each series' colour, and var(--chart-1) on white falls below the
// 4.5:1 that text this size needs. The swatch beside each name still carries
// the series colour.
export const LEGEND_PROPS = {
  ...LEGEND_STYLE,
  labelStyle: { color: TEXT.muted },
};
export const TOOLTIP_PROPS = {
  contentStyle: TOOLTIP_CONTENT_STYLE,
  labelStyle: TOOLTIP_LABEL_STYLE,
  itemStyle: TOOLTIP_ITEM_STYLE,
};

// Recharts' default margin, which a chart keeps when it passes no margin, and
// the width a YAxis takes when it sets none.
const RECHARTS_DEFAULT_MARGIN = { top: 5, right: 5, bottom: 5, left: 5 };
const RECHARTS_Y_AXIS_WIDTH = 60;

// Spread onto every Recharts Tooltip: the kit's styles, text that wraps, and
// a box no wider than the room between the plot's left edge and the chart's
// right edge. Recharts' default tooltip content sets white-space: nowrap, so
// each row stays on one line however long its series name runs. Recharts puts
// that content in a wrapper, .recharts-tooltip-wrapper, which it positions
// absolutely inside the chart and gives no width, so with rows that never wrap
// it grows as wide as its longest row. Recharts pins a box wider than the
// plot at the plot's left edge, so on a phone a long name runs past the
// chart's right edge and widens the page. These props let the rows wrap,
// break any word too long for a line, and cap the wrapper.
//
// Recharts 3.8 measures the wrapper's box and places it beside the pointer:
// to the right if the box fits before the plot's right edge, otherwise to the
// left, but never left of the plot's left edge. A box no wider than the chart
// less the plot's left offset therefore ends at or before the chart's right
// edge wherever Recharts puts it by its current size. The cap leaves the
// right margin to the box, so the rows wrap less and the box stays shorter.
// Recharts can still draw the box past the chart's edge: for a moment as a
// tooltip reopens or slides back from where it closed, and after a resize,
// where a tooltip keeps its old place. So Figure.css clips each chart
// sideways, and the kit's Tooltip (Tooltip.jsx) hides a tooltip left open
// across a resize until the reader moves it. On phones Figure.css also sets
// the tooltip's lines closer, so the tallest tooltips stay within their
// charts at 320px and up.
//
// Pass the margin the chart takes and the total width of its y-axes, from the
// same constants the chart reads. A margin prop replaces Recharts' default
// margin as a whole, and Recharts counts any side the margin leaves out as 0.
// A YAxis that sets no width takes Recharts' 60px. A Legend that Recharts
// draws beside the plot (align "left" or "right", with layout "vertical" or
// verticalAlign "middle") takes its own width from the plot, which this cap
// doesn't count, so the charts draw their legends below the plot or in a
// portal. A reverseDirection prop would let the box pass the chart's right
// edge, so no chart sets one.
export function fitTooltipProps(
  margin = RECHARTS_DEFAULT_MARGIN,
  yAxisWidth = RECHARTS_Y_AXIS_WIDTH,
) {
  const { left = 0 } = margin;
  return {
    ...TOOLTIP_PROPS,
    contentStyle: {
      ...TOOLTIP_CONTENT_STYLE,
      whiteSpace: "normal",
      overflowWrap: "anywhere",
    },
    wrapperStyle: { maxWidth: `calc(100% - ${left + yAxisWidth}px)` },
  };
}

// Spread onto every XAxis and YAxis, as the kit's own charts set them: tick
// text in the kit's axis style, the axis line in the grid's colour and no
// tick marks. Recharts otherwise draws all three in #666. An axis title takes
// AXIS_LABEL_STYLE, the same muted ink at 13px. A y-axis title turned to read
// upwards also sets textAnchor: "middle" on its label. Recharts' "insideLeft"
// position anchors it at its start, at the axis's middle, so a long title
// would otherwise run up past the chart's top edge.
export const AXIS_PROPS = {
  tick: AXIS_STYLE,
  tickLine: false,
  axisLine: { stroke: GRID_STYLE.stroke },
};
export const AXIS_LABEL_STYLE = { ...AXIS_STYLE, fontSize: 13 };

// Every CSS variable a chart can reach through this module, including the
// ones inside the kit's axis, grid, legend and tooltip styles.
export function tokensUsed() {
  const found = new Set();
  const walk = (value) => {
    if (typeof value === "string") {
      for (const [, name] of value.matchAll(/var\((--[\w-]+)\)/g)) {
        found.add(name);
      }
    } else if (value && typeof value === "object") {
      Object.values(value).forEach(walk);
    }
  };
  walk([
    AXIS_STYLE,
    GRID_STYLE,
    LEGEND_STYLE,
    TOOLTIP_STYLE,
    SERIES,
    GAIN,
    LOSS,
    FALL_IS_GOOD,
    LINE,
    ZERO_LINE,
    BAND_EDGE,
    TEXT,
    LEGEND_PROPS,
    TOOLTIP_PROPS,
    fitTooltipProps(),
    AXIS_PROPS,
    AXIS_LABEL_STYLE,
  ]);
  return [...found].sort();
}
