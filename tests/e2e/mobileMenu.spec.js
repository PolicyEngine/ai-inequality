import { test, expect } from "@playwright/test";
import { appUrl } from "./basePath";

// On a 375px phone the shared header's menu opens above the sticky header, so
// its Close button, which takes focus when the menu opens, is visible.
// @policyengine/ui-kit 0.12 drew the menu under the header and hid the button.
const WIDTH = 375;
const HEIGHT = 812;

test.use({
  viewport: { width: WIDTH, height: HEIGHT },
  contextOptions: { screen: { width: WIDTH, height: HEIGHT } },
  isMobile: true,
  hasTouch: true,
  deviceScaleFactor: 2,
});

// Whether `locator`'s element is painted on top at its centre. The open menu
// turns pointer events off on <body>, and elementFromPoint skips elements that
// ignore them, so a plain probe would look through the header. The probe
// turns pointer events back on, so it reports what a sighted user sees.
function paintedOnTop(locator) {
  return locator.evaluate((el) => {
    const r = el.getBoundingClientRect();
    const probe = document.createElement("style");
    probe.textContent = "* { pointer-events: auto !important; }";
    document.head.append(probe);
    try {
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return hit !== null && el.contains(hit);
    } finally {
      probe.remove();
    }
  });
}

for (const path of ["/", "/policy-analysis"]) {
  test(`the menu's Close button shows above the header on ${path}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(appUrl(path));
    await page.getByRole("button", { name: "Toggle navigation" }).click();
    const menu = page.getByRole("dialog");
    await expect(menu).toBeVisible();
    await page.waitForFunction(() =>
      document.getAnimations().every((a) => a.playState !== "running"),
    );

    // Whatever takes focus on opening is visible.
    const focused = page.locator(":focus");
    await expect(focused).toHaveCount(1);
    expect(await menu.evaluate((m) => m.contains(document.activeElement))).toBe(true);
    expect(await paintedOnTop(focused)).toBe(true);

    // The Close button sits in the header's band, above the header, and
    // takes keyboard focus.
    const close = menu.getByRole("button", { name: "Close" });
    const header = await page
      .getByRole("button", { name: "Toggle navigation", includeHidden: true })
      .evaluate((button) => {
        let el = button;
        while (el && getComputedStyle(el).position !== "sticky") el = el.parentElement;
        return el.getBoundingClientRect().bottom;
      });
    expect((await close.boundingBox()).y).toBeLessThan(header);
    expect(await paintedOnTop(close)).toBe(true);
    await close.focus();
    await expect(close).toBeFocused();
  });
}
