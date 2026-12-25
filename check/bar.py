"""What another bar for Holm's method costs and what it holds, on years made from the comparing one.

Usage: python check/bar.py FOLDER false STUDY KIND [KIND ...]     KIND: products, stores, both or rows
       python check/bar.py FOLDER power
       python check/bar.py FOLDER uneven KIND SIZE     the costs spread otherwise over stores and products
       python check/bar.py FOLDER pairs KIND           any two planners of the grid, not only the five pairs

Prints rates, no cost. "false": the two planners of a question change places by a coin, for whole
products, whole stores, both at once or single rows, so nothing differs. "power": a true difference, as in
check/power.py. Beside the p of the judge stands one by exchange: how often do the two planners lie as
far apart if a coin for each product, or for each store, says which is which?
"""

import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import my_judge as mine
from eval.rule import read_rule

FOLDER = Path(sys.argv[1])
RULE = read_rule()
DRAWS, CHUNK, LEAST = 4000, 200, 0.03
BARS = (0.05, 0.04, 0.03, 0.025, 0.02, 0.015, 0.01)
OWN = (0.05, 0.02)


def load(study, every=False):
    """cost[arm][start * calendar, row], and the product and the store of each row as numbers."""
    cost, one = {}, None
    for cell in RULE.cells():
        name = str(cell.arm).replace("YARDSTICK ", "")
        if cell.study != study or not (every or any(name in pair for pair in mine.QUESTIONS)):
            continue
        one = json.loads((FOLDER / f"{cell.key}.json").read_text())
        assert one["scored_to"] == "2023-04-10", "only the comparing year may be read here"
        table = cost.setdefault(name, np.zeros((12, len(one["rows"]))))
        table[mine.STARTS.index(cell.level) * 4 + mine.CALENDARS.index(cell.weeks)] = one["cost"]
    groups = [np.unique(one[name], return_inverse=True)[1] for name in ("products", "stores")]
    return cost, groups


def hot(member):
    table = np.zeros((len(member), member.max() + 1))
    table[np.arange(len(member)), member] = 1
    return table


KNOWN = {}


def draws(n):
    """The judge's draws of n groups, and as many rounds of n coins."""
    if n not in KNOWN:
        times = np.random.default_rng(1).multinomial(n, np.full(n, 1 / n), size=DRAWS)
        coins = np.random.default_rng(2).integers(0, 2, (DRAWS, n)) * 2 - 1
        KNOWN[n] = times.astype(np.float64), coins.astype(np.float64)
    return KNOWN[n]


def both_p(a, b):
    """a, b: [world, 12, group]. The largest p of the three starts: the judge's, and by exchange."""
    n = a.shape[2]
    times, coins = draws(n)
    one, two = (x.reshape(len(x), 3, 4, n).sum(axis=2).reshape(-1, n) for x in (a, b))
    more, less = times @ one.T, times @ two.T
    smaller = np.minimum((more <= less).sum(axis=0), (more >= less).sum(axis=0))
    drawn = np.minimum(2 * (1 + smaller) / (DRAWS + 1), 1)
    apart = one - two
    far = (np.abs(coins @ apart.T) >= np.abs(apart.sum(axis=1)) - 1e-6).sum(axis=0)
    return [p.reshape(-1, 3).max(axis=1) for p in (drawn, (1 + far) / (DRAWS + 1))]


def judged(a, b, tables):
    """a, b: [world, 12, row]. Both p, and whether 3% and the signs allow a claim."""
    parts = [both_p(a @ table, b @ table) for table in tables]
    p = [np.maximum(*some) for some in zip(*parts, strict=True)]
    one, two = a.sum(axis=2), b.sum(axis=2)
    share = one.reshape(-1, 3, 4).sum(axis=2) / two.reshape(-1, 3, 4).sum(axis=2) - 1
    alike = np.abs(np.sign(one - two).sum(axis=1)) == 12
    return *p, (np.abs(share) >= LEAST).all(axis=1) & alike


def coins_for(kind, rng, groups):
    products, stores = groups
    if kind == "rows":
        return rng.random((CHUNK, len(products))) < 0.5
    if kind == "both":
        first = rng.random((CHUNK, products.max() + 1)) < 0.5
        return first[:, products] ^ (rng.random((CHUNK, stores.max() + 1)) < 0.5)[:, stores]
    member = products if kind == "products" else stores
    return (rng.random((CHUNK, member.max() + 1)) < 0.5)[:, member]


def years(cost, groups, kind, worlds, seed, alike=False):
    """For each question: [world] of both p and of what is allowed. As one table [world, question]."""
    tables = [hot(member) for member in groups]
    found = []
    for q, (arm, against) in enumerate(mine.QUESTIONS, 1):
        rng = np.random.default_rng([*seed, 0 if alike else q])
        a, b = cost[arm], cost[against]
        some = []
        for _ in range(worlds // CHUNK):
            swap = coins_for(kind, rng, groups)[:, None, :]
            some.append(judged(np.where(swap, b, a), np.where(swap, a, b), tables))
        found.append([np.concatenate(part) for part in zip(*some, strict=True)])
    return [np.stack(part, axis=1) for part in zip(*found, strict=True)]


def any_of(p, allowed, some, bar):
    """How often one of these questions is claimed, if all the others truly differ and pass before them."""
    p, allowed = p[:, some], allowed[:, some]
    order = np.argsort(p, axis=1, kind="stable")
    p, allowed = np.take_along_axis(p, order, axis=1), np.take_along_axis(allowed, order, axis=1)
    lines = bar / np.arange(len(some), 0, -1)
    passed = np.logical_and.accumulate(p <= lines + 1e-12, axis=1)
    return (passed & allowed).any(axis=1).mean()


def told(words, p, allowed, bars):
    for bar in bars:
        last = ", ".join(f"{np.mean((p[:, q] <= bar) & allowed[:, q]):.1%}" for q in range(5))
        first = ", ".join(f"{np.mean((p[:, q] <= bar / 5) & allowed[:, q]):.1%}" for q in range(5))
        sets = [s for size in range(1, 6) for s in combinations(range(5), size)]
        rates = {s: any_of(p, allowed, list(s), bar) for s in sets}
        worst = max(rates, key=rates.get)
        print(f"  {words}, bar {bar:.1%}: each question at the last step {last}; at the first {first}; any of "
              f"the five if none differs {rates[tuple(range(5))]:.1%}; at worst {rates[worst]:.1%}, if only "
              f"{'+'.join(str(q + 1) for q in worst)} don't differ", flush=True)  # fmt: skip


def false_claims(study, kinds):
    cost, groups = load(study)
    for kind in kinds:
        sets = [(4000, (7, len(kind)), False, "the same 4,000 years as before"),
                (4000, (7, len(kind)), True, "the same 4,000 years, one coin for all five")]  # fmt: skip
        if study != "vn2" or kind in ("both", "rows"):
            sets = []
        for worlds, seed, alike, words in [*sets, (40000, (71, len(kind), len(study)), False, "40,000 other years")]:
            drawn, exchanged, allowed = years(cost, groups, kind, worlds, seed, alike)
            print(f"{study}, whole {kind}, {words}")
            told("the judge's p", drawn, allowed, BARS)
            told("p by exchange", exchanged, allowed, (0.05,))


def shares(a, b, picks):
    one, two = (x[:, picks].sum(axis=2).T.reshape(-1, 3, 4) for x in (a, b))
    return one.sum(axis=2) / two.sum(axis=2) - 1, one / two - 1


def power():
    cost, groups = load("vn2")
    tables = [hot(member) for member in groups]
    worlds = 4000
    rules = [("the judge's p", bar) for bar in BARS] + [("p by exchange", 0.05)]
    for way in ("scaled", "shifted"):
        for true in (0.03, 0.05, 0.10):
            told_of = {rule: [] for rule in rules}
            for q, (arm, against) in enumerate(mine.QUESTIONS, 1):
                rates = {rule: [] for rule in rules}
                for sign in (1, -1):
                    a, b = cost[arm], cost[against]
                    here = [x.sum(axis=1).reshape(3, 4) for x in (a, b)]
                    base = here[0].sum(axis=1) / here[1].sum(axis=1) - 1
                    if way == "scaled":
                        a = a * np.repeat((1 + sign * true) / (1 + base), 4)[:, None]
                    else:
                        a = a + np.repeat(sign * true - base, 4)[:, None] * b
                    spreads, exchanges, made = [], [], []
                    for table, seed in zip(tables, (1, 2), strict=True):
                        own = [x @ table for x in (a, b)]
                        n = table.shape[1]
                        picks = np.random.default_rng(1).integers(0, n, (DRAWS, n))
                        spreads.append(np.sort(shares(*own, picks)[0] - sign * true, axis=0))
                        one, two = (x.reshape(3, 4, n).sum(axis=1) for x in own)
                        apart = np.abs(draws(n)[1] @ (one - two).T) / (one + two).sum(axis=1)
                        exchanges.append(np.sort(apart, axis=0))
                        rng = np.random.default_rng([3, q, int(true * 100), seed])
                        made.append(shares(*own, rng.integers(0, n, (worlds, n))))
                    for total, calendars in made:
                        if way == "shifted":  # the calendars lie as far apart as in the year itself
                            usual = a.sum(axis=1).reshape(3, 4) / here[1] - 1
                            calendars = usual - sign * true + total[:, :, None]
                        drawn, exchanged = np.zeros(worlds), np.zeros(worlds)
                        for spread, apart in zip(spreads, exchanges, strict=True):
                            for s in range(3):
                                low = np.searchsorted(spread[:, s], -total[:, s], side="right")
                                high = DRAWS - np.searchsorted(spread[:, s], -total[:, s], side="left")
                                drawn = np.maximum(drawn, 2 * (1 + np.minimum(low, high)) / (DRAWS + 1))
                                seen = np.abs(total[:, s] / (2 + total[:, s]))
                                far = DRAWS - np.searchsorted(apart[:, s], seen, side="left")
                                exchanged = np.maximum(exchanged, (1 + far) / (DRAWS + 1))
                        fits = (sign * total >= LEAST).all(axis=1) & (sign * calendars > 0).all(axis=(1, 2))
                        for name, bar in rules:
                            p = drawn if name == "the judge's p" else exchanged
                            rates[(name, bar)] += [np.mean((p <= step) & fits) for step in (bar / 5, bar)]
                for rule in rules:
                    # Two directions, two kinds of luck, first and last step of Holm.
                    dearer, cheaper = rates[rule][:4], rates[rule][4:]
                    told_of[rule].append(f"{q}: {min(rates[rule]):.0%} to {max(rates[rule]):.0%} "
                                         f"(dearer {min(dearer):.0%} to {max(dearer):.0%}, cheaper "
                                         f"{min(cheaper):.0%} to {max(cheaper):.0%}, mean {np.mean(rates[rule]):.0%})")  # fmt: skip
            for (name, bar), words in told_of.items():
                print(f"a true {true:.0%}, {way}, {name}, bar {bar:.1%} | {'; '.join(words)}", flush=True)


def uneven(kind, size):
    """Five other years: each store and each product weighs otherwise, for both planners alike."""
    cost, groups = load("vn2")
    for year in range(1, 6):
        rng = np.random.default_rng([91, year, int(size * 10)])
        weight = np.ones(len(groups[0]))
        for member in groups:
            weight = weight * np.exp(size * rng.standard_normal(member.max() + 1))[member]
        made = {arm: table * weight for arm, table in cost.items()}
        top = np.sort(np.bincount(groups[1], sum(made.values()).sum(axis=0)))[::-1]
        print(f"uneven by {size}, year {year}, whole {kind}: the largest five stores bear {top[:5].sum() / top.sum():.0%}")
        drawn, exchanged, allowed = years(made, groups, kind, 10000, (92, year, len(kind)))
        told("the judge's p", drawn, allowed, (0.05, 0.02, 0.015, 0.01))
        told("p by exchange", exchanged, allowed, (0.05,))


def pairs(kind):
    """Any two planners: how often is one claimed at the last step, and at half and a fifth of the bar?"""
    cost, groups = load("vn2", every=True)
    tables = [hot(member) for member in groups]
    found = {}
    for number, (one, two) in enumerate(combinations(sorted(cost), 2)):
        rng = np.random.default_rng([93, number, len(kind)])
        some = []
        for _ in range(10000 // CHUNK):
            swap = coins_for(kind, rng, groups)[:, None, :]
            some.append(judged(np.where(swap, cost[two], cost[one]), np.where(swap, cost[one], cost[two]), tables))
        found[(one, two)] = [np.concatenate(part) for part in zip(*some, strict=True)]
    print(f"{len(cost)} planners, {len(found)} pairs, whole {kind}, 10,000 years each")
    for name, which, bars in (("the judge's p", 0, (0.05, 0.02, 0.015, 0.01)), ("p by exchange", 1, (0.05,))):
        for bar in bars:
            for part, words in ((1, "alone"), (2, "at half the bar"), (5, "at a fifth of the bar")):
                rates = {pair: np.mean((all_[which] <= bar / part) & all_[2]) for pair, all_ in found.items()}
                worst = max(rates, key=rates.get)
                print(f"  {name}, bar {bar:.1%}, {words}: median {np.median(list(rates.values())):.1%}, highest "
                      f"{rates[worst]:.1%} ({worst[0]} and {worst[1]}), above 5% / {part}: "
                      f"{sum(r > 0.05 / part for r in rates.values())} pairs", flush=True)  # fmt: skip


def itself():
    """The comparing year as it is: which of the five would be claimed by which rule?"""
    cost, groups = load("vn2")
    tables = [hot(member) for member in groups]
    all_ = [judged(cost[arm][None], cost[against][None], tables) for arm, against in mine.QUESTIONS]
    drawn, exchanged, allowed = (np.array([float(one[i][0]) for one in all_]) for i in range(3))
    for name, p, bars in (("the judge's p", drawn, (0.05, 0.02, 0.01)), ("p by exchange", exchanged, (0.05,))):
        for bar in bars:
            taken = [t and bool(m) for t, m in zip(mine.holm(list(p), bar), allowed, strict=True)]
            print(f"the comparing year itself, {name}, bar {bar:.1%}: claimed {[q + 1 for q in range(5) if taken[q]]}")


if __name__ == "__main__":
    if sys.argv[2] == "power":
        power()
    elif sys.argv[2] == "uneven":
        uneven(sys.argv[3], float(sys.argv[4]))
    elif sys.argv[2] == "pairs":
        itself()
        pairs(sys.argv[3])
    else:
        false_claims(sys.argv[3], sys.argv[4:])
