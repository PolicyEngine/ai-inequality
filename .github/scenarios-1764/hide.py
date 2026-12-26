"""Take poverty and top 1% figures out of a checkpoint before upload. They stay on the runner.

usage: python -I hide.py SAVED.json CHECKPOINT.jsonl OUT.jsonl

A figure that equals the published run's stays, so the comparison can check it. Any other becomes "held".
"""
import json
import re
import sys

HELD = re.compile(r"poverty|top_1_share|top_0_1_share")


def hide(new, old):
    if isinstance(new, dict):
        old = old if isinstance(old, dict) else {}
        return {k: held(v, old.get(k)) if HELD.search(k) else hide(v, old.get(k)) for k, v in new.items()}
    if isinstance(new, list):
        same = isinstance(old, list) and len(old) == len(new)
        return [hide(v, old[i] if same else None) for i, v in enumerate(new)]
    return new


def held(new, old):
    number = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (new, old))
    return old if number and abs(new - old) <= max(1e-6 * abs(old), 1e-9) else "held"


if __name__ == "__main__":
    saved_path, checkpoint, out = sys.argv[1:]
    with open(saved_path) as f:
        saved = json.load(f)
    rows = {f"grid:{r['scenario']['label']}": r for r in saved["scenarios"]}
    with open(checkpoint) as f, open(out, "w") as g:
        for line in filter(str.strip, f):
            record = json.loads(line)
            name = record["key"].rsplit("@", 1)[0]
            old = {"row": saved["baseline"]} if name == "baseline" else rows.get(name)
            record["payload"] = hide(record["payload"], old)
            g.write(json.dumps(record) + "\n")
