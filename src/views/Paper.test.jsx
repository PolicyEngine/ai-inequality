import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import headline from "../../income-shift-paper/_generated/headline.json";
import { billions } from "../charts/billions";
import { PAPER_VERSION } from "../data/paperVersion";
import revenueLines from "../data/revenueLines.json";
import { withBasePath } from "../utils/basePath";
import Paper from "./Paper";

afterEach(() => {
  window.history.replaceState(null, "", "/");
});

test.each(["us", "uk"])(
  "serves the same paper revision from the %s path in the iframe and links",
  (country) => {
    window.history.replaceState(null, "", `/${country}/ai-inequality/paper`);
    render(
      <MemoryRouter initialEntries={["/paper"]}>
        <Paper />
      </MemoryRouter>,
    );

    const title = "The fiscal cost of a labor-to-capital income shift";
    const html = withBasePath(`/paper/web?v=${PAPER_VERSION}`);
    const link = (name) => screen.getByRole("link", { name });
    const frame = screen.getByTitle(title);
    expect(
      screen.getByRole("heading", { name: title, level: 1 }),
    ).toBeVisible();
    expect(document.querySelectorAll("iframe")).toHaveLength(1);
    expect(frame).toHaveAttribute("src", html);
    // Vercel returns 404 for public paths that end in .html.
    expect(frame.getAttribute("src")).not.toMatch(/\.html\b/);
    expect(frame).toHaveAttribute("loading", "lazy");
    expect(frame).toHaveAttribute("referrerpolicy", "same-origin");
    expect(frame).toHaveAttribute(
      "sandbox",
      "allow-same-origin allow-popups allow-popups-to-escape-sandbox",
    );
    expect(link("Open standalone HTML")).toHaveAttribute("href", html);
    expect(link("Open the paper in a new page")).toHaveAttribute("href", html);
    expect(link("Download PDF")).toHaveAttribute(
      "href",
      withBasePath(`/paper/web/index.pdf?v=${PAPER_VERSION}`),
    );
    expect(link("Download PDF")).toHaveAttribute("download");
    expect(link("Code and data")).toHaveAttribute(
      "href",
      "https://github.com/PolicyEngine/ai-inequality",
    );
    expect(link("Live analysis")).toHaveAttribute(
      "href",
      withBasePath(
        country === "uk" ? "/policy-analysis?country=us" : "/policy-analysis",
      ),
    );
  },
);

test("summarizes the paper's own split, not the interactive page's lines", () => {
  render(
    <MemoryRouter initialEntries={["/paper"]}>
      <Paper />
    </MemoryRouter>,
  );
  const summary = screen.getByText(/in net revenue, counting health coverage/);
  const text = summary.textContent.replace(/\s+/g, " ");
  const amount = (value, options) =>
    billions(value, { unit: "billion", ...options });
  expect(text).toContain(`governments would lose ${amount(headline.total_b)}`);
  expect(text).toContain(
    `the federal government would lose ${amount(headline.federal_b)}`,
  );
  expect(text).toContain(
    `the states would lose ${amount(headline.states_b, { precision: 1 })}`,
  );
  expect(text).toContain(`California would gain ${amount(headline.california_b)}`);
  const line = revenueLines.lines.find((row) => row.shift_pct === 10);
  expect(text).not.toContain(
    amount(line.california_net_counting_health_change_b),
  );
});
