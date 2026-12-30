// Every sentence of the policy-analysis page's health-coverage section, with
// each number read from src/data/revenueLines.json (analysis/revenue_lines.py
// writes it) and printed by one formatter.
import { billions } from "../charts/billions";

// The shift the titles, captions and footnote quote.
export const QUOTED_SHIFT = 10;

// One shift's stored lines; throws if the file lacks it.
export function linesAt(revenueLines, shift) {
  const line = revenueLines.lines.find((row) => row.shift_pct === shift);
  if (!line) throw new Error(`revenueLines has no ${shift}% shift`);
  return line;
}

// The states' line leaves out workers' state payroll taxes, such as
// California's State Disability Insurance. Where the line not counting health
// coverage is smaller than those taxes' change, its sign is not settled, so
// the caption says "about even" rather than print it.
export function statesAboutEven(line) {
  return (
    Math.abs(line.states_not_counting_health_change_b) <
    Math.abs(line.employee_state_payroll_tax_change_b)
  );
}

const word = (value) => billions(value, { unit: "billion" });

function movement(value, plural = false) {
  if (value === 0) return plural ? "stay unchanged" : "stays unchanged";
  const verb = value > 0 ? "rise" : "fall";
  return `${verb}${plural ? "" : "s"} ${word(value)}`;
}

// The revenue figure's footnote: what neither line counts, so that the two
// lines and the taxes it names add up to the total it closes on. Local income
// taxes, such as New York City's, get a sentence of their own where the run
// models them (policyengine-us 2.x) and they change by LOCAL_INCOME_MIN_B or
// more.
export const LOCAL_INCOME_MIN_B = 0.05;
function revenueFootnote(at) {
  const amt = `the Additional Medicare Tax, which ${movement(at.additional_medicare_tax_change_b)} at a ${QUOTED_SHIFT}% shift`;
  const payroll = `workers' state payroll taxes, such as California's State Disability Insurance, and local taxes on occupations, which ${movement(at.employee_state_payroll_tax_change_b + at.local_occupational_tax_change_b, true)}`;
  const local = at.local_income_tax_before_refundable_credits_change_b;
  const localIncome =
    Number.isFinite(local) && Math.abs(local) >= LOCAL_INCOME_MIN_B
      ? ` Both also leave out local income taxes, such as New York City's, which ${movement(local, true)}.`
      : "";
  return `The federal line includes employers' state and local payroll taxes. Neither line counts ${amt}, or ${payroll}.${localIncome} With those taxes, all governments' net revenue ${movement(at.total_rev_change_b)}.`;
}
const signed = (value) => billions(value, { sign: true });

// The states' line not counting health coverage at one shift, as the caption
// and the tooltip print it: "about even" where statesAboutEven holds, else
// the signed amount.
export function statesNotCounting(line) {
  return statesAboutEven(line)
    ? "about even"
    : signed(line.states_not_counting_health_change_b);
}

export function healthCoverageCopy(revenueLines) {
  const at = linesAt(revenueLines, QUOTED_SHIFT);
  const year = revenueLines.provenance.year;
  const shift = `At a ${QUOTED_SHIFT}% shift`;
  const series = {
    counting: "Counting health coverage",
    notCounting: "Not counting health coverage",
  };
  const californiaTax = at.california_income_and_use_tax_change_b;
  const californiaSpending =
    californiaTax - at.california_net_counting_health_change_b;
  const federal = at.federal_health_change_b;
  const state = at.state_health_change_b;
  const stateChange = state !== 0 && Math.sign(state) === Math.sign(federal)
    ? word(state)
    : movement(state);
  const spending = californiaSpending > 0 && californiaTax >= californiaSpending
    ? `added health and benefit spending takes ${word(californiaSpending)} of it`
    : `health and benefit spending ${movement(californiaSpending)}`;
  const total = federal + state;
  const direction = total === 0 ? "stays unchanged" : total > 0 ? "rises" : "falls";

  return {
    section: {
      heading: "What counting health coverage changes",
      intro: `As the modeled shift moves labor income to capital income, total health spending in the model ${direction}. That spending includes Medicaid, CHIP and ACA premium tax credits, among other programs. The lines counting health coverage subtract each government's share of the ${total > 0 ? "spending added over" : "change in spending from"} the baseline.`,
    },
    revenueByGovernment: {
      title: `${shift}, health spending ${movement(federal)} for the federal government and ${stateChange} for the states`,
      subtitle: `Net revenue change in ${year}, taxes less benefits and excluding corporate taxes, by share of labor income shifted to capital income`,
      panels: {
        federal: "Federal government",
        states: "States combined",
      },
      series,
      captions: {
        federal: `${shift}: ${signed(at.federal_counting_health_change_b)} counting health coverage, ${signed(at.federal_not_counting_health_change_b)} not counting it`,
        states: `${shift}: ${signed(at.states_counting_health_change_b)} counting health coverage, ${statesNotCounting(at)} not counting it`,
      },
      footnote: revenueFootnote(at),
    },
    california: {
      title: `${shift}, California's income and use tax after refundable credits ${movement(californiaTax)}, and ${spending}`,
      subtitle: `Change in California's income and use tax in ${year}, before and after subtracting the state's ${californiaSpending > 0 ? "added" : "change in"} health and benefit spending, by share of labor income shifted to capital income`,
      series: {
        incomeTax: "Income and use tax, after refundable credits",
        net: californiaSpending > 0 ? "Less added health and benefit spending" : "Less change in health and benefit spending",
      },
      footnote: `Neither line counts payroll taxes, such as workers' State Disability Insurance contributions${at.employee_state_payroll_tax_change_b < 0 ? ", which fall with wages" : ""}.`,
    },
  };
}
