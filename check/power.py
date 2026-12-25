"""The chance to see a true difference, once more, with the noise of the comparing year and no more.

Usage: python check/power.py FOLDER     Prints rates, no cost.

When products are drawn again, a product that comes twice brings the same rows into a store twice. That
makes the stores look noisier than they are, so check/more_worlds.py finds too small a chance. Here each
world is one draw of products or of stores, and its p comes from the spread of the year itself.
"scaled": the arm's costs are multiplied until it costs so much more. "shifted": the differences are
moved, as the judge's own section 12 describes it.
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import more_worlds as made
import my_judge as mine

DRAWS, WORLDS = 4000, 4000


def shares(a, b, picks):
    """a, b: [12, group]. Per draw: the share per start, and per start and calendar."""
    one, two = (x[:, picks].sum(axis=2).T.reshape(-1, 3, 4) for x in (a, b))
    return one.sum(axis=2) / two.sum(axis=2) - 1, one / two - 1


def main():
    cost = made.load()
    for q, (arm, against) in enumerate(mine.QUESTIONS, 1):
        a0, b = cost[arm], cost[against]
        for true in (0.03, 0.05, 0.10):
            said = []
            for way in ("scaled", "shifted"):
                for sign in (1, -1):
                    a = made.level(a0, b, sign * true) if way == "scaled" else a0
                    here = [x.sum(axis=(1, 2)).reshape(3, 4) for x in (a, b)]
                    base = here[0].sum(axis=1) / here[1].sum(axis=1) - 1
                    each = here[0] / here[1] - 1
                    off, worlds = [], []
                    for axis, seed in ((2, 1), (1, 2)):
                        own = [x.sum(axis=axis) for x in (a, b)]
                        n = own[0].shape[1]
                        picks = np.random.default_rng(1).integers(0, n, (DRAWS, n))
                        off.append(np.sort(shares(*own, picks)[0] - base, axis=0))
                        rng = np.random.default_rng([3, q, int(true * 100), seed])
                        worlds.append(shares(*own, rng.integers(0, n, (WORLDS, n))))
                    rates = []
                    for total, calendars in worlds:
                        if way == "shifted":
                            total = total - base + sign * true
                            calendars = each - base[:, None] + total[:, :, None]
                        p = np.zeros(WORLDS)
                        for spread in off:
                            for s in range(3):
                                low = np.searchsorted(spread[:, s], -total[:, s], side="right")
                                high = DRAWS - np.searchsorted(spread[:, s], -total[:, s], side="left")
                                p = np.maximum(p, 2 * (1 + np.minimum(low, high)) / (DRAWS + 1))
                        fits = (sign * total >= 0.03).all(axis=1) & (sign * calendars > 0).all(axis=(1, 2))
                        rates.append([np.mean((p <= e) & fits) for e in (0.01, 0.05)])
                    low, high = np.min(rates, axis=0), np.max(rates, axis=0)
                    said.append(f"{way} {'dearer' if sign > 0 else 'cheaper'} {low[0]:.0%} to {low[1]:.0%} at least, "
                                f"{high[0]:.0%} to {high[1]:.0%} at most")  # fmt: skip
            print(f"question {q}, {true:.0%}: " + "; ".join(said), flush=True)


if __name__ == "__main__":
    main()
