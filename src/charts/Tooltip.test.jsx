import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The chart as the kit's Tooltip reads it from Recharts' store. Each test
// sets it, then redraws.
const chart = vi.hoisted(() => ({}));

// Recharts' own Tooltip, drawn as a g that shows the `active` it was given,
// "false" while the kit's Tooltip holds it shut and "undefined" otherwise,
// and the `isAnimationActive`, "false" from the end of a hold until the
// tooltip next moves and the chart's own otherwise.
vi.mock("recharts", async (importOriginal) => {
  const { createElement } = await import("react");
  return {
    ...(await importOriginal()),
    Tooltip: (props) =>
      createElement("g", {
        "data-testid": "recharts-tooltip",
        "data-active": String(props.active),
        "data-animate": String(props.isAnimationActive),
      }),
    useChartWidth: () => chart.width,
    useIsTooltipActive: () => chart.active,
    usePlotArea: () => chart.plotArea,
    // Recharts returns a new object on every call.
    useActiveTooltipCoordinate: () =>
      chart.coordinate == null ? undefined : { ...chart.coordinate },
  };
});

const { Tooltip } = await import("./Tooltip");

function Chart(props) {
  return (
    <div className="recharts-wrapper" data-testid="wrapper">
      <svg>
        <Tooltip {...props} />
      </svg>
    </div>
  );
}

const plotAreaFor = (width) => ({
  x: 65,
  y: 5,
  width: width - 70,
  height: 260,
});
const ON_PLOT = { clientX: 120, clientY: 150 };
const OFF_PLOT_Y = { clientX: 20, clientY: 150 };
const OFF_PLOT_X = { clientX: 200, clientY: 285 };

// requestAnimationFrame runs nothing until a test calls nextFrame.
let frames = [];
beforeEach(() => {
  Object.assign(chart, {
    width: 812,
    active: true,
    coordinate: { x: 120, y: 120 },
    plotArea: plotAreaFor(812),
  });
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

// What the kit's Tooltip says in its g's data-tooltip-hold, which a test in a
// browser reads: "held", "shown" or "none".
const mark = () =>
  document
    .querySelector("g[data-tooltip-hold]")
    .getAttribute("data-tooltip-hold");
const passed = (name) =>
  screen.getByTestId("recharts-tooltip").getAttribute(`data-${name}`);

// Whether the kit's Tooltip holds Recharts' shut. It says so twice, in the
// `active` it passes Recharts and in its g's mark, and the two must agree.
const held = () => {
  const shut = passed("active") === "false";
  expect(mark() === "held").toBe(shut);
  return shut;
};

// Whether the kit's Tooltip turns Recharts' transition off, as it does from
// the end of a hold until the tooltip next moves. It says so twice, in the
// `isAnimationActive` it passes Recharts and in its g's mark.
const still = () => {
  const off = passed("animate") === "false";
  expect(mark() === "shown").toBe(off);
  return off;
};

// Draws the chart, opens its tooltip, then changes its width.
function turn(rerender, width = 375) {
  chart.width = width;
  chart.plotArea = plotAreaFor(width);
  rerender(<Chart />);
}

describe("the kit's Tooltip", () => {
  it("passes Recharts' tooltip through until the chart changes width, then holds it shut", () => {
    const { rerender } = render(<Chart />);
    expect(held()).toBe(false);
    turn(rerender);
    expect(held()).toBe(true);
  });

  for (const [name, fire] of [
    ["mousemove", (el) => fireEvent.mouseMove(el, ON_PLOT)],
    ["mouseenter", (el) => fireEvent.mouseEnter(el, ON_PLOT)],
    ["touchmove", (el) => fireEvent.touchMove(el, { touches: [ON_PLOT] })],
  ]) {
    it(`lets it show two frames after an on-plot ${name}, at the same in-plot coordinate`, () => {
      const { rerender } = render(<Chart />);
      turn(rerender);
      fire(screen.getByTestId("wrapper"));
      expect(held()).toBe(true);
      nextFrame();
      expect(held()).toBe(true);
      nextFrame();
      expect(held()).toBe(false);
      expect(still()).toBe(true);
    });
  }

  for (const [name, fireOff] of [
    ["mousemove", (el, point) => fireEvent.mouseMove(el, point)],
    ["mouseenter", (el, point) => fireEvent.mouseEnter(el, point)],
    ["touchmove", (el, point) => fireEvent.touchMove(el, { touches: [point] })],
  ]) {
    it(`keeps it shut on an off-plot ${name}`, () => {
      const { rerender } = render(<Chart />);
      turn(rerender);
      const wrapper = screen.getByTestId("wrapper");
      fireOff(wrapper, OFF_PLOT_Y);
      fireOff(wrapper, OFF_PLOT_X);
      expect(frames).toEqual([]);
      expect(held()).toBe(true);
    });
  }

  it("keeps it shut on a touchmove with no touches", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    const wrapper = screen.getByTestId("wrapper");
    fireEvent.touchMove(wrapper, { touches: [] });
    expect(frames).toEqual([]);
    expect(held()).toBe(true);
    fireEvent.touchMove(wrapper, { touches: [ON_PLOT] });
    nextFrame();
    expect(held()).toBe(true);
    nextFrame();
    expect(held()).toBe(false);
    expect(still()).toBe(true);
  });

  it("cancels a pending touchmove release when an off-plot touchmove arrives before frame 1", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    const wrapper = screen.getByTestId("wrapper");
    fireEvent.touchMove(wrapper, { touches: [ON_PLOT] });
    expect(frames.length).toBe(1);
    fireEvent.touchMove(wrapper, { touches: [OFF_PLOT_Y] });
    expect(frames).toEqual([]);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
  });

  it("cancels a pending mousemove release when an off-plot mousemove arrives before frame 1", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    const wrapper = screen.getByTestId("wrapper");
    fireEvent.mouseMove(wrapper, ON_PLOT);
    expect(frames.length).toBe(1);
    fireEvent.mouseMove(wrapper, OFF_PLOT_Y);
    expect(frames).toEqual([]);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
  });

  it("keeps a pending touchmove release when an empty touchmove arrives before frame 1", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    const wrapper = screen.getByTestId("wrapper");
    fireEvent.touchMove(wrapper, { touches: [ON_PLOT] });
    fireEvent.touchMove(wrapper, { touches: [] });
    expect(frames.length).toBe(1);
    nextFrame();
    expect(held()).toBe(true);
    nextFrame();
    expect(held()).toBe(false);
    expect(still()).toBe(true);
  });

  it("keeps a coordinate-change release even if an off-plot pointer event arrives before frame 1", () => {
    chart.coordinate = { x: 700, y: 120 };
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.coordinate = { x: 300, y: 120 };
    rerender(<Chart />);
    const wrapper = screen.getByTestId("wrapper");
    fireEvent.mouseMove(wrapper, OFF_PLOT_Y);
    fireEvent.touchMove(wrapper, { touches: [OFF_PLOT_Y] });
    expect(frames.length).toBe(1);
    nextFrame();
    expect(held()).toBe(true);
    nextFrame();
    expect(held()).toBe(false);
    expect(still()).toBe(true);
  });

  it("lets it show on on-plot pointer input after a width that changed and changed back", () => {
    chart.coordinate = { x: 700, y: 120 };
    const { rerender } = render(<Chart />);
    turn(rerender, 375);
    turn(rerender, 812);
    expect(held()).toBe(true);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    nextFrame();
    nextFrame();
    expect(held()).toBe(false);
  });

  it("keeps it shut through a key that gives it no new coordinate", () => {
    chart.coordinate = { x: 700, y: 120 };
    const { rerender } = render(<Chart />);
    turn(rerender);
    fireEvent.keyDown(screen.getByTestId("wrapper"), { key: "ArrowRight" });
    for (let frame = 0; frame < 4; frame += 1) nextFrame();
    expect(held()).toBe(true);
  });

  it("lets it show two frames after it gets a new in-plot coordinate, and not before", () => {
    chart.coordinate = { x: 700, y: 120 };
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.coordinate = { x: 300, y: 120 };
    rerender(<Chart />);
    expect(held()).toBe(true);
    nextFrame();
    expect(held()).toBe(true);
    nextFrame();
    expect(held()).toBe(false);
  });

  it("keeps the release it scheduled when the coordinate changes back to an in-plot place", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.coordinate = { x: 300, y: 120 };
    rerender(<Chart />);
    chart.coordinate = { x: 120, y: 120 };
    rerender(<Chart />);
    nextFrame();
    nextFrame();
    expect(held()).toBe(false);
  });

  it("cancels a scheduled release and stays held when the coordinate falls back outside the plot", () => {
    chart.coordinate = { x: 700, y: 120 };
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.coordinate = { x: 300, y: 120 };
    rerender(<Chart />);
    chart.coordinate = { x: 700, y: 120 };
    rerender(<Chart />);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
  });

  it("keeps a stale off-plot coordinate held even if an on-plot pointer release fires without moving it", () => {
    chart.coordinate = { x: 700, y: 120 };
    const { rerender } = render(<Chart />);
    turn(rerender);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
  });

  it("keeps a new hold when the width changes again before a release lands", () => {
    const { rerender } = render(<Chart />);
    turn(rerender, 375);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    nextFrame();
    turn(rerender, 600);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    nextFrame();
    nextFrame();
    expect(held()).toBe(false);
  });

  it("ends the hold when the tooltip closes", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.active = false;
    rerender(<Chart />);
    expect(held()).toBe(false);
    chart.active = true;
    rerender(<Chart />);
    expect(held()).toBe(false);
  });

  it("holds nothing when the tooltip is closed as the width changes", () => {
    chart.active = false;
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.active = true;
    rerender(<Chart />);
    expect(held()).toBe(false);
  });

  it("shows it again with Recharts' transition off, until it next moves", () => {
    const { rerender } = render(<Chart />);
    expect(still()).toBe(false);
    turn(rerender);
    expect(still()).toBe(false);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    nextFrame();
    nextFrame();
    expect(held()).toBe(false);
    expect(still()).toBe(true);
    rerender(<Chart />);
    expect(still()).toBe(true);
    chart.coordinate = { x: 300, y: 120 };
    rerender(<Chart />);
    expect(still()).toBe(false);
    expect(mark()).toBe("none");
  });

  it("turns the transition back on as the tooltip closes", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    nextFrame();
    nextFrame();
    expect(still()).toBe(true);
    chart.active = false;
    rerender(<Chart />);
    expect(still()).toBe(false);
    chart.active = true;
    rerender(<Chart />);
    expect(still()).toBe(false);
    expect(mark()).toBe("none");
  });

  it("holds it shut again if the width changes before it moves", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    nextFrame();
    nextFrame();
    expect(still()).toBe(true);
    turn(rerender, 600);
    expect(held()).toBe(true);
    expect(still()).toBe(false);
  });

  // Guards the `hold.shown != null` check in the release effect: without it,
  // a coordinate-change release (`hold.moved === true`) would keep scheduling
  // new frames every two frames while the tooltip stays shown.
  it("schedules no further frames once the tooltip shows again", () => {
    chart.coordinate = { x: 700, y: 120 };
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.coordinate = { x: 300, y: 120 };
    rerender(<Chart />);
    nextFrame();
    nextFrame();
    expect(held()).toBe(false);
    expect(still()).toBe(true);
    expect(frames).toEqual([]);
    fireEvent.mouseMove(screen.getByTestId("wrapper"), ON_PLOT);
    expect(frames).toEqual([]);
  });

  it("passes the chart's own active and isAnimationActive while it holds nothing", () => {
    render(<Chart active isAnimationActive={false} />);
    expect(passed("active")).toBe("true");
    expect(passed("animate")).toBe("false");
    expect(mark()).toBe("none");
  });

  it("stops listening once its chart is gone", () => {
    const { rerender, unmount } = render(<Chart />);
    turn(rerender);
    const wrapper = screen.getByTestId("wrapper");
    unmount();
    fireEvent.mouseMove(wrapper, ON_PLOT);
    expect(frames).toEqual([]);
  });
});
