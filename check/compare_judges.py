"""Give made-up results to their judge and to mine, and list every difference. No real number is in it."""

import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "tests"), str(HERE)]

import my_judge as mine
from eval import gate_final as theirs
from eval.gate_loop import CantJudge
from eval.rule import read_rule
from support.final import PRODUCTS, ROWS, STORES, made_up_runs

RULE = read_rule()
ARMS = sorted({arm for pair in mine.QUESTIONS for arm in pair})
YARD = "YARDSTICK "


def plain(cell):
    return str(cell.arm).replace(YARD, "")


def world(rng, kind):
    """cost[(arm, start, calendar)] per row, whole numbers."""
    base = rng.integers(500, 5000, ROWS) * 20
    if kind in ("edge", "zero", "flip"):
        base = np.full(ROWS, 100_000)
    cost = {}
    size = {arm: 0.0 for arm in ARMS}
    noise = float(rng.choice([0.0, 0.02, 0.05, 0.1, 0.2]))
    wobble = float(rng.choice([0.0, 0.002, 0.01, 0.03]))
    for arm in ARMS:
        size[arm] = float(rng.normal(0, 0.09))
    bump = {arm: rng.normal(0, 0.02, 3) for arm in ARMS}
    by_product = {arm: rng.normal(0, noise, 20)[PRODUCTS] for arm in ARMS}
    by_store = {arm: rng.normal(0, noise / 2, 6)[STORES] for arm in ARMS}
    for arm in ARMS:
        for i, start in enumerate(mine.STARTS):
            for c in mine.CALENDARS:
                if kind in ("edge", "zero", "flip"):
                    cost[(arm, start, c)] = base.copy()
                    continue
                factor = 1 + size[arm] + bump[arm][i] + rng.normal(0, wobble)
                factor = factor + by_product[arm] + by_store[arm]
                cost[(arm, start, c)] = np.maximum(np.rint(base * factor), 1).astype(np.int64)
    if kind in ("edge", "zero", "flip"):
        # Each question's own arm moves alone where that is possible. The middle stays at 100,000.
        for arm in ("trees/none/share", "average/floor/share", "trees/floor/share/every-4",
                    "trees/floor/replay", "trees/all-sales/share"):  # fmt: skip
            step = int(rng.choice([-3001, -3000, -2999, 2999, 3000, 3001, 3092, 3093, -2912, -2913]))
            for start in mine.STARTS:
                for c in mine.CALENDARS:
                    cost[(arm, start, c)] = base + step
            if kind == "edge" and rng.random() < 0.5:  # exactly 3% only over the four calendars together
                start = mine.STARTS[rng.integers(3)]
                for c, extra in zip(mine.CALENDARS, (700, -300, -500, 100), strict=True):
                    cost[(arm, start, c)] = base + step + extra
        start, c = mine.STARTS[rng.integers(3)], mine.CALENDARS[rng.integers(4)]
        arm = str(rng.choice(["trees/none/share", "average/floor/share",
                              "trees/floor/share/every-4", "trees/floor/replay"]))  # fmt: skip
        if kind == "zero":
            for other in mine.CALENDARS:
                cost[(arm, start, other)] = base + 6000
            cost[(arm, start, c)] = base.copy()
        if kind == "flip":
            for other in mine.CALENDARS:
                cost[(arm, start, other)] = base + 6000
            cost[(arm, start, c)] = base - 1
    return cost


def theirs_of(cost, drop=None):
    def of(cell):
        return cost.get((plain(cell), cell.level, cell.weeks), np.full(ROWS, 1000))

    runs = made_up_runs(RULE, of)
    if drop is not None:
        runs = {cell: run for cell, run in runs.items() if not drop(cell)}
    theirs.check(runs, RULE)
    return theirs.answers(runs, RULE)


def same_picks(labels, one, other, rng, draws=mine.DRAWS):
    """My sums with their draws, to tell luck from a difference in the rule."""
    names, where = np.unique(np.asarray(labels), return_inverse=True)
    n = len(names)
    a, b = np.bincount(where, one, n), np.bincount(where, other, n)
    picks = np.random.default_rng(1).integers(0, n, (draws, n))
    return a[picks].sum(axis=1), b[picks].sum(axis=1)


def my_sentence(question, answer):
    sizes = [abs(float(d)) * 100 for d in answer.measured]
    if answer.outcome == "not_shown":
        return [f"{float(d) * 100:+.1f}%" for d in answer.measured]
    return [f"{min(sizes):.1f}%", f"{max(sizes):.1f}%"]


def numbers_in(text):
    return re.findall(r"[+-]?\d+\.\d%", text)


def main():
    kinds = ["random"] * 170 + ["edge"] * 80 + ["zero"] * 40 + ["flip"] * 40
    tally, differ, luck, told, seen = Counter(), [], [], 0, Counter()
    for number, kind in enumerate(kinds):
        rng = np.random.default_rng(1000 + number)
        cost = world(rng, kind)
        found = theirs_of(cost)
        own = mine.judge(cost, PRODUCTS, STORES, seed=5)
        kept, mine.drawn = mine.drawn, same_picks
        same = mine.judge(cost, PRODUCTS, STORES)
        mine.drawn = kept
        for q, (a, b, s) in enumerate(zip(found, own, same, strict=True), 1):
            tally[(kind, a.outcome)] += 1
            seen[tuple(s.why_not)] += 1
            off = abs(a.p - min(1.0, (s.p * 4000 + 2) / 4001))
            if off > 1e-9:
                differ.append((number, kind, q, "p", a.p, s.p))
            if a.outcome != s.outcome:
                differ.append((number, kind, q, a.outcome, s.outcome, a.p, s.p, s.why_not))
            if a.outcome != b.outcome:
                luck.append((number, kind, q, a.outcome, b.outcome, round(a.p, 5), round(b.p, 5)))
            text = theirs.sentence(a, "17 April 2023")
            if numbers_in(text) != my_sentence(a.question, s) and a.outcome == s.outcome:
                differ.append((number, kind, q, "numbers", numbers_in(text), my_sentence(q, s)))
            head = a.question.says[a.outcome].split("{")[0]
            told += text.startswith(head)
    print("worlds:", len(kinds), "answers:", 5 * len(kinds), "sentences of the right kind:", told)
    for key in sorted(tally):
        print("  ", key, tally[key])
    print("why mine says not shown:", dict(seen))
    print("with the same draws, differences:", len(differ))
    for one in differ[:20]:
        print("  ", one)
    print("with draws of its own, differences:", len(luck))
    for one in luck[:20]:
        print("  ", one)

    # Something missing: an arm, a start, a calendar.
    cost = world(np.random.default_rng(1), "random")
    for what, gone in {
        "an arm": lambda cell: plain(cell) == "average/floor/share",
        "a start": lambda cell: cell.level == 1.5,
        "a calendar": lambda cell: cell.weeks == 9,
        "one run": lambda cell: plain(cell) == "trees/floor/replay" and cell.weeks == 3
        and cell.level == 2,
    }.items():
        try:
            theirs_of(cost, gone)
            print(what, "missing: they judge all the same")
        except CantJudge as error:
            print(what, "missing: they refuse:", error)

    # Holm and the deciding part by themselves, on given p, with the lines hit exactly.
    rng, wrong = np.random.default_rng(3), 0
    lines = [0.05, 0.025, 0.05 / 3, 0.0125, 0.01, 0.0005, 0.009, 0.011, 0.049, 0.051, 1.0]
    for _ in range(20000):
        ps = [float(p) for p in rng.choice(lines, 5)]
        a = [held <= RULE.error for held in theirs.holm(ps)]
        wrong += a != mine.holm(ps)
    print("Holm, 20000 sets of p on the lines, different:", wrong)


if __name__ == "__main__":
    main()
