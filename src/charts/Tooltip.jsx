import { useState } from "react";
import {
  Tooltip as RechartsTooltip,
  useActiveTooltipCoordinate,
  useChartWidth,
  useIsTooltipActive,
} from "recharts";

// Recharts' Tooltip, held shut after its chart changes width until the reader
// moves it. Recharts places a tooltip at the coordinate the pointer or the
// keyboard last gave it, and a resize gives it no new one. So after a phone
// turns upright, a tooltip left open stays where it was on the wider chart,
// past the edge of the narrower one, where Figure.css's clip cuts it off: it
// stays open, and screen readers still read it, with none of its text in
// view. This component hides a tooltip that is open as its chart's width
// changes, and keeps it hidden while its coordinate stays the one it had
// then. A tap or a pointer move over the chart gives it a coordinate taken
// from the new layout, and so does an arrow key that moves the keyboard's
// tooltip, and it shows there. Enter, which shows or hides the keyboard's
// tooltip, closes it on the first press and shows it in the new layout on
// the second. Recharts itself shows again a tooltip dismissed with Escape
// only once its coordinate changes. This component remounts nothing, so a
// chart that has the keyboard focus keeps it. A tooltip already closed as
// the width changes also keeps its old place, but stays hidden, and the clip
// holds its box in.
//
// Recharts sets the svg's width attribute, and places the tooltip, from the
// same store as useChartWidth, so this hides the tooltip in the same render
// that redraws the chart at its new width. Until then a tooltip left open
// still shows where the old width put it, cut off by the clip. On the first
// frame after a resize the chart keeps its old width. ResponsiveContainer
// then measures the new one and passes it on, and the chart's box, svg
// included, takes it in that render; the store takes it in an effect after
// the render, and a frame can paint between. Every chart draws its tooltip
// through this component, as a Tooltip tag that spreads fitTooltipProps, and
// chartText.test.jsx checks that no other file draws Recharts' own.
export function Tooltip(props) {
  const width = useChartWidth();
  const isActive = useIsTooltipActive();
  const coordinate = useActiveTooltipCoordinate();
  const [lastWidth, setLastWidth] = useState(width);
  // The coordinate an open tooltip had as its chart's width last changed,
  // while the tooltip stays open there.
  const [held, setHeld] = useState(null);
  let next = held;
  if (
    next != null &&
    !(isActive && coordinate?.x === next.x && coordinate?.y === next.y)
  ) {
    next = null;
  }
  if (width !== lastWidth) {
    setLastWidth(width);
    if (lastWidth != null && isActive && coordinate != null) next = coordinate;
  }
  if (next !== held) setHeld(next);
  return (
    <RechartsTooltip {...props} active={next != null ? false : props.active} />
  );
}
