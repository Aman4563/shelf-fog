"""The simulated shop. It holds what people really wanted, so planners may not import this module.

Only the evaluation may. ``scripts/check_wall.py`` refuses any other import.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import NoReturn

import numpy as np

from shelffog.log import Observed, Planner, ShopLog
from shelffog.roster import ROSTER, check_label
from shelffog.rules import Flags, Rules, Stock, Units, counts, marks, play


class Demand:
    """What people wanted, [row, period], sealed: only the shop opens it.

    ``start`` is the date of the first period and ``every`` the time between two periods.
    ``not_observed`` marks periods without a usable record. Deliveries still arrive then, but there
    are no sales and no cost, and the numbers given for them are ignored.

    Until a row opens, its numbers go into the log as the sales that the real shop recorded. So they
    must be recorded sales there, not an estimate of demand.
    """

    __slots__ = ("_not_observed", "_wanted", "every", "start")

    def __init__(
        self, wanted: Units, start: date, every: timedelta, not_observed: Flags | None = None
    ) -> None:
        self._wanted = counts("wanted", wanted, (None, None))
        flags = np.zeros(wanted.shape, np.bool_) if not_observed is None else not_observed
        self._not_observed = marks("not_observed", flags, wanted.shape)
        self.start, self.every = start, every

    @property
    def shape(self) -> tuple[int, ...]:
        return self._wanted.shape

    def __repr__(self) -> str:
        return f"Demand({self.shape[0]} rows, {self.shape[1]} periods, sealed)"

    def __reduce__(self) -> NoReturn:
        raise TypeError("demand is sealed: it can't be pickled or copied")


@dataclass(frozen=True, eq=False, slots=True)
class Ledger:
    """What really happened, [row, period]. No planner may see it.

    ``cost`` is an integer, in tenths of a euro under the VN2 rules. It is zero in a period without
    a record, though goods may be left on the shelf or expire then. All is zero until the row is
    ``open``.
    """

    open: Flags = field(repr=False)
    left: Units = field(repr=False)
    lost: Units = field(repr=False)
    expired: Units = field(repr=False)
    cost: Units = field(repr=False)


class Shop:
    """Plays one period after another. Its stock carries over and never restarts.

    ``opens`` is the period of the demand, counted from 0, on whose morning each row opens. By
    default, all open at once. ``start`` is each row's stock on its own opening morning. It is the
    caller's duty to work it out from sales before that morning only.
    """

    def __init__(
        self, demand: Demand, rules: Rules, start: Stock, opens: Units | None = None
    ) -> None:
        start.check(rules)
        size = demand.shape[0]
        if size != len(start.shelf):
            raise ValueError("the demand and the stock don't have the same number of rows")
        self._opens = counts("opens", np.zeros(size, np.int64) if opens is None else opens, (size,))
        self._demand, self._rules, self._start = demand, rules, start
        self._entries: list[tuple[Flags, Units, Units, Units, Units]] = []
        nothing = Stock(np.zeros_like(start.shelf), np.zeros_like(start.transit))
        self._stock = self._with_openings(nothing, 0)

    def _with_openings(self, stock: Stock, period: int) -> Stock:
        """The stock of the morning before a period, with that of the rows that open on it."""
        opens = (self._opens == period)[:, None]
        return Stock(
            np.where(opens, self._start.shelf, stock.shelf),
            np.where(opens, self._start.transit, stock.transit),
        )

    @property
    def stock(self) -> Stock:
        """The stock this morning, zero for a row that hasn't opened yet."""
        return self._stock

    @property
    def open_now(self) -> Flags:
        """The rows that may be ordered this morning."""
        return self._opens <= len(self._entries)

    @property
    def every(self) -> timedelta:
        return self._demand.every

    @property
    def today(self) -> date:
        """The date of the next period."""
        return self._demand.start + len(self._entries) * self._demand.every

    @property
    def periods_left(self) -> int:
        return self._demand.shape[1] - len(self._entries)

    def step(self, order: Units) -> Observed:
        """Play the next period. The order is placed before it, and arrives after the lead time."""
        if self.periods_left == 0:
            raise ValueError("no period left to play")
        now, is_open = len(self._entries), self.open_now
        order = counts("order", order, is_open.shape)
        if order[~is_open].any():
            raise ValueError("order: a row that hasn't opened yet can't be ordered")
        hidden = self._demand._not_observed[:, now]
        counted = is_open & ~hidden
        recorded = np.where(hidden, 0, self._demand._wanted[:, now])
        period = play(self._rules, self._stock, np.where(is_open, recorded, 0), order)
        left = period.stock.shelf.sum(axis=1)
        cost = (
            self._rules.hold * left
            + self._rules.lost * period.lost
            + self._rules.expired * period.expired
        )
        seen = Observed(
            sold=np.where(is_open, period.sold, recorded),
            ended_empty=period.sold_out & counted,
            not_observed=hidden,
            nothing_to_sell=period.nothing_to_sell & counted,
        )
        stock = self._with_openings(period.stock, now + 1)
        # Nothing above has changed the shop, so a refusal leaves it as it was.
        entry = (is_open, left, period.lost, period.expired, np.where(counted, cost, 0))
        self._entries.append(entry)
        self._stock = stock
        return seen

    def ledger(self) -> Ledger:
        """The truth about every period played so far."""
        if not self._entries:
            size = (self._demand.shape[0], 0)
            return Ledger(np.zeros(size, np.bool_), *(np.zeros(size, np.int64) for _ in range(4)))
        is_open, left, lost, expired, cost = (
            np.stack(part, axis=1) for part in zip(*self._entries, strict=True)
        )
        return Ledger(is_open, left, lost, expired, cost)


@dataclass(frozen=True, eq=False, slots=True)
class Replayed:
    """A finished run. The planner still holds its own notes, such as the forecasts it issued."""

    log: ShopLog
    planner: Planner


def replay(shop: Shop, name: str, log: ShopLog) -> ShopLog:
    """Let a planner of the roster run the shop until the demand ends, and return its log."""
    return replay_with_notes(shop, name, log).log


def replay_with_notes(shop: Shop, name: str, log: ShopLog) -> Replayed:
    """Let a planner of the roster run the shop until the demand ends.

    Before each period, the planner gets a separate copy of the log, up to the period before.
    """
    if not isinstance(name, str) or name not in ROSTER:
        raise ValueError(f"{name!r} is not a name in the roster, so its peeking is not tested")
    entry = ROSTER[name]
    check_label(name, entry)
    if entry.every not in (None, shop.every):
        raise ValueError(f"{name}: not made for a period every {shop.every.days} days")
    if entry.lost and shop._rules.lost not in entry.lost:
        raise ValueError(f"{name}: no settings for a lost sale at {shop._rules.lost}")
    if entry.all_sales_shown != log.all_sales_shown:
        raise ValueError(f"{name}: the roster and the log disagree on whether all sales are shown")
    if (log.every, log.date_of(log.now)) != (shop.every, shop.today):
        raise ValueError(
            f"the log goes on at {log.date_of(log.now)}, every {log.every.days} days, "
            f"but the demand at {shop.today}, every {shop.every.days} days"
        )
    if not (
        np.array_equal(log.stock.shelf, shop.stock.shelf)
        and np.array_equal(log.stock.transit, shop.stock.transit)
        and np.array_equal(log.open_now, shop.open_now)
    ):
        raise ValueError("the log and the shop don't have the same stock or open rows")
    planner = entry.make(shop._rules)
    while shop.periods_left:
        order = planner.order(log.until(log.now), log.now)
        seen = shop.step(order)
        if log.all_sales_shown:
            wanted = seen.sold + shop._entries[-1][2]
            seen = Observed(wanted, seen.ended_empty, seen.not_observed, seen.nothing_to_sell)
        log = log.append(order, seen, shop.stock, shop.open_now)
    return Replayed(log, planner)
