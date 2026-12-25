"""Pass a run's log through without its poverty, Gini or revenue figures: the log is public.

A line that says two runs differ keeps the figure's name and the gap, and loses both values.
"""
import re
import sys

DROP = re.compile(r"poverty:|gini:|revenue change:", re.I)
GAP = re.compile(r"^(\s*DIFFERS .*?): (\S+) whole and (\S+) in groups$")

for line in sys.stdin:
    if found := GAP.match(line.rstrip("\n")):
        try:
            line = f"{found[1]}: gap {float(found[3]) - float(found[2]):.3g}\n"
        except ValueError:
            line = f"{found[1]}: not equal\n"
    elif DROP.search(line):
        continue
    sys.stdout.write(line)
    sys.stdout.flush()
