"""Turn a shop log into the history that a forecaster learns from.

An empty shelf hides demand. A repair is one way to deal with that, and "none" is not to.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, get_args

import numpy as np
import numpy.typing as npt

from shelffog.data import Row
from shelffog.log import ShopLog
from shelffog.rules import Flags, fixed

Floats = npt.NDArray[np.float64]
How = Literal["none", "drop", "floor", "censored"]


@dataclass(frozen=True, eq=False, slots=True)
class History:
    """What a forecaster may learn from, [row, period], up to yesterday.

    ``value`` counts only where ``weight`` is above 0. The weight is 0 before a row's first sale,
    where there is no usable record and where a repair dropped the period.
    ``at_least``: the shelf emptied, so the record is a lower limit of what people wanted. It stays
    marked after a repair.
    """

    rows: tuple[Row, ...]
    start: date
    every: timedelta
    value: Floats
    weight: Floats
    at_least: Flags

    @property
    def now(self) -> int:
        return int(self.value.shape[1])

    def date_of(self, period: int) -> date:
        return self.start + period * self.every


def mean_before(value: Floats, usable: Flags, window: int) -> Floats:
    """For each period, the mean of the last ``window`` usable values before it, [row, now + 1].

    The last column is about this morning. NaN where nothing usable came before.
    """
    size, now = value.shape
    before = np.zeros((size, now + 1), np.int64)
    np.cumsum(usable, axis=1, out=before[:, 1:])
    # The usable values of each row side by side, then their running sums.
    packed = np.zeros((size, now + 1))
    row, period = np.nonzero(usable)
    packed[row, before[row, period] + 1] = value[row, period]
    sums = np.cumsum(packed, axis=1)
    first = np.maximum(before - window, 0)
    total = np.take_along_axis(sums, before, 1) - np.take_along_axis(sums, first, 1)
    count = before - first
    return np.where(count > 0, total / np.maximum(count, 1), np.nan)


def repair(log: ShopLog, how: How, current: Floats, window: int = 13) -> History:
    """The history under one view of the empty shelf.

    ``current`` is the forecast in force, in units per period: [row], or [row, period] with the one
    of each period. NaN where there was none.

    - "none" believes the record: an empty shelf sold what people wanted.
    - "drop" leaves out the periods whose shelf emptied.
    - "floor" puts the forecast then in force in their place, if it is higher than the sales. Where
      there was none, or a negative one, it takes the mean of the last ``window`` periods before
      that did not end empty.
    - "censored" keeps the record as what it is, a lower limit. It is for a forecaster that reads
      the marks in ``at_least``; to any other one it is the same as "none".
    """
    if how not in get_args(How):
        raise ValueError(f"no repair is called {how!r}")
    if log.all_sales_shown and how != "none":
        raise ValueError("a log that shows all sales hides nothing, so there is nothing to repair")
    known = ~log.not_observed
    live = np.logical_or.accumulate(log.sold > 0, axis=1) & known
    value = log.sold.astype(np.float64)
    at_least = np.zeros_like(live) if log.all_sales_shown else log.ended_empty & live
    if how == "drop":
        live = live & ~at_least
    elif how == "floor" and at_least.any():
        current = np.asarray(current, np.float64)
        forecast = np.broadcast_to(current[:, None] if current.ndim == 1 else current, value.shape)
        usual = mean_before(value, live & ~at_least, window)[:, :-1]
        forecast = np.where(forecast >= 0, forecast, usual)  # NaN fails the comparison
        value = np.where(at_least, np.fmax(value, forecast), value)
    return History(
        rows=log.rows,
        start=log.start,
        every=log.every,
        value=fixed(value),
        weight=fixed(live.astype(np.float64)),
        at_least=fixed(at_least),
    )
