"""Put the five jobs' totals in one file and one page. usage: python report.py FOLDER OUT.json OUT.md

Exits 1 if a job's file is missing, a job differed from the study's run, or the jobs' baselines differ.
"""
import glob
import json
import sys

LABELS = ("baseline", "Rapid / shares fixed", "Rapid / proportional", "Rapid / compressive", "Rapid / expansive")


def cell(value):
    if value is None:
        return "-"
    return f"{value:,}" if isinstance(value, int) else str(value)


def lines(name, value, depth=2):
    """A heading and a table for each block of rows that share columns."""
    if not isinstance(value, dict):
        return [f"- {name.replace('_', ' ')}: {cell(value)}"]
    if "withheld" in value:
        return [f"- {name.replace('_', ' ')}: withheld, {value['withheld']}"]
    out = ["", f"{'#' * min(depth, 5)} {name.replace('_', ' ')}", ""]
    if "note" in value:
        out += [value["note"], ""]
    table = {k: v for k, v in value.items() if isinstance(v, dict) and all(not isinstance(x, dict) for x in v.values())}
    table = {k: v for k, v in table.items() if "withheld" not in v}
    if table:
        columns = list(dict.fromkeys(c for row in table.values() for c in row))
        out += ["| | " + " | ".join(c.replace("_", " ") for c in columns) + " |", "|---" * (len(columns) + 1) + "|"]
        out += [f"| {k} | " + " | ".join(cell(row.get(c)) for c in columns) + " |" for k, row in table.items()]
        out += [""]
    for key, item in value.items():
        if key != "note" and key not in table:
            out += lines(key, item, depth + 1)
    return out


def main(folder, out_json, out_md):
    docs = {}
    for path in glob.glob(f"{folder}/**/diagnosis.json", recursive=True):
        with open(path) as f:
            doc = json.load(f)
        docs[doc["label"]] = doc
    failures = [f"no result for {label}" for label in LABELS if label not in docs]
    for label, doc in docs.items():
        failures += doc["differences_from_the_study"]
        if doc["baseline"] != next(iter(docs.values()))["baseline"]:
            failures.append(f"{label}'s baseline differs from {next(iter(docs))}'s")
    page = ["# Health spending in the Rapid scenarios, 2030"]
    if docs:
        first = next(iter(docs.values()))
        page += ["", f"Compared with {first['source']['run']}. Dollars in billions; averages in dollars a year."]
        page += lines("baseline", first["baseline"])
    for label in LABELS[1:]:
        if label in docs:
            page += lines(label, docs[label]["change"])
    page += ["", "## Check", ""] + ([f"- FAIL {f}" for f in failures] or ["- Every total matches the study's run."])
    with open(out_md, "w") as f:
        f.write("\n".join(page) + "\n")
    with open(out_json, "w") as f:
        json.dump({label: docs[label] for label in LABELS if label in docs}, f, indent=1)
        f.write("\n")
    print("\n".join(failures) or "CHECK PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
