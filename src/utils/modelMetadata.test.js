import usShiftSweepData from "../data/shiftSweepData.json";
import ukShiftSweepData from "../data/ukShiftSweepData.json";
import {
  baselineYearLabel,
  dataLabel,
  microcosmBuildLabel,
  predatesHeadStartCorrection,
} from "./modelMetadata";

describe("microcosmBuildLabel", () => {
  test("names the build and its date without the release id", () => {
    expect(
      microcosmBuildLabel(
        "populace-us-2024-buildp-sparse-rmloss100-cae8640-20260728T011454Z",
      ),
    ).toBe("Microcosm US 2024 (build p, 28 July 2026)");
  });

  test("accepts the migrated spelling and an unpadded day", () => {
    expect(
      microcosmBuildLabel("microcosm-us-2025-buildab-abc1234-20270103T000000Z"),
    ).toBe("Microcosm US 2025 (build ab, 3 January 2027)");
  });

  test("names a build without a letter by its commit", () => {
    expect(
      microcosmBuildLabel(
        "populace-us-2024-3b3de63-5f8ee819d241-20261216T170247Z",
      ),
    ).toBe("Microcosm US 2024 (build 3b3de63, 16 December 2026)");
    expect(
      microcosmBuildLabel("microcosm-us-2024-3b3de63-5f8ee819d241"),
    ).toBe("Microcosm US 2024 (build 3b3de63)");
  });

  test.each([
    [undefined],
    [null],
    [""],
    ["policyengine-us-data-1.113.1"],
    // UK releases and SPM refreshes carry other id shapes.
    ["populace-uk-2023-buildp-abc1234-20260728T011454Z"],
    ["populace-us-2024-spm-20260915"],
    ["populace-us-2024-3b3de63"],
    ["populace-us-2024-3b3de63-20260915"],
    // Stamps that name no calendar date.
    ["populace-us-2024-3b3de63-5f8ee819d241-20261328T011454Z"],
    ["populace-us-2024-buildp-abc1234-20261328T011454Z"],
    ["populace-us-2024-buildp-abc1234-20260732T011454Z"],
    ["populace-us-2024-buildp-abc1234-20260700T011454Z"],
    ["populace-us-2024-buildp-abc1234-20260231T011454Z"],
    ["populace-us-2024-buildp-abc1234-20270229T011454Z"],
    // Stamps that name no time of day.
    ["populace-us-2024-buildp-abc1234-20260728T241454Z"],
    ["populace-us-2024-buildp-abc1234-20260728T016054Z"],
    ["populace-us-2024-buildp-abc1234-20260728T011460Z"],
    ["populace-us-2024-buildp-abc1234-20260728T0114Z"],
  ])("returns null for %s", (buildId) => {
    expect(microcosmBuildLabel(buildId)).toBeNull();
  });

  test("accepts a leap day", () => {
    expect(
      microcosmBuildLabel("microcosm-us-2027-buildq-abc1234-20280229T120000Z"),
    ).toBe("Microcosm US 2027 (build q, 29 February 2028)");
  });

  test("keeps a year below 100 as written", () => {
    expect(
      microcosmBuildLabel("microcosm-us-2024-buildp-abc1234-00500101T235959Z"),
    ).toBe("Microcosm US 2024 (build p, 1 January 50)");
    expect(
      microcosmBuildLabel("microcosm-us-2024-buildp-abc1234-00000229T000000Z"),
    ).toBe("Microcosm US 2024 (build p, 29 February 0)");
    expect(
      microcosmBuildLabel("microcosm-us-2024-buildp-abc1234-01000229T000000Z"),
    ).toBeNull();
  });
});

describe("dataLabel", () => {
  const release = (folder) =>
    `/data/releases/microcosm-us-2024-national/${folder}/microcosm_us_2024.h5`;

  test("names the committed sweep's release, whose folder names no build", () => {
    expect(dataLabel(usShiftSweepData.metadata)).toBe(
      "Microcosm US 2024 (national release)",
    );
  });

  test.each(["dataset_uri", "datasetUri"])(
    "names an uncertified run's build from its file's path (%s)",
    (key) => {
      const label = (path) =>
        dataLabel({ certifiedDataBuildId: null, [key]: path });
      expect(label(release("microcosm-us-2024-3b3de63-5f8ee819d241"))).toBe(
        "Microcosm US 2024 (build 3b3de63)",
      );
      expect(
        label(
          release("microcosm-us-2024-3b3de63-5f8ee819d241-20261216T170247Z"),
        ),
      ).toBe("Microcosm US 2024 (build 3b3de63, 16 December 2026)");
      expect(label(release("another-name"))).toBe(
        "Microcosm US 2024 (national release)",
      );
      expect(label("/data/microcosm_us_2024.h5")).toBeNull();
      expect(label(null)).toBeNull();
    },
  );
});

describe("predatesHeadStartCorrection", () => {
  test("does not flag the committed US sweep, which reran after the correction", () => {
    // The sweep ran through managed_us_microsimulation, so its bundle records
    // the programs it keeps out of net income: none on policyengine-us
    // 2.201.4, whose household_head_start_benefits is zero unless
    // gov.simulation.include_head_start_benefits_in_net_income is on (off by
    // default). The on-page note stays off.
    expect(usShiftSweepData.metadata.country_model_version).toBe("2.201.4");
    expect(
      usShiftSweepData.metadata.policyengine_bundle
        .net_income_excluded_benefits,
    ).toEqual([]);
    expect(predatesHeadStartCorrection(usShiftSweepData.metadata)).toBe(false);
  });

  test("does not flag the UK sweep", () => {
    expect(predatesHeadStartCorrection(ukShiftSweepData.metadata)).toBe(false);
  });

  test("does not flag a run that records its exclusions, even an empty list", () => {
    const base = {
      country_model_package: "policyengine-us",
      country_model_version: "1.764.6",
    };
    expect(
      predatesHeadStartCorrection({
        ...base,
        policyengine_bundle: {
          net_income_excluded_benefits: ["early_head_start", "head_start"],
        },
      }),
    ).toBe(false);
    expect(
      predatesHeadStartCorrection({
        ...base,
        country_model_version: "2.15.1",
        policyengine_bundle: { net_income_excluded_benefits: [] },
      }),
    ).toBe(false);
    expect(
      predatesHeadStartCorrection({
        ...base,
        net_income_excluded_benefits: ["early_head_start", "head_start"],
      }),
    ).toBe(false);
  });

  test("reads the package from the bundle when the top level lacks it", () => {
    expect(
      predatesHeadStartCorrection({
        policyengine_bundle: { model_package: "policyengine-us" },
      }),
    ).toBe(true);
  });

  test("returns false for missing or non-object metadata", () => {
    expect(predatesHeadStartCorrection(undefined)).toBe(false);
    expect(predatesHeadStartCorrection(null)).toBe(false);
    expect(predatesHeadStartCorrection("policyengine-us")).toBe(false);
  });
});

describe("baselineYearLabel", () => {
  test("names the UK's tax year and the US's calendar year", () => {
    expect(baselineYearLabel(ukShiftSweepData.metadata)).toBe("2026-27");
    expect(baselineYearLabel(usShiftSweepData.metadata)).toBe("2026");
    expect(baselineYearLabel({ country_id: "uk" }, 2029)).toBe("2029-30");
    expect(baselineYearLabel({ country_id: "uk" }, 2099)).toBe("2099-00");
    expect(baselineYearLabel({}, 2026)).toBe("2026");
    expect(baselineYearLabel({ country_id: "uk" })).toBeUndefined();
  });
});
