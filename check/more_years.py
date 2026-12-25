"""One kind of year, counted with many more years, by check/bars.py.

Usage: python check/more_years.py FOLDER KIND YEARS

Prints the same rates for p with endless draws and for the judge's own 4,000 draws. No cost.
"""

import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor

import bars
import my_judge as mine
import numpy as np

PIECE = 10000


def main():
    kind, years = sys.argv[2], int(sys.argv[3])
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
