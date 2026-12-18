import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import {
  SERIES,
  TOOLTIP_CONTENT_STYLE,
  TOOLTIP_ITEM_STYLE,
  TOOLTIP_LABEL_STYLE,
  fitTooltipProps,
  tokensUsed,
} from "./kitTheme";

// The CSS next build exported, or null before a build. CI builds before it
// tests; locally, rebuild (bun run build) to check current code.
const CSS_DIR = join(process.cwd(), "out", "_next", "static", "chunks");
const BUILT_CSS = existsSync(CSS_DIR)
  ? readdirSync(CSS_DIR)
      .filter((name) => name.endsWith(".css"))
      .map((name) => readFileSync(join(CSS_DIR, name), "utf8"))
      .join("\n")
  : null;

test("charts take six distinct series colours, all kit tokens", () => {
  expect(new Set(SERIES).size).toBe(6);
  for (const colour of SERIES) {
    expect(colour).toMatch(/^var\(--[\w-]+\)$/);
  }
});

test("the theme names its tokens, including the kit's own styles", () => {
  const tokens = tokensUsed();
  expect(tokens).toContain("--chart-1");
  expect(tokens).toContain("--color-gray-600");
  expect(tokens).toContain("--foreground");
  expect(tokens).toContain("--border");
});

// The plot starts after the chart's left margin and its y-axis. Recharts
// never puts the box left of the plot, so the cap takes both off the chart's
// width and leaves the right margin to the box.
describe("fitTooltipProps", () => {
  it("caps the tooltip at the room right of the plot's left edge", () => {
    const cap = (...args) => fitTooltipProps(...args).wrapperStyle;
    expect(cap({ left: 20, right: 30, top: 10 })).toEqual({
      maxWidth: "calc(100% - 80px)",
    });
    expect(cap({ left: 12, right: 12, top: 10 }).maxWidth).toBe(
      "calc(100% - 72px)",
    );
    expect(cap({ left: 10, right: 30, top: 10, bottom: 30 }, 40).maxWidth).toBe(
      "calc(100% - 50px)",
    );
    expect(cap({ left: 28, right: 30, top: 20, bottom: 30 }, 92).maxWidth).toBe(
      "calc(100% - 120px)",
    );
    // LinePanel's margin and y-axis.
    expect(cap({ top: 8, right: 16, bottom: 4, left: 0 }, 68).maxWidth).toBe(
      "calc(100% - 68px)",
    );
  });

  it("reads the margin and axis width as Recharts does", () => {
    const cap = (...args) => fitTooltipProps(...args).wrapperStyle.maxWidth;
    // A side the margin leaves out counts as 0, not as the default 5px.
    expect(cap({ top: 10 })).toBe("calc(100% - 60px)");
    expect(cap({ right: 30 }, 40)).toBe("calc(100% - 40px)");
    // No margin keeps Recharts' 5px a side; no width keeps its 60px axis.
    expect(cap()).toBe("calc(100% - 65px)");
    expect(cap(undefined, 0)).toBe("calc(100% - 5px)");
  });

  it("keeps the kit's styles and lets the text wrap", () => {
    const props = fitTooltipProps({ left: 20, right: 30 });
    expect(Object.keys(props).sort()).toEqual([
      "contentStyle",
      "itemStyle",
      "labelStyle",
      "wrapperStyle",
    ]);
    // Rows wrap at spaces, and a word wider than the box breaks inside it.
    expect(props.contentStyle).toEqual({
      ...TOOLTIP_CONTENT_STYLE,
      whiteSpace: "normal",
      overflowWrap: "anywhere",
    });
    expect(props.labelStyle).toBe(TOOLTIP_LABEL_STYLE);
    expect(props.itemStyle).toBe(TOOLTIP_ITEM_STYLE);
    // The kit's own style object stays as the kit wrote it.
    expect(TOOLTIP_CONTENT_STYLE).not.toHaveProperty("whiteSpace");
    expect(TOOLTIP_CONTENT_STYLE).not.toHaveProperty("overflowWrap");
  });
});

it.skipIf(!BUILT_CSS && !process.env.CI)(
  "the export's CSS defines every token the charts use",
  () => {
    expect(BUILT_CSS, "build the export (bun run build) first").not.toBeNull();
    const missing = tokensUsed().filter(
      (token) => !new RegExp(`${token}\\s*:`).test(BUILT_CSS),
    );
    expect(missing).toEqual([]);
  },
);
