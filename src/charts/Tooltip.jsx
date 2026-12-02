import { useEffect, useRef, useState } from "react";
import {
  Tooltip as RechartsTooltip,
  useActiveTooltipCoordinate,
  useChartWidth,
  useIsTooltipActive,
} from "recharts";

// The events on a chart's wrapper div from which Recharts takes a new place
// for its tooltip: mousemove and mouseenter (a tap sends both, after its
// touch events) and touchmove. Recharts reads the pointer against the chart
// as it then lies, on the next animation frame.
const POINTER_INPUTS = ["mousemove", "mouseenter", "touchmove"];

// Recharts' Tooltip, held shut after its chart changes width until the reader
// moves it. Recharts places a tooltip at the coordinate the pointer or the
// keyboard last gave it, and a resize gives it no new one. So after a phone
// turns upright, a tooltip left open stays where it was on the wider chart,
// past the edge of the narrower one, where Figure.css's clip cuts it off: it
// stays open, and screen readers still read it, with none of its text in
// view. This component hides a tooltip that is open as its chart's width
// changes, and keeps it hidden until the reader moves it.
//
// The hold ends two animation frames after either of two things. One is
// pointer input on the chart (POINTER_INPUTS), which makes Recharts place
// the tooltip again from the chart's new layout, even at the same
// coordinate, such as a tap on the same point or a width that changed and
// changed back. Its listener runs before Recharts' own, so by the second
// frame Recharts has placed the tooltip. The other is a new coordinate,
// such as one an arrow key gives the keyboard's tooltip. Keys end the hold
// only that way: at the last point, ArrowRight gives Recharts no new place,
// and the old one lies past the chart. While held the tooltip moves to its
// new place unseen, so Recharts' transition doesn't slide it in from the
// old one. Enter, which shows or hides the keyboard's tooltip, closes it on
// the first press and shows it in the new layout on the second. Recharts
// itself shows again a tooltip dismissed with Escape only once its
// coordinate changes. This component remounts nothing, so a chart that has
// the keyboard focus keeps it. A tooltip already closed as the width
// changes also keeps its old place, but stays hidden, and the clip holds its
// box in.
//
// Recharts sets the svg's width attribute, and places the tooltip, from the
// same store as useChartWidth, so this hides the tooltip in the same render
// that redraws the chart at its new width. Until then a tooltip left open
// still shows where the old width put it, cut off by the clip. On the first
// frame after a resize the chart keeps its old width. ResponsiveContainer
// then measures the new one and passes it on, and the chart's box, svg
// included, takes it in that render; the store takes it in an effect after
// the render, and a frame can paint between.
//
// Recharts draws a chart's children inside its svg, so the empty g below
// lies in the chart's wrapper div, and the hold finds the div from it. Its
// data-tooltip-hold reads "held" while the hold lasts and "none" otherwise,
// so a test can tell a held tooltip from a closed one; both draw nothing.
// Every chart draws its tooltip through this component, as a Tooltip tag
// that spreads fitTooltipProps, and chartText.test.jsx checks that no other
// file draws Recharts' own.
export function Tooltip(props) {
  const width = useChartWidth();
  const isActive = useIsTooltipActive();
  const coordinate = useActiveTooltipCoordinate();
  const [lastWidth, setLastWidth] = useState(width);
  // While an open tooltip is held: the coordinate it had as its chart's
  // width last changed, and whether it has had a new one since. Each hold is
  // its own object, so a release meant for one never ends the next.
  const [hold, setHold] = useState(null);
  const anchor = useRef(null);
  let next = hold;
  if (next != null && !isActive) next = null;
  if (
    next != null &&
    !next.moved &&
    (coordinate?.x !== next.x || coordinate?.y !== next.y)
  ) {
    next = { ...next, moved: true };
  }
  if (width !== lastWidth) {
    setLastWidth(width);
    if (lastWidth != null && isActive && coordinate != null) {
      next = { x: coordinate.x, y: coordinate.y, moved: false };
    }
  }
  if (next !== hold) setHold(next);

  useEffect(() => {
    if (hold == null) return undefined;
    let frame = null;
    const release = () => {
      if (frame != null) return;
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(() => {
          setHold((current) => (current === hold ? null : current));
        });
      });
    };
    const wrapper = anchor.current?.closest(".recharts-wrapper");
    for (const type of POINTER_INPUTS) {
      wrapper?.addEventListener(type, release);
    }
    if (hold.moved) release();
    return () => {
      if (frame != null) cancelAnimationFrame(frame);
      for (const type of POINTER_INPUTS) {
        wrapper?.removeEventListener(type, release);
      }
    };
  }, [hold]);

  return (
    <>
      <RechartsTooltip
        {...props}
        active={next != null ? false : props.active}
      />
      <g ref={anchor} data-tooltip-hold={next != null ? "held" : "none"} />
    </>
  );
}
