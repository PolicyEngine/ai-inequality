import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

// CI's e2e step runs one command that lets Playwright find every spec in
// tests/e2e, and playwright.config.js leaves out the two specs CI skips. A
// step that named spec files, filtered them or only listed them would run
// fewer, and a merge that kept one side's named list could drop the other
// side's spec without failing anything. So the step must be exactly this
// command, alone, in the job that runs on pull requests, and Playwright must
// find every other spec under CI.
const ROOT = process.cwd();
const WORKFLOW = join(ROOT, ".github", "workflows", "deploy.yml");
const E2E_STEP = [
  "      - name: Run E2E tests",
  "        run: bunx playwright test --project=chromium",
];
const CI_SKIPS = ["homepage.spec.js", "visual-inspection.spec.js"];

const indentOf = (line) => line.search(/\S/);
const isContent = (line) => line.trim() !== "" && !/^\s*#/.test(line);

// The job that holds the step named "Run E2E tests", and the step's lines
// from its name to the next step or job, leaving out blank lines and YAML
// comments. A comment can't continue a YAML value, so leaving them out can't
// hide part of the step.
export function e2eStep(workflow) {
  const lines = workflow.split("\n").map((line) => line.trimEnd());
  const start = lines.findIndex((line) => line === E2E_STEP[0]);
  if (start < 0) return null;
  const step = [lines[start]];
  for (const line of lines.slice(start + 1).filter(isContent)) {
    if (indentOf(line) <= indentOf(lines[start])) break;
    step.push(line);
  }
  const jobStart = lines.findLastIndex(
    (line, index) => index < start && /^ {2}[\w-]+:$/.test(line),
  );
  const jobEnd = lines.findIndex(
    (line, index) => index > jobStart && /^ {2}[\w-]+:$/.test(line),
  );
  const job = lines.slice(jobStart, jobEnd < 0 ? undefined : jobEnd);
  return {
    job: job[0]?.trim().replace(/:$/, ""),
    jobKeys: job
      .filter((line) => /^ {4}[\w-]+:/.test(line))
      .map((line) => line.trim().split(":")[0]),
    step,
  };
}

test("CI's e2e step runs every spec on pull requests", () => {
  const found = e2eStep(readFileSync(WORKFLOW, "utf8"));
  expect(found?.step).toEqual(E2E_STEP);
  expect(found.job).toBe("lint-and-test");
  expect(found.jobKeys).not.toContain("if");
  expect(found.jobKeys).not.toContain("continue-on-error");
});

test("a step that runs fewer specs fails the check", () => {
  const workflow = (...step) =>
    [
      "jobs:",
      "  lint-and-test:",
      "    runs-on: ubuntu-24.04",
      "    steps:",
      ...step,
      "  build-and-deploy:",
      "    if: github.ref == 'refs/heads/main'",
      "",
    ].join("\n");
  const passes = (...step) => {
    const found = e2eStep(workflow(...step));
    return (
      JSON.stringify(found?.step) === JSON.stringify(E2E_STEP) &&
      found.job === "lint-and-test" &&
      !found.jobKeys.includes("if")
    );
  };
  expect(passes(...E2E_STEP)).toBe(true);
  expect(passes(E2E_STEP[0], "        # one comment", E2E_STEP[1])).toBe(true);
  for (const step of [
    [E2E_STEP[0], `${E2E_STEP[1]} tests/e2e/images.spec.js`],
    [E2E_STEP[0], E2E_STEP[1], "          tests/e2e/images.spec.js"],
    [
      E2E_STEP[0],
      "        run: >-",
      "          bunx playwright test --project=chromium",
      "          tests/e2e/images.spec.js",
    ],
    [
      E2E_STEP[0],
      "        run: bunx playwright test --project=chromium --grep=images",
    ],
    [
      E2E_STEP[0],
      "        run: bunx playwright test --project=chromium --list",
    ],
    [E2E_STEP[0], E2E_STEP[1], "        if: false"],
    [E2E_STEP[0], E2E_STEP[1], "        continue-on-error: true"],
    ["      - name: Run end-to-end tests", E2E_STEP[1]],
  ]) {
    expect(passes(...step), step.join("\n")).toBe(false);
  }
});

test("under CI, Playwright finds every spec but CI's two skips", () => {
  const listed = spawnSync(
    "node",
    [
      join(ROOT, "node_modules", "@playwright", "test", "cli.js"),
      "test",
      "--list",
      "--project=chromium",
      "--reporter=json",
    ],
    { cwd: ROOT, encoding: "utf8", env: { ...process.env, CI: "1" } },
  );
  expect(listed.status, listed.stderr).toBe(0);
  const report = JSON.parse(listed.stdout);
  expect(report.errors).toEqual([]);
  const specs = readdirSync(join(ROOT, "tests", "e2e")).filter((file) =>
    file.endsWith(".spec.js"),
  );
  expect(specs).toEqual(expect.arrayContaining(CI_SKIPS));
  expect([...new Set(report.suites.map((suite) => suite.file))].sort()).toEqual(
    specs.filter((file) => !CI_SKIPS.includes(file)).sort(),
  );
}, 60_000);
