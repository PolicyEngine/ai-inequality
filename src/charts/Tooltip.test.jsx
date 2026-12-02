import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The chart as the kit's Tooltip reads it from Recharts' store. Each test
// sets it, then redraws.
const chart = vi.hoisted(() => ({}));

// Recharts' own Tooltip, drawn as a g that shows the `active` it was given:
// "false" while the kit's Tooltip holds it shut, "undefined" otherwise.
vi.mock("recharts", async (importOriginal) => {
  const { createElement } = await import("react");
  return {
    ...(await importOriginal()),
    Tooltip: (props) =>
      createElement("g", {
        "data-testid": "recharts-tooltip",
        "data-active": String(props.active),
      }),
    useChartWidth: () => chart.width,
    useIsTooltipActive: () => chart.active,
    // Recharts returns a new object on every call.
    useActiveTooltipCoordinate: () =>
      chart.coordinate == null ? undefined : { ...chart.coordinate },
  };
});

const { Tooltip } = await import("./Tooltip");

function Chart() {
  return (
    <div className="recharts-wrapper" data-testid="wrapper">
      <svg>
        <Tooltip />
      </svg>
    </div>
  );
}

// requestAnimationFrame runs nothing until a test calls nextFrame.
let frames = [];
beforeEach(() => {
  Object.assign(chart, {
    width: 812,
    active: true,
    coordinate: { x: 700, y: 120 },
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

// Whether the kit's Tooltip holds Recharts' shut. It says so twice: in the
// `active` it passes Recharts and in its g's data-tooltip-hold, which a test
// in a browser reads. The two must agree.
const held = () => {
  const passed =
    screen.getByTestId("recharts-tooltip").getAttribute("data-active") ===
    "false";
  const mark = document
    .querySelector("g[data-tooltip-hold]")
    .getAttribute("data-tooltip-hold");
  expect(mark).toBe(passed ? "held" : "none");
  return passed;
};

// Draws the chart, opens its tooltip, then changes its width.
function turn(rerender, width = 375) {
  chart.width = width;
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
    ["mousemove", (el) => fireEvent.mouseMove(el)],
    ["mouseenter", (el) => fireEvent.mouseEnter(el)],
    ["touchmove", (el) => fireEvent.touchMove(el)],
  ]) {
    it(`lets it show two frames after a ${name} on the chart, at the same coordinate`, () => {
      const { rerender } = render(<Chart />);
      turn(rerender);
      fire(screen.getByTestId("wrapper"));
      expect(held()).toBe(true);
      nextFrame();
      expect(held()).toBe(true);
      nextFrame();
      expect(held()).toBe(false);
    });
  }

  it("lets it show on pointer input after a width that changed and changed back", () => {
    const { rerender } = render(<Chart />);
    turn(rerender, 375);
    turn(rerender, 812);
    expect(held()).toBe(true);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
    fireEvent.mouseMove(screen.getByTestId("wrapper"));
    nextFrame();
    nextFrame();
    expect(held()).toBe(false);
  });

  it("keeps it shut through a key that gives it no new coordinate", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    fireEvent.keyDown(screen.getByTestId("wrapper"), { key: "ArrowRight" });
    for (let frame = 0; frame < 4; frame += 1) nextFrame();
    expect(held()).toBe(true);
  });

  it("lets it show two frames after it gets a new coordinate, and not before", () => {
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

  it("keeps the release it scheduled when the coordinate changes back", () => {
    const { rerender } = render(<Chart />);
    turn(rerender);
    chart.coordinate = { x: 300, y: 120 };
    rerender(<Chart />);
    chart.coordinate = { x: 700, y: 120 };
    rerender(<Chart />);
    nextFrame();
    nextFrame();
    expect(held()).toBe(false);
  });

  it("keeps a new hold when the width changes again before a release lands", () => {
    const { rerender } = render(<Chart />);
    turn(rerender, 375);
    fireEvent.mouseMove(screen.getByTestId("wrapper"));
    nextFrame();
    turn(rerender, 600);
    nextFrame();
    nextFrame();
    expect(held()).toBe(true);
    fireEvent.mouseMove(screen.getByTestId("wrapper"));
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

  it("stops listening once its chart is gone", () => {
    const { rerender, unmount } = render(<Chart />);
    turn(rerender);
    const wrapper = screen.getByTestId("wrapper");
    unmount();
    fireEvent.mouseMove(wrapper);
    expect(frames).toEqual([]);
  });
});
