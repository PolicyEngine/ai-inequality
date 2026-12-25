"""Compare a rerun of the 0% and 10% shifts with the rows a commit saved.

usage: compare.py NEW.json SAVED.json   (exits 1 on any gap over the limit)
Dollar fields (names ending _b) may differ by $0.001 billion; other numbers by one part in a million or 1e-9.
"""
import json
import sys

new, saved = (json.load(open(p)) for p in sys.argv[1:3])
gaps, seen = [], 0


def walk(path, name, a, b):
    global seen
    if isinstance(b, dict):
        for k, v in b.items():
            if not isinstance(a, dict) or k not in a:
                gaps.append((path + "/" + str(k), "missing", ""))
            else:
                walk(f"{path}/{k}", k if str(k).endswith("_b") or not name.endswith("_b") else name, a[k], v)
        for k in set(a if isinstance(a, dict) else ()) - set(b):
            print("new field", path + "/" + str(k))
    elif isinstance(b, list):
        if not isinstance(a, list) or len(a) != len(b):
            gaps.append((path, "length", ""))
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                walk(f"{path}[{i}]", name, x, y)
    elif isinstance(b, (int, float)) and not isinstance(b, bool):
        seen += 1
        limit = 1e-3 if name.endswith("_b") else max(1e-9, 1e-6 * abs(b))
        if not isinstance(a, (int, float)) or not abs(a - b) <= limit:
            gaps.append((path, a, b))
    elif a != b:
        gaps.append((path, a, b))


rows = {r["shift_pct"]: r for r in saved["scenarios"]}
got = {r["shift_pct"]: r for r in new["scenarios"]}
assert sorted(got) == [0, 10], sorted(got)
for level, row in got.items():
    walk(f"{level}%", "", row, rows[level])
walk("facts", "", new["metadata"]["baseline_facts"], {
    k: v for k, v in saved["metadata"]["baseline_facts"].items() if k != "decile_impacts"})
for where, a, b in gaps[:200]:
    print("GAP", where, a, b)
print(f"{seen} numbers compared, {len(gaps)} gaps")
sys.exit(1 if gaps or seen < 100 else 0)
