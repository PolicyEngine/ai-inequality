import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import stateHealthPrograms from "../../analysis/tests/fixtures/state_health_programs.json";
import sweepData from "../data/shiftSweepData.json";
import ukSweepData from "../data/ukShiftSweepData.json";
import ShiftSweep, {
  federalLineNoteUsHealthTanf,
  healthProgramState,
  revenueDescriptionUsHealthTanf,
  stateLineNoteHealthTanf,
} from "./ShiftSweep";

// The site's sweep file as a run before d2671 wrote it: no health coverage or
// TANF fields, so the page keeps the bands and copy it published with.
function withoutHealthTanf(data) {
  return {
    ...data,
    scenarios: data.scenarios.map((scenario) => {
      const row = { ...scenario };
      delete row.federal_health_change_b;
      return row;
    }),
  };
}

// MOCK_HEALTH_TANF_PAYLOAD: made-up health and TANF amounts on the site's
// sweep file, to test the copy and bands that a run counting them gets. Its
// revenue falls at every step, so the summary takes its "falls to" form. None
// of these numbers come from a simulation.
const MOCK_HEALTH_TANF_PAYLOAD = {
  ...sweepData,
  metadata: {
    ...sweepData.metadata,
    health_tanf_programs: {
      state: ["or_healthier_oregon_cost"],
    },
  },
  scenarios: sweepData.scenarios.map((scenario) => ({
    ...scenario,
    revenue_change_b: -scenario.shift_pct,
    total_rev_change_b: -scenario.shift_pct,
    federal_health_change_b: scenario.shift_pct / 10,
    state_health_change_b: scenario.shift_pct / 20,
    tanf_change_b: scenario.shift_pct / 100,
    state_deltas: Object.fromEntries(
      Object.entries(scenario.state_deltas ?? {}).map(([code, delta]) => [
        code,
        {
          ...delta,
          state_health_change_b: scenario.shift_pct / 1000,
          tanf_change_b: scenario.shift_pct / 10000,
          tanf_in_state_benefits_change_b: 0,
        },
      ]),
    ),
  })),
};

function renderSweep(data) {
  render(
    <MemoryRouter>
      <ShiftSweep sweepData={data} />
    </MemoryRouter>,
  );
}

test("switches the single sweep chart between inequality and revenue outcomes", () => {
  const shift50 = sweepData.scenarios.find(
    (scenario) => scenario.shift_pct === 50,
  );
  const shift90 = sweepData.scenarios.find(
    (scenario) => scenario.shift_pct === 90,
  );
  const shift100 = sweepData.scenarios.find(
    (scenario) => scenario.shift_pct === 100,
  );
  // The revenue summary's amounts: the verb carries the sign, and amounts of
  // $10B or more print whole.
  const proseBillions = (value) =>
    `$${Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: 0 })}B`;
  const formatShare = (value) => {
    const pct = value * 100;
    if (Math.abs(pct) >= 10) {
      return `${pct.toFixed(0)}%`;
    }
    if (Math.abs(pct) >= 1) {
      return `${pct.toFixed(1)}%`;
    }
    return `${pct.toFixed(2)}%`;
  };

  renderSweep(withoutHealthTanf(sweepData));

  expect(
    screen.getByRole("radio", { name: /gini coefficient/i }),
  ).toHaveAttribute("aria-checked", "true");
  expect(screen.getByRole("radio", { name: /net income/i })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  expect(document.body).toHaveTextContent(
    sweepData.scenarios[0].net_gini.toFixed(3),
  );
  expect(document.body).toHaveTextContent(shift100.net_gini.toFixed(3));

  fireEvent.click(screen.getByRole("radio", { name: /market income/i }));
  expect(screen.getByRole("radio", { name: /market income/i })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  expect(document.body).toHaveTextContent(
    sweepData.scenarios[0].market_gini.toFixed(3),
  );
  expect(document.body).toHaveTextContent(shift100.market_gini.toFixed(3));

  fireEvent.click(screen.getByRole("radio", { name: /top 1% share/i }));
  expect(document.body).toHaveTextContent(
    formatShare(sweepData.scenarios[0].market_top_1_share),
  );
  expect(document.body).toHaveTextContent(
    formatShare(shift100.market_top_1_share),
  );

  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(
    screen.queryByRole("radiogroup", { name: /income concept/i }),
  ).not.toBeInTheDocument();
  // The site's sweep reaches its low point at a 90% shift, so the summary
  // names the 50% shift and the low point, then the 100% shift, where the
  // fall narrows.
  expect(document.body).toHaveTextContent(
    `We estimate net government revenue falls by ${proseBillions(shift50.revenue_change_b)} at a 50% shift and by ${proseBillions(shift90.revenue_change_b)} at a 90% shift, its low point. At a 100% shift, the fall narrows to ${proseBillions(shift100.revenue_change_b)}.`,
  );
  // Every US run closes on the corporate-tax scope.
  expect(document.body).toHaveTextContent(
    /policyengine-us doesn't model corporate income tax, so these estimates leave out any change in corporate tax revenue\./i,
  );
  expect(document.body).toHaveTextContent(/capital-gains tax and niit/i);
  expect(document.body).toHaveTextContent(
    /we leave out health coverage such as medicaid/i,
  );
  expect(
    screen.getByRole("heading", { name: /federal revenue decomposition/i }),
  ).toBeInTheDocument();
  expect(document.body).toHaveTextContent(
    /payroll band includes employers' state unemployment insurance/i,
  );
  expect(document.body).toHaveTextContent(/the additional medicare tax/i);
  expect(document.body).toHaveTextContent(
    /local taxes on income and occupations, among them new york city's and maryland's county income taxes, local refundable credits, and denver's property tax relief/i,
  );
  expect(document.body).toHaveTextContent(
    /no state's figures include local income taxes or refundable credits, such as new york city's income tax, maryland's county income taxes and montgomery county's earned income credit\. teal gains, gray loses\./i,
  );
  expect(document.body).toHaveTextContent(
    "We sort households into deciles by weighted baseline market income and keep each household in its baseline decile in every scenario. Bars show the total change in each decile's net income ($B).",
  );
});

test("the UK revenue view prices its deciles in pounds and names what moves its total", () => {
  render(
    <MemoryRouter>
      <ShiftSweep sweepData={ukSweepData} />
    </MemoryRouter>,
  );
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    "Bars show the total change in each decile's net income (£B).",
  );
  expect(document.body).not.toHaveTextContent(/dollar/i);
  expect(document.body).not.toHaveTextContent("$");
  expect(screen.getByRole("radio", { name: "£ billions" })).toBeInTheDocument();
  expect(
    screen.getByRole("radio", {
      name: "% of Income Tax, Capital Gains Tax and National Insurance revenue",
    }),
  ).toBeInTheDocument();
  expect(document.body).toHaveTextContent(
    "We estimate that Income Tax and Capital Gains Tax receipts, taken together, climb at the top of the sweep, while National Insurance receipts keep falling and household benefits keep rising.",
  );
  // No decile has a baseline mean net income of zero or less, so the chart
  // drops none.
  expect(document.body).not.toHaveTextContent(/we leave out d\d/i);
});

test("the decile chart names each decile it leaves out", () => {
  // compute_decile_impacts writes no percentage change for a decile whose
  // baseline mean net income is zero or less.
  const data = JSON.parse(JSON.stringify(sweepData));
  for (const scenario of data.metadata.baseline_facts.decile_impacts
    .scenarios) {
    scenario.deciles[0].pct_change = null;
    scenario.deciles[1].pct_change = null;
  }
  render(
    <MemoryRouter>
      <ShiftSweep sweepData={data} />
    </MemoryRouter>,
  );
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    "We leave out D1 and D2, whose baseline mean net incomes don't exceed zero.",
  );
});

test("a run that counts health coverage and TANF gets their bands and copy", () => {
  renderSweep(MOCK_HEALTH_TANF_PAYLOAD);

  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    /we count what governments spend on medicaid, chip, the medicare savings programs, aca premium tax credits/i,
  );
  expect(document.body).not.toHaveTextContent(
    /leaves? out health coverage such as medicaid/i,
  );
  expect(document.body).toHaveTextContent(
    /the health band includes what the federal government spends on aca premium tax credits, the basic health program, and its matching share of medicaid, chip and the medicare savings programs\./i,
  );
  expect(document.body).toHaveTextContent(
    /congress sets each state's tanf block grant at a fixed amount, so we charge every change in tanf benefits to the states\./i,
  );
  // The description names the taxes outside the charts, since a state's view
  // shows no list of them.
  expect(document.body).toHaveTextContent(
    /the federal and state charts add up to the total, apart from some taxes, credits and benefits\. we count workers' state payroll taxes such as california's sdi, the additional medicare tax, local taxes on income and occupations, among them new york city's and maryland's county income taxes, local refundable credits, and denver's property tax relief only in the total\./i,
  );
  expect(document.body).toHaveTextContent(/the additional medicare tax/i);
  // The federal note leaves that list to the description above the chart.
  expect(document.body).not.toHaveTextContent(
    /we count some taxes, credits and benefits only in the net government revenue total/i,
  );
  expect(document.body).not.toHaveTextContent(
    /the benefits band includes tanf/i,
  );
  // The state ranking nets TANF and health spending.
  expect(document.body).toHaveTextContent(
    /− tanf − state health coverage spending\./i,
  );
  expect(document.body).not.toHaveTextContent(
    /we leave medicaid, chip and tanf out/i,
  );
  // Revenue falls at every step of the mock, so the summary has no rebound,
  // and its second sentence gives health spending rather than tax drivers.
  expect(document.body).toHaveTextContent(
    /we estimate net government revenue falls by \$10B at a 10% shift, by \$50B at a 50% shift and by \$100B at a 100% shift\. at that shift, the federal government spends \$10B more on health coverage and the states \$5\.0B more\. policyengine-us doesn't model corporate income tax, so these estimates leave out any change in corporate tax revenue\./i,
  );
  expect(document.body).not.toHaveTextContent(/capital-gains tax and niit/i);
  // The state ranking charges each state the federal share it moves.
  expect(document.body).toHaveTextContent(
    /where a state covers people whose immigration status bars federal matching, policyengine-us charges it the federal share as well\. the federal government still matches their emergency care, so we likely overstate the state's cost\. in states that cover unborn children through chip, the federal government also matches a pregnant woman's prenatal care whatever her immigration status, so policyengine-us keeps that federal share\./i,
  );
  expect(document.body).toHaveTextContent(
    /for children a state covers through medicaid with chip funds, the federal government pays chip's higher rate, and we use medicaid's regular rate\. that overstates the state's share of their cost, and the error in the state's change can run either way\./i,
  );
  expect(document.body).not.toHaveTextContent(/the whole cost/i);
  // The national view shows each caveat once: the ranking carries them, and
  // the federal note carries none.
  for (const caveat of [
    "still matches their emergency care",
    "cover unborn children through CHIP",
    "pays CHIP's higher rate",
  ]) {
    expect(document.body.textContent.split(caveat)).toHaveLength(2);
  }
  expect(document.body).toHaveTextContent(
    /the chart ranks every state and dc by its net change in state revenue/i,
  );

  fireEvent.change(screen.getByLabelText(/jurisdiction/i), {
    target: { value: "CA" },
  });
  expect(
    screen.getByRole("heading", { name: /ca state revenue decomposition/i }),
  ).toBeInTheDocument();
  expect(document.body).toHaveTextContent(
    /the health band includes what the state spends on its matching share of medicaid, chip and the medicare savings programs\. where the state covers people whose immigration status bars federal matching, policyengine-us charges it the federal share as well\. congress sets each state's tanf block grant/i,
  );
  // The ranking below carries the caveats, so a state view shows each once.
  for (const caveat of [
    "still matches their emergency care",
    "cover unborn children through CHIP",
    "pays CHIP's higher rate",
  ]) {
    expect(document.body.textContent.split(caveat)).toHaveLength(2);
  }
  expect(document.body).toHaveTextContent(
    /congress sets each state's tanf block grant at a fixed amount, so we charge the state every change in its tanf benefits\./i,
  );

  fireEvent.change(screen.getByLabelText(/jurisdiction/i), {
    target: { value: "OR" },
  });
  expect(document.body).toHaveTextContent(
    /medicare savings programs, and on its own healthier oregon program\./i,
  );
});

test("the health sentence says when a government's health spending doesn't change", () => {
  const run = {
    ...MOCK_HEALTH_TANF_PAYLOAD,
    scenarios: MOCK_HEALTH_TANF_PAYLOAD.scenarios.map((scenario) => ({
      ...scenario,
      federal_health_change_b: 0,
    })),
  };
  renderSweep(run);
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    /at that shift, the federal government spends the same on health coverage and the states \$5\.0B more\./i,
  );
});

test("after a low point, the health clause joins the sentence on the last shift", () => {
  // MOCK_HEALTH_TANF_PAYLOAD with revenue that falls to $70B at 70% and
  // narrows to $40B at 100%.
  const run = {
    ...MOCK_HEALTH_TANF_PAYLOAD,
    scenarios: MOCK_HEALTH_TANF_PAYLOAD.scenarios.map((scenario) => {
      const revenue = -Math.min(scenario.shift_pct, 140 - scenario.shift_pct);
      return {
        ...scenario,
        revenue_change_b: revenue,
        total_rev_change_b: revenue,
      };
    }),
  };
  renderSweep(run);
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    "We estimate net government revenue falls by $50B at a 50% shift and by $70B at a 70% shift, its low point. At a 100% shift, the fall narrows to $40B, and the federal government spends $10B more on health coverage and the states $5.0B more.",
  );
  expect(document.body).not.toHaveTextContent(/at that shift/i);
});

// Every state health program the sweep's metadata can list, across
// policyengine-us releases. analysis/tests/test_health_tanf.py checks the
// fixture against analysis/health_tanf.py's STATE_HEALTH.
const STATE_HEALTH = stateHealthPrograms.programs.map(
  ({ variable }) => variable,
);

test("each state health program maps to its state", () => {
  expect(STATE_HEALTH.map(healthProgramState)).toEqual(
    stateHealthPrograms.programs.map(({ state }) => state),
  );
});

test("a state's health note names only the programs that state runs", () => {
  // At policyengine-us 1.764.6, the sweep's metadata lists Healthier Oregon.
  // A run that also counts OmniSalud lists it too, and the note names it.
  const programs = ["co_omnisalud", "or_healthier_oregon_cost"];
  expect(stateLineNoteHealthTanf("OR", programs)).toMatch(
    /Medicare Savings Programs, and on its own Healthier Oregon program\./,
  );
  expect(stateLineNoteHealthTanf("CO", programs)).toMatch(
    /Medicare Savings Programs, and on its own OmniSalud program\./,
  );
  expect(stateLineNoteHealthTanf("TX", programs)).toMatch(
    /Medicare Savings Programs\. Where the state covers/,
  );
  expect(stateLineNoteHealthTanf("TX")).not.toMatch(/OmniSalud|Oregon/);
  // Later releases add programs the page has no display name for.
  expect(
    stateLineNoteHealthTanf("CO", [...STATE_HEALTH, "co_omnisalud"]),
  ).toMatch(
    /Medicare Savings Programs, and on OmniSalud and other health programs it runs on its own\./,
  );
  expect(stateLineNoteHealthTanf("OR", STATE_HEALTH)).toMatch(
    /Medicare Savings Programs, and on its own Healthier Oregon program\./,
  );
  for (const state of ["CA", "CO", "NM", "MD", "MA"]) {
    expect(stateLineNoteHealthTanf(state, STATE_HEALTH)).toMatch(
      /Medicare Savings Programs, and on health programs it runs on its own\./,
    );
  }
  expect(stateLineNoteHealthTanf("TX", STATE_HEALTH)).toMatch(
    /Medicare Savings Programs\. Where the state covers/,
  );
});

test("the data comes from the model the method copy describes", () => {
  // The method copy describes policyengine-us 2.180.1 or later: Medicaid
  // priced from MACPAC's per-enrollee amounts by state and cost group, with
  // each enrollee's relative cost index read from the baseline simulation
  // (medicaid_priced_from_root_index), so every branch matches the baseline's
  // index; the model's own federal immigration tests; local income taxes,
  // credits and benefits outside every government's chart. A sweep from
  // another model needs copy of its own.
  const { metadata, scenarios } = sweepData;
  const version = metadata.country_model_version;
  const [major, minor, patch] = version.split(".").map(Number);
  expect([major, minor, patch].every(Number.isInteger)).toBe(true);
  expect(
    major > 2 ||
      (major === 2 && (minor > 180 || (minor === 180 && patch >= 1))),
  ).toBe(true);
  expect(metadata.policyengine_us_version).toBe(version);
  const programs = metadata.health_tanf_programs;
  expect(programs.medicaid_priced_from_root_index).toBe(true);
  expect(programs.federal_immigration_test).toMatch(/^policyengine-us's own/);
  for (const row of scenarios) {
    expect(Number.isFinite(row.local_transfers_change_b)).toBe(true);
    // analysis/compare_shift_sweeps.py's check_sweep holds the same bound.
    expect(row.medicaid_relative_index_max_abs_diff).toBeGreaterThanOrEqual(0);
    expect(row.medicaid_relative_index_max_abs_diff).toBeLessThanOrEqual(1e-9);
  }
});

test("the revenue description names the state programs the run counts and leaves out", () => {
  // At policyengine-us 2.201.4, the sweep counts Healthier Oregon and state
  // premium programs that have no display name yet, and leaves out OmniSalud.
  // The lists are written out from that run's metadata, so the test holds
  // after the published sweep moves to a later release.
  const published = revenueDescriptionUsHealthTanf({
    state: [
      "assigned_ca_premium_subsidy",
      "assigned_co_premium_assistance",
      "md_premium_assistance",
      "assigned_nm_premium_assistance",
      "or_healthier_oregon_cost",
      "ct_covered_connecticut",
      "ma_connector_care",
      "nj_njhps",
      "vt_premium_assistance",
      "wa_cascade_care_savings",
      "assigned_ct_temporary_premium_assistance",
      "assigned_nm_puente_health_premium_assistance",
      "assigned_ri_rimap",
    ],
    excluded: ["co_omnisalud"],
    federal: ["assigned_aca_ptc", "basic_health_program"],
  });
  expect(published).toMatch(
    /We count what governments spend on Medicaid, CHIP, the Medicare Savings Programs, ACA premium tax credits, the Basic Health Program, Oregon's Healthier Oregon program and other health programs that states run on their own\. We don't yet model Colorado's OmniSalud program for the people it covers, so we leave it out\. PolicyEngine-US prices each Medicaid enrollee from MACPAC's spending per enrollee in their state and cost group, such as children or adults under 65 who aren't disabled\. It prices enrollees whose Medicare or employer coverage pays first at less, and scales most enrollees' price by their ACA benchmark premium against others in their state and group/,
  );
  expect(published).not.toMatch(/state programs such as/);
  // A later release's premium subsidies have no display name yet.
  expect(
    revenueDescriptionUsHealthTanf({ state: STATE_HEALTH, excluded: [] }),
  ).toMatch(
    /the Basic Health Program, Oregon's Healthier Oregon program and other health programs that states run on their own\. PolicyEngine-US prices/,
  );
  expect(
    revenueDescriptionUsHealthTanf({ state: [], excluded: ["xx_program"] }),
  ).toMatch(
    /ACA premium tax credits and the Basic Health Program\. We leave out state health programs that we don't yet model\. PolicyEngine-US prices/,
  );
  // "other" follows only a program the description has already named.
  expect(
    revenueDescriptionUsHealthTanf({
      state: [],
      excluded: ["co_omnisalud", "xx_program"],
    }),
  ).toMatch(
    /so we leave it out\. We leave out other state health programs that we don't yet model\. PolicyEngine-US prices/,
  );
  expect(revenueDescriptionUsHealthTanf(undefined)).toMatch(
    /ACA premium tax credits and the Basic Health Program\. PolicyEngine-US prices/,
  );
});

test("the descriptions name Extra Help only when the run counts it", () => {
  // policyengine-us 2.222.0 adds Medicare's Part D low-income subsidy, which
  // analysis/health_tanf.py counts as federal; 2.201.4 doesn't price it.
  const withExtraHelp = {
    state: [],
    excluded: [],
    federal: ["assigned_aca_ptc", "basic_health_program", "part_d_lis"],
  };
  expect(revenueDescriptionUsHealthTanf(withExtraHelp)).toMatch(
    /Medicaid, CHIP, the Medicare Savings Programs, Medicare's Extra Help with Part D drug costs, ACA premium tax credits and the Basic Health Program\./,
  );
  expect(federalLineNoteUsHealthTanf(withExtraHelp)).toContain(
    "spends on ACA premium tax credits, the Basic Health Program, Medicare's Extra Help with Part D drug costs, and its matching share",
  );
  const without = {
    state: [],
    excluded: [],
    federal: ["assigned_aca_ptc", "basic_health_program"],
  };
  expect(revenueDescriptionUsHealthTanf(without)).not.toMatch(/Extra Help/);
  expect(federalLineNoteUsHealthTanf(without)).toBe(
    "The payroll band includes employers' state unemployment insurance and other state and local payroll taxes. The health band includes what the federal government spends on ACA premium tax credits, the Basic Health Program, and its matching share of Medicaid, CHIP and the Medicare Savings Programs. Congress sets each state's TANF block grant at a fixed amount, so we charge every change in TANF benefits to the states.",
  );
});

// Baseline totals turn share mode on (src/data/ukShiftSweepData.json carries
// them); these are made up.
const MOCK_BASELINE_TOTALS = {
  national: { fed_income_tax: 2.4e12, employer_payroll_tax: 1.3e12 },
  per_state: {
    CA: {
      household_state_tax_before_refundable_credits: 1.5e11,
      household_refundable_state_tax_credits: 5e9,
      household_state_benefits: 1e10,
    },
  },
};

function withTotals(data) {
  return {
    ...data,
    metadata: {
      ...data.metadata,
      baseline_facts: {
        ...(data.metadata?.baseline_facts ?? {}),
        totals: MOCK_BASELINE_TOTALS,
      },
    },
  };
}

test("share mode shows only for runs that count no health coverage or TANF", () => {
  renderSweep(withTotals(withoutHealthTanf(sweepData)));
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(
    screen.getByRole("radiogroup", { name: /units/i }),
  ).toBeInTheDocument();
  cleanup();

  renderSweep(withTotals(MOCK_HEALTH_TANF_PAYLOAD));
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(
    screen.queryByRole("radiogroup", { name: /units/i }),
  ).not.toBeInTheDocument();
});

function withRevenue(data, revenueAt) {
  return {
    ...data,
    scenarios: data.scenarios.map((scenario) => ({
      ...scenario,
      revenue_change_b: revenueAt(scenario.shift_pct),
      total_rev_change_b: revenueAt(scenario.shift_pct),
    })),
  };
}

test("the revenue summary handles a sweep that never falls or ends early", () => {
  renderSweep(withRevenue(withoutHealthTanf(sweepData), (pct) => pct));
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    /we estimate net government revenue never falls below its baseline and rises by \$100B at a 100% shift\./i,
  );
  // The baseline is the lowest point, so the summary names no low point.
  expect(document.body).not.toHaveTextContent(/its low point|at a 0% shift/i);
  cleanup();

  const toNinety = withRevenue(withoutHealthTanf(sweepData), (pct) => -pct);
  toNinety.scenarios = toNinety.scenarios.filter(
    (scenario) => scenario.shift_pct <= 90,
  );
  renderSweep(toNinety);
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    /we estimate net government revenue falls by \$10B at a 10% shift, by \$50B at a 50% shift and by \$90B at a 90% shift\./i,
  );
});

test("the revenue summary names its low point and where it ends", () => {
  const summaries = [
    // A fall that ends at 80%.
    [
      (pct) => -pct,
      80,
      /we estimate net government revenue falls by \$10B at a 10% shift, by \$50B at a 50% shift and by \$80B at an 80% shift\./i,
    ],
    // A rebound after a low point past 50%, as in the UK sweep.
    [
      (pct) => (pct <= 70 ? -pct : pct - 140),
      100,
      /we estimate net government revenue falls by \$50B at a 50% shift and by \$70B at a 70% shift, its low point\. at a 100% shift, the fall narrows to \$40B\./i,
    ],
    // A recovery above baseline after an early low point.
    [
      (pct) => (pct <= 30 ? -pct : pct - 60),
      100,
      /we estimate net government revenue falls by \$30B at a 30% shift, its low point\. at a 100% shift, it exceeds its baseline by \$40B\./i,
    ],
    // A rise at 50% before a fall to the end.
    [
      (pct) => (pct <= 50 ? pct / 5 : 60 - pct),
      100,
      /we estimate net government revenue rises by \$10B at a 50% shift and falls by \$40B at a 100% shift\./i,
    ],
  ];
  for (const [revenueAt, lastShift, summary] of summaries) {
    const run = withRevenue(withoutHealthTanf(sweepData), revenueAt);
    run.scenarios = run.scenarios.filter(
      (scenario) => scenario.shift_pct <= lastShift,
    );
    renderSweep(run);
    fireEvent.click(
      screen.getByRole("radio", { name: /net government revenue change/i }),
    );
    expect(document.body).toHaveTextContent(summary);
    cleanup();
  }
});

test("the UK revenue summary names its low point and what moves its total", () => {
  renderSweep(ukSweepData);
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(
    "We estimate net government revenue falls by £115B at a 50% shift and by £130B at a 70% shift, its low point. At a 100% shift, the fall narrows to £79B. We estimate that Income Tax and Capital Gains Tax receipts, taken together, climb at the top of the sweep, while National Insurance receipts keep falling and household benefits keep rising.",
  );
});

test("the old copy survives on a run without health coverage and TANF", () => {
  renderSweep(withoutHealthTanf(sweepData));

  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  expect(document.body).toHaveTextContent(/the benefits band includes tanf\./i);
  expect(document.body).toHaveTextContent(
    /we leave medicaid, chip and tanf out of these figures, apart from massachusetts's tafdc\./i,
  );
  expect(document.body).not.toHaveTextContent(/the health band includes/i);
  // The caveats that come with health coverage and TANF stay out too.
  const healthCaveats = [
    /congress sets each state's tanf block grant/i,
    /immigration status/i,
    /unborn children/i,
    /medicaid with chip funds/i,
  ];
  for (const caveat of healthCaveats) {
    expect(document.body).not.toHaveTextContent(caveat);
  }

  fireEvent.change(screen.getByLabelText(/jurisdiction/i), {
    target: { value: "CA" },
  });
  for (const caveat of healthCaveats) {
    expect(document.body).not.toHaveTextContent(caveat);
  }
});

test("the site's revenue summary names its low point and the health spending at the end, and leaves out corporate tax", () => {
  const row = (pct) =>
    sweepData.scenarios.find((scenario) => scenario.shift_pct === pct);
  const at = (pct) => row(pct).revenue_change_b;
  const billions = (value) =>
    `$${Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: 0 })}B`;
  renderSweep(sweepData);
  fireEvent.click(
    screen.getByRole("radio", { name: /net government revenue change/i }),
  );
  // The site's run counts health coverage, and its fall is deepest at a 90%
  // shift; the sentence on the last shift adds what each level of government
  // spends on health coverage there.
  const lowest = sweepData.scenarios.reduce((low, scenario) =>
    scenario.revenue_change_b <= low.revenue_change_b ? scenario : low,
  );
  expect(lowest.shift_pct).toBe(90);
  expect(document.body).toHaveTextContent(
    `We estimate net government revenue falls by ${billions(at(50))} at a 50% shift and by ${billions(at(90))} at a 90% shift, its low point. At a 100% shift, the fall narrows to ${billions(at(100))}, and the federal government spends ${billions(row(100).federal_health_change_b)} more on health coverage and the states ${billions(row(100).state_health_change_b)} more.`,
  );
  expect(document.body).toHaveTextContent(
    "PolicyEngine-US doesn't model corporate income tax, so these estimates leave out any change in corporate tax revenue.",
  );
});
