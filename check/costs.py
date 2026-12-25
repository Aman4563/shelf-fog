"""Costs worked out again from the raw sales and the orders alone, by the words of docs/method.md.

Usage: python check/costs.py FOLDER [final CACHE]    FOLDER: finished runs. Prints how many rows agree, no cost.

With "final", the sales in CACHE have to be the copy whose closed year is invented.
"""

import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from eval.periods import VALIDATE, Key, Span
from eval.rule import read_rule
from eval.studies import load_study
from shelffog.forecast import Trees
from shelffog.level import ReplayTuner, ShareTuner
from shelffog.shop import replay_with_notes

RULE = read_rule()
FOLDER = Path(sys.argv[1])
FINAL = len(sys.argv) > 2
CACHE = Path(sys.argv[3]) if FINAL else ROOT / ".cache"
FIRST, LAST = (105, 156) if FINAL else (53, 104)  # the scored weeks, counted from 12 April 2021
if FINAL:
    lock = json.loads((ROOT / "data.lock").read_text())
    real = "d991624e74091de36a594dc00faead9543d50d3652f0248154df09a4def79789"
    pins = [pin["sha256"] for pin in lock["vn2"]["files"]]
    assert real not in pins, "only on the copy whose closed year is invented"


def half_even(value):
    low = int(value // 1)
    rest = value - low
    return low + (rest > 0.5 or (rest == 0.5 and low % 2 == 1))


def raw():
    with (CACHE / "vn2/Week 0 - 2024-04-08 - Sales.csv").open(newline="") as file:
        head, *lines = csv.reader(file)
    with (CACHE / "vn2/Week 0 - In Stock.csv").open(newline="") as file:
        _, *marks = csv.reader(file)
    assert date.fromisoformat(head[2 + FIRST]) == (RULE.scored_from if FINAL else date(2022, 4, 18))
    assert date.fromisoformat(head[2 + LAST]) == (RULE.scored_to if FINAL else date(2023, 4, 10))
    stop = 2 + LAST + 1
    sales = [[int(float(cell)) for cell in line[2:stop]] for line in lines]
    seen = [[cell == "True" for cell in line[2:stop]] for line in marks]
    return sales, seen


def shelf(sales, seen, orders):
    """One shelf from its opening to the end: what the scored weeks cost, in tenths, and units lost."""
    live, opening, began = [], None, False
    cost = lost_units = 0
    stock = coming = later = 0
    for week, wanted in enumerate(sales):
        if opening is None and len(live) >= 13:
            mean = sum(live[-13:]) / 13
            opening, stock = week, half_even(1.5 * mean)
            coming = later = half_even(mean)
        if opening is not None:
            stock += coming
            coming, later = later, int(orders[week])
            if seen[week]:
                sold = min(stock, wanted)
                stock -= sold
                if week >= FIRST:
                    cost += 2 * stock + 10 * (wanted - sold)
                    lost_units += wanted - sold
        elif orders[week]:
            raise SystemExit("an order for a shelf that isn't open")
        if seen[week]:
            began = began or wanted > 0
            if began:
                live.append(wanted)
    return cost, lost_units


def main():
    sales, seen = raw()
    key = Key() if FINAL else None
    span = Span("final", RULE.played_from, RULE.scored_from, RULE.scored_to, key) if FINAL else VALIDATE
    study = load_study("vn2", CACHE, key)
    picked = ("trees/none/share", "YARDSTICK trees/all-sales/share", "trees/floor/share",
              "average/floor/share", "trees/floor/share/every-4", "trees/floor/replay",
              "YARDSTICK trees/none/truth")  # fmt: skip
    fits, moves = [], []

    def watched(kind, name, into):
        plain = getattr(kind, name)

        def call(self, *words):
            into.append(words[1] if name == "fit" else words[0].now)
            return plain(self, *words)

        setattr(kind, name, call)

    watched(Trees, "fit", fits)
    watched(ShareTuner, "next", moves)
    watched(ReplayTuner, "next", moves)
    earlier, wrong = {}, 0
    for cell in RULE.cells():
        if cell.study != "vn2" or str(cell.arm) not in picked or cell.level not in (1.0, 1.375, 2.0):
            continue
        if cell.level == 2.0 and "replay" not in str(cell.arm):
            continue
        fits.clear()
        moves.clear()
        shop, log = study.open(span, RULE.lost_sale, cell.arm.view == "all-sales")
        done = replay_with_notes(shop, cell.planner, log)
        orders = done.log.ordered
        assert orders.shape == (len(sales), LAST + 1)
        result = json.loads((FOLDER / f"{cell.key}.json").read_text())
        mine = [shelf(*row) for row in zip(sales, seen, orders, strict=True)]
        same = sum(a[0] == b for a, b in zip(mine, result["cost"], strict=True))
        units = sum(a[1] == b for a, b in zip(mine, result["lost_units"], strict=True))
        off = sum(a[0] for a in mine) - sum(result["cost"])
        # When it really learned and really moved its level, seen from outside.
        every = {"share": 4, "replay": 13}.get(cell.arm.tuner)
        learns = 4 if cell.arm.way else 13
        trees = cell.arm.forecaster == "trees"
        late = [w for w in range(53, LAST + 1) if (w - 52 - cell.weeks) % learns == 0]
        due = [0, 13, 26, 39, 52, *late] if trees else []
        tuned = [w for w in range(1, LAST + 1) if every and (
            w % every == 0 if w <= 52 else (w - cell.weeks) % every == 0)]  # fmt: skip
        dates = fits == due and moves == tuned
        levels = done.planner.levels
        moved = [w for w in range(1, LAST + 1) if levels[w] != levels[w - 1]]
        dates = dates and set(moved) <= set(tuned)
        first = earlier.setdefault((str(cell.arm), cell.level), orders)
        alike = bool((first[:, :53] == orders[:, :53]).all())
        parts = np.flatnonzero((first != orders).any(axis=0))
        begins = int(parts[0]) if len(parts) else None
        wrong += same != len(mine) or units != len(mine) or off != 0 or not dates or not alike
        print(f"{cell.key}: rows with the same cost {same} of {len(mine)}, same units lost {units}, "
              f"sum off by {off}; dates as told: {dates} (after the first year it learns at "
              f"{[w for w in fits if w > 52][:3]}, moves at {[w for w in moves if w > 52][:3]}); same orders "
              f"as calendar 0 in weeks 0 to 52: {alike}, first other order in week {begins}")  # fmt: skip
    print("runs with a fault:", wrong)


if __name__ == "__main__":
    main()
