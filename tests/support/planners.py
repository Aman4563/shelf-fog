"""Planners that only the tests use. Importing this module puts them in the roster."""

from datetime import date

import numpy as np

from shelffog import roster
from shelffog.forecast import TreeSettings
from shelffog.log import ShopLog
from shelffog.monitor import CENSORED, EMPTY, IN_STOCK, SALES, Usual
from shelffog.roster import FORECASTERS, ROSTER, Entry, entries
from shelffog.rules import Flags, Rules, Units, play, whole_units
from shelffog.settings import LOST, AlarmSettings, Settings


def up_to(level: np.ndarray, log: ShopLog) -> Units:
    """Order what lifts the stock to this level, for the open rows only."""
    return whole_units(np.where(log.open_now, level - log.position, 0.0))


class FixedOrders:
    """Orders written down beforehand, one column per period of the replay, then nothing."""

    def __init__(self, orders: Units) -> None:
        self.orders = orders
        self.asked = 0

    def order(self, log: ShopLog, t: int) -> Units:
        column, self.asked = self.asked, self.asked + 1
        if column >= self.orders.shape[1]:
            return np.zeros(len(log.rows), np.int64)
        return np.where(log.open_now, self.orders[:, column], 0)


class MovingAverage:
    """Order up to the mean of the last periods with a usable record, times the periods to cover."""

    def __init__(self, window: int, cover: int) -> None:
        self.window, self.cover = window, cover

    def order(self, log: ShopLog, t: int) -> Units:
        known = ~log.not_observed[:, -self.window :]
        sold = np.where(known, log.sold[:, -self.window :], 0).sum(axis=1)
        mean = sold / np.maximum(known.sum(axis=1), 1)
        return up_to(mean * self.cover, log)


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
        return up_to(np.outer(base, coming).sum(axis=1), log)

    @staticmethod
    def _week(day: date) -> int:
        return day.isocalendar().week


class PerfectForesight:
    """Knows every unit that will be wanted, so it orders what each period lacks and no more.

    A period without a usable record sells nothing, so nothing is ordered for it.
    """

    def __init__(self, wanted: Units, hidden: Flags, rules: Rules) -> None:
        self.wanted, self.rules = np.where(hidden, 0, wanted), rules
        self.now = -1

    def order(self, log: ShopLog, t: int) -> Units:
        self.now += 1
        nothing = np.zeros(len(log.rows), np.int64)
        arrival = self.now + self.rules.lead
        if arrival >= self.wanted.shape[1]:
            return nothing
        stock = log.stock
        for period in range(self.now, arrival):
            stock = play(self.rules, stock, self.wanted[:, period], nothing).stock
        # The order itself is the last thing to arrive, so all else is on the shelf by then.
        lacking = np.maximum(self.wanted[:, arrival] - stock.shelf.sum(axis=1), 0)
        return np.where(log.open_now, lacking, 0)


class BoldAfterSellOut:
    """Treats a sell-out as one more unit than was sold, so it leans on every mark in the log."""

    def order(self, log: ShopLog, t: int) -> Units:
        known = ~log.not_observed
        guess = np.where(known, log.sold + log.ended_empty, 0).sum(axis=1)
        return up_to(3 * guess / np.maximum(known.sum(axis=1), 1), log)


class ShareTuner:
    """Moves its level by the share of shelves that emptied, every 13 weeks or 28 days.

    It looks back over 13 weeks or 56 days.
    """

    def __init__(self, act: int, look_back: int, cover: int) -> None:
        self.act, self.look_back = act, look_back
        self.average = MovingAverage(look_back, cover)
        self.level = 1.0
        self.asked = 0

    def order(self, log: ShopLog, t: int) -> Units:
        if self.asked and self.asked % self.act == 0:
            counts = log.shelf_counts(self.look_back)
            share = counts.emptied.sum() / max(counts.judged.sum(), 1)
            self.level = float(np.clip(self.level + (0.25 if share > 0.2 else -0.25), 0.5, 3))
        self.asked += 1
        return whole_units(self.level * self.average.order(log, t))


def share_tuner(rules: Rules) -> ShareTuner:
    daily = rules.shelf_life is not None
    return ShareTuner(28 if daily else 13, 56 if daily else 13, rules.lead + 1)


def add(name: str, entry: Entry) -> None:
    """Only tests may add to the roster from outside."""
    roster._roster[name] = entry


add("test: moving average", Entry(lambda rules: MovingAverage(6, rules.lead + 1)))
add("test: bold after a sell-out", Entry(lambda rules: BoldAfterSellOut()))
add("test: share tuner", Entry(share_tuner))
add("test: benchmark", Entry(lambda rules: Benchmark()))
add(
    "YARDSTICK test: moving average, all sales",
    Entry(lambda rules: MovingAverage(6, rules.lead + 1), True),
)
add("YARDSTICK test: benchmark, all sales", Entry(lambda rules: Benchmark(), True))


# Made-up settings, so that every planner is tested before anything was chosen on real sales. The
# trees are small, as the made-up shops are. The alarms go off often, so that they matter there.
LEVELS = {SALES: (-3.0, 3.0), IN_STOCK: (-3.0, 2.0), EMPTY: (None, 3.0), CENSORED: (-3.0, 4.0)}
ALARMS = AlarmSettings(Usual(0.8, 0.7), alone=LEVELS, together=LEVELS)
SETTINGS = Settings(
    window=9,
    alpha=0.2,
    beta=0.1,
    trees=TreeSettings(12, 6, 0.2, 5, 1.3, 0.8, 1.0),
    count_rounds=12,
    spread=0.5,
    targets={name: dict(zip(LOST, (0.15, 0.3, 0.45), strict=True)) for name in FORECASTERS},
    alarms={name: ALARMS for name in ("trees", "average")},
)
for name, entry in entries(SETTINGS):
    if name not in ROSTER:
        add(name, entry)
