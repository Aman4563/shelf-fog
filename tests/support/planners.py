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
    the factors average 1.
    """

    WINDOW, COVER = 13, 4

    def order(self, log: ShopLog, t: int) -> Units:
        sales = np.where(log.not_observed, np.nan, log.sold.astype(float))
        numbers = np.array([self._week(log.date_of(i)) for i in range(t)])
        weekly = np.nanmean(sales, axis=0)
        factors = {n: float(np.nanmean(weekly[numbers == n])) for n in sorted(set(numbers))}
        scale = float(np.mean(list(factors.values())))
        season = np.array([factors[n] / scale for n in numbers])
        recent = (sales / season)[:, -self.WINDOW :]
        known = ~np.isnan(recent)
        base = np.where(known, recent, 0.0).sum(axis=1) / np.maximum(known.sum(axis=1), 1)
        ahead = [factors[self._week(log.date_of(t + i))] / scale for i in range(self.COVER)]
        return whole_units(np.outer(base, ahead).sum(axis=1) - log.position)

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
