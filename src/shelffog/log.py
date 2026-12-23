"""What a shop can know, and nothing else. A planner receives this log and no other data.

It never holds demand, lost units or whether any were lost, later periods, the true cost, or the
log of another planner.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Protocol, Self

import numpy as np

from shelffog.data import Row
from shelffog.rules import Flags, Stock, Units, counts, fixed, marks


@dataclass(frozen=True, eq=False, slots=True)
class Observed:
    """What a shop sees of one period ([row]) or of several ([row, period]).

    ``ended_empty``: the last unit was sold, so at least ``sold`` units were wanted. A shelf that
    exactly met demand looks the same. ``not_observed``: there is no usable record of the period.
    Then nothing counts as sold, and the shelf mark stays false.
    """

    sold: Units
    ended_empty: Flags
    not_observed: Flags

    def __post_init__(self) -> None:
        sold = counts("sold", self.sold, (None,) * max(self.sold.ndim, 1))
        object.__setattr__(self, "sold", sold)
        for name in ("ended_empty", "not_observed"):
            object.__setattr__(self, name, marks(name, getattr(self, name), sold.shape))
        if ((self.sold > 0) | self.ended_empty)[self.not_observed].any():
            raise ValueError("a period that was not observed can't have sales or an empty shelf")


@dataclass(frozen=True, eq=False, slots=True)
class ShopLog:
    """The shop's own record. It only grows: ``append`` returns a longer log and edits nothing.

    Periods are counted from 0, and real history comes before the replay. ``opened`` is the first
    period of the replay. ``sold``, ``ended_empty`` and ``not_observed`` are [row, period] from
    period 0. ``ordered`` is [row, period] from ``opened``. ``shelf`` and ``transit`` have one more
    period, because they begin with the opening stock; their last axis is the one of ``Stock``.

    ``all_sales_shown`` marks the log of a yardstick, not of a shop: its ``sold`` holds all that was
    wanted. Results from such a log must be labelled.
    """

    rows: tuple[Row, ...]
    start: date
    every: timedelta
    opened: int
    all_sales_shown: bool
    sold: Units
    ended_empty: Flags
    not_observed: Flags
    ordered: Units
    shelf: Units
    transit: Units

    @classmethod
    def opening(
        cls,
        rows: tuple[Row, ...],
        start: date,
        every: timedelta,
        stock: Stock,
        history: Observed,
        *,
        all_sales_shown: bool = False,
    ) -> Self:
        """A log on the morning before the first order. ``start`` is the date of period 0."""
        counts("history sold", history.sold, (len(rows), None))
        counts("stock shelf", stock.shelf, (len(rows), None))
        return cls(
            rows=rows,
            start=start,
            every=every,
            opened=history.sold.shape[1],
            all_sales_shown=all_sales_shown,
            sold=history.sold,
            ended_empty=history.ended_empty,
            not_observed=history.not_observed,
            ordered=fixed(np.zeros((len(rows), 0), np.int64)),
            shelf=fixed(stock.shelf[:, None]),
            transit=fixed(stock.transit[:, None]),
        )

    @property
    def now(self) -> int:
        """The next period, which is also the number of periods on record."""
        return int(self.sold.shape[1])

    @property
    def stock(self) -> Stock:
        """The shelf and the goods on their way, as they are now."""
        return Stock(self.shelf[:, -1], self.transit[:, -1])

    @property
    def position(self) -> Units:
        """Units on the shelf and on their way, as they are now."""
        return self.stock.total

    def date_of(self, period: int) -> date:
        return self.start + period * self.every

    def append(self, order: Units, seen: Observed, stock: Stock) -> Self:
        """The log after one more period: its order, what was seen and the stock it left."""
        size = (len(self.rows),)
        order = counts("order", order, size)
        counts("sold", seen.sold, size)
        counts("stock shelf", stock.shelf, (*size, self.shelf.shape[2]))
        counts("stock transit", stock.transit, (*size, self.transit.shape[2]))
        return replace(
            self,
            sold=fixed(np.hstack([self.sold, seen.sold[:, None]])),
            ended_empty=fixed(np.hstack([self.ended_empty, seen.ended_empty[:, None]])),
            not_observed=fixed(np.hstack([self.not_observed, seen.not_observed[:, None]])),
            ordered=fixed(np.hstack([self.ordered, order[:, None]])),
            shelf=fixed(np.concatenate([self.shelf, stock.shelf[:, None]], axis=1)),
            transit=fixed(np.concatenate([self.transit, stock.transit[:, None]], axis=1)),
        )

    def until(self, t: int) -> Self:
        """What was known on the morning before period t, in copies that hold nothing later.

        The rows are copied too: their groups are dicts, which two planners could write notes in.
        """
        if not self.opened <= t <= self.now:
            raise ValueError(f"t must be between {self.opened} and {self.now}, not {t}")
        own = t - self.opened
        return replace(
            self,
            rows=tuple(replace(row, groups=dict(row.groups)) for row in self.rows),
            sold=fixed(self.sold[:, :t]),
            ended_empty=fixed(self.ended_empty[:, :t]),
            not_observed=fixed(self.not_observed[:, :t]),
            ordered=fixed(self.ordered[:, :own]),
            shelf=fixed(self.shelf[:, : own + 1]),
            transit=fixed(self.transit[:, : own + 1]),
        )


class Planner(Protocol):
    """Decides, before period t, how many units of each row to order."""

    def order(self, log: ShopLog, t: int) -> Units:
        """``log`` ends with period t - 1. Return whole numbers, 0 or more, one per row."""
        ...
