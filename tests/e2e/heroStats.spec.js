import { test, expect } from "@playwright/test";
import { appUrl } from "./basePath";
import { UK_PATH, serveUkStudyPath } from "./ukStudyRoute";

// The home hero's stat cards show a number, a caption and a source. Every
// stylesheet loads on every page, so a rule another component writes for a
// class the cards share reaches them too. From May to November 2026 one did:
// Overview.css's .stat-label and .stat-value came after Hero.css, so the
// captions drew white on the white cards and the numbers shrank. This checks
// what a reader sees, at a desktop and a phone width, in both countries:
// - three cards, each with a number, a caption and a source, all rendered:
//   not hidden, faded, filtered, clipped or masked, inside the card, and on
//   top at their centre, so nothing covers them;
// - each card's text meets WCAG AA (4.5:1) against the card;
// - each number stays display-sized: at least 24px, the hero's smallest size;
// - the cards are that country's: its first figure leads.
const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "phone", width: 375, height: 812 },
];
const COUNTRIES = [
  { name: "US", url: appUrl("/"), uk: false, first: "11.7%" },
  { name: "UK", url: UK_PATH, uk: true, first: "59%" },
];
const MIN_CONTRAST = 4.5;
const MIN_VALUE_PX = 24;

// Each card's text, measured in the page. Colours are read by painting them
// onto a canvas, so any CSS colour syntax parses. Contrast is taken against
// the card, so the card must be opaque with no background image; the test
// reports anything else instead of measuring past it.
function measureCards() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const rgba = (colour) => {
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = colour;
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
    return { r, g, b, a: a / 255 };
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
  const shown = (element) =>
    element.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  // The opacity a reader sees: the element's own and every ancestor's.
  const opacity = (element) => {
    let product = 1;
    for (let e = element; e; e = e.parentElement) {
      product *= Number(getComputedStyle(e).opacity);
    }
    return product;
  };
  // Nothing on the element or above it that repaints or cuts away part of
  // it while leaving its box in place: no filter (opacity(), blur() ...), no
  // clip-path, no mask, and no legacy clip (which only takes effect on an
  // absolutely positioned element).
  const unaltered = (element) => {
    for (let e = element; e; e = e.parentElement) {
      const s = getComputedStyle(e);
      const clipped =
        s.clip !== "auto" &&
        (s.position === "absolute" || s.position === "fixed");
      if (
        s.filter !== "none" ||
        s.clipPath !== "none" ||
        s.maskImage !== "none" ||
        clipped
      ) {
        return false;
      }
    }
    return true;
  };
  // The element is what a reader would see at its centre: nothing covers it
  // and no ancestor clips it there.
  const onTop = (element, r) => {
    const hit = document.elementFromPoint(
      r.left + r.width / 2,
      r.top + r.height / 2,
    );
    return hit !== null && (hit === element || element.contains(hit));
  };
  return [...document.querySelectorAll(".hero-stats .stat-box")].map((card) => {
    // Bring the card into view so the hit test can see it, on a phone too.
    card.scrollIntoView({ block: "center", behavior: "instant" });
    const style = getComputedStyle(card);
    const cardColour = rgba(style.backgroundColor);
    const box = card.getBoundingClientRect();
    const part = (selector) => {
      const element = card.querySelector(selector);
      if (!element) return null;
      const s = getComputedStyle(element);
      const r = element.getBoundingClientRect();
      return {
        text: element.textContent.trim(),
        shown: shown(element),
        opacity: opacity(element),
        unaltered: unaltered(element),
        onTop: onTop(element, r),
        // A non-empty box inside the card (1px of rounding allowed).
        inCard:
          r.width > 0 &&
          r.height > 0 &&
          r.left >= box.left - 1 &&
          r.right <= box.right + 1 &&
          r.top >= box.top - 1 &&
          r.bottom <= box.bottom + 1,
        contrast: contrast(over(rgba(s.color), cardColour), cardColour),
        fontSize: parseFloat(s.fontSize),
      };
    };
    return {
      shown: shown(card),
      opacity: opacity(card),
      backgroundAlpha: cardColour.a,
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
        expect(cards[0].value?.text, `${country.name} figures`).toBe(
          country.first,
        );
        for (const [i, card] of cards.entries()) {
          const where = `${country.name} card ${i + 1}`;
          expect(card.shown, `${where}: rendered`).toBe(true);
          expect(card.opacity, `${where}: opacity`).toBe(1);
          expect(card.backgroundAlpha, `${where}: opaque background`).toBe(1);
          expect(card.backgroundImage, `${where}: solid background`).toBe(
            "none",
          );
          for (const name of ["value", "label", "source"]) {
            const part = card[name];
            expect(part, `${where}: ${name}`).not.toBeNull();
            expect(part.text, `${where}: ${name} text`).not.toBe("");
            expect(part.shown, `${where}: ${name} rendered`).toBe(true);
            expect(part.opacity, `${where}: ${name} opacity`).toBe(1);
            expect(
              part.unaltered,
              `${where}: ${name} not filtered, clipped or masked`,
            ).toBe(true);
            expect(part.inCard, `${where}: ${name} inside the card`).toBe(true);
            expect(part.onTop, `${where}: ${name} uncovered`).toBe(true);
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

test("the UK jobs card names its scenario and keeps its source legible on hover", async ({
  page,
}) => {
  await serveUkStudyPath(page);
  await page.goto(UK_PATH);
  const jobs = page.locator(".hero-stats .stat-box").filter({ hasText: "3.9m" });
  await expect(jobs.locator(".stat-label")).toContainText(
    "Technological Opportunities scenario",
  );
  await jobs.hover();
  await jobs.evaluate(async (card) => {
    await Promise.all(card.getAnimations({ subtree: true }).map((a) => a.finished));
  });
  const cards = await page.evaluate(measureCards);
  const jobsCard = cards.find((card) => card.value.text === "3.9m");
  expect(jobsCard.source.contrast).toBeGreaterThanOrEqual(MIN_CONTRAST);
});
