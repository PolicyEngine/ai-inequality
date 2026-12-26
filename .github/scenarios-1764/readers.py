"""List what the installed policyengine-us reads from each stored part and each labor item.

usage: python readers.py OUT.json   (run it from the repository root)

Searches the package's formulas and parameter lists for the names, and follows household income totals that
add one. The states it lists are the ones whose taxes and benefits can move when only the parts do.
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

#: The totals whose stored parts the lists hold. A scenario sets these itself.
SET_BY_THE_SCENARIO = ("long_term_capital_gains", "partnership_s_corp_income", "taxable_pension_income")


def readers(root, names):
    """``{name: [files]}`` for the formulas and parameter lists under ``root`` that use each name."""
    found = {name: [] for name in names}
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b")
    for folder, ending in (("variables", "*.py"), ("parameters", "*.yaml")):
        for path in sorted((root / folder).rglob(ending)):
            text = "\n".join(line.split("#")[0] for line in path.read_text().splitlines())
            for name in set(pattern.findall(text)):
                # A variable's own file defines it.
                if path.stem != name:
                    found[name].append(str(path.relative_to(root)))
    return found


def state_of(path):
    match = re.search(r"/gov/(?:states|local)/([a-z]{2})/", "/" + path)
    return match.group(1).upper() if match else None


def followed(root, path):
    """The household total in ``path`` if it is one a scenario doesn't set, else None.

    A total such as public pension income passes a part on to whatever reads the total.
    """
    if not path.startswith("variables/household/income/"):
        return None
    name, text = Path(path).stem, (root / path).read_text()
    computed = re.search(r"^    (adds =|def formula)", text, re.M)
    return name if computed and name not in SET_BY_THE_SCENARIO else None


def summary(root, names):
    files, todo = {}, set(names)
    while todo:
        files.update(readers(root, sorted(todo)))
        todo = {followed(root, p) for paths in files.values() for p in paths} - {None, *files}
    everything = sorted({path for paths in files.values() for path in paths})
    return {
        "states": sorted({state_of(p) for p in everything} - {None}),
        "outside_states": [p for p in everything if state_of(p) is None],
        "files": files,
    }


if __name__ == "__main__":
    import policyengine_us

    from analysis.income_columns import CAPITAL_PARTS, CAPITAL_SUBSETS
    from analysis.labor_inputs import BUSINESS_WAGE_BILLS, WAGE_COMPONENTS, WAGE_DEFERRALS

    package = Path(policyengine_us.__file__).parent
    parts = [p for group in (CAPITAL_PARTS, CAPITAL_SUBSETS) for v in group.values() for p in v]
    result = {
        "parts": summary(package, parts),
        "labor_items": summary(package, WAGE_COMPONENTS + WAGE_DEFERRALS + BUSINESS_WAGE_BILLS),
    }
    with open(sys.argv[1], "w") as handle:
        json.dump(result, handle, indent=2)
    for kind, found in result.items():
        print(f"{kind}: states {found['states']}")
        for path in found["outside_states"]:
            print("  outside the states:", path)
