import { test, expect } from "@playwright/test";
import { appUrl } from "./basePath";
import { UK_PATH, serveUkStudyPath } from "./ukStudyRoute";

// The home hero's stat cards show a number, a caption and a source. Every
// stylesheet loads on every page, so a rule another component writes for a
// class the cards share reaches them too. From May to November 2026 one did:
// Overview.css's .stat-label and .stat-value came after Hero.css, so the
// captions drew white on the white cards and the numbers shrank. This checks
// what a reader sees, at a desktop and a phone width, in both countries:
// - three cards, each with a number, a caption and a source;
// - each card's text meets WCAG AA (4.5:1) against the card;
// - each number stays display-sized: at least 24px, the hero's smallest size.
const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "phone", width: 375, height: 812 },
];
const COUNTRIES = [
  { name: "US", url: appUrl("/"), uk: false },
  { name: "UK", url: UK_PATH, uk: true },
];
const MIN_CONTRAST = 4.5;
const MIN_VALUE_PX = 24;

// Contrast of each card's text against the card, measured in the page. The
// card must have a solid background colour for this to mean anything, so the
// test reports a background image instead of measuring past it.
function measureCards() {
  const parse = (colour) => {
    const [r, g, b, a = 1] = colour.match(/[\d.]+/g).map(Number);
    return { r, g, b, a };
  };
  const over = (top, bottom) => ({
    r: top.r * top.a + bottom.r * (1 - top.a),
    g: top.g * top.a + bottom.g * (1 - top.a),
    b: top.b * top.a + bottom.b * (1 - top.a),
    a: 1,
  });
  const luminance = ({ r, g, b }) => {
    const channel = (c) => {
      const s = c / 255;
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
  };
  const contrast = (a, b) => {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };
  // The colour behind an element: its own background, laid over its
  // ancestors' down to white.
  const background = (element) => {
    const layers = [];
    for (let e = element; e; e = e.parentElement) {
      layers.push(parse(getComputedStyle(e).backgroundColor));
    }
    return layers
      .reverse()
      .reduce((under, layer) => over(layer, under), parse("rgb(255,255,255)"));
  };
  return [...document.querySelectorAll(".hero-stats .stat-box")].map((card) => {
    const style = getComputedStyle(card);
    const cardColour = background(card);
    const part = (selector) => {
      const element = card.querySelector(selector);
      if (!element) return null;
      const s = getComputedStyle(element);
      return {
        text: element.textContent.trim(),
        contrast: contrast(over(parse(s.color), cardColour), cardColour),
        opacity: Number(s.opacity),
        fontSize: parseFloat(s.fontSize),
      };
    };
    return {
      backgroundImage: style.backgroundImage,
      value: part(".stat-value"),
      label: part(".stat-label"),
      source: part(".stat-source"),
    };
  });
}

for (const viewport of VIEWPORTS) {
  test.describe(`hero stat cards, ${viewport.name}`, () => {
    test.use({
      viewport: { width: viewport.width, height: viewport.height },
    });

    for (const country of COUNTRIES) {
      test(`${country.name}: every caption and number reads on its card`, async ({
        page,
      }) => {
        if (country.uk) await serveUkStudyPath(page);
        await page.goto(country.url);
        const stats = page.locator(".hero-stats");
        await expect(stats).toBeVisible();
        // The row fades in; measure it once the animation has finished.
        await expect
          .poll(() => stats.evaluate((e) => getComputedStyle(e).opacity))
          .toBe("1");

        const cards = await page.evaluate(measureCards);
        expect(cards, "three stat cards").toHaveLength(3);
        for (const [i, card] of cards.entries()) {
          const where = `${country.name} card ${i + 1}`;
          expect(card.backgroundImage, `${where}: solid background`).toBe(
            "none",
          );
          for (const name of ["value", "label", "source"]) {
            const part = card[name];
            expect(part, `${where}: ${name}`).not.toBeNull();
            expect(part.text, `${where}: ${name} text`).not.toBe("");
            expect(part.opacity, `${where}: ${name} opacity`).toBe(1);
            expect(
              part.contrast,
              `${where}: ${name} "${part.text}" contrast`,
            ).toBeGreaterThanOrEqual(MIN_CONTRAST);
          }
          expect(
            card.value.fontSize,
            `${where}: number "${card.value.text}" size`,
          ).toBeGreaterThanOrEqual(MIN_VALUE_PX);
        }
      });
    }
  });
}
