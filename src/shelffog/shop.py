"""The simulated shop. It holds what people really wanted, so planners may not import this module.

Only the evaluation may. ``scripts/check_wall.py`` refuses any other import.
"""

from dataclasses import dataclass, field
from typing import NoReturn

import numpy as np

from shelffog.log import Observed, Planner, ShopLog
from shelffog.rules import Flags, Rules, Stock, Units, counts, marks, play


class Demand:
    """What people wanted, [row, period], sealed: only the shop opens it.

    ``not_observed`` marks periods without a usable record. Deliveries still arrive then, but there
    are no sales and no cost, and the numbers given for them are ignored.
    """

    __slots__ = ("_not_observed", "_wanted")

    def __init__(self, wanted: Units, not_observed: Flags | None = None) -> None:
        self._wanted = counts("wanted", wanted, (None, None))
        flags = np.zeros(wanted.shape, np.bool_) if not_observed is None else not_observed
        self._not_observed = marks("not_observed", flags, wanted.shape)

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
    a record, though goods may be left on the shelf or expire then.
    """

    left: Units = field(repr=False)
    lost: Units = field(repr=False)
    expired: Units = field(repr=False)
    cost: Units = field(repr=False)


class Shop:
    """Plays one period after another. Its stock carries over and never restarts."""

    def __init__(self, demand: Demand, rules: Rules, start: Stock) -> None:
        start.check(rules)
        if demand.shape[0] != len(start.shelf):
            raise ValueError("the demand and the stock don't have the same number of rows")
        self._demand, self._rules, self._stock = demand, rules, start
        self._entries: list[tuple[Units, Units, Units, Units]] = []

    @property
    def stock(self) -> Stock:
        return self._stock

    @property
    def periods_left(self) -> int:
        return self._demand.shape[1] - len(self._entries)

    def step(self, order: Units) -> Observed:
        """Play the next period. The order is placed before it, and arrives after the lead time."""
        if self.periods_left == 0:
            raise ValueError("no period left to play")
        now = len(self._entries)
        hidden = self._demand._not_observed[:, now]
        wanted = np.where(hidden, 0, self._demand._wanted[:, now])
        period = play(self._rules, self._stock, wanted, order)
        left = period.stock.shelf.sum(axis=1)
        cost = (
            self._rules.hold * left
            + self._rules.lost * period.lost
            + self._rules.expired * period.expired
        )
        self._entries.append((left, period.lost, period.expired, np.where(hidden, 0, cost)))
        self._stock = period.stock
        return Observed(period.sold, period.sold_out & ~hidden, hidden)

    def ledger(self) -> Ledger:
        """The truth about every period played so far."""
        if not self._entries:
            return Ledger(*(np.zeros((self._demand.shape[0], 0), np.int64) for _ in range(4)))
        left, lost, expired, cost = zip(*self._entries, strict=True)
        return Ledger(*(np.stack(part, axis=1) for part in (left, lost, expired, cost)))


def replay(shop: Shop, planner: Planner, log: ShopLog) -> ShopLog:
    """Let a planner run the shop until the demand ends, and return its log.

    Before each period, the planner gets a separate copy of the log, up to the period before.
    """
    if not (
        np.array_equal(log.stock.shelf, shop.stock.shelf)
        and np.array_equal(log.stock.transit, shop.stock.transit)
    ):
        raise ValueError("the log and the shop don't have the same stock")
    while shop.periods_left:
        order = planner.order(log.until(log.now), log.now)
        seen = shop.step(order)
        if log.all_sales_shown:
            wanted = seen.sold + shop.ledger().lost[:, -1]
            seen = Observed(wanted, seen.ended_empty, seen.not_observed)
        log = log.append(order, seen, shop.stock)
    return log
