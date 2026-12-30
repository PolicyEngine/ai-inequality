import React, { useState, useMemo } from "react";
import { IconBulb } from "@tabler/icons-react";
import {
  POLICYENGINE_US_SNAPSHOT,
  formatReleaseMonth,
  policyengineUsSourceUrl,
} from "../utils/policyengineUsSource";
import {
  cardForCategory,
  counted,
  formulaSourceUrl,
} from "../utils/upratingTable";
import { useUpratingTable } from "../utils/useUpratingTable";

const INCOME_CARD = "income-by-source";
const isIncomeCategory = (category) =>
  cardForCategory(category).id === INCOME_CARD;
// The filter's value for all categories. No group is named "", since a row
// with no category groups under "Unknown", so the value can't pick one.
const ALL_CATEGORIES = "";

// A parent that already loaded the table hands it over as `table`, so the
// page fetches it once; on its own, the viewer loads it.
function UpratingViewer({ table }) {
  const loaded = useUpratingTable({ enabled: !table });
  const { rows, loading, error } = table ?? loaded;
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedCategory, setSelectedCategory] = useState(ALL_CATEGORIES);
  const [expandedCategory, setExpandedCategory] = useState(null);

  const data = useMemo(
    () =>
      rows.map((row) => ({
        ...row,
        sourceUrl: policyengineUsSourceUrl(row),
        formulaUrl: formulaSourceUrl(row),
      })),
    [rows],
  );

  // Each category's rows, in a Map: on a plain object, a category such as
  // "constructor" or "__proto__" would find a key from Object.prototype.
  const groupedData = useMemo(() => {
    const grouped = new Map();
    data.forEach((row) => {
      const category = row.uprating_category || "Unknown";
      if (!grouped.has(category)) {
        grouped.set(category, { parameters: [], variables: [] });
      }
      const group = grouped.get(category);
      if (row.type === "parameter") {
        group.parameters.push(row);
      } else if (row.type === "variable") {
        group.variables.push(row);
      }
    });

    return grouped;
  }, [data]);

  const categories = useMemo(() => {
    // Income-by-source categories first, then by row count.
    return [...groupedData.keys()].sort((a, b) => {
      const aIsIncome = isIncomeCategory(a);
      const bIsIncome = isIncomeCategory(b);

      if (aIsIncome && !bIsIncome) return -1;
      if (!aIsIncome && bIsIncome) return 1;

      const aGroup = groupedData.get(a);
      const bGroup = groupedData.get(b);
      const aTotal = aGroup.parameters.length + aGroup.variables.length;
      const bTotal = bGroup.parameters.length + bGroup.variables.length;
      return bTotal - aTotal;
    });
  }, [groupedData]);

  const filteredData = useMemo(() => {
    let filtered = groupedData;

    // A selection the table lacks, kept while a table loads or not yet cleared
    // by the reset below, picks no group, so search and the counts read only
    // groups the table holds.
    if (
      selectedCategory !== ALL_CATEGORIES &&
      groupedData.has(selectedCategory)
    ) {
      filtered = new Map([
        [selectedCategory, groupedData.get(selectedCategory)],
      ]);
    }

    if (searchTerm) {
      const result = new Map();
      filtered.forEach((group, category) => {
        const allRows = [...group.parameters, ...group.variables];
        const matchingRows = allRows.filter((row) => {
          const searchLower = searchTerm.toLowerCase();
          return (
            row.path?.toLowerCase().includes(searchLower) ||
            row.description?.toLowerCase().includes(searchLower) ||
            row.uprating?.toLowerCase().includes(searchLower)
          );
        });
        if (matchingRows.length > 0) {
          result.set(category, {
            parameters: matchingRows.filter((r) => r.type === "parameter"),
            variables: matchingRows.filter((r) => r.type === "variable"),
          });
        }
      });
      return result;
    }

    return filtered;
  }, [groupedData, selectedCategory, searchTerm]);

  const totalCounts = useMemo(() => {
    let parameters = 0;
    let variables = 0;
    filteredData.forEach((group) => {
      parameters += group.parameters.length;
      variables += group.variables.length;
    });
    return { parameters, variables, total: parameters + variables };
  }, [filteredData]);

  const datasetCounts = useMemo(
    () => ({
      parameters: data.filter((row) => row.type === "parameter").length,
      variables: data.filter((row) => row.type === "variable").length,
    }),
    [data],
  );

  if (loading) {
    return (
      <div className="section" style={{ textAlign: "center", padding: "3rem" }}>
        <p>Loading the uprating table…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="section" style={{ textAlign: "center", padding: "3rem" }}>
        <p style={{ color: "var(--text-error)" }}>
          Error loading data: {error}
        </p>
      </div>
    );
  }

  // When a loaded table drops the selected category, the filter goes back to
  // "All categories" and stays there if a later table brings the category
  // back. While a table loads, the viewer returns above and keeps the choice.
  if (
    selectedCategory !== ALL_CATEGORIES &&
    !groupedData.has(selectedCategory)
  ) {
    setSelectedCategory(ALL_CATEGORIES);
  }

  return (
    <div id="uprating-viewer" className="section section-alt">
      <h2>
        Parameter files and variables that{" "}
        <span style={{ whiteSpace: "nowrap" }}>PolicyEngine-US</span> uprates
      </h2>
      <p
        style={{
          textAlign: "center",
          maxWidth: "800px",
          margin: "0 auto 1rem",
          fontSize: "1.1rem",
        }}
      >
        Explore the values that PolicyEngine-US{" "}
        {POLICYENGINE_US_SNAPSHOT.version} (
        {formatReleaseMonth(POLICYENGINE_US_SNAPSHOT.date)}) grows over time
        with indexes and projections, in{" "}
        <strong>{datasetCounts.parameters} parameter files</strong> and{" "}
        <strong>{datasetCounts.variables} input variables</strong>.
      </p>
      <div
        style={{
          textAlign: "center",
          marginBottom: "2rem",
          padding: "1rem",
          backgroundColor: "var(--warm-neutral)",
          borderRadius: "8px",
          maxWidth: "800px",
          margin: "0 auto 2rem",
        }}
      >
        <p
          style={{
            margin: 0,
            fontWeight: "500",
            display: "flex",
            alignItems: "flex-start",
            gap: "0.5rem",
          }}
        >
          <IconBulb
            size={20}
            stroke={1.5}
            style={{ flexShrink: 0, marginTop: "2px" }}
          />
          <span>
            PolicyEngine-US grows wages, capital gains, Social Security benefits
            and most other incomes in its microdata with CBO's projections. AI
            could speed or slow the growth of those incomes, or shift income
            from wages to capital.
          </span>
        </p>
      </div>

      {/* Search and Filter Controls */}
      <div
        style={{
          maxWidth: "800px",
          margin: "0 auto 2rem",
          display: "flex",
          flexDirection: "column",
          gap: "1rem",
        }}
      >
        <input
          type="text"
          placeholder="Search by parameter name, path, or description..."
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          style={{
            padding: "0.75rem 1rem",
            fontSize: "1rem",
            border: "2px solid var(--border)",
            borderRadius: "8px",
            width: "100%",
          }}
        />

        <div style={{ display: "flex", gap: "1rem", alignItems: "center" }}>
          <label htmlFor="category-filter" style={{ fontWeight: "500" }}>
            Filter by category:
          </label>
          <select
            id="category-filter"
            value={selectedCategory}
            onChange={(e) => setSelectedCategory(e.target.value)}
            style={{
              padding: "0.5rem 1rem",
              fontSize: "1rem",
              border: "2px solid var(--border)",
              borderRadius: "8px",
              flex: 1,
              // Lets the select shrink below its longest option on a phone.
              minWidth: 0,
            }}
          >
            <option value={ALL_CATEGORIES}>
              All categories ({data.length} total)
            </option>
            {categories.map((category) => {
              const group = groupedData.get(category);
              const total = group.parameters.length + group.variables.length;
              return (
                <option key={category} value={category}>
                  {category} ({total})
                </option>
              );
            })}
          </select>
        </div>

        <p
          style={{
            textAlign: "center",
            color: "var(--muted-foreground)",
            fontSize: "0.95rem",
            // The summary repeats the search, which can be a long path.
            overflowWrap: "anywhere",
          }}
        >
          Showing {counted(totalCounts.total, "item")} (
          {counted(totalCounts.parameters, "parameter file")},{" "}
          {counted(totalCounts.variables, "variable")})
          {searchTerm && ` matching "${searchTerm}"`}
        </p>
      </div>

      {/* Grouped Parameter Display */}
      <div className="grid">
        {[...filteredData].map(([category, group]) => {
          const allItems = [...group.parameters, ...group.variables];
          const isExpanded = expandedCategory === category;
          const isIncome = isIncomeCategory(category);

          return (
            <div
              key={category}
              className={`card ${isExpanded ? "expanded" : ""}`}
              onClick={() => setExpandedCategory(isExpanded ? null : category)}
              style={{
                cursor: "pointer",
                border: isIncome ? "2px solid var(--color-warning)" : undefined,
                backgroundColor: isIncome ? "var(--warm-neutral)" : undefined,
              }}
            >
              <h3
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <span>{category}</span>
                <span
                  style={{
                    fontSize: "0.85rem",
                    color: "var(--primary)",
                    fontWeight: "normal",
                    display: "flex",
                    alignItems: "center",
                    gap: "0.5rem",
                  }}
                >
                  <span>
                    {group.parameters.length}p {group.variables.length}v
                  </span>
                  <span style={{ fontSize: "1.2rem" }}>
                    {isExpanded ? "▼" : "▶"}
                  </span>
                </span>
              </h3>

              {isExpanded && (
                <div
                  style={{ marginTop: "1rem" }}
                  onClick={(e) => e.stopPropagation()}
                >
                  <div
                    style={{
                      maxHeight: "400px",
                      overflowY: "auto",
                      border: "1px solid var(--border)",
                      borderRadius: "4px",
                      padding: "1rem",
                    }}
                  >
                    {allItems.slice(0, 50).map((param, idx) => (
                      <div
                        key={idx}
                        data-uprating-item={param.path}
                        style={{
                          marginBottom: "1rem",
                          paddingBottom: "1rem",
                          borderBottom:
                            idx < allItems.length - 1
                              ? "1px solid var(--border)"
                              : "none",
                        }}
                      >
                        <div
                          style={{
                            fontFamily: "monospace",
                            fontSize: "0.85rem",
                            color: "var(--foreground)",
                            marginBottom: "0.25rem",
                            display: "flex",
                            // On a phone, the type moves below a long path,
                            // and the path breaks between any two characters.
                            flexWrap: "wrap",
                            gap: "0.25rem 0.5rem",
                            justifyContent: "space-between",
                            alignItems: "center",
                          }}
                        >
                          <strong style={{ overflowWrap: "anywhere" }}>
                            {param.path}
                          </strong>
                          <span
                            style={{
                              fontSize: "0.75rem",
                              padding: "0.125rem 0.375rem",
                              borderRadius: "4px",
                              backgroundColor:
                                param.type === "variable"
                                  ? "var(--color-blue-100)"
                                  : "var(--secondary)",
                              color:
                                param.type === "variable"
                                  ? "var(--color-blue-700)"
                                  : "var(--color-gray-700)",
                            }}
                          >
                            {param.type}
                          </span>
                        </div>
                        {param.description && (
                          <div
                            style={{
                              fontSize: "0.9rem",
                              color: "var(--muted-foreground)",
                              marginBottom: "0.25rem",
                              // A description can name a parameter path.
                              overflowWrap: "anywhere",
                            }}
                          >
                            {param.description}
                          </div>
                        )}
                        <div
                          style={{
                            fontSize: "0.85rem",
                            color: "var(--muted-foreground)",
                            marginTop: "0.25rem",
                          }}
                        >
                          Uprating:{" "}
                          <code style={{ overflowWrap: "anywhere" }}>
                            {param.uprating}
                          </code>
                        </div>
                        {param.sourceUrl && (
                          <a
                            href={param.sourceUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            style={itemLinkStyle}
                            onClick={(e) => e.stopPropagation()}
                          >
                            View source →
                          </a>
                        )}
                        {param.formulaUrl && (
                          <a
                            href={param.formulaUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            style={{ ...itemLinkStyle, marginLeft: "1rem" }}
                            onClick={(e) => e.stopPropagation()}
                          >
                            View formula →
                          </a>
                        )}
                      </div>
                    ))}
                    {allItems.length > 50 && (
                      <p
                        style={{
                          textAlign: "center",
                          color: "var(--muted-foreground)",
                          fontSize: "0.9rem",
                          marginTop: "1rem",
                        }}
                      >
                        Showing first 50 of {allItems.length} items. Use search
                        to narrow results.
                      </p>
                    )}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {filteredData.size === 0 && (
        <p
          style={{
            textAlign: "center",
            color: "var(--muted-foreground)",
            fontSize: "1.1rem",
            marginTop: "2rem",
          }}
        >
          No parameter file or variable matches your search.
        </p>
      )}

      <div
        className="card"
        style={{ marginTop: "2rem", backgroundColor: "var(--color-blue-50)" }}
      >
        <h3>How PolicyEngine-US grows these values</h3>
        <p>
          PolicyEngine-US grows most parameters with the index their file names,
          starting from the latest value in the file. For some, such as the family
          HSA contribution limit, it starts from the amount in the statute instead.
          Many files also set a rounding rule. The family HSA limit rounds to
          the nearest $50. For
          amounts such as the Social Security payroll tax cap, the explorer
          also links to the formula in <code>uprating_extensions.py</code>.
        </p>
        <p style={{ marginTop: "1rem" }}>
          By default, PolicyEngine-US grows dollar inputs that name no index with CBO&apos;s
          projection of adjusted gross income per person. It grows an input that
          names a national total, such as the IRS&apos;s total of wages, with
          that total per person. It holds a few inputs flat, such as federal
          student loan balances and past unemployment insurance wages.
        </p>
      </div>
    </div>
  );
}

const itemLinkStyle = {
  fontSize: "0.85rem",
  color: "var(--primary)",
  textDecoration: "none",
  marginTop: "0.5rem",
  display: "inline-block",
};

UpratingViewer.displayName = "UpratingViewer";

export default UpratingViewer;
