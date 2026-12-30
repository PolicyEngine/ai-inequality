import { test, expect } from "@playwright/test";
import { appUrl } from "./basePath";

for (const width of [375, 1280]) {
  for (const path of ["/income-shift", "/policy-analysis"]) {
    for (const direct of [true, false]) {
      test(`${path} changelog by ${direct ? "URL" : "click"} at ${width}px`, async ({
        page,
      }) => {
        await page.setViewportSize({ width, height: 812 });
        await page.goto(appUrl(path) + (direct ? "#results-changelog" : ""));
        const section = page.locator("#results-changelog");
        const heading = section.locator("h2");
        if (direct) {
          // The initial jump can happen during the 20px sectionFadeIn slide.
          await section.evaluate(async (el) => {
            await document.fonts.ready;
            await Promise.all(
              el.getAnimations().map((animation) => animation.finished),
            );
          });
        } else {
          await page.getByRole("link", { name: "Results changelog" }).click();
        }

        await expect(heading).toBeInViewport({ ratio: 1 });
        const bottom = await page
          .getByRole("button", { name: "Toggle navigation", includeHidden: true })
          .evaluate((button) => {
            let header = button;
            while (getComputedStyle(header).position !== "sticky") {
              header = header.parentElement;
            }
            return header.getBoundingClientRect().bottom;
          });
        if (direct) {
          await expect
            .poll(() => heading.evaluate((el) => el.getBoundingClientRect().top))
            .toBeGreaterThan(bottom);
          return;
        }
        await expect
          .poll(() => section.evaluate((el) => el.getBoundingClientRect().top))
          .toBeCloseTo(bottom, 0);
      });
    }
  }
}
