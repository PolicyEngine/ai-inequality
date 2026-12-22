"""Check the first two units of the v1.0.0 run before the rest starts.

usage: check_gate.py CHECKPOINT ARCHIVE
1. The baseline row must equal the archived July run's baseline (same engine,
   data and accounting; the scenario code change doesn't touch it).
2. The first scenario row (the stored-input labor shock's first real
   simulation) must be finite, keep the archived inputs, and land near the
   archived row. The shock fix (#89) is meant to move it, so its differences
   are printed and only a large one fails.
"""
import json
import math
import sys

checkpoint, archive = sys.argv[1:3]
with open(checkpoint) as f:
    records = [json.loads(line) for line in f if line.strip()]
with open(archive) as f:
    old = json.load(f)

payloads = {}
for r in records:
    key = r.get("key") or r.get("unit")
    payloads[key] = next(v for k, v in r.items() if isinstance(v, dict))
base = [p for k, p in payloads.items() if k.startswith("baseline")]
rows = [p for k, p in payloads.items() if not k.startswith("baseline")]
fail = []
if len(base) != 1 or len(rows) < 1:
    sys.exit(f"want one baseline and at least one scenario unit; keys: {list(payloads)}")


def walk(a, b, path=""):
    if isinstance(b, dict):
        for k in b:
            if k not in a:
                yield f"{path}.{k}", None, b[k]
            else:
                yield from walk(a[k], b[k], f"{path}.{k}")
    elif isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from walk(x, y, f"{path}[{i}]")
        if len(a) != len(b):
            yield f"{path}.len", len(a), len(b)
    else:
        yield path, a, b


worst = 0.0
for path, a, b in walk(base[0]["row"], old["baseline"]):
    if isinstance(b, (int, float)) and not isinstance(b, bool):
        if a is None:
            fail.append(f"baseline{path} missing")
            continue
        gap = abs(a - b) / max(abs(b), 1e-12)
        worst = max(worst, gap)
        if gap > 1e-6:
            fail.append(f"baseline{path}: {a} against the archive's {b}")
    elif a != b:
        fail.append(f"baseline{path}: {a!r} against the archive's {b!r}")
print(f"baseline: worst relative gap {worst:.2e}")
fp = base[0]["metadata"]["runtime_fingerprint"]["digest"]
print("runtime digest", fp)
if fp != old["metadata"]["runtime_fingerprint"]["digest"]:
    fail.append(f"runtime digest {fp} differs from the archive's")
sha = base[0]["metadata"]["certified_data_artifact_sha256"]
if sha != old["metadata"]["certified_data_artifact_sha256"]:
    fail.append(f"data sha {sha} differs from the archive's")

row = rows[0].get("row", rows[0])
label = row["scenario"]["label"]
match = [r for r in old["scenarios"] if r["scenario"]["label"] == label]
if not match:
    fail.append(f"no archived row for {label}")
else:
    was = match[0]
    for k in ("name", "target_labor_share", "gdp_growth", "labor_growth"):
        if k not in was["scenario"]:
            continue
        new, wanted = row["scenario"].get(k), was["scenario"][k]
        same = (
            math.isclose(new, wanted, rel_tol=1e-9)
            if isinstance(wanted, float) and isinstance(new, (int, float))
            else new == wanted
        )
        if not same:
            fail.append(f"{label} input {k}: {row['scenario'].get(k)} against {was['scenario'][k]}")
    for k, v in was.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            n = row.get(k)
            if n is None or not math.isfinite(n):
                fail.append(f"{label} {k}: {n}")
            elif abs(n - v) > 1e-9:
                print(f"{label} {k}: {v:.6g} -> {n:.6g}")
    gap = abs(row["total_rev_change_b"] - was["total_rev_change_b"])
    if gap > max(5.0, 0.25 * abs(was["total_rev_change_b"])):
        fail.append(f"{label} revenue moved {gap:.1f}B")
print("GATE FAIL:\n" + "\n".join(fail) if fail else "GATE PASS")
sys.exit(1 if fail else 0)
