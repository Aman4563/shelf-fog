"""Small shops for the tests."""

from collections.abc import Sequence
from datetime import date, timedelta

import numpy as np

from shelffog.data import Row
from shelffog.log import AllSalesLog, Observed, ShopLog
from shelffog.rules import Flags, Rules, Units
from shelffog.shop import Demand, Shop

FRESH = Rules(lead=1, shelf_life=3, hold=2, lost=10, expired=10)
WEEK = timedelta(weeks=1)
DAY = timedelta(days=1)
MONDAY = date(2024, 1, 1)


def rows(count: int) -> tuple[Row, ...]:
    return tuple(Row(f"{i}-1", i, 1, {"Division": i % 2}) for i in range(count))


def units(*lines: Sequence[int]) -> np.ndarray:
    return np.array(lines, dtype=np.int64)


def flags(*lines: Sequence[int]) -> np.ndarray:
    return np.array(lines, dtype=np.bool_)


def recorded(sold: Units, not_observed: Flags | None = None) -> Observed:
    """The real shop's record, with sales and marks of missing records only."""
    none = np.zeros(sold.shape, np.bool_)
    return Observed(sold, none, none if not_observed is None else not_observed, none)


def no_history(count: int) -> Observed:
    return recorded(np.zeros((count, 0), np.int64))


def demand(wanted: Units, not_observed: Flags | None = None, start: date = MONDAY) -> Demand:
    return Demand(wanted, start, WEEK, not_observed)


def open_log(shop: Shop, history: Observed | None = None, all_sales_shown: bool = False) -> ShopLog:
    """The log on the shop's current morning, so the history is dated back from there."""
    count = len(shop.stock.shelf)
    history = no_history(count) if history is None else history
    return (AllSalesLog if all_sales_shown else ShopLog).opening(
        rows(count),
        shop.today - history.sold.shape[1] * shop.every,
        shop.every,
        history,
        shop.stock,
        shop.open_now,
    )


def cut_off_sales(spread: float, size: int = 160, weeks: int = 60) -> tuple[Units, Flags]:
    """Made-up sales of a shop where 6 units a week are wanted, and the marks of empty shelves.

    The stock is drawn apart from demand, and gets smaller until 40% of the weeks end empty. A shelf
    that met demand exactly is marked too, as in the shop.
    """
    wanted = np.random.default_rng(3).negative_binomial(
        1 / spread, 1 / (1 + spread * 6), (size, weeks)
    )
    for level in np.arange(8, 0, -0.02):
        stock = np.random.default_rng(4).poisson(6 * level, wanted.shape)
        if (wanted >= stock).mean() >= 0.4:
            break
    return np.minimum(wanted, stock), wanted >= stock
