import time

import numpy as np
from support.build import open_log
from support.planners import MovingAverage

from shelffog.log import Observed
from shelffog.rules import VN2, Stock
from shelffog.shop import Demand, Shop, replay


def test_a_year_of_599_rows_takes_under_2_seconds() -> None:
    rng = np.random.default_rng(8)
    history = rng.poisson(3, (599, 104))
    none = np.zeros(history.shape, np.bool_)
    opening = Stock(rng.integers(0, 9, (599, 1)), rng.integers(0, 6, (599, 2)))
    shop = Shop(Demand(rng.poisson(3, (599, 52))), VN2, opening)
    log = open_log(opening, Observed(history, none, none))
    began = time.perf_counter()
    done = replay(shop, MovingAverage(13, 3), log)
    seconds = time.perf_counter() - began
    print(f"\n{seconds:.3f} s")
    assert done.now == 156
    assert seconds < 2
