// Regenerate src/data/memoContent.js from ai-scenarios-memo.md.
// The memo markdown is the single source.
// Run: bun run build:memo
import { readFileSync, writeFileSync } from "node:fs";

const src = readFileSync("ai-scenarios-memo.md", "utf8");

const banner =
  "// GENERATED from ai-scenarios-memo.md by scripts/build-memo-content.mjs — do not edit.\n";
const body = `export const memoMarkdown = ${JSON.stringify(src)};\n`;
writeFileSync("src/data/memoContent.js", banner + body);
console.log("src/data/memoContent.js written,", src.length, "chars");
