"""How often is something claimed where nothing differs, and how often is a true difference seen?

Usage: python check/more_worlds.py FOLDER      FOLDER: the runs of the rehearsal, so the comparing year

Prints rates, no cost. In a year made by drawing products again, a product that is drawn twice counts as
two products, or the judge would see too few of them. The same goes for stores.
"""

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import my_judge as mine
from eval.rule import read_rule

FOLDER = Path(sys.argv[1])
RULE = read_rule()
DRAWS, CHUNK, LEAST = 4000, 200, 0.03


def load():
    """cost[arm][start * calendar, product, store], for the ten planners of the five questions."""
    cost, products, stores = {}, None, None
    for cell in RULE.cells():
        name = str(cell.arm).replace("YARDSTICK ", "")
        if cell.study != "vn2" or not any(name in pair for pair in mine.QUESTIONS):
            continue
        one = json.loads((FOLDER / f"{cell.key}.json").read_text())
        assert one["scored_to"] == "2023-04-10", "only the comparing year may be read here"
        if products is None:
            products = np.unique(one["products"], return_inverse=True)[1]
            stores = np.unique(one["stores"], return_inverse=True)[1]
            assert len(set(zip(products.tolist(), stores.tolist(), strict=True))) == len(products)
        table = cost.setdefault(name, np.zeros((12, products.max() + 1, stores.max() + 1)))
        place = mine.STARTS.index(cell.level) * 4 + mine.CALENDARS.index(cell.weeks)
        table[place, products, stores] = one["cost"]
    return cost


def judge_draws(n):
    return np.random.default_rng(1).multinomial(n, np.full(n, 1 / n), size=DRAWS).astype(np.float64)


TIMES = {}


def p_of(a, b):
    """a, b: [world, 12, group]. The largest p of the three starts, for one kind of groups."""
    n = a.shape[2]
    if n not in TIMES:
        TIMES[n] = judge_draws(n)
    one, two = (x.reshape(len(x), 3, 4, n).sum(axis=2).reshape(-1, n) for x in (a, b))
    more, less = TIMES[n] @ one.T, TIMES[n] @ two.T
    smaller = np.minimum((more <= less).sum(axis=0), (more >= less).sum(axis=0))
    return np.minimum(2 * (1 + smaller) / (DRAWS + 1), 1).reshape(-1, 3).max(axis=1)


def judged(by_product, by_store):
    """Each a pair of [world, 12, group]. p, whether 3% and the signs allow a claim, and the direction."""
    p = np.maximum(p_of(*by_product), p_of(*by_store))
    a, b = (x.sum(axis=2) for x in by_product)
    share = a.reshape(-1, 3, 4).sum(axis=2) / b.reshape(-1, 3, 4).sum(axis=2) - 1
    signs = np.sign(a - b).sum(axis=1)
    allowed = (np.abs(share) >= LEAST).all(axis=1) & (np.abs(signs) == 12)
    return p, allowed, np.sign(signs)


def flat(weights, table):
    """[world, member] times [12, member, other]: the sums of the other kind of groups, per world."""
    twelve, member, other = table.shape
    return (weights @ table.transpose(1, 0, 2).reshape(member, -1)).reshape(-1, twelve, other)


def swapped(a, b, coin):
    """The two arms change places in the groups whose coin says so. The groups are the second axis."""
    own = [x.sum(axis=2) for x in (a, b)]
    pick = coin[:, None, :]
    mine_, its = np.where(pick, own[1], own[0]), np.where(pick, own[0], own[1])
    other = [flat(1.0 - coin, x) + flat(coin * 1.0, y) for x, y in ((a, b), (b, a))]
    return (mine_, its), tuple(other)


def again(a, b, picks):
    """Groups drawn again. Each time that one is drawn counts as a group of its own."""
    own = tuple(x.sum(axis=2)[:, picks].transpose(1, 0, 2) for x in (a, b))
    n = a.shape[1]
    times = np.stack([np.bincount(row, minlength=n) for row in picks]).astype(np.float64)
    return own, tuple(flat(times, x) for x in (a, b))


def turned(a, b, kind):
    """The groups that make the worlds always lie on the second axis."""
    return (a, b) if kind == "products" else (a.transpose(0, 2, 1), b.transpose(0, 2, 1))


def many(a, b, kind, way, worlds, rng, factor=1.0):
    """p, allowed and direction in each world. ``factor`` makes the arm dearer by so much, at last."""
    a, b = turned(a, b, kind)
    found = []
    for _ in range(worlds // CHUNK):
        n = a.shape[1]
        if way == "coin":
            made = swapped(a, b, rng.random((CHUNK, n)) < 0.5)
        else:
            made = again(a, b, rng.integers(0, n, (CHUNK, n)))
        groups, others = (((x * factor), y) for x, y in made)
        found.append(judged(groups, others) if kind == "products" else judged(others, groups))
    return [np.concatenate(part) for part in zip(*found, strict=True)]


def level(a, b, true=0.0):
    """The arm made to cost exactly so much more than the other, from each start."""
    starts = [x.sum(axis=(1, 2)).reshape(3, 4).sum(axis=1) for x in (a, b)]
    return a * np.repeat((1 + true) * starts[1] / starts[0], 4)[:, None, None]


def any_claim(ps, allowed, error):
    hits = 0
    for one, may in zip(ps, allowed, strict=True):
        taken = mine.holm(list(one), error)
        hits += any(t and m for t, m in zip(taken, may, strict=True))
    return hits / len(ps)


def main():
    cost = load()
    pairs = [(cost[arm], cost[against]) for arm, against in mine.QUESTIONS]
    worlds = 4000
    print("nothing differs:", worlds, "worlds each. p at most 5% and 1%, then claimed (3% and signs too)")
    for way, words in (("coin", "arms swapped by a coin"), ("again", "arms made equal, drawn again")):
        for kind in ("products", "stores"):
            for alike in (False, True):
                ps, may = [], []
                for q, (a, b) in enumerate(pairs, 1):
                    rng = np.random.default_rng([7, len(kind), 0 if alike else q])
                    p, allowed, _ = many(a if way == "coin" else level(a, b), b, kind, way, worlds, rng)
                    ps.append(p)
                    may.append(allowed)
                    if not alike:
                        print(f"  {words}, whole {kind}, question {q}: p {np.mean(p <= .05):.1%}, "
                              f"{np.mean(p <= .01):.1%}; claimed {np.mean((p <= .05) & allowed):.1%}, "
                              f"{np.mean((p <= .01) & allowed):.1%}")  # fmt: skip
                ps, may = np.stack(ps, axis=1), np.stack(may, axis=1)
                rates = ", ".join(f"at {e:.1%}: {any_claim(ps, may, e):.1%}" for e in (.05, .04, .03, .025, .02, .01))
                print(f"  {words}, whole {kind}, {'the same luck' if alike else 'own luck'} for each "
                      f"question: any of the five claimed, by Holm {rates}")  # fmt: skip
    worlds = 1000
    print("a true difference:", worlds, "worlds each. Claimed if it has to pass the first step of Holm, "
          "and if only the last")  # fmt: skip
    for q, (a, b) in enumerate(pairs, 1):
        for true in (0.03, 0.05, 0.10):
            line = []
            for way, kind in (("again", "products"), ("again", "stores"), ("coin", "products"), ("coin", "stores")):
                for sign in (1, -1):
                    rng = np.random.default_rng([9, q, int(true * 100), sign + 1, len(kind)])
                    start = level(a, b, sign * true) if way == "again" else a
                    factor = 1 + sign * true if way == "coin" else 1.0
                    p, allowed, where = many(start, b, kind, way, worlds, rng, factor)
                    right = allowed & (where == sign)
                    line.append(f"{way} {kind} {'dearer' if sign > 0 else 'cheaper'} "
                                f"{np.mean((p <= .01) & right):.0%} to {np.mean((p <= .05) & right):.0%}")  # fmt: skip
            print(f"  question {q}, {true:.0%}: " + "; ".join(line), flush=True)


if __name__ == "__main__":
    main()
