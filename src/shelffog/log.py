"""What a shop can know, and nothing else. A planner receives this log and no other data.

It never holds demand, lost units or whether any were lost, later periods, the true cost, or the
log of another planner.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import ClassVar, Protocol, Self

import numpy as np
import numpy.typing as npt

from shelffog.data import Row
from shelffog.rules import Flags, Stock, Units, counts, fixed, marks


@dataclass(frozen=True, eq=False, slots=True)
class Observed:
    """What a shop sees of one period ([row]) or of several ([row, period]).

    ``ended_empty``: everything available was sold, so at least ``sold`` units were wanted. A shelf
    that exactly met demand looks the same.
    ``not_observed``: there is no usable record of the period. Then nothing counts as sold, and the
    marks about the shelf stay false.
    ``nothing_to_sell``: the shelf was bare all along. It ended empty too, but says nothing about
    demand.

    Records from before a row opens come from the real shop. They have no mark for "unknown": there,
    a false mark doesn't say that goods were left.
    """

    sold: Units
    ended_empty: Flags
    not_observed: Flags
    nothing_to_sell: Flags

    def __post_init__(self) -> None:
        sold = counts("sold", self.sold, (None,) * max(np.ndim(self.sold), 1))
        object.__setattr__(self, "sold", sold)
        for name in ("ended_empty", "not_observed", "nothing_to_sell"):
            object.__setattr__(self, name, marks(name, getattr(self, name), sold.shape))
        if ((self.sold > 0) | self.ended_empty)[self.not_observed].any():
            raise ValueError("a period that was not observed can't have sales or an empty shelf")
        if not self.ended_empty[self.nothing_to_sell].all():
            raise ValueError("a shelf with nothing to sell must be marked as empty")


@dataclass(frozen=True, eq=False, slots=True)
class ShelfCounts:
    """How often each row's shelf emptied, one number per row.

    The share of empty shelves is ``emptied / judged``. Periods with ``nothing_to_sell`` are in
    neither number.
    """

    emptied: Units
    judged: Units
    nothing_to_sell: Units


@dataclass(frozen=True, eq=False, slots=True)
class ShopLog:
    """The shop's own record. It only grows: ``append`` returns a longer log and edits nothing.

    Periods are counted from 0, at the date ``start``, and real history comes before the replay.
    ``sold``, ``ended_empty``, ``not_observed``, ``nothing_to_sell`` and ``ordered`` are
    [row, period]. ``open``, ``shelf`` and ``transit`` have one more period, because they also hold
    this morning. The last axis of the stock is the one of ``Stock``.

    ``open``: the row is run by this shop, so it may be ordered. Before that, its sales are those
    that the real shop recorded, and its stock and orders are zero.
    """

    # On the class and not in a field, so that no copy of a log can lose it.
    all_sales_shown: ClassVar[bool] = False

    rows: tuple[Row, ...]
    start: date
    every: timedelta
    open: Flags
    sold: Units
    ended_empty: Flags
    not_observed: Flags
    nothing_to_sell: Flags
    ordered: Units
    shelf: Units
    transit: Units

    @classmethod
    def opening(
        cls,
        rows: tuple[Row, ...],
        start: date,
        every: timedelta,
        history: Observed,
        stock: Stock,
        open_now: Flags,
    ) -> Self:
        """A log on the morning before the first order. ``start`` is the date of period 0."""
        size = len(rows)
        sold = counts("history sold", history.sold, (size, None))
        counts("stock shelf", stock.shelf, (size, None))
        open_now = marks("open", open_now, (size,))
        past = sold.shape[1]

        def after_nothing(stock: Units) -> Units:
            nothing = np.zeros((size, past, stock.shape[1]), np.int64)
            return fixed(np.concatenate([nothing, stock[:, None]], axis=1))

        return cls(
            rows=rows,
            start=start,
            every=every,
            open=fixed(np.hstack([np.zeros((size, past), np.bool_), open_now[:, None]])),
            sold=sold,
            ended_empty=history.ended_empty,
            not_observed=history.not_observed,
            nothing_to_sell=history.nothing_to_sell,
            ordered=fixed(np.zeros((size, past), np.int64)),
            shelf=after_nothing(stock.shelf),
            transit=after_nothing(stock.transit),
        )

    @property
    def now(self) -> int:
        """The next period, which is also the number of periods on record."""
        return int(self.sold.shape[1])

    @property
    def open_now(self) -> Flags:
        """The rows that may be ordered this morning."""
        return self.open[:, -1]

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

    def shelf_counts(self, periods: int) -> ShelfCounts:
        """Count the last periods in which a row was open and observed.

        In a log that shows all sales, this is still about the planner's own shelf.
        """
        if periods < 1:
            raise ValueError("periods must be 1 or more")
        since = max(self.now - periods, 0)
        nothing = self.nothing_to_sell[:, since:]
        judged = self.open[:, since : self.now] & ~self.not_observed[:, since:] & ~nothing
        emptied = self.ended_empty[:, since:] & judged
        return ShelfCounts(emptied.sum(axis=1), judged.sum(axis=1), nothing.sum(axis=1))

    def append(self, order: Units, seen: Observed, stock: Stock, open_now: Flags) -> Self:
        """The log after one more period: its order, what was seen, and the next morning."""
        size = (len(self.rows),)
        order = counts("order", order, size)
        counts("sold", seen.sold, size)
        counts("stock shelf", stock.shelf, (*size, self.shelf.shape[2]))
        counts("stock transit", stock.transit, (*size, self.transit.shape[2]))
        open_now = marks("open", open_now, size)

        def grown[T: np.generic](past: npt.NDArray[T], last: npt.NDArray[T]) -> npt.NDArray[T]:
            return fixed(np.concatenate([past, last[:, None]], axis=1))

        return replace(
            self,
            open=grown(self.open, open_now),
            sold=grown(self.sold, seen.sold),
            ended_empty=grown(self.ended_empty, seen.ended_empty),
            not_observed=grown(self.not_observed, seen.not_observed),
            nothing_to_sell=grown(self.nothing_to_sell, seen.nothing_to_sell),
            ordered=grown(self.ordered, order),
            shelf=grown(self.shelf, stock.shelf),
            transit=grown(self.transit, stock.transit),
        )

    def until(self, t: int) -> Self:
        """What was known on the morning before period t, in copies that hold nothing later.

        The rows are copied too: their groups are dicts, which two planners could write notes in.
        """
        if not 0 <= t <= self.now:
            raise ValueError(f"t must be between 0 and {self.now}, not {t}")
        return replace(
            self,
            rows=tuple(replace(row, groups=dict(row.groups)) for row in self.rows),
            open=fixed(self.open[:, : t + 1]),
            sold=fixed(self.sold[:, :t]),
            ended_empty=fixed(self.ended_empty[:, :t]),
            not_observed=fixed(self.not_observed[:, :t]),
            nothing_to_sell=fixed(self.nothing_to_sell[:, :t]),
            ordered=fixed(self.ordered[:, :t]),
            shelf=fixed(self.shelf[:, : t + 1]),
            transit=fixed(self.transit[:, : t + 1]),
        )


@dataclass(frozen=True, eq=False, slots=True)
class AllSalesLog(ShopLog):
    """The log of a yardstick, not of a shop: ``sold`` holds all that was wanted.

    Results from it must be labelled. Here ``ended_empty`` speaks of the planner's own shelf only:
    ``sold`` is the demand itself, not "at least" that much, so it needs no repair.
    """

    all_sales_shown: ClassVar[bool] = True


class Planner(Protocol):
    """Decides, before period t, how many units of each row to order.

    A planner that keeps a cache outside of itself must key it by the content of the log, never by
    row and period: the same row and period mean something else in another run.
    """

    def order(self, log: ShopLog, t: int) -> Units:
        """``log`` ends with period t - 1. Return whole numbers, 0 or more, one per row.

        A row that isn't in ``log.open_now`` must get 0.
        """
        ...
