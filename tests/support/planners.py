"""Planners that only the tests use."""

from datetime import date

import numpy as np

from shelffog.log import ShopLog
from shelffog.rules import Rules, Units, play, whole_units


class FixedOrders:
    """Orders written down beforehand, one column per period of the replay, then nothing."""

    def __init__(self, orders: Units) -> None:
        self.orders = orders

    def order(self, log: ShopLog, t: int) -> Units:
        column = t - log.opened
        if column >= self.orders.shape[1]:
            return np.zeros(len(log.rows), np.int64)
        return self.orders[:, column]


class MovingAverage:
    """Order up to the mean of the last periods with a usable record, times the periods to cover."""

    def __init__(self, window: int, cover: int) -> None:
        self.window, self.cover = window, cover

    def order(self, log: ShopLog, t: int) -> Units:
        known = ~log.not_observed[:, -self.window :]
        sold = np.where(known, log.sold[:, -self.window :], 0).sum(axis=1)
        mean = sold / np.maximum(known.sum(axis=1), 1)
        return whole_units(mean * self.cover - log.position)


class Benchmark:
    """The competition's benchmark: a seasonal moving average, ordered up to four weeks.

    Written for this project from the arithmetic of the publisher's vn2_benchmark.py (MIT). The
    seasonal factor of a week number is the mean of its weekly means over all rows, scaled so that
    the factors average 1. A week number without a sale on record gets the factor 1, which the
    organiser's files never need.
    """

    WINDOW, COVER = 13, 4

    def order(self, log: ShopLog, t: int) -> Units:
        known = ~log.not_observed
        sales = np.where(known, log.sold, 0)
        seen = known.sum(axis=0)
        weekly = sales.sum(axis=0) / np.maximum(seen, 1)
        numbers = np.array([self._week(log.date_of(i)) for i in range(t)])
        means = {
            n: float(weekly[(numbers == n) & (seen > 0)].mean()) for n in set(numbers[seen > 0])
        }
        factors = {n: mean for n, mean in sorted(means.items()) if mean > 0}
        scale = float(np.mean(list(factors.values()))) if factors else 1.0
        season = np.array([factors.get(n, scale) / scale for n in numbers])
        recent = (sales / season)[:, -self.WINDOW :].sum(axis=1)
        base = recent / np.maximum(known[:, -self.WINDOW :].sum(axis=1), 1)
        ahead = [self._week(log.date_of(t + i)) for i in range(self.COVER)]
        coming = np.array([factors.get(n, scale) / scale for n in ahead])
        return whole_units(np.outer(base, coming).sum(axis=1) - log.position)

    @staticmethod
    def _week(day: date) -> int:
        return day.isocalendar().week


class PerfectForesight:
    """Knows every unit that will be wanted, so it orders what each period lacks and no more.

    A period without a usable record sells nothing, so nothing is ordered for it.
    """

    def __init__(self, wanted: Units, rules: Rules) -> None:
        self.wanted, self.rules = wanted, rules

    def order(self, log: ShopLog, t: int) -> Units:
        now = t - log.opened
        nothing = np.zeros(len(log.rows), np.int64)
        arrival = now + self.rules.lead
        if arrival >= self.wanted.shape[1]:
            return nothing
        stock = log.stock
        for period in range(now, arrival):
            stock = play(self.rules, stock, self.wanted[:, period], nothing).stock
        # The order itself is the last thing to arrive, so all else is on the shelf by then.
        return np.maximum(self.wanted[:, arrival] - stock.shelf.sum(axis=1), 0)


class BoldAfterSellOut:
    """Treats a sell-out as one more unit than was sold, so it leans on every mark in the log."""

    def order(self, log: ShopLog, t: int) -> Units:
        known = ~log.not_observed
        guess = np.where(known, log.sold + log.ended_empty, 0).sum(axis=1)
        return whole_units(3 * guess / np.maximum(known.sum(axis=1), 1) - log.position)
