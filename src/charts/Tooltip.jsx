import { useEffect, useRef, useState } from "react";
import {
  Tooltip,
  getRelativeCoordinate,
  useActiveTooltipCoordinate,
  useChartWidth,
  useIsTooltipActive,
  usePlotArea,
} from "recharts";

// The events on a chart's wrapper div from which Recharts takes a new place
// for its tooltip: mousemove and mouseenter (a tap sends both, after its
// touch events) and touchmove. Recharts reads the pointer's place relative
// to the wrapper at event time, and maps it to a tooltip point against the
// chart's layout on the next animation frame.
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
// changed back. For touchmove, Recharts ignores touches outside the plot
// instead of closing the tooltip, so only a touch inside usePlotArea() ends
// the hold; off-plot mousemove and mouseenter close the tooltip in Recharts
// on frame 1, which clears the hold before frame 2. Both this listener and
// Recharts' request an animation frame before frame 1 runs (for mouseenter,
// React synthesises onMouseEnter from mouseover before native mouseenter,
// and any following mousemove re-schedules Recharts on frame 1 while the
// hold waits for frame 2), so by the second frame Recharts has placed the
// tooltip. The other is a new coordinate, such as one an arrow key gives the
// keyboard's tooltip. Keys end the hold only that way: at the last point,
// ArrowRight gives Recharts no new place, and the old one lies past the
// chart. Enter, which shows or hides the keyboard's tooltip, closes it on
// the first press and shows it in the new layout on the second. Recharts
// itself shows again a tooltip dismissed with Escape only once its
// coordinate changes. This component remounts nothing, so a chart that has
// the keyboard focus keeps it.
//
// While it holds a tooltip shut, Recharts empties it and measures its box
// from the label alone. As the hold ends, Recharts fills the tooltip and
// places its box again by the box's full size, and with motion on its
// transition would slide the box there from where the label's box stood,
// which on a narrow chart can lie past the edge. So the tooltip shows again
// with Recharts' transition off, until it next moves. A tooltip that closes
// before, during or after a turn (such as one whose pointer leaves the
// chart, or one closed with Enter) isn't held: it keeps its old place,
// hidden, where the clip holds its box in, and as Recharts opens it again it
// slides it from there, as it does for any tooltip that closed and opens
// (#92).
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
// data-tooltip-hold reads "held" while the tooltip is held shut, "shown"
// from the end of the hold until the tooltip next moves, and "none"
// otherwise, so a test can tell a held tooltip from a closed one; both draw
// nothing. Every chart draws its tooltip through this component, as a
// Tooltip tag that spreads fitTooltipProps, and chartText.test.jsx checks
// that no other file draws Recharts' own.
function KitTooltip(props) {
  const width = useChartWidth();
  const isActive = useIsTooltipActive();
  const coordinate = useActiveTooltipCoordinate();
  const plotArea = usePlotArea();
  const [lastWidth, setLastWidth] = useState(width);
  // From the moment an open tooltip's chart changes width until the tooltip
  // next moves after showing again: the coordinate it had as the width last
  // changed, whether it has had a new one since, and once the hold ends,
  // shown: true, then the coordinate it shows at. Each hold is its own
  // object, so a release meant for one never ends the next.
  const [hold, setHold] = useState(null);
  const anchor = useRef(null);
  const plotAreaRef = useRef(plotArea);
  useEffect(() => {
    plotAreaRef.current = plotArea;
  }, [plotArea]);
  let next = hold;
  if (next != null && !isActive) {
    next = null;
  } else if (next?.shown === true) {
    next = { ...next, shown: { x: coordinate?.x, y: coordinate?.y } };
  } else if (next?.shown != null) {
    if (coordinate?.x !== next.shown.x || coordinate?.y !== next.shown.y) {
      next = null;
    }
  } else if (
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
  const holding = next != null && next.shown == null;

  useEffect(() => {
    if (hold == null || hold.shown != null) return undefined;
    let frame = null;
    const release = () => {
      if (frame != null) return;
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(() => {
          setHold((current) =>
            current === hold ? { ...current, shown: true } : current,
          );
        });
      });
    };
    const onPointerInput = (event) => {
      if (event.type === "touchmove") {
        if (!event.touches?.length) return;
        const area = plotAreaRef.current;
        if (area != null) {
          const [point] = getRelativeCoordinate(event);
          if (
            !point ||
            point.relativeX < area.x ||
            point.relativeX > area.x + area.width ||
            point.relativeY < area.y ||
            point.relativeY > area.y + area.height
          ) {
            return;
          }
        }
      }
      release();
    };
    const wrapper = anchor.current?.closest(".recharts-wrapper");
    for (const type of POINTER_INPUTS) {
      wrapper?.addEventListener(type, onPointerInput);
    }
    if (hold.moved) release();
    return () => {
      if (frame != null) cancelAnimationFrame(frame);
      for (const type of POINTER_INPUTS) {
        wrapper?.removeEventListener(type, onPointerInput);
      }
    };
  }, [hold]);

  return (
    <>
      <Tooltip
        {...props}
        active={holding ? false : props.active}
        isAnimationActive={
          next != null && !holding ? false : props.isAnimationActive
        }
      />
      <g
        ref={anchor}
        data-tooltip-hold={holding ? "held" : next != null ? "shown" : "none"}
      />
    </>
  );
}

export { KitTooltip as Tooltip };
