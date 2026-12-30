import { Children } from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { moneyAxis } from "../charts/billions";
import us from "../data/shiftSweepData.json";
import uk from "../data/ukShiftSweepData.json";
import revenueLines from "../data/revenueLines.json";
import ShiftSweep, { decompositionCharts } from "./ShiftSweep";
import { healthCoverageCopy, linesAt } from "./healthCoverageCopy";
import Approach from "./Approach";
import BaselineDistributionSummary from "./BaselineDistributionSummary";

// Read the value axis before Recharts hides ticks to fit the viewport.
vi.mock("recharts", async (load) => {
  const charts = await load();
  return {
    ...charts,
    ResponsiveContainer: ({ children, id }) => {
      const axis = id === "chart-state-exposure" ? charts.XAxis : charts.YAxis;
      const { ticks, tickFormatter } = Children.toArray(children.props.children)
        .find((child) => child.type === axis).props;
      return (
        <output data-ticks={JSON.stringify(ticks)}>
          {ticks.map(tickFormatter).join(" ")}
        </output>
      );
    },
  };
});

function checkLabels(unit) {
  const axes = document.querySelectorAll("output");
  expect(axes.length).toBeGreaterThan(0);
  for (const axis of axes) {
    const ticks = JSON.parse(axis.dataset.ticks);
    const labels = axis.textContent.split(" ");
    expect(new Set(labels).size).toBe(ticks.length);
    for (const [i, label] of labels.entries()) {
      expect(label).toContain(unit);
      const value = Number(label.replace(/[$£B%]/g, ""));
      expect(value).toBeCloseTo(ticks[i], 10);
    }
  }
}

test.each([["$", us], ["£", uk]])("labels each sweep tick in %s", (symbol, data) => {
  render(<MemoryRouter><ShiftSweep sweepData={data} /></MemoryRouter>);
  for (const button of within(screen.getByRole("radiogroup", { name: "Measure" })).getAllByRole("radio")) {
    fireEvent.click(button);
    if (/revenue/i.test(button.textContent)) break;
    const gini = /Gini/.test(button.textContent);
    const axis = document.querySelector("output");
    const ticks = JSON.parse(axis.dataset.ticks);
    expect(axis.textContent.split(" ")).toEqual(
      ticks.map((tick) => gini ? String(tick) : `${Number((tick * 100).toFixed(10))}%`),
    );
  }
  checkLabels(symbol);
  if (data === us) {
    const select = screen.getByLabelText("Jurisdiction");
    expect(select.options).toHaveLength(52);
    for (const option of select.options) {
      fireEvent.change(select, { target: { value: option.value } });
      checkLabels(symbol);
    }
  }
  const units = screen.queryByRole("radiogroup", { name: "Units" });
  for (const button of units ? within(units).getAllByRole("radio") : [null]) {
    if (button) fireEvent.click(button);
    for (const group of screen.getAllByRole("radiogroup", { name: "Shift percentage" })) {
      for (const shift of within(group).getAllByRole("radio")) {
        fireEvent.click(shift);
        checkLabels(button?.textContent.startsWith("%") ? "%" : symbol);
      }
    }
  }
});

test("money ticks use consistent precision across zero", () => {
  for (const step of [1, 0.1, 0.05]) {
    const ticks = [-step, 0, step];
    const digits = step === 1 ? 0 : step === 0.1 ? 1 : 2;
    expect(ticks.map(moneyAxis(ticks))).toEqual([
      `-$${step.toFixed(digits)}B`, `$${(0).toFixed(digits)}B`, `+$${step.toFixed(digits)}B`,
    ]);
  }
});

test("the state income and use tax band matches California's revenue line", () => {
  const ca = decompositionCharts(us).find((chart) => chart.name === "CA");
  const band = ca.buckets.find(({ label }) => label.includes("income and use taxes"));
  for (const line of revenueLines.lines) {
    const row = ca.rows.find(({ shift }) => shift === line.shift_pct);
    expect(row[band.key]).toBeCloseTo(line.california_income_and_use_tax_change_b, 5);
  }
});

test.each([
  [-2, 3, "raises household market income by $2B and lowers net revenue by $3B"],
  [0, -3, "leaves household market income unchanged and raises net revenue by $3B"],
  [2, 0, "lowers household market income by $2B and leaves net revenue unchanged"],
])("describes market and revenue costs of %s and %s", (marketIncomeCostB, revenueCostB, text) => {
  const tilt = { name: "Rapid", year: 2030, marketIncomeCostB, revenueCostB, tiltedRevenueB: 0 };
  render(
    <MemoryRouter>
      <ShiftSweep forecastBand={{ markers: [], maxPct: 1, tilt }} />
    </MemoryRouter>,
  );
  expect(document.body).toHaveTextContent(text);
  expect(document.body).toHaveTextContent("leaving revenue unchanged");
});

test("health captions follow each revenue and spending change independently", () => {
  const line = {
    ...linesAt(revenueLines, 10),
    federal_health_change_b: -12,
    state_health_change_b: 10,
    additional_medicare_tax_change_b: 0,
    employee_state_payroll_tax_change_b: 11,
    local_occupational_tax_change_b: 1,
    total_rev_change_b: 20,
    california_income_and_use_tax_change_b: -15,
    california_net_counting_health_change_b: -5,
  };
  const copy = healthCoverageCopy({ ...revenueLines, lines: [line] });
  expect(copy.section.intro).toContain("spending in the model falls");
  expect(copy.revenueByGovernment.title).toContain("falls $12 billion for the federal government and rises $10 billion for the states");
  expect(copy.revenueByGovernment.footnote).toContain("Medicare Tax, which stays unchanged");
  expect(copy.revenueByGovernment.footnote).toContain("occupations, which rise $12 billion");
  expect(copy.revenueByGovernment.footnote).toContain("net revenue rises $20 billion");
  expect(copy.california.title).toContain("falls $15 billion, and health and benefit spending falls $10 billion");
});

test("the baseline explains why losses do not receive shifted income", () => {
  render(<BaselineDistributionSummary />);
  expect(document.body).toHaveTextContent(
    "We set capital losses to zero because the shift adds income in proportion to positive capital income.",
  );
});

test("the approach counts growth paths in the US and includes the UK baseline", () => {
  const { rerender } = render(<Approach />);
  expect(screen.getByText("Growth scenarios").previousElementSibling).toHaveTextContent(/^3$/);
  rerender(<Approach countryKey="uk" />);
  expect(screen.getByText("Income-shift levels, including today's baseline").previousElementSibling)
    .toHaveTextContent(/^11$/);
});
