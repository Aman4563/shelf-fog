"""How often does the judge claim where nothing differs, and how often does it see a true difference?

Made from the published rows of the rehearsal, so of the comparing year alone. Prints rates, no cost.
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
DRAWS, WORLDS, CHUNK = 4000, 1000, 100
LEAST = 0.03


def load():
    """cost[arm][start, calendar, row] for the ten planners of the five questions."""
    cost, one = {}, None
    for cell in RULE.cells():
        name = str(cell.arm).replace("YARDSTICK ", "")
        if cell.study != "vn2" or not any(name in pair for pair in mine.QUESTIONS):
            continue
        one = json.loads((FOLDER / f"{cell.key}.json").read_text())
        assert one["scored_to"] == "2023-04-10", "only the comparing year may be read here"
        table = cost.setdefault(name, np.zeros((3, 4, len(one["rows"]))))
        table[mine.STARTS.index(cell.level), mine.CALENDARS.index(cell.weeks)] = one["cost"]
    products = np.unique(one["products"], return_inverse=True)[1]
    stores = np.unique(one["stores"], return_inverse=True)[1]
    return cost, products, stores


def hot(member):
    table = np.zeros((len(member), member.max() + 1))
    table[np.arange(len(member)), member] = 1
    return table


def weights(n, rng):
    return rng.multinomial(n, np.full(n, 1 / n), size=DRAWS).astype(np.float64)


def p_of(a, b, table):
    """a, b: [world, start, row] summed over the calendars. p for each world and start."""
    n = table.shape[1]
    times = weights(n, np.random.default_rng(1))
    size = a.shape[:2]
    one = times @ (a.reshape(-1, a.shape[2]) @ table).T
    two = times @ (b.reshape(-1, b.shape[2]) @ table).T
    smaller = np.minimum((one <= two).sum(axis=0), (one >= two).sum(axis=0))
    return np.minimum(2 * (1 + smaller) / (DRAWS + 1), 1).reshape(size)


def judged(a, b, by_product, by_store):
    """a, b: [world, start, calendar, row]. The p of each world, and whether 3% and signs allow it."""
    one, two = a.sum(axis=2), b.sum(axis=2)
    p = np.maximum(p_of(one, two, by_product), p_of(one, two, by_store)).max(axis=1)
    share = one.sum(axis=2) / two.sum(axis=2) - 1
    signs = np.sign(a.sum(axis=3) - b.sum(axis=3)).reshape(len(a), -1)
    alike = np.abs(signs.sum(axis=1)) == signs.shape[1]
    return p, (np.abs(share) >= LEAST).all(axis=1), alike


def holm_any(ps, allowed):
    """Any claim among five questions in each world."""
    found = np.zeros(len(ps), bool)
    for w in range(len(ps)):
        taken = mine.holm(list(ps[w]))
        found[w] = any(t and ok for t, ok in zip(taken, allowed[w], strict=True))
    return found


def main():
    cost, products, stores = load()
    by_product, by_store = hot(products), hot(stores)
    print("rows", len(products), "products", by_product.shape[1], "stores", by_store.shape[1])
    for kind, member in (("products", products), ("stores", stores)):
        everything, limits = [], []
        for q, (arm, against) in enumerate(mine.QUESTIONS, 1):
            rng = np.random.default_rng([q, len(kind)])
            a, b = cost[arm], cost[against]
            ps, big, alike = [], [], []
            for _ in range(WORLDS // CHUNK):
                coin = rng.random((CHUNK, member.max() + 1))[:, member] < 0.5
                swap = coin[:, None, None, :]
                got = judged(np.where(swap, b, a), np.where(swap, a, b), by_product, by_store)
                for into, part in zip((ps, big, alike), got, strict=True):
                    into.append(part)
            p, big, alike = map(np.concatenate, (ps, big, alike))
            everything.append(p)
            limits.append(big & alike)
            print(f"nothing differs, arms swapped by a coin for whole {kind}, question {q}: "
                  f"p<=5% in {np.mean(p <= 0.05):.1%}, p<=1% in {np.mean(p <= 0.01):.1%}; claimed at the "
                  f"last step {np.mean((p <= 0.05) & big & alike):.1%}, at the first "
                  f"{np.mean((p <= 0.01) & big & alike):.1%}")  # fmt: skip
        ps = np.stack(everything, axis=1)
        allowed = np.stack(limits, axis=1)
        print(f"  any of the five claimed, by Holm: {holm_any(ps, allowed).mean():.1%}; without the 3% "
              f"and the signs {holm_any(ps, np.ones_like(allowed)).mean():.1%}")  # fmt: skip
    # A true difference: products are drawn again (a world), and the arm is made to cost exactly so
    # much more from each start. The calendars lie as far apart as they did.
    for q, (arm, against) in enumerate(mine.QUESTIONS, 1):
        a, b = cost[arm], cost[against]
        measured = a.sum(axis=(1, 2)) / b.sum(axis=(1, 2))
        for true in (0.03, 0.05, 0.10):
            said = []
            for sign in (1, -1):
                rng = np.random.default_rng([q, int(true * 100), sign + 1])
                scaled = a * ((1 + sign * true) / measured)[:, None, None]
                first, last = [], []
                for _ in range(WORLDS // CHUNK):
                    n = by_product.shape[1]
                    times = rng.multinomial(n, np.full(n, 1 / n), size=CHUNK)[:, products]
                    one, two = scaled * times[:, None, None, :], b * times[:, None, None, :]
                    p, big, alike = judged(one, two, by_product, by_store)
                    first.append((p <= 0.01) & big & alike)
                    last.append((p <= 0.05) & big & alike)
                said.append(f"{'dearer' if sign > 0 else 'cheaper'} {np.mean(first):.0%} to {np.mean(last):.0%}")
            print(f"true difference {true:.0%}, question {q}: claimed {', '.join(said)}")


if __name__ == "__main__":
    main()
