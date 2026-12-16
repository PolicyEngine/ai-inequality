import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

// Next's production compiler drops the space between an expression and the
// text after it when that text runs over several lines and contains an HTML
// entity such as &apos;. The page then printed "Take Rapidwith" and "$211Bon".
// Vitest's compiler keeps the space, so a render test can't catch it; this
// scan flags the source shape instead. Write the space as {" "} after the
// expression and start the text on the next line.
const AFTER_EXPRESSION = /\}([ \t][^{}<>]*)/g;
const ENTITY = /&[a-zA-Z#0-9]+;/;

function jsxFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return jsxFiles(path);
    return /\.jsx?$/.test(name) && !/\.test\.jsx?$/.test(name) ? [path] : [];
  });
}

test("no JSX text that the production compiler would join to the expression before it", () => {
  const found = ["src", "app"].flatMap((dir) =>
    jsxFiles(dir).flatMap((path) => {
      const source = readFileSync(path, "utf8");
      return [...source.matchAll(AFTER_EXPRESSION)]
        .filter(([, text]) => text.includes("\n") && ENTITY.test(text))
        .map((match) => {
          const line = source.slice(0, match.index).split("\n").length;
          return `${path}:${line}`;
        });
    }),
  );
  expect(found).toEqual([]);
});
