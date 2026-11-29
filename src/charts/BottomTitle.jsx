// A horizontal x-axis title that wraps to fit its chart.
//
// Recharts centres a title at the "bottom" of an x-axis on the plot and
// draws it on one line, so on a phone a long title runs past the chart's
// edges. Given as a label's content, BottomTitle renders Recharts' own Label
// with every prop the label has, plus a width: the room the title has.
// Recharts' Text then wraps the title onto as many lines as that width
// needs, each a <tspan>, in the label's own style. BottomTitle paints
// nothing itself.
//
// A title that fits on one line stays centred on the plot. One that has to
// wrap centres on the whole chart instead, where it has the most room: on a
// phone the y-axis takes much of the chart's width.
import { useLayoutEffect, useRef, useState } from "react";
import { Label, useChartWidth } from "recharts";

// The share of its room a title may fill. Recharts measures each word once
// and keeps that width, so a word it measured in a fallback font, before
// Inter loaded, draws wider once Inter arrives. At 13px, Inter draws a title
// about 7% wider than Arial. The rest covers rounding.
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

// Recharts' Text measures each word by giving a hidden span the label's
// style. A span ignores a bare number for fontSize, so it would measure at
// whatever size it last had; a length works.
const measurable = (style) =>
  typeof style?.fontSize === "number"
    ? { ...style, fontSize: `${style.fontSize}px` }
    : style;

export default function BottomTitle(props) {
  const { viewBox, value, style } = props;
  const chartWidth = useChartWidth();
  const text = useRef(null);
  // The chart width and title at which the title wrapped on the plot.
  const [wrapped, setWrapped] = useState(null);
  const key = `${chartWidth}|${value}`;
  const onPlot = wrapped !== key;
  useLayoutEffect(() => {
    if (onPlot && text.current?.querySelectorAll("tspan").length > 1) {
      setWrapped(key);
    }
  });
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
  return (
    <Label
      {...props}
      content={undefined}
      labelRef={text}
      viewBox={box}
      style={measurable(style)}
      width={bottomTitleWidth(chartWidth, box)}
    />
  );
}
