// Whether a page gives the income shares of the top 1% and top 0.1%. The US
// pages leave them out until the rerun planned for January 2027, which should
// turn them back on. The US sweep's metadata names no country.
export function showsTopOnePercent(metadata) {
  return metadata?.country_id === "uk";
}
