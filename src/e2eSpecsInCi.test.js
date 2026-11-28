import { readFileSync } from "node:fs";
import { join } from "node:path";

// CI's e2e step lets Playwright find every spec in tests/e2e, and
// playwright.config.js leaves out the two CI skips. A step that names spec
// files or folders again would run only those, so a merge that keeps one
// side's list could drop another side's spec without failing anything. So
// each command that runs Playwright's tests may pass it flags only.
const WORKFLOW = join(process.cwd(), ".github", "workflows", "deploy.yml");

// The arguments after "playwright test" on each line that runs it, in a
// one-line run or a block, leaving out YAML comments.
export function playwrightTestArgs(workflow) {
  return workflow
    .split("\n")
    .filter((line) => !/^\s*#/.test(line))
    .map((line) => line.replace(/\s+#.*$/, ""))
    .filter((line) => /\bplaywright test\b/.test(line))
    .map((line) =>
      line
        .split(/\bplaywright test\b/)[1]
        .trim()
        .split(/\s+/)
        .filter(Boolean),
    );
}

test("CI's e2e step lets Playwright find every spec", () => {
  const commands = playwrightTestArgs(readFileSync(WORKFLOW, "utf8"));
  expect(commands.length).toBeGreaterThan(0);
  for (const args of commands) {
    expect(args.filter((arg) => !arg.startsWith("--"))).toEqual([]);
  }
});

test("a step that names spec files or folders fails the check", () => {
  const named = (workflow) =>
    playwrightTestArgs(workflow).flatMap((args) =>
      args.filter((arg) => !arg.startsWith("--")),
    );
  expect(
    named(
      "      - name: Run E2E tests\n" +
        "        run: bunx playwright test tests/e2e/images.spec.js tests/e2e/mobileOverflow.spec.js --project=chromium\n",
    ),
  ).toEqual(["tests/e2e/images.spec.js", "tests/e2e/mobileOverflow.spec.js"]);
  expect(
    named(
      "        run: |\n" +
        "          bunx playwright install chromium\n" +
        "          bunx playwright test tests/e2e --project=chromium\n",
    ),
  ).toEqual(["tests/e2e"]);
  expect(
    named(
      "        run: bunx playwright test --project=chromium # tests/e2e/x.spec.js\n",
    ),
  ).toEqual([]);
});
