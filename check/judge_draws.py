"""False claims and power with the very draws that the judge makes: its seed, and as many as it is told.

Usage: python check/judge_draws.py FOLDER DRAWS false KIND YEARS
       python check/judge_draws.py FOLDER DRAWS power [QUESTION ...]

Made by check/bars.py. "false": p is worked out for each year, and where it lies between 0.08% and 7%, it
is made again from the judge's own draws. Prints rates, no cost.
"""

import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor

import bar
import bars
import my_judge as mine
import numpy as np

DRAWS = int(sys.argv[2])
PIECE = 5000
TIMES = []  # how often each draw picks each group, products and stores; made before the processes fork


def picked():
    for member in bars.DATA["vn2"][1]:
        n = member.max() + 1
        picks = np.random.default_rng(1).integers(0, n, (DRAWS, n)) + np.arange(DRAWS)[:, None] * n
        TIMES.append(np.bincount(picks.ravel(), minlength=DRAWS * n).reshape(DRAWS, n).astype(np.float64))


def own(d, times):
    """d: [year, start, group]. The judge's p."""
    sums = times @ d.reshape(-1, d.shape[-1]).T
    smaller = np.minimum((sums <= 0).sum(axis=0), (sums >= 0).sum(axis=0))
    return np.minimum(2 * (1 + smaller) / (DRAWS + 1), 1).reshape(d.shape[:-1])


def claims(what):
    one, two, kind, seed = what
    cost, groups = bars.DATA["vn2"]
    apart, both = cost[one] - cost[two], (cost[one] + cost[two]).sum(axis=1).reshape(3, 4).sum(axis=1)
    year = apart.reshape(3, 4, -1).sum(axis=1)
    tables = [bar.hot(member) for member in groups]
    rng, found = np.random.default_rng(seed), []
    for _ in range(PIECE // bar.CHUNK):
        sign = 1.0 - 2.0 * bar.coins_for(kind, rng, groups)
        cells = sign @ apart.T
        gap = cells.reshape(-1, 3, 4).sum(axis=2)
        allowed = (np.abs(gap / ((both - gap) / 2)) >= bar.LEAST).all(axis=1)
        allowed &= np.abs(np.sign(cells).sum(axis=1)) == 12
        parts = [(sign[:, None, :] * year) @ table for table in tables]
        p = np.max([bars.endless(d).max(axis=1) for d in parts], axis=0)
        near = (p > 0.0008) & (p < 0.07)
        if near.any():
            p[near] = np.max([own(d[near], times).max(axis=1) for d, times in zip(parts, TIMES, strict=True)], axis=0)
        found.append((p, allowed))
    return [np.concatenate(part) for part in zip(*found, strict=True)]


def false(kind, years):
    picked()
    each = years // PIECE
    asked = [(*pair, kind, [74, len(kind), q, part]) for q, pair in enumerate(mine.QUESTIONS, 1) for part in range(each)]
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(claims, asked))
    found = [[np.concatenate([done[q * each + part][i] for part in range(each)]) for i in range(2)] for q in range(5)]
    p, allowed = (np.stack([one[i] for one in found], axis=1) for i in range(2))
    bars.told(f"whole {kind}, {years:,} years, the judge's {DRAWS:,} draws", p, allowed)


def power_of(q):
    drawn = [np.sort(x, axis=0) for x in bars.ratios(q, DRAWS, 1, piece=DRAWS)]
    said = []
    for way in ("scaled", "shifted"):
        for level in (0.05, 0.02, 0.01):
            cells = []
            for true in (0.03, 0.05, 0.10):
                rates = []
                for sign in (1, -1):
                    for zero, allowed in bars.true_years(q, true, way, sign):
                        p = bars.p_from(drawn, zero)
                        rates += [np.mean((p <= step) & allowed) for step in (level / 5, level)]
                cells.append(f"{100 * min(rates):.2f} to {100 * max(rates):.2f}")
            said.append(f"question {q + 1}, {way}, bar {level:.0%}: a true 3% {cells[0]}, 5% {cells[1]}, 10% {cells[2]}")
    for way in ("scaled", "shifted"):
        for sign, word in ((1, "dearer"), (-1, "cheaper")):
            said.append(f"question {q + 1}, {way}, {word}, found four times in five at a bar of 1%: "
                        f"{found_from(q, drawn, way, sign, (0.01,))} at the last step of Holm, "
                        f"{found_from(q, drawn, way, sign, (0.002,))} at the first")  # fmt: skip
    return said


def found_from(q, drawn, way, sign, steps):
    """The smallest true difference, in steps of half a percent, that is claimed in 80% of the years by either luck."""

    def often(true):
        rates = []
        for zero, allowed in bars.true_years(q, true, way, sign):
            p = bars.p_from(drawn, zero)
            rates += [np.mean((p <= step) & allowed) for step in steps]
        return min(rates)

    low, high = 6, 160  # half percents: 3% and 80%
    if often(high / 200) < 0.8:
        return "more than 80%"
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if often(middle / 200) >= 0.8 else (middle, high)
    return f"{high / 2:g}% ({often(high / 200):.0%}, half a percent less {often(low / 200):.0%})"


if __name__ == "__main__":
    bars.DATA["vn2"] = bars.load("vn2")
    if sys.argv[3] == "false":
        false(sys.argv[4], int(sys.argv[5]))
    else:
        for number in [int(x) - 1 for x in sys.argv[4:]] or range(5):
            print("\n".join(power_of(number)), flush=True)
