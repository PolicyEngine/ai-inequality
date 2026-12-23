"""Extract the Budget Lab's full-year income changes from their result workbook.

The Budget Lab's published grid (``yale_publishable_2030*.xlsx``) reports
changes in fiscal-year 2030 receipts. Their other result workbook,
``results/aggregates/ai_fiscal_2030_latest.xlsx`` in AI-Fiscal, also holds
pre-tax and after-tax income for the full year on its ``income_deltas`` sheet.
Their difference is income tax net of refundable credits for the full year,
which ``reconcile_budget_lab.py`` sets beside our full-year estimates.

This script copies that sheet, and the workbook's fiscal-year receipts, into
one small JSON file per release. The receipts show that both workbooks come
from the same model run: ``reconcile_budget_lab.load_theirs`` checks them
against the published grid. The script refuses a workbook that is not the
pinned git blob.

Usage, after downloading the workbook from the URL ``SOURCES`` gives:
    python analysis/extract_budget_lab_income.py v1.0.1 ai_fiscal_2030_latest.xlsx
    python analysis/extract_budget_lab_income.py v1.0.1 ai_fiscal_2030_latest.xlsx --check
"""

import argparse
import hashlib
import io
import json
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")

REPOSITORY = "https://github.com/Budget-Lab-Yale/AI-Fiscal"
WORKBOOK = "results/aggregates/ai_fiscal_2030_latest.xlsx"

#: Each release's commit, and the workbook's git blob at that commit.
SOURCES = {
    "v1.0.0": {
        "commit": "7e6335fb2e63d5ce9c2f7a9e7a9a9ec5a0d26f30",
        "git_blob": "9afbb90440e0443202553356fb32e5fa4d3a6937",
        "file": "budget_lab_income_2030_v100.json",
    },
    "v1.0.1": {
        "commit": "2190fe15b66b47ed00fe8df53497f11128ecc46b",
        "git_blob": "c104f98e74f4e7aeaef2f75665aa36775345350f",
        "file": "budget_lab_income_2030_v101.json",
    },
}

RECEIPTS = (
    "revenues_income_tax",
    "outlays_tax_credits",
    "revenues_payroll_tax",
    "total",
)
INCOME_TYPES = ("pretax", "aftertax")


def git_blob(content):
    """The id git gives a file with these bytes."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def _rows(workbook, name):
    sheet = workbook[name]
    sheet.reset_dimensions()  # the workbook records each sheet's size wrongly
    rows = sheet.iter_rows(values_only=True)
    header = next(rows)
    return [dict(zip(header, row)) for row in rows]


def _cells(rows, kind, kinds):
    """{scenario: {kind: row}}, with every scenario holding every kind once."""
    cells = {}
    for row in rows:
        if row[kind] not in kinds:
            continue
        cell = cells.setdefault(row["scenario_id"], {})
        if row[kind] in cell:
            raise ValueError(f"{row['scenario_id']}: {row[kind]} appears twice")
        cell[row[kind]] = row
    for scenario, cell in cells.items():
        if set(cell) != set(kinds):
            raise ValueError(f"{scenario}: expected {kinds}, found {sorted(cell)}")
    return cells


def extract(content, version):
    """The extract for one release, from the workbook's bytes."""
    import openpyxl

    source = SOURCES[version]
    blob = git_blob(content)
    if blob != source["git_blob"]:
        raise ValueError(
            f"{version}: expected git blob {source['git_blob']}, got {blob}"
        )
    workbook = openpyxl.load_workbook(
        io.BytesIO(content), data_only=True, read_only=True
    )
    info = {row["field"]: row["value"] for row in _rows(workbook, "run_info")}
    income = _cells(_rows(workbook, "income_deltas"), "income_type", INCOME_TYPES)
    receipts = _cells(_rows(workbook, "revenue_deltas"), "instrument", RECEIPTS)
    if set(income) != set(receipts):
        raise ValueError(f"{version}: the two sheets list different scenarios")
    return {
        "source": {
            "repository": REPOSITORY,
            "license": "MIT, Copyright (c) 2026 The Budget Lab at Yale",
            "version": version,
            "commit": source["commit"],
            "path": WORKBOOK,
            "url": f"{REPOSITORY}/blob/{source['commit']}/{WORKBOOK}",
            "git_blob": blob,
            "workbook_generated": info["Generated"],
            "tax_simulator_vintage": info["Tax-Simulator vintage"],
            "extracted_by": "analysis/extract_budget_lab_income.py",
        },
        "units": "billions of dollars",
        "full_year_income": {
            "what": (
                "Sheet income_deltas. Calendar-year 2030 income of everyone but "
                "dependents. pretax is expanded income; aftertax is pretax less "
                "individual income tax net of refundable credits."
            ),
            "cells": {
                scenario: {
                    kind: {
                        key: cell[kind][key]
                        for key in ("baseline", "counterfactual", "delta")
                    }
                    for kind in INCOME_TYPES
                }
                for scenario, cell in sorted(income.items())
            },
        },
        "fiscal_year_receipts": {
            "what": (
                "Sheet revenue_deltas, column delta. Change in fiscal-year 2030 "
                "receipts, equal to the published grid's."
            ),
            "cells": {
                scenario: {kind: cell[kind]["delta"] for kind in RECEIPTS}
                for scenario, cell in sorted(receipts.items())
            },
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("version", choices=sorted(SOURCES))
    parser.add_argument("workbook")
    parser.add_argument(
        "--check", action="store_true", help="compare with the committed extract"
    )
    parser.add_argument("--output", help="default: the committed extract's path")
    args = parser.parse_args(argv)

    with open(args.workbook, "rb") as fh:
        text = json.dumps(extract(fh.read(), args.version), indent=1) + "\n"
    path = args.output or os.path.join(OUT, SOURCES[args.version]["file"])
    if args.check:
        with open(path) as fh:
            if fh.read() != text:
                print(f"{path} is not what {args.workbook} gives")
                return 1
        print(f"{path} matches {args.workbook}")
        return 0
    with open(path, "w") as fh:
        fh.write(text)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
