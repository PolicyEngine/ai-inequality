import { expect, it } from "vitest";
import config from "../../vercel.json";

const direct = "ai-inequality-theta.vercel.app";
const site = "www.policyengine.org";
const base = "/us/ai-inequality";
const ukPage = `${base}/policy-analysis?country=uk`;

function request(host, path) {
  const { pathname, search, searchParams } = new URL(path, `https://${host}`);
  const headers = { "x-forwarded-host": host };
  for (const route of config.routes) {
    const pattern = new RegExp(`^${route.src}$`);
    if (!pattern.test(pathname)) continue;
    const matches = (route.has ?? []).every(({ type, key, value }) => {
      const input = type === "header" ? headers[key] : searchParams.get(key);
      return input != null && new RegExp(`^${value}$`).test(input);
    });
    if (!matches) continue;
    if (route.dest) return { dest: route.dest };
    // Model Vercel's query forwarding on redirects.
    return {
      status: route.status,
      location: pathname.replace(pattern, route.headers.Location) + search,
    };
  }
  return {};
}

it.each([
  ["/", base],
  [base, base],
  [`${base}/policy-analysis`, `${base}/policy-analysis`],
  [`${base}?a=1&b=x%20y`, `${base}?a=1&b=x%20y`],
  [`${base}?country=uk`, "/uk/ai-inequality?country=uk"],
  [ukPage, "/uk/ai-inequality/policy-analysis?country=uk"],
  ["/_next/static/app.js", "/_next/static/app.js"],
])("redirects a direct visit to %s exactly once", (path, target) => {
  const response = request(direct, path);
  expect(response).toEqual({ status: 308, location: `https://${site}${target}` });
  const url = new URL(response.location);
  expect(request(url.host, url.pathname + url.search)).not.toHaveProperty("location");
});

it.each([site, "ai-inequality-preview.vercel.app", `${direct}.example.org`])(
  "leaves pages and assets on %s in place",
  (host) => {
    for (const path of [
      "/",
      base,
      `${base}/policy-analysis`,
      "/_next/static/app.js",
      `${base}/_next/static/app.js`,
    ]) {
      expect(request(host, path)).toEqual({});
    }
    expect(request(host, ukPage)).toEqual({ dest: `${base}/uk/policy-analysis` });
    expect(request(host, `${base}/uk/policy-analysis?country=uk`)).toEqual({});
  },
);
