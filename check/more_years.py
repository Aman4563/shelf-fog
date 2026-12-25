"""One kind of year, counted with many more years, by check/bars.py.

Usage: python check/more_years.py FOLDER KIND YEARS
       python check/more_years.py FOLDER KIND YEARS ONE TWO     two planners by their names, alone

Prints the same rates for p with endless draws and for the judge's own 4,000 draws. No cost.
"""

import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor

import bars
import my_judge as mine
import numpy as np

PIECE = 10000


def alone(kind, years, one, two):
    bars.DATA["all"] = bars.load("vn2", every=True)
    asked = [("all", one, two, kind, PIECE, [73, len(kind), part], True) for part in range(years // PIECE)]
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as pool:
        p, by_draws, allowed = (np.concatenate(x) for x in zip(*pool.map(bars.claims, asked), strict=True))
    for words, some in (("endless draws", p), ("the judge's 4,000 draws", by_draws)):
        for level in bars.BARS:
            rate = np.mean((some <= level) & allowed)
            print(f"{one} and {two} alone, whole {kind}, {years:,} years, {words} | bar {level:.1%} | {rate:.2%} "
                  f"(+-{2 * np.sqrt(rate * (1 - rate) / years):.2%})", flush=True)  # fmt: skip


def main():
    kind, years = sys.argv[2], int(sys.argv[3])
    if len(sys.argv) > 4:
        alone(kind, years, *sys.argv[4:])
        return
    bars.DATA["vn2"] = bars.load("vn2")
    asked = [("vn2", *pair, kind, PIECE, [72, len(kind), q, part], True)
             for q, pair in enumerate(mine.QUESTIONS, 1) for part in range(years // PIECE)]  # fmt: skip
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(bars.claims, asked))
    each = years // PIECE
    found = [[np.concatenate([done[q * each + part][i] for part in range(each)]) for i in range(3)] for q in range(5)]
    p, by_draws, allowed = (np.stack([one[i] for one in found], axis=1) for i in range(3))
    bars.told(f"as it is, whole {kind}, {years:,} years, endless draws", p, allowed)
    bars.told(f"as it is, whole {kind}, {years:,} years, the judge's 4,000 draws", by_draws, allowed)


if __name__ == "__main__":
    main()
