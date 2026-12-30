import fc from "fast-check";
import { describe, expect, it } from "vitest";

import { POLICYENGINE_US_SNAPSHOT } from "./policyengineUsSource";
import {
  FORMULA_LINES,
  FORMULA_MODULE,
  OTHER_CARD,
  cardForCategory,
  formulaSourceUrl,
  summarizeUprating,
} from "./upratingTable";

// Names that a plain object answers for before any row sets them.
const PROTOTYPE_NAMES = [
  "constructor",
  "__proto__",
  "toString",
  "hasOwnProperty",
  "valueOf",
];
const moduleUrl = `https://github.com/${POLICYENGINE_US_SNAPSHOT.repository}/blob/${POLICYENGINE_US_SNAPSHOT.commit}/${FORMULA_MODULE}`;
const listed = (path) =>
  Object.prototype.hasOwnProperty.call(FORMULA_LINES.lines, path);

describe("formulaSourceUrl", () => {
  it.each(PROTOTYPE_NAMES)(
    "links a formula row whose path is %s to the module, with no anchor",
    (path) => {
      expect(listed(path)).toBe(false);
      expect(
        formulaSourceUrl({ path, uprating: "gov.ssa.nawi via some_step" }),
      ).toBe(moduleUrl);
    },
  );

  it("anchors only the paths FORMULA_LINES lists", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.constantFrom(
            ...PROTOTYPE_NAMES,
            ...Object.keys(FORMULA_LINES.lines),
          ),
          fc.string({ maxLength: 16 }),
        ),
        (path) => {
          const url = formulaSourceUrl({
            path,
            uprating: "gov.ssa.nawi via some_step",
          });
          expect(url).toBe(
            listed(path)
              ? `${moduleUrl}#${FORMULA_LINES.lines[path]}`
              : moduleUrl,
          );
        },
      ),
    );
  });
});

describe("cards for categories named like Object.prototype keys", () => {
  it.each([...PROTOTYPE_NAMES, "all"])(
    "puts %s on the card for other indexes",
    (category) => {
      expect(cardForCategory(category)).toBe(OTHER_CARD);
    },
  );

  it("counts each such category on that card", () => {
    const names = [...PROTOTYPE_NAMES, "all"];
    const rows = names.flatMap((category, index) => [
      { type: "parameter", uprating_category: category, path: `p${index}` },
      { type: "variable", uprating_category: category, path: `v${index}` },
    ]);
    const summary = summarizeUprating(rows);
    expect(summary.total).toBe(rows.length);
    expect(summary.cards.map((card) => card.id)).toEqual([OTHER_CARD.id]);
    const [other] = summary.cards;
    expect(other.parameters).toBe(names.length);
    expect(other.variables).toBe(names.length);
    // Ties in count sort by name.
    expect(other.categories).toEqual(
      [...names]
        .sort((a, b) => a.localeCompare(b))
        .map((name) => ({ name, count: 2 })),
    );
  });
});
