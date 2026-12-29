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
        if (!direct) {
          await page.getByRole("link", { name: "Results changelog" }).click();
        }

        const section = page.locator("#results-changelog");
        await expect(section.locator("h2")).toBeInViewport({ ratio: 1 });
        const bottom = await page
          .getByRole("button", { name: "Toggle navigation", includeHidden: true })
          .evaluate((button) => {
            let header = button;
            while (getComputedStyle(header).position !== "sticky") {
              header = header.parentElement;
            }
            return header.getBoundingClientRect().bottom;
          });
        await expect
          .poll(() => section.evaluate((el) => el.getBoundingClientRect().top))
          .toBeCloseTo(bottom, 0);
      });
    }
  }
}
