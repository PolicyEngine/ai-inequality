import { act, fireEvent, render } from "@testing-library/react";
import { Line, LineChart, XAxis, YAxis } from "recharts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Tooltip } from "./Tooltip";

// The kit's Tooltip in a real Recharts chart, where Tooltip.test.jsx mocks
// Recharts. A width the test passes the chart stands in for a phone's turn.
// jsdom lays nothing out, so Recharts reads a pointer's place on the chart
// from its clientX and clientY alone, and the tooltip's box never leaves the
// chart's top left; these tests read whether the tooltip shows and whether
// Recharts would slide it, from the box's inline style.
const DATA = [0, 1, 2, 3, 4].map((x) => ({ x, y: x * x }));

function Chart({ width }) {
  return (
    <LineChart width={width} height={300} data={DATA}>
      <XAxis dataKey="x" />
      <YAxis />
      <Line dataKey="y" isAnimationActive={false} />
      <Tooltip />
    </LineChart>
  );
}

// The plot runs from x = 65 (Recharts' 5px margin and a 60px y-axis) to the
// chart's width less 5, and the first point lies at its left edge whatever
// the width, as the Gini sweep's Baseline point does.
const FIRST_POINT = [66, 150];

// requestAnimationFrame runs nothing until a test calls nextFrame. Recharts
// reads the pointer on the frame after a mousemove.
let frames = [];
beforeEach(() => {
  frames = [];
  let id = 0;
  vi.stubGlobal("requestAnimationFrame", (callback) => {
    id += 1;
    frames.push([id, callback]);
    return id;
  });
  vi.stubGlobal("cancelAnimationFrame", (cancelled) => {
    frames = frames.filter(([id]) => id !== cancelled);
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
});

function nextFrame() {
  act(() => {
    const due = frames;
    frames = [];
    for (const [, callback] of due) callback();
  });
}
const frame = (n) => {
  for (let i = 0; i < n; i += 1) nextFrame();
};

const tooltipBox = (container) =>
  container.querySelector(".recharts-tooltip-wrapper");
const shows = (container) =>
  tooltipBox(container).style.visibility === "visible";
const slides = (container) =>
  /^transform /.test(tooltipBox(container).style.transition);
const hold = (container) =>
  container
    .querySelector("g[data-tooltip-hold]")
    .getAttribute("data-tooltip-hold");
const move = (container, [x, y]) =>
  fireEvent.mouseMove(container.querySelector(".recharts-wrapper"), {
    clientX: x,
    clientY: y,
  });
const touch = (container, [x, y]) =>
  fireEvent.touchMove(container.querySelector(".recharts-wrapper"), {
    touches: [{ clientX: x, clientY: y }],
  });

describe("the kit's Tooltip in a Recharts chart", () => {
  it("shows Recharts' tooltip as before while the width holds", () => {
    const { container } = render(<Chart width={812} />);
    move(container, [600, 150]);
    frame(1);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(true);
    expect(hold(container)).toBe("none");
  });

  // Round 4's first P1: the tooltip stayed hidden after a turn and a tap on
  // the same point, which gave Recharts the coordinate it already held.
  it("shows a tooltip held across a turn once the pointer moves at the same coordinate", () => {
    const { container, rerender } = render(<Chart width={812} />);
    move(container, FIRST_POINT);
    frame(1);
    expect(shows(container)).toBe(true);
    rerender(<Chart width={375} />);
    expect(shows(container)).toBe(false);
    expect(hold(container)).toBe("held");
    frame(4);
    expect(shows(container)).toBe(false);
    move(container, FIRST_POINT);
    frame(1);
    expect(shows(container)).toBe(false);
    frame(1);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(false);
    expect(hold(container)).toBe("shown");
    frame(1);
    expect(frames).toEqual([]);
    move(container, [FIRST_POINT[0], FIRST_POINT[1] - 20]);
    frame(1);
    expect(slides(container)).toBe(true);
    expect(hold(container)).toBe("none");
  });

  it("shows a tooltip held across a turn there and back once the pointer moves where it was", () => {
    const { container, rerender } = render(<Chart width={812} />);
    move(container, [600, 150]);
    frame(1);
    rerender(<Chart width={375} />);
    rerender(<Chart width={812} />);
    frame(4);
    expect(shows(container)).toBe(false);
    move(container, [600, 150]);
    frame(2);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(false);
    expect(hold(container)).toBe("shown");
    frame(1);
    expect(frames).toEqual([]);
  });

  // Round 4's motion P2. While the tooltip is held, Recharts empties it and
  // measures its box from the label alone; on showing it again, Recharts
  // measures the full box and places it again, and a transition would slide
  // the box there from where the label's box stood.
  it("shows a held tooltip again without a slide, and slides it as before once it moves", () => {
    const { container, rerender } = render(<Chart width={812} />);
    move(container, [600, 150]);
    frame(1);
    rerender(<Chart width={375} />);
    move(container, [300, 150]);
    // Recharts gives the tooltip its new coordinate on the next frame, and
    // the kit's Tooltip shows it two frames after that.
    frame(2);
    expect(shows(container)).toBe(false);
    frame(1);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(false);
    expect(hold(container)).toBe("shown");
    frame(1);
    expect(frames).toEqual([]);
    move(container, [300, 120]);
    frame(1);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(true);
    expect(hold(container)).toBe("none");
  });

  // Recharts ignores a touchmove outside the plot instead of closing the
  // tooltip, so an off-plot touch (on the y-axis or x-axis band) must keep
  // the tooltip held rather than revealing it at its stale wide-layout place.
  it("keeps a held tooltip shut on an off-plot touchmove, and shows it without a slide on an on-plot touchmove", () => {
    const { container, rerender } = render(<Chart width={812} />);
    move(container, [600, 150]);
    frame(1);
    rerender(<Chart width={375} />);
    expect(hold(container)).toBe("held");
    touch(container, [20, 150]);
    touch(container, [200, 285]);
    frame(4);
    expect(shows(container)).toBe(false);
    expect(hold(container)).toBe("held");
    touch(container, [300, 150]);
    frame(2);
    expect(shows(container)).toBe(false);
    frame(1);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(false);
    expect(hold(container)).toBe("shown");
    frame(1);
    expect(frames).toEqual([]);
  });

  it("shows a held keyboard tooltip again without a slide on an arrow key, and slides it on the next key", () => {
    const { container, rerender } = render(<Chart width={812} />);
    const wrapper = container.querySelector(".recharts-wrapper");
    fireEvent.focus(wrapper);
    for (let i = 0; i < DATA.length; i += 1) {
      fireEvent.keyDown(wrapper, { key: "ArrowRight" });
    }
    expect(shows(container)).toBe(true);
    rerender(<Chart width={375} />);
    expect(shows(container)).toBe(false);
    expect(hold(container)).toBe("held");
    // At the last point, ArrowRight gives no new coordinate, so it stays held.
    fireEvent.keyDown(wrapper, { key: "ArrowRight" });
    frame(4);
    expect(shows(container)).toBe(false);
    expect(hold(container)).toBe("held");
    fireEvent.keyDown(wrapper, { key: "ArrowLeft" });
    frame(1);
    expect(shows(container)).toBe(false);
    frame(1);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(false);
    expect(hold(container)).toBe("shown");
    frame(1);
    expect(frames).toEqual([]);
    fireEvent.keyDown(wrapper, { key: "ArrowLeft" });
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(true);
    expect(hold(container)).toBe("none");
  });

  it("holds nothing, and slides as before, when the tooltip closes across a turn", () => {
    const { container, rerender } = render(<Chart width={812} />);
    move(container, [600, 150]);
    frame(1);
    fireEvent.mouseLeave(container.querySelector(".recharts-wrapper"));
    frame(1);
    expect(shows(container)).toBe(false);
    rerender(<Chart width={375} />);
    expect(hold(container)).toBe("none");
    move(container, [300, 150]);
    frame(1);
    expect(shows(container)).toBe(true);
    expect(slides(container)).toBe(true);
  });
});
