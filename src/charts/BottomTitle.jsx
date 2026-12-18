// A horizontal x-axis title that fits its chart.
//
// Recharts centres a title at the "bottom" of an x-axis on the plot and
// draws it on one line, so on a phone a long title runs past the chart's
// edges. Given as a label's content, BottomTitle renders Recharts' own Label
// with every prop the label has, plus a width: the room the title has.
// Recharts' Text then wraps the title onto as many lines as that width
// needs, each a <tspan>, in the label's own style. BottomTitle paints
// nothing itself.
//
// A title that fits on one line on the plot stays centred on the plot. One
// that doesn't moves to the centre of the whole chart, where it has the most
// room (on a phone the y-axis takes much of the chart's width), and wraps
// there only if it still doesn't fit on one line.
import { useState } from "react";
import { Label, useChartWidth } from "recharts";

// The share of its room a title may fill. Recharts measures each word once
// and keeps that width, so a word it measured in a fallback font, before
// Inter loaded, draws wider once Inter arrives. At 13px, Inter draws text
// about 7% wider than Arial, Roboto or Segoe UI. The rest covers rounding.
//
// The room bounds lines, not words: Recharts' Text never breaks inside a
// word, so a single word wider than the room would still run past it. No
// word in the study's titles comes close, and the axis-titles spec fails any
// title that runs past its chart.
export const FILL = 0.9;

// The width a title centred in box can take: twice the distance from the
// box's centre to the chart's nearer edge, times FILL. box is the x-axis's
// box, which spans the plot, or one that spans the chart.
export function bottomTitleWidth(chartWidth, box) {
  const centre = box.x + box.width / 2;
  return Math.max(
    0,
    Math.floor(2 * Math.min(centre, chartWidth - centre) * FILL),
  );
}

// Recharts' Text measures each word in one hidden span, which it gives the
// label's style. A span ignores a bare number for fontSize, so it would keep
// whatever size it last had, or the page's if it had none; a length works.
const measurable = (style) =>
  typeof style?.fontSize === "number"
    ? { ...style, fontSize: `${style.fontSize}px` }
    : style;

export default function BottomTitle(props) {
  const { viewBox, value, style } = props;
  const chartWidth = useChartWidth();
  // The chart width, plot and title at which the title didn't fit on the
  // plot. Any change to them puts the title back on the plot to try again.
  const [moved, setMoved] = useState(null);
  const key = `${chartWidth}|${viewBox?.x}|${viewBox?.width}|${value}`;
  const onPlot = moved !== key;
  if (!chartWidth || !viewBox) {
    return <Label {...props} content={undefined} />;
  }
  const box = onPlot
    ? viewBox
    : {
        ...viewBox,
        x: 0,
        width: chartWidth,
        lowerWidth: chartWidth,
        upperWidth: chartWidth,
      };
  // React hands this ref the title's <text> once Recharts has drawn it, every
  // line included: after each render, and when Recharts draws the label later,
  // in a layer of its own. A title that took more than one line on the plot
  // moves to the chart.
  const checkFit = (text) => {
    if (onPlot && text?.querySelectorAll("tspan").length > 1) {
      setMoved(key);
    }
  };
  return (
    <Label
      {...props}
      content={undefined}
      labelRef={checkFit}
      viewBox={box}
      style={measurable(style)}
      width={bottomTitleWidth(chartWidth, box)}
    />
  );
}
