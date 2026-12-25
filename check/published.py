"""Are the runs on the usual calendar the ones published before, row by row?

Usage: python check/published.py NEW OLD [OLD ...]      folders of finished runs
       python check/published.py orders                 hashes of the orders of a few planners

Prints counts and hashes, no cost.
"""

import hashlib
import json
import sys
from pathlib import Path


def compare(new, *old):
    known, machines = {}, {}
    for folder in map(Path, old):
        for path in folder.glob("*.json"):
            if path.name == "manifest.json":
                continue
            one = json.loads(path.read_text())
            if "planner" in one and "cost" in one and "change" not in one:
                known[(one["study"], one["planner"], one["lost_sale"])] = one
                machines[one["machine"]] = machines.get(one["machine"], 0) + 1
    same, other, unknown, mine = 0, [], 0, {}
    for path in sorted(Path(new).glob("*.json")):
        if path.name == "manifest.json" or "late-" in path.name:
            continue
        one = json.loads(path.read_text())
        mine[one["machine"]] = mine.get(one["machine"], 0) + 1
        before = known.get((one["study"], one["planner"], one["lost_sale"]))
        if before is None:
            unknown += 1
            continue
        names = ("cost", "lost_units", "levels", "refits", "forecast_error", "rows", "sales")
        differs = [name for name in names if name in before and before[name] != one[name]]
        same += not differs
        if differs:
            other.append((path.name, differs))
    print(f"on the usual calendar: {same} as published, {len(other)} not, {unknown} never published")
    print("machines of the new ones:", mine, "and of the old ones:", machines)
    for line in other[:10]:
        print("  ", line)


def orders():
    sys.path.insert(0, str(Path.cwd()))
    from eval.periods import VALIDATE
    from eval.studies import load_study
    from shelffog.shop import replay_with_notes

    study = load_study("vn2", Path(sys.argv[2]))
    for name in ("average/floor/share/from-1.0", "trees/floor/share/from-1.5",
                 "trees/floor/replay/from-2.0", "trees/none/share/from-1.0"):  # fmt: skip
        shop, log = study.open(VALIDATE, 10, False)
        done = replay_with_notes(shop, name, log)
        print(name, hashlib.sha256(done.log.ordered.astype("int64").tobytes()).hexdigest())


if __name__ == "__main__":
    if sys.argv[1] == "orders":
        orders()
    else:
        compare(*sys.argv[1:])
