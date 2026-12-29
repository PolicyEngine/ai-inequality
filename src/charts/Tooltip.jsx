import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Tooltip,
  getRelativeCoordinate,
  useActiveTooltipCoordinate,
  useChartHeight,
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
// on-plot pointer input on the chart (POINTER_INPUTS), which makes Recharts
// place the tooltip again from the chart's new layout, even at the same
// coordinate, such as a tap on the same point or a width that changed and
// changed back (if that pointer input moves the tooltip to a new coordinate
// on frame 1, the coordinate-change branch restarts the two-frame timer, so
// the tooltip shows on frame 3). Every pointer event is checked against
// usePlotArea() via Recharts' getRelativeCoordinate(): Recharts ignores
// off-plot touchmove instead of closing the tooltip, and off-plot mousemove
// or mouseenter clears only hover state while leaving a keyboard tooltip
// active at its stale coordinate. An off-plot pointer event arriving before
// frame 1 also overwrites Recharts' pending throttled sample, so it cancels
// any frame-1 pointer release; an empty touchmove (touches.length === 0) is
// ignored by Recharts without cancelling its pending frame, so this ignores
// it too. Both this listener and Recharts' request an animation frame before
// frame 1 runs (for mouseenter, React synthesises onMouseEnter from
// mouseover before native mouseenter, and any following on-plot pointer
// event cancels and re-requests frame 1), so by the second frame after
// unchanged-coordinate input Recharts has placed the tooltip. The other is a
// new coordinate inside the plot's horizontal span (usePlotArea()), such as
// one an arrow key gives the keyboard's tooltip; if a release ever lands
// while the tooltip's x still lies outside the plot, the hold stays shut.
// Enter recomputes the coordinate at the current index.
// Recharts draws a chart's children inside its svg, so the empty g below
// lies in the chart's wrapper div, and the hold finds the div from it. Its
// data-tooltip-hold reads "held" while the tooltip is held shut, "shown"
// from the end of the hold until the tooltip next moves, and "none"
// otherwise, so a test can tell a held tooltip from a closed one; both draw
// nothing. Every chart draws its tooltip through this component, as a
// Tooltip tag that spreads fitTooltipProps, and chartText.test.jsx checks
// that no other file draws Recharts' own.
function isInsidePlot(event, area) {
  if (area == null) return true;
  const coord = getRelativeCoordinate(event);
  const point = Array.isArray(coord) ? coord[0] : coord;
  return (
    point != null &&
    point.relativeX >= area.x &&
    point.relativeX <= area.x + area.width &&
    point.relativeY >= area.y &&
    point.relativeY <= area.y + area.height
  );
}

function isXInPlot(coordinate, area) {
  if (area == null || typeof coordinate?.x !== "number") return true;
  return (
    coordinate.x >= area.x - 0.5 && coordinate.x <= area.x + area.width + 0.5
  );
}

function checkWidth(wrapper, width) {
  const container = wrapper.closest(".recharts-responsive-container");
  if (!container) return;
  const measured = Math.round(container.getBoundingClientRect().width);
  wrapper.toggleAttribute("data-resizing", measured !== width);
}

function KitTooltip(props) {
  const width = useChartWidth();
  const height = useChartHeight();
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
  const xInPlot = isXInPlot(coordinate, plotArea);
  let next = hold;
  if (next != null && !isActive) {
    next = null;
  } else if (next?.shown === true) {
    next = xInPlot
      ? { ...next, shown: { x: coordinate?.x, y: coordinate?.y } }
      : { x: coordinate.x, y: coordinate.y, moved: false };
  } else if (next?.shown != null) {
    if (coordinate?.x !== next.shown.x || coordinate?.y !== next.shown.y) {
      next = xInPlot
        ? null
        : { x: coordinate.x, y: coordinate.y, moved: false };
    }
  } else if (next != null) {
    if (
      !next.moved &&
      xInPlot &&
      (coordinate?.x !== next.x || coordinate?.y !== next.y)
    ) {
      next = { ...next, moved: true };
    } else if (next.moved && !xInPlot) {
      next = { x: coordinate.x, y: coordinate.y, moved: false };
    }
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
    const wrapper = anchor.current?.closest(".recharts-wrapper");
    if (!isActive || !wrapper) return;
    let frame = null;
    // True while a pointer-armed release has not yet reached frame 1 (when
    // Recharts runs its throttled rAF callback). A newer off-plot pointer
    // event before frame 1 overwrites Recharts' pending sample, so it cancels
    // this release; a release armed by hold.moved (coordinate already updated)
    // is never cancelled by pointer events.
    let pendingPointerFrame1 = false;
    const cancelPending = () => {
      if (frame != null) {
        cancelAnimationFrame(frame);
        frame = null;
      }
      pendingPointerFrame1 = false;
    };
    const release = (fromPointer) => {
      if (frame != null) {
        if (!fromPointer) pendingPointerFrame1 = false;
        return;
      }
      pendingPointerFrame1 = fromPointer;
      frame = requestAnimationFrame(() => {
        pendingPointerFrame1 = false;
        frame = requestAnimationFrame(() => {
          setHold((current) =>
            current === hold ? { ...current, shown: true } : current,
          );
        });
      });
    };
    const onPointerInput = (event) => {
      if (event.type === "touchmove" && !event.touches?.length) return;
      if (!isInsidePlot(event, plotAreaRef.current)) {
        if (pendingPointerFrame1) cancelPending();
        return;
      }
      if (pendingPointerFrame1) cancelPending();
      release(true);
    };
    const dismissHover = ({ clientX, clientY }) => {
      const { left, right, top, bottom } = wrapper.getBoundingClientRect();
      if (clientX < left || clientX > right || clientY < top || clientY > bottom) {
        // Recharts clears hover on mouse leave and keeps keyboard focus.
        wrapper.dispatchEvent(new MouseEvent("mouseout", { bubbles: true }));
      }
    };
    const onKeyDown = (event) => {
      if (event.key !== "Enter") return;
      // Reset the keyboard toggle before Enter without moving focus.
      wrapper.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
      release(false);
    };
    const inputs = [
      [document, "pointerdown", dismissHover],
      [window, "resize", () => checkWidth(wrapper, width)],
    ];
    if (holding) {
      inputs.push([wrapper, "keydown", onKeyDown]);
      for (const type of POINTER_INPUTS) {
        inputs.push([wrapper, type, onPointerInput]);
      }
      if (hold.moved) release(false);
    }
    for (const [target, type, handle] of inputs) {
      target.addEventListener(type, handle, target === document);
    }
    return () => {
      cancelPending();
      for (const [target, type, handle] of inputs) {
        target.removeEventListener(type, handle, target === document);
      }
    };
  }, [hold, holding, isActive, width]);

  // Percentages in a transform use the box's current height, even on reopen.
  const y = coordinate?.y ?? 0;
  const tipY =
    y <= (height + (plotArea?.y ?? 0)) / 2
      ? `min(${y + 12}px, calc(${height - 6}px - 100%))`
      : `max(6px, calc(${y - 12}px - 100%))`;
  useLayoutEffect(() => {
    const wrapper = anchor.current?.closest(".recharts-wrapper");
    const box = wrapper?.querySelector(".recharts-tooltip-wrapper");
    if (!box || !isActive || holding) return;
    checkWidth(wrapper, width);
    box.style.translate = `6px ${tipY}`;
    // A container can resize without a window event. Match Recharts' rounding.
    box.style.opacity = `calc(1 - abs(sign(round(100cqw, 1px) - ${width}px)))`;
    return () => {
      box.style.translate = "";
      box.style.opacity = "";
    };
  }, [width, tipY, isActive, holding]);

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
        data-tip-open={isActive && !holding ? "" : undefined}
        data-tooltip-hold={holding ? "held" : next != null ? "shown" : "none"}
      />
    </>
  );
}

export { KitTooltip as Tooltip };
