"""Small shops for the tests."""

from collections.abc import Sequence
from datetime import date, timedelta

import numpy as np

from shelffog.data import Row
from shelffog.log import Observed, ShopLog
from shelffog.rules import Rules, Stock

FRESH = Rules(lead=1, shelf_life=3, hold=2, lost=10, expired=10)
WEEK = timedelta(weeks=1)


def rows(count: int) -> tuple[Row, ...]:
    return tuple(Row(f"{i}-1", i, 1, {"Division": i % 2}) for i in range(count))


def units(*lines: Sequence[int]) -> np.ndarray:
    return np.array(lines, dtype=np.int64)


def no_history(count: int) -> Observed:
    none = np.zeros((count, 0), np.bool_)
    return Observed(np.zeros((count, 0), np.int64), none, none)


def open_log(
    opening: Stock, history: Observed | None = None, all_sales_shown: bool = False
) -> ShopLog:
    count = len(opening.shelf)
    return ShopLog.opening(
        rows(count),
        date(2024, 1, 1),
        WEEK,
        opening,
        no_history(count) if history is None else history,
        all_sales_shown=all_sales_shown,
    )
