"""Which bar for Holm's method keeps false claims at 5% or below, and how many draws does it need?

Usage: python check/bars.py FOLDER count KIND [KIND ...]   KIND: products, stores, both, rows, zeros-products,
                                    zeros-stores, uneven-0.5-products, uneven-1.0-stores and so on
       python check/bars.py FOLDER pairs KIND [KIND ...]   any two planners, one pair alone
       python check/bars.py FOLDER power                   a true 3, 5 and 10%
       python check/bars.py FOLDER seeds                   how often two seeds differ, by the number of draws
       python check/bars.py FOLDER time DRAWS              the judge itself with so many draws
       python check/bars.py FOLDER exact                   the p that is worked out, against ten million draws

All of it is made from the comparing year, by check/bar.py. "count": the two planners of a question
change places by a coin, so that nothing differs. A draw adds up as many picks as there are groups, and
only the side of zero on which the sum lies counts. So p with endless draws can be worked out from the
characteristic function of one pick, without drawing. Prints rates and seconds, no cost.
"""

import json
import multiprocessing
import resource
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import combinations

import bar
import my_judge as mine
import numpy as np

BARS = (0.05, 0.02, 0.015, 0.01, 0.005)
STEP, POINTS = 0.3, 200
DATA = {}  # filled before the processes fork


def load(study, every=False):
    """As bar.load, but only runs that begin at one of the three levels, and planners that have all twelve."""
    wanted = {name for pair in mine.QUESTIONS for name in pair}
    cost, filled, one = {}, {}, None
    for cell in bar.RULE.cells():
        name = str(cell.arm).replace("YARDSTICK ", "")
        if cell.study != study or cell.level not in mine.STARTS or not (every or name in wanted):
            continue
        one = json.loads((bar.FOLDER / f"{cell.key}.json").read_text())
        assert one["scored_to"] == "2023-04-10", "only the comparing year may be read here"
        table = cost.setdefault(name, np.zeros((12, len(one["rows"]))))
        table[mine.STARTS.index(cell.level) * 4 + mine.CALENDARS.index(cell.weeks)] = one["cost"]
        filled[name] = filled.get(name, 0) + 1
    groups = [np.unique(one[name], return_inverse=True)[1] for name in ("products", "stores")]
    return {name: table for name, table in cost.items() if filled[name] == 12}, groups


def endless(d):
    """d: [..., group]. Twice the smaller side of zero for the sum of as many picks as there are groups."""
    n = d.shape[-1]
    spread = np.sqrt(n * d.var(axis=-1, keepdims=True))
    x = d / np.where(spread > 0, spread, 1)
    turn, now = np.exp(1j * STEP * x), np.exp(0.5j * STEP * x)
    above = np.zeros(d.shape[:-1])
    for k in range(POINTS):
        above += (now.mean(axis=-1) ** n).imag / (k + 0.5)
        now *= turn
    below = np.where(np.abs(x.sum(axis=-1)) > 9, 0, 0.5 - above / np.pi)
    return np.clip(2 * np.minimum(below, 1 - below), 0, 1)


def drawn(d):
    """The same as the judge does it now, by 4,000 draws."""
    times, _ = bar.draws(d.shape[-1])
    sums = times @ d.reshape(-1, d.shape[-1]).T
    smaller = np.minimum((sums <= 0).sum(axis=0), (sums >= 0).sum(axis=0))
    return np.minimum(2 * (1 + smaller) / (bar.DRAWS + 1), 1).reshape(d.shape[:-1])


def claims(what):
    """p with endless draws, p of 4,000 draws (or nothing), and what 3% and the signs allow, per world."""
    data, one, two, kind, worlds, seed, too = what
    cost, groups = DATA[data]
    apart, both = cost[one] - cost[two], (cost[one] + cost[two]).sum(axis=1).reshape(3, 4).sum(axis=1)
    year = apart.reshape(3, 4, -1).sum(axis=1)
    tables = [bar.hot(member) for member in groups]
    rng, found = np.random.default_rng(seed), []
    for _ in range(worlds // bar.CHUNK):
        sign = 1.0 - 2.0 * bar.coins_for(kind, rng, groups)
        cells = sign @ apart.T
        gap = cells.reshape(-1, 3, 4).sum(axis=2)
        allowed = (np.abs(gap / ((both - gap) / 2)) >= bar.LEAST).all(axis=1)
        allowed &= np.abs(np.sign(cells).sum(axis=1)) == 12
        parts = [(sign[:, None, :] * year) @ table for table in tables]
        p = np.max([endless(d).max(axis=1) for d in parts], axis=0)
        by_draws = np.max([drawn(d).max(axis=1) for d in parts], axis=0) if too else p
        found.append((p, by_draws, allowed))
    return [np.concatenate(part) for part in zip(*found, strict=True)]


def told(words, p, allowed):
    sets = [s for size in range(1, 6) for s in combinations(range(5), size)]
    for level in BARS:
        alone = ", ".join(f"{np.mean((p[:, q] <= level) & allowed[:, q]):.2%}" for q in range(5))
        first = ", ".join(f"{np.mean((p[:, q] <= level / 5) & allowed[:, q]):.2%}" for q in range(5))
        rates = {s: bar.any_of(p, allowed, list(s), level) for s in sets}
        worst = max(rates, key=rates.get)
        error = np.sqrt(rates[worst] * (1 - rates[worst]) / len(p))
        print(f"{words} | bar {level:.1%} | none differs {rates[sets[-1]]:.2%} | at worst {rates[worst]:.2%} "
              f"(+-{2 * error:.2%}) if only {'+'.join(str(q + 1) for q in worst)} don't | last step {alone} | "
              f"first step {first}", flush=True)  # fmt: skip


def uneven(size, year):
    cost, groups = DATA["vn2"]
    rng = np.random.default_rng([91, year, int(size * 10)])
    weight = np.ones(len(groups[0]))
    for member in groups:
        weight = weight * np.exp(size * rng.standard_normal(member.max() + 1))[member]
    return {arm: table * weight for arm, table in cost.items()}, groups


def count(names):
    DATA["vn2"], DATA["zeros"] = load("vn2"), load("vn2-zeros")
    jobs = []  # words, data, kind of coin, worlds, seed, whether the judge's own draws are made too
    for name in names:
        parts = name.split("-")
        kind = parts[-1]
        if parts[0] == "uneven":
            for year in range(1, 6):
                key = f"uneven {parts[1]}, year {year}"
                DATA[key] = uneven(float(parts[1]), year)
                jobs.append((f"{key}, whole {kind}", key, kind, 40000, (92, year, len(kind)), False))
        elif parts[0] == "alike":
            jobs.append((f"one coin for all five, whole {kind}", "vn2", kind, 40000, (71, len(kind), 3), False))
        elif parts[0] == "zeros":
            jobs.append((f"zeros, whole {kind}", "zeros", kind, 40000, (71, len(kind), 9), False))
        else:
            if kind in ("products", "stores"):
                jobs.append((f"the 4,000 years of the review, whole {kind}", "vn2", kind, 4000, (7, len(kind)), True))
            jobs.append((f"as it is, whole {kind}", "vn2", kind, 40000, (71, len(kind), 3), kind in ("products", "stores")))
    asked = [(data, *pair, kind, worlds, [*seed, 0 if words.startswith("one coin") else q], too)
             for words, data, kind, worlds, seed, too in jobs for q, pair in enumerate(mine.QUESTIONS, 1)]  # fmt: skip
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(claims, asked))
    for number, (words, *_, too) in enumerate(jobs):
        p, by_draws, allowed = (np.stack(x, axis=1) for x in zip(*done[5 * number : 5 * number + 5], strict=True))
        told(f"{words}, endless draws", p, allowed)
        if too:
            told(f"{words}, 4,000 draws", by_draws, allowed)


def pairs(kinds):
    DATA["all"] = load("vn2", every=True)
    names = list(combinations(sorted(DATA["all"][0]), 2))
    worlds = 20000
    asked = [("all", *pair, kind, worlds, [93, number, len(kind)], False)
             for kind in kinds for number, pair in enumerate(names)]  # fmt: skip
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(claims, asked))
    for place, kind in enumerate(kinds):
        some = done[place * len(names) : (place + 1) * len(names)]
        for level in BARS:
            rates = [np.mean((p <= level) & allowed) for p, _, allowed in some]
            worst = int(np.argmax(rates))
            error = np.sqrt(rates[worst] * (1 - rates[worst]) / worlds)
            print(f"{len(names)} pairs of {len(DATA['all'][0])} planners, each alone, whole {kind} | bar {level:.1%} | "
                  f"median {np.median(rates):.2%} | highest {rates[worst]:.2%} (+-{2 * error:.2%}) for "
                  f"{names[worst][0]} and {names[worst][1]} | above 5%: {sum(r > 0.05 for r in rates)}", flush=True)  # fmt: skip


def ratios(q, draws, seed, piece=50000):
    """The cost of the one planner as a share of the other's in each draw: [draw, start], products and stores."""
    cost, groups = DATA["vn2"]
    year = [cost[name].reshape(3, 4, -1).sum(axis=1) for name in mine.QUESTIONS[q]]
    found = []
    for number, member in enumerate(groups):
        both = np.concatenate([x @ bar.hot(member) for x in year]).T  # [group, planner and start]
        n, rng, some = len(both), np.random.default_rng(seed if seed == 1 else [seed, number]), []
        for begin in range(0, draws, piece):
            size = min(piece, draws - begin)
            picks = rng.integers(0, n, (size, n)) + np.arange(size)[:, None] * n
            sums = np.bincount(picks.ravel(), minlength=size * n).reshape(size, n).astype(np.float64) @ both
            some.append(sums[:, :3] / sums[:, 3:])
        found.append(np.concatenate(some))
    return found


def true_years(q, true, way, sign):
    """4,000 years by products and 4,000 by stores, as in check/power.py. Per kind of luck: where zero lies among
    the drawn shares [year, start], and whether 3% and the signs allow a claim."""
    cost, groups = DATA["vn2"]
    a, b = (cost[name] for name in mine.QUESTIONS[q])
    here = [x.sum(axis=1).reshape(3, 4) for x in (a, b)]
    base = here[0].sum(axis=1) / here[1].sum(axis=1) - 1
    factor = (1 + sign * true) / (1 + base) if way == "scaled" else np.ones(3)
    if way == "scaled":
        a = a * np.repeat(factor, 4)[:, None]
    found = []
    for member, seed in zip(groups, (1, 2), strict=True):
        table = bar.hot(member)
        own = [x @ table for x in (a, b)]
        rng = np.random.default_rng([3, q + 1, int(true * 100), seed])
        total, calendars = bar.shares(*own, rng.integers(0, table.shape[1], (4000, table.shape[1])))
        if way == "shifted":
            total = total - base + sign * true
            calendars = here[0] / here[1] - 1 - base[:, None] + total[:, :, None]
        allowed = (sign * total >= bar.LEAST).all(axis=1) & (sign * calendars > 0).all(axis=(1, 2))
        middle = sign * true if way == "scaled" else base
        # A draw lies on the other side of zero if its share, less the year's own, plus this year's, does.
        found.append(((1 + middle - total) / factor, allowed))
    return found


def p_from(sorted_, zero, add=1):
    """sorted_: the drawn ratios of products and of stores [draw, start], sorted. zero: [year, start]."""
    p = np.zeros(len(zero))
    for some in sorted_:
        for s in range(3):
            low = np.searchsorted(some[:, s], zero[:, s], side="right")
            high = len(some) - np.searchsorted(some[:, s], zero[:, s], side="left")
            p = np.maximum(p, 2 * (add + np.minimum(low, high)) / (len(some) + add))
    return p


def power_of(q):
    few = [np.sort(x, axis=0) for x in ratios(q, 4000, 1)]  # the judge's own draws
    many = [np.sort(x, axis=0) for x in ratios(q, 2000000, 6)]
    said = []
    for true in (0.03, 0.05, 0.10):
        for way in ("scaled", "shifted"):
            for words, some in (("4,000 draws", few), ("2,000,000 draws", many)):
                for level in BARS:
                    rates = {}
                    for sign in (1, -1):
                        for luck, (zero, allowed) in enumerate(true_years(q, true, way, sign)):
                            p = p_from(some, zero)
                            for step in (level / 5, level):
                                rates[(sign, luck, step)] = np.mean((p <= step) & allowed)
                    dearer = [r for (sign, *_), r in rates.items() if sign > 0]
                    cheaper = [r for (sign, *_), r in rates.items() if sign < 0]
                    said.append(f"question {q + 1}, a true {true:.0%}, {way}, {words} | bar {level:.1%} | "
                                f"{min(rates.values()):.1%} to {max(rates.values()):.1%} | dearer {min(dearer):.1%} to "
                                f"{max(dearer):.1%}, cheaper {min(cheaper):.1%} to {max(cheaper):.1%} | mean "
                                f"{np.mean(list(rates.values())):.1%}")  # fmt: skip
    return said


SIZES = (4000, 20000, 40000, 100000, 200000, 400000, 1000000)


def seeds_of(q):
    """For each number of draws and each step: how often two seeds differ on a year, near the step and at all."""
    pool = ratios(q, 16000000, 8)
    years = [part for true in (0.05, 0.10) for way in ("scaled", "shifted") for sign in (1, -1)
             for part in true_years(q, true, way, sign)]  # fmt: skip
    zero = np.concatenate([z for z, _ in years])
    allowed = np.concatenate([a for _, a in years])
    exact = p_from([np.sort(x, axis=0) for x in pool], zero, add=0)
    steps = sorted({level / part for level in (0.02, 0.015, 0.01, 0.005) for part in (1, 5)})
    found = {}
    for size in SIZES:
        blocks = min(100, len(pool[0]) // size)
        yes = np.zeros((len(steps), len(zero)))
        for block in range(blocks):
            p = p_from([np.sort(x[block * size : (block + 1) * size], axis=0) for x in pool], zero)
            yes += np.stack([(p <= step) for step in steps])
        r = yes / blocks
        other = 2 * r * (1 - r) * blocks / (blocks - 1) * allowed
        for step, one in zip(steps, other, strict=True):
            near = allowed & (exact >= step / 2) & (exact <= 2 * step)
            tight = allowed & (exact >= step / 1.25) & (exact <= 1.25 * step)
            found[(size, step)] = (one[near].sum(), near.sum(), one.sum(), len(one), one[tight].sum(), tight.sum())
    return found


def seeds():
    with ProcessPoolExecutor(3, multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(seeds_of, range(5)))
    for size, step in done[0]:
        for words, some in (("all five", done), *((f"question {q + 1}", [done[q]]) for q in range(5))):
            near, nears, every, all_, tight, tights = (sum(d[(size, step)][i] for d in some) for i in range(6))
            print(f"step {step:.2%}, {size:,} draws, {words} | near the step, half to twice: {near / max(nears, 1):.2%} of "
                  f"{nears} | within a quarter: {tight / max(tights, 1):.2%} of {tights} | of all years with a true 5 or "
                  f"10%: {every / all_:.2%}", flush=True)  # fmt: skip


def clock(draws):
    """The judge itself, its whole printout, with another number of draws."""
    from eval.gate_final import answers, read, report

    rule = bar.RULE
    results = read(bar.FOLDER, rule)
    for number in (rule.draws, draws):
        begin = time.monotonic()
        report(results, replace(rule, draws=number))
        print(f"{number:,} draws: {time.monotonic() - begin:.0f} s, at most "
              f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6:.1f} GB in memory", flush=True)  # fmt: skip
        found = answers(results, replace(rule, draws=number))
        for level in BARS:
            taken = [q for q, a in enumerate(found, 1) if a.held <= level and a.large and a.alike]
            print(f"  the comparing year itself, bar {level:.1%}: claimed {taken}", flush=True)


def against_draws(case):
    words, d, total = case
    global STEP, POINTS
    ways = {}
    for STEP, POINTS in ((0.3, 200), (0.15, 800), (0.05, 3000)):
        ways[(STEP, POINTS)] = float(endless(d[None])[0])
    low = high = 0
    rng = np.random.default_rng([99, len(words)])
    for _ in range(total // 50000):
        sums = d[rng.integers(0, len(d), (50000, len(d)))].sum(axis=1)
        low, high = low + int((sums <= 0).sum()), high + int((sums >= 0).sum())
    p = 2 * min(low, high) / total
    return (f"{words}: worked out {', '.join(f'{one:.6f}' for one in ways.values())}; drawn {p:.6f} "
            f"+- {4 * np.sqrt(p / 2 / total):.6f}")  # fmt: skip


def exact():
    rng = np.random.default_rng(5)
    lumpy = np.concatenate([[900.0, -350.0, 300.0], rng.normal(0, 20, 64)])
    cases = [("made up, lumpy", lumpy, 10000000), ("made up, lumpy, moved by 14", lumpy + 14, 10000000)]
    cost, groups = DATA["vn2"]
    for q, (one, two) in enumerate(mine.QUESTIONS, 1):
        for kind, member in zip(("products", "stores"), groups, strict=True):
            d = (cost[one] - cost[two])[:4].sum(axis=0) @ bar.hot(member)
            for low, high in ((0.0005, 0.003), (0.005, 0.03)):
                for _ in range(20000):
                    x = d * rng.choice([-1.0, 1.0], len(d))
                    if low < endless(x[None])[0] < high:
                        cases.append((f"question {q}, {kind}, p of {low:.2%} to {high:.1%}", x, 10000000))
                        break
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as pool:
        for said in pool.map(against_draws, cases):
            print(said, flush=True)


if __name__ == "__main__":
    asked = sys.argv[2]
    if asked == "count":
        count(sys.argv[3:])
    elif asked == "pairs":
        pairs(sys.argv[3:])
    elif asked == "time":
        clock(int(sys.argv[3]))
    else:
        DATA["vn2"] = load("vn2")
        if asked == "seeds":
            seeds()
        elif asked == "exact":
            exact()
        else:
            with ProcessPoolExecutor(3, multiprocessing.get_context("fork")) as pool:
                for said in pool.map(power_of, range(5)):
                    print("\n".join(said), flush=True)
