"""How generous a planner is: one level for all its rows, times the forecast.

The three tuners here see the shop's log only. There is no tuner that knows the true cost in this
package: the evaluation picks such a level itself, and what it runs then is a ``FixedLevel``.
"""

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from shelffog.log import ShopLog
from shelffog.repair import Floats, How, repair
from shelffog.rules import MOST_UNITS, Rules, Stock, Units, play, whole_units

# 0 to 3 in steps of 0.125, then to 6 in steps of 0.25. At level 0 nothing is ordered, so the choice
# ends there by nature. It could go on above 6.
LEVELS = (*(i / 8 for i in range(25)), *(3 + i / 4 for i in range(1, 13)))
# Where a tuned planner ends up depends on where it began, so each one runs from all of these.
STARTS = (1.0, 1.5, 2.0)
# How far the adaptive level moves in a week for a gap of 100 points between the share of empty
# shelves and its target. A gap of 12.5 points moves it as fast as the tuner "share" always moves:
# by 0.125 in four weeks. Fixed before any run, and not tuned.
STEP = 0.25


@dataclass(frozen=True)
class Cadence:
    """How often a planner learns and tunes, and over how many periods it looks back."""

    refit: int
    share_every: int
    share_over: int
    replay_every: int
    replay_over: int
    window: int  # periods of the moving average that stands in for a missing forecast


WEEKLY = Cadence(refit=13, share_every=4, share_over=13, replay_every=13, replay_over=26, window=13)


class Tuner(Protocol):
    """``every``: periods between two decisions, counted from a planner's first order."""

    every: int

    def next(self, log: ShopLog, level: float, issued: Floats, rules: Rules) -> float:
        """The level to use from now on.

        ``issued``, [row, period], holds the forecast that each past order was based on: units over
        the protection period, NaN before the planner's first order.
        """
        ...


class FixedLevel:
    """Never moves."""

    every = 1

    def next(self, log: ShopLog, level: float, issued: Floats, rules: Rules) -> float:
        return level


class ShareTuner:
    """One step up if shelves emptied more often than the target, one step down if less often.

    The share is that of all rows together, over the last ``over`` periods. Periods without a
    record, before a row opened or with nothing to sell are left out.
    """

    def __init__(self, target: float, every: int, over: int) -> None:
        if not 0 <= target <= 1:
            raise ValueError("the target is a share, 0 to 1")
        self.target, self.every, self.over = target, every, over

    def next(self, log: ShopLog, level: float, issued: Floats, rules: Rules) -> float:
        counts = log.shelf_counts(self.over)
        judged = int(counts.judged.sum())
        if judged == 0:
            return level
        share = int(counts.emptied.sum()) / judged
        change = (share > self.target) - (share < self.target)
        return LEVELS[min(max(LEVELS.index(level) + change, 0), len(LEVELS) - 1)]


class AdaptiveLevel:
    """Moves the level every period, by ``step`` times the gap between two shares of empty shelves:
    the one of the last period, all rows together, and the target.

    This is the update of adaptive conformal inference (Gibbs and Candès, 2021), with an empty shelf
    in the place of a miss. The further off, the longer the step, so it comes to rest where
    ``ShareTuner`` keeps swinging. The level needn't be one of ``LEVELS``, but stays in their range.

    It promises nothing about later shares. An order arrives after the lead time, and what a shelf
    could not sell changes the forecasts that the level is multiplied with.
    """

    every = 1

    def __init__(self, target: float, step: float) -> None:
        if not 0 <= target <= 1:
            raise ValueError("the target is a share, 0 to 1")
        if not step > 0:
            raise ValueError("the step must be above 0")
        self.target, self.step = target, step

    def update(self, ended_empty_share: float) -> float:
        """How far to move the level after a period in which this share of the shelves emptied."""
        return self.step * (ended_empty_share - self.target)

    def next(self, log: ShopLog, level: float, issued: Floats, rules: Rules) -> float:
        counts = log.shelf_counts(self.every)
        judged = int(counts.judged.sum())
        if judged == 0:
            return level
        moved = level + self.update(int(counts.emptied.sum()) / judged)
        return min(max(moved, LEVELS[0]), LEVELS[-1])


class ReplayTuner:
    """Replays each level on the planner's own repaired log and takes the cheapest.

    It goes back ``over`` periods, or to the planner's first order. Each level starts from the stock
    of that morning and gets the forecasts issued since. Only rows that were open by then take part.
    A period that the repair left out sells what the log says, but costs nothing: nobody knows what
    it cost. Between equally cheap levels, the one closest to the present level wins.
    """

    def __init__(self, how: How, cover: int, every: int, over: int, window: int) -> None:
        self.how, self.cover = how, cover
        self.every, self.over, self.window = every, over, window

    def next(self, log: ShopLog, level: float, issued: Floats, rules: Rules) -> float:
        costs = self.costs(log, issued, rules)
        if costs is None:
            return level
        return min(zip(costs, LEVELS, strict=True), key=lambda x: (x[0], abs(x[1] - level), x[1]))[
            1
        ]

    def costs(self, log: ShopLog, issued: Floats, rules: Rules) -> list[int] | None:
        """What each level would have cost, or None if there is nothing to replay."""
        ordered = np.flatnonzero(~np.isnan(issued).all(axis=0))
        if not len(ordered):
            return None
        since = max(int(ordered[0]), log.now - self.over)
        rows = np.flatnonzero(log.open[:, since])
        if not len(rows):
            return None
        history = repair(log, self.how, issued / self.cover, self.window)
        counted = history.weight[rows, since:] > 0
        wanted = np.where(counted, history.value[rows, since:], log.sold[rows, since:])
        forecast = issued[rows, since:]
        shelf, transit = log.shelf[rows, since], log.transit[rows, since]
        # Slow rows want parts of a unit, so the replay counts in thousandths where they fit.
        most = max(float(part.max()) for part in (wanted, forecast, shelf, transit))
        scale = 1000 if most * 1000 * LEVELS[-1] * (self.cover + 1) < MOST_UNITS else 1
        times = len(LEVELS)
        levels = np.repeat(LEVELS, len(rows))
        stock = Stock(np.tile(shelf * scale, (times, 1)), np.tile(transit * scale, (times, 1)))
        wanted_units = np.tile(whole_units(wanted * scale), (times, 1))
        paid: Units = np.zeros(len(levels), np.int64)
        for i in range(wanted.shape[1]):
            target = levels * np.tile(forecast[:, i], times)
            order = whole_units(target - stock.total / scale) * scale
            period = play(rules, stock, wanted_units[:, i], order)
            stock = period.stock
            cost = (
                rules.hold * stock.shelf.sum(axis=1)
                + rules.lost * period.lost
                + rules.expired * period.expired
            )
            paid += np.where(np.tile(counted[:, i], times), cost, 0)
        return [int(total) for total in paid.reshape(times, -1).sum(axis=1)]
