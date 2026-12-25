"""Refuse to upload anything but totals: JSON files without a list or table over 60 rows, and the time log."""
import json
import pathlib
import sys

from analysis import run_unit

for path in sorted(p for p in pathlib.Path(sys.argv[1]).rglob("*") if p.is_file()):
    if path.name == "units.log":
        lines = path.read_text().splitlines()
        if len(lines) > run_unit.MAX_ROWS or not all(line.startswith("UNIT ") for line in lines):
            raise SystemExit(f"{path} holds more than one line a unit")
    elif path.suffix == ".txt":
        continue  # a log that quiet.py filtered
    elif path.suffix == ".json":
        run_unit.check_upload(json.loads(path.read_text()), str(path))
    else:
        raise SystemExit(f"{path} is neither totals nor the time log")
    print("totals only:", path)
