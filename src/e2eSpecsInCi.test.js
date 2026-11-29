import { spawnSync } from "node:child_process";
import {
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// CI's e2e step runs one command that lets Playwright find every spec in
// tests/e2e, and playwright.config.js leaves out the two specs CI skips. A
// step that named spec files, filtered them or only listed them would run
// fewer, and a merge that kept one side's named list could drop the other
// side's spec without failing anything. So the workflow must run on pull
// requests, its lint-and-test job must run that command as its own step, and
// under CI Playwright must list every test in tests/e2e but the two skipped
// specs'.
//
// What no check here can see: an earlier step that deletes a spec, edits the
// config or sets variables for later steps, or a test.skip inside a spec.
const ROOT = process.cwd();
const WORKFLOW = join(ROOT, ".github", "workflows", "deploy.yml");
const TOP_KEYS = ["name", "on", "permissions", "concurrency", "jobs"];
const TRIGGERS = [
  "on:",
  "  push:",
  "    branches:",
  "      - main",
  "  pull_request:",
  "    branches:",
  "      - main",
];
const JOB = "lint-and-test";
const JOB_KEYS = ["runs-on", "steps"];
const E2E_STEP = [
  "      - name: Run E2E tests",
  "        run: bunx playwright test --project=chromium",
];
const CI_SKIPS = ["homepage.spec.js", "visual-inspection.spec.js"];

const indentOf = (line) => line.search(/\S/);

// The workflow's lines without blank lines and YAML comments, which can't
// continue a YAML value, so leaving them out can't hide part of one.
const linesOf = (workflow) =>
  workflow
    .split(/\r?\n/)
    .map((line) => line.replace(/\s+#.*$/, "").trimEnd())
    .filter((line) => line.trim() !== "" && !/^\s*#/.test(line));

// What keeps the workflow from running every spec on pull requests.
export function workflowProblems(workflow) {
  const lines = linesOf(workflow);
  const keyOf = (line) => line.trim().split(":")[0];
  const top = lines.filter((line) => indentOf(line) === 0).map(keyOf);
  const section = (key) => {
    const start = lines.indexOf(key);
    if (start < 0) return [];
    const end = lines.findIndex((line, i) => i > start && indentOf(line) === 0);
    return lines.slice(start, end < 0 ? undefined : end);
  };
  const jobs = section("jobs:").slice(1);
  const start = jobs.indexOf(`  ${JOB}:`);
  const end = jobs.findIndex((line, i) => i > start && indentOf(line) <= 2);
  const job = start < 0 ? [] : jobs.slice(start + 1, end < 0 ? undefined : end);
  const keys = job.filter((line) => indentOf(line) === 4).map(keyOf);
  const stepStart = job.indexOf(E2E_STEP[0]);
  const stepEnd = job.findIndex(
    (line, i) => i > stepStart && indentOf(line) <= indentOf(E2E_STEP[0]),
  );
  const step =
    stepStart < 0
      ? []
      : job.slice(stepStart, stepEnd < 0 ? undefined : stepEnd);
  return [
    ...top
      .filter((key) => !TOP_KEYS.includes(key))
      .map(
        (key) => `the workflow may set only ${TOP_KEYS.join(", ")}, not ${key}`,
      ),
    ...top
      .filter((key, i) => top.indexOf(key) < i)
      .map((key) => `the workflow sets ${key} twice`),
    ...(JSON.stringify(section("on:")) === JSON.stringify(TRIGGERS)
      ? []
      : [
          "the workflow must run on pushes and pull requests to main, unfiltered",
        ]),
    ...(start < 0 ? [`the workflow has no ${JOB} job`] : []),
    ...keys
      .filter((key) => !JOB_KEYS.includes(key))
      .map((key) => `${JOB} may set only runs-on and steps, not ${key}`),
    ...(JSON.stringify(step) === JSON.stringify(E2E_STEP)
      ? []
      : [`${JOB} must hold the step:\n${E2E_STEP.join("\n")}`]),
  ];
}

test("the workflow runs every spec on pull requests", () => {
  expect(workflowProblems(readFileSync(WORKFLOW, "utf8"))).toEqual([]);
});

test("a workflow that would run fewer specs fails the check", () => {
  // Each fixture edits the workflow as the check reads it, without comments
  // or blank lines, so a comment in the real workflow can't move an edit's
  // anchor.
  const workflow = `${linesOf(readFileSync(WORKFLOW, "utf8")).join("\n")}\n`;
  const [name, run] = E2E_STEP;
  const edit = (from, to) => {
    expect(workflow).toContain(from);
    return workflow.replace(from, to);
  };
  const job = `  ${JOB}:\n`;
  const step = `${name}\n${run}\n`;
  const pullRequest = "  pull_request:\n    branches:\n      - main\n";
  for (const fixture of [
    workflow.replaceAll("\n", "\r\n"),
    edit(run, `        # every spec\n${run}`),
    edit(run, `${run} # every spec`),
    edit(job, `  ${JOB}: # runs on pull requests\n`),
    edit("jobs:\n", "# lint, test, then deploy\n\njobs:\n"),
  ]) {
    expect(workflowProblems(fixture)).toEqual([]);
  }
  // A copy of the step outside the jobs section, with the real one deleted.
  const copied = edit(
    "jobs:\n",
    `run-name: |\n  jobs:\n    ${JOB}:\n      steps:\n${step}jobs:\n`,
  );
  const last = copied.lastIndexOf(step);
  for (const fixture of [
    edit(run, `${run} tests/e2e/images.spec.js`),
    edit(run, `${run}\n          tests/e2e/images.spec.js`),
    edit(
      run,
      "        run: >-\n          bunx playwright test --project=chromium\n          tests/e2e/images.spec.js",
    ),
    edit(run, `${run} --grep=images`),
    edit(run, `${run} --list`),
    edit(run, `${run}\n        if: false`),
    edit(run, `${run}\n        continue-on-error: true`),
    edit(name, "      - name: Run end-to-end tests"),
    edit(job, `${job}    if: github.event_name == 'push'\n`),
    edit(job, `${job}    "if": false\n`),
    edit(job, `${job}    if : false\n`),
    edit(job, `${job}    continue-on-error: true\n`),
    edit(job, `${job}    needs: build-and-deploy\n`),
    edit(job, `${job}    defaults:\n      run:\n        shell: "true {0}"\n`),
    edit("jobs:\n", 'defaults:\n  run:\n    shell: "true {0}"\njobs:\n'),
    edit("jobs:\n", 'env:\n  CI: ""\njobs:\n'),
    edit("jobs:\n", "on:\n  workflow_dispatch:\njobs:\n"),
    edit(job, "  lint:\n"),
    edit(step, ""),
    copied.slice(0, last) + copied.slice(last + step.length),
    edit(pullRequest, ""),
    edit(pullRequest, `${pullRequest}    paths:\n      - analysis/**\n`),
  ]) {
    expect(workflowProblems(fixture), fixture).not.toEqual([]);
  }
});

// The tests Playwright lists, as file › titles › project, with CI set the way
// GitHub sets it or unset, under playwright.config.js or another config. The
// child gets none of Vitest's or Playwright's own environment, which could
// change what Playwright lists or where it writes the report.
function listTests(ci, config) {
  const env = Object.fromEntries(
    Object.entries(process.env).filter(
      ([key]) => !/^(CI|NODE_ENV|VITEST.*|PW_.*|PLAYWRIGHT_.*)$/.test(key),
    ),
  );
  if (ci) env.CI = "true";
  const listed = spawnSync(
    "node",
    [
      join(ROOT, "node_modules", "@playwright", "test", "cli.js"),
      "test",
      "--list",
      "--project=chromium",
      "--reporter=json",
      ...(config ? ["--config", config] : []),
    ],
    { cwd: ROOT, encoding: "utf8", env },
  );
  expect(listed.status, listed.stderr).toBe(0);
  const report = JSON.parse(listed.stdout);
  expect(report.errors).toEqual([]);
  const tests = [];
  const visit = (suite, titles) => {
    for (const spec of suite.specs) {
      for (const run of spec.tests) {
        tests.push(
          [spec.file, ...titles, spec.title, run.projectName].join(" › "),
        );
      }
    }
    for (const child of suite.suites ?? []) {
      visit(child, [...titles, child.title]);
    }
  };
  for (const file of report.suites) visit(file, []);
  return {
    config: report.config,
    files: report.suites.map((s) => s.file),
    tests,
  };
}

// What Playwright finds in tests/e2e with no filter, under CI.
function listUnfiltered() {
  const dir = mkdtempSync(join(tmpdir(), "e2e-unfiltered-"));
  try {
    const config = join(dir, "playwright.config.mjs");
    const unfiltered = {
      testDir: join(ROOT, "tests", "e2e"),
      projects: [{ name: "chromium" }],
    };
    writeFileSync(config, `export default ${JSON.stringify(unfiltered)};\n`);
    return listTests(true, config);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("under CI, Playwright lists every test in tests/e2e but the two skipped specs'", () => {
  const everywhere = listTests(false);
  const ci = listTests(true);
  const unfiltered = listUnfiltered();
  const kept = (id) => !CI_SKIPS.some((skip) => id.startsWith(`${skip} › `));
  const specs = readdirSync(join(ROOT, "tests", "e2e"), { recursive: true })
    .map(String)
    .filter((file) => file.endsWith(".spec.js"));
  expect(specs).toEqual(expect.arrayContaining(CI_SKIPS));
  expect([...everywhere.files].sort()).toEqual([...specs].sort());
  expect(ci.config.forbidOnly).toBe(true);
  // A spec that drops tests under CI shows up against a local run, and a
  // filter in playwright.config.js, even one local runs share, against the
  // unfiltered list.
  expect(ci.tests).toEqual(everywhere.tests.filter(kept));
  expect([...ci.tests].sort()).toEqual(unfiltered.tests.filter(kept).sort());
}, 90_000);
