"""Copy the weekly sales, with every number from 17 April 2023 on replaced by an invented one.

An invented week of a row is one of the row's own 52 weeks up to 10 April 2023, drawn by a seed, and so is
its mark. No later number of the real files has a part in it, and nothing is printed but counts.
"""

import csv
import hashlib
import json
import random
import sys
from pathlib import Path

REAL, COPY = Path(sys.argv[1]), Path(sys.argv[2])
FIRST_CLOSED = "2023-04-17"
FILES = {
    "all": "Week 8 - 2024-06-03 - Sales.csv",
    "before": "Week 0 - 2024-04-08 - Sales.csv",
    "marks": "Week 0 - In Stock.csv",
}
COPY.mkdir(parents=True, exist_ok=True)


def read(name):
    with (REAL / name).open(encoding="utf-8", newline="") as file:
        head, *lines = csv.reader(file)
    cut = next(i for i, title in enumerate(head) if i > 1 and title >= FIRST_CLOSED)
    return head, [line[:cut] for line in lines], cut  # the closed part is dropped at once


def write(name, head, lines):
    with (COPY / name).open("w", encoding="utf-8", newline="") as file:
        csv.writer(file, lineterminator="\n").writerows([head, *lines])


draw = random.Random("invented, 26 December")
head, sales, cut = read(FILES["all"])
mark_head, marks, mark_cut = read(FILES["marks"])
assert head == mark_head and cut == mark_cut, "the files don't cover the same weeks"
later = len(head) - cut
for one, mark in zip(sales, marks, strict=True):
    weeks = [draw.randrange(cut - 52, cut) for _ in range(later)]
    one += [one[week] for week in weeks]
    mark += [mark[week] for week in weeks]
write(FILES["all"], head, sales)
write(FILES["marks"], mark_head, marks)
before_head, before, before_cut = read(FILES["before"])
assert before_head == head[: len(before_head)] and before_cut == cut
write(FILES["before"], before_head, [one[: len(before_head)] for one in sales])
# Of these two only the keys and the groups are read. The state is one of April 2024, so it is blanked.
state = "Week 0 - 2024-04-08 - Initial State.csv"
with (REAL / state).open(encoding="utf-8", newline="") as file:
    state_head, *state_lines = csv.reader(file)
write(state, state_head, [line[:2] + ["0"] * (len(line) - 2) for line in state_lines])
master = "Week 0 - Master.csv"
(COPY / master).write_bytes((REAL / master).read_bytes())
(COPY / "LICENSE-DATA").write_bytes((REAL / "LICENSE-DATA").read_bytes())

names = [*FILES.values(), state, master, "LICENSE-DATA"]
pins = {
    name: (len((COPY / name).read_bytes()), hashlib.sha256((COPY / name).read_bytes()).hexdigest())
    for name in names
}
(COPY.parent / "pins.json").write_text(json.dumps(pins, indent=1))
print(len(sales), "rows,", later, "weeks invented from", head[cut], "to", head[-1])
