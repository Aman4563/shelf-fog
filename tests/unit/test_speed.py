import time

import numpy as np
from support import planners  # noqa: F401  puts the tests' planners in the roster
from support.build import demand, open_log, recorded

from shelffog.rules import VN2, Stock
from shelffog.shop import Shop, replay


def test_a_year_of_599_rows_takes_under_2_seconds() -> None:
    rng = np.random.default_rng(8)
    history = rng.poisson(3, (599, 104))
    opening = Stock(rng.integers(0, 9, (599, 1)), rng.integers(0, 6, (599, 2)))
    shop = Shop(demand(rng.poisson(3, (599, 52))), VN2, opening)
    log = open_log(shop, recorded(history))
    began = time.perf_counter()
    done = replay(shop, "test: moving average", log)
    seconds = time.perf_counter() - began
    print(f"\n{seconds:.3f} s")
    assert done.now == 156
    assert seconds < 2
