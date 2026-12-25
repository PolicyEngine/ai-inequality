export function policyEngineVersion(metadata) {
  return metadata.policyengine_version ?? "version unavailable";
}

// The model a run used, named by its country package: "policyengine-us
// 2.201.4". policyengine_version is the policyengine.py wrapper's version,
// which says nothing about the tax and benefit rules, so it names the run only
// when the country package goes unrecorded. Sweep exports spell the fields in
// snake case and the scenario export in camel case.
export function policyEngineLabel(metadata) {
  const modelPackage =
    metadata.country_model_package ?? metadata.countryModelPackage;
  const modelVersion =
    metadata.country_model_version ?? metadata.countryModelVersion;
  if (modelPackage && modelVersion) return `${modelPackage} ${modelVersion}`;
  return `PolicyEngine ${policyEngineVersion(metadata)}`;
}

const MICROCOSM_US_NATIONAL_RELEASE =
  /\/releases\/microcosm-us-(\d{4})-national\/(?:([^/@]+)\/)?/;

// The Microcosm national release a dataset path points into, as a page names
// it, or null for any other path. The release's folder is named for its build,
// so the label names the build where microcosmBuildLabel can read it.
export function microcosmReleaseLabel(path) {
  const release = MICROCOSM_US_NATIONAL_RELEASE.exec(path ?? "");
  if (!release) return null;
  const [, dataYear, build] = release;
  return (
    microcosmBuildLabel(build) ?? `Microcosm US ${dataYear} (national release)`
  );
}

// The microdata a run used, as a page names it, or null for data with no such
// label. A run on a build that no policyengine release certifies has no
// certified id, so its file's path names the build. Each key that holds a
// frozen id appears only inside the call that labels it
// (retiredDatasetNames.test.jsx, ALLOWED_READS), so a page never prints the id.
export function dataLabel(metadata) {
  return (
    microcosmBuildLabel(metadata.certifiedDataBuildId) ??
    microcosmReleaseLabel(metadata.dataset_uri) ??
    microcosmReleaseLabel(metadata.datasetUri)
  );
}

// The baseline year as a reader names it. policyengine-uk's year 2026 is the
// 2026-27 tax year, April 2026 to March 2027.
export function baselineYearLabel(metadata, year = metadata.year) {
  if (year == null) return year;
  return metadata.country_id === "uk"
    ? `${year}-${String(year + 1).slice(-2)}`
    : `${year}`;
}

const MICROCOSM_US_BUILD_ID =
  /^(?:microcosm|populace)-us-(\d{4})-(.+?)(?:-(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z)?$/;

// What a build id holds between its data year and its stamp: a letter and more,
// as in buildp-<...>, or the build's commit and content hash.
const LETTER_BUILD = /^build([a-z0-9]+)-.+$/;
const COMMIT_BUILD = /^([0-9a-f]{7,40})-[0-9a-f]{12}$/;

const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

// Published release ids keep Microcosm's pre-August spelling, so pages show
// this label and never the id. Returns null for anything other than a
// Microcosm US build. A stamp must give a real UTC date and time, and only a
// build named for its commit can go without one.
export function microcosmBuildLabel(buildId) {
  const match = MICROCOSM_US_BUILD_ID.exec(buildId ?? "");
  if (!match) return null;
  const [, dataYear, name, stamped] = match;
  const byCommit = COMMIT_BUILD.exec(name);
  const build = (byCommit ?? LETTER_BUILD.exec(name))?.[1];
  if (!build) return null;
  if (stamped === undefined) {
    return byCommit ? `Microcosm US ${dataYear} (build ${build})` : null;
  }
  const [year, month, day, hours, minutes, seconds] = match
    .slice(3)
    .map(Number);
  // setUTCFullYear keeps years 0 to 99 as written, where Date.UTC would read
  // them as 1900 to 1999.
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  if (
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() !== month - 1 ||
    date.getUTCDate() !== day ||
    hours > 23 ||
    minutes > 59 ||
    seconds > 59
  ) {
    return null;
  }
  return `Microcosm US ${dataYear} (build ${build}, ${day} ${MONTH_NAMES[month - 1]} ${year})`;
}

function hasNetIncomeExclusionRecord(record) {
  return (
    record != null &&
    typeof record === "object" &&
    Object.prototype.hasOwnProperty.call(record, "net_income_excluded_benefits")
  );
}

// True for a US run made before the September 2026 Head Start correction.
// Since RUNTIME_REVISION 3, every run built through
// analysis/policyengine_runtime.managed_us_microsimulation records the benefit
// programs it kept out of household net income as
// `net_income_excluded_benefits` in its bundle metadata (an empty list when the
// engine already leaves Head Start out). Runs without that record predate the
// correction; the ones committed here ran on policyengine-us 1.764.6, which
// counts Head Start and Early Head Start in household benefits and net income.
export function predatesHeadStartCorrection(metadata) {
  if (metadata == null || typeof metadata !== "object") return false;
  const bundle = metadata.policyengine_bundle;
  const modelPackage =
    metadata.country_model_package ?? bundle?.model_package ?? null;
  if (modelPackage !== "policyengine-us") return false;
  return !(
    hasNetIncomeExclusionRecord(metadata) || hasNetIncomeExclusionRecord(bundle)
  );
}
