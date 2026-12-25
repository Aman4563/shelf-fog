"""Four numbers that a shop can watch, and the alarms that they raise.

An order has to last for several periods. So a forecast is judged by all of them together, as soon
as the last one is over. Each number has two readings:

- ``score`` is one figure for the whole shop, about the latest forecasts that can be judged.
- ``drift`` is one figure per row: how far the last periods lie from what was planned, counted so
  that misses to the same side add up and others cancel. Alarms come from it.

All this is worked out from a shop's log and the forecasts that it ordered by. Neither of them
holds what an empty shelf hid, so an alarm can suspect hidden demand but never know it.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from shelffog.log import ShopLog
from shelffog.loss import loss, slopes
from shelffog.repair import Floats
from shelffog.rules import Flags, Units

SALES, IN_STOCK, EMPTY, CENSORED = "sales", "in-stock", "empty", "censored"
SCORE = "score"  # not one of the four. See ``CensoredScore``.
KINDS = ("none", "demand_fell", "demand_rose", "shelf_hides")
WINDOW = 13  # periods that an alarm looks back over
EMPTY_WINDOW = 26  # the same for the share of empty shelves. See ``EmptyShare``.
LEAST = 6  # forecasts in the window that can be judged, or the row isn't watched yet
REST = 13  # periods after an alarm in which its row raises no other
FALSE_ALARMS = 0.05  # per watched row and year: what the levels allow on the tuning year
SMALLEST = 0.05  # units. Nobody can be surprised by a sale if a forecast may be exactly nothing.

# The number raises an alarm below the first level or above the second one. None: never.
Levels = Mapping[str, tuple[float | None, float | None]]


@dataclass(frozen=True)
class Usual:
    """How far a forecast usually misses: ``scale`` x forecast ^ ``power``, in units.

    A forecast of less than one unit counts as one.
    """

    scale: float
    power: float

    def __call__(self, forecast: Floats) -> Floats:
        found: Floats = self.scale * np.maximum(forecast, 1.0) ** self.power
        return found


@dataclass(frozen=True, eq=False, slots=True)
class Totals:
    """Forecasts of several periods together, [row, forecast], and what came of them.

    ``sold``, ``empty`` and ``nothing``, [row, forecast, period], are the shop's record of each
    period. ``usable``: the row was open and ordered by this forecast, and each of its periods was
    observed.
    """

    forecast: Floats
    sold: Units
    empty: Flags
    nothing: Flags
    usable: Flags


def totals(log: ShopLog, issued: Floats, t: int, cover: int, periods: int) -> Totals:
    """The forecasts that lie in the last ``periods`` periods before t with all they were for."""
    if log.all_sales_shown:
        raise ValueError("a yardstick is shown all sales, so its marks don't say what it lacked")
    first = np.arange(max(t - periods, 0), t - cover + 1)
    ahead = first[:, None] + np.arange(cover)
    forecast = issued[:, first]
    observed = ~log.not_observed[:, ahead].any(axis=2)
    return Totals(
        forecast,
        log.sold[:, ahead],
        log.ended_empty[:, ahead],
        log.nothing_to_sell[:, ahead],
        log.open[:, first] & observed & ~np.isnan(forecast),
    )


def watched(log: ShopLog, issued: Floats, t: int, cover: int) -> Flags:
    """The rows with enough forecasts behind them on the morning before period t."""
    enough: Flags = totals(log, issued, t, cover, WINDOW).usable.sum(axis=1) >= LEAST
    return enough


def _ratio(above: Floats, below: Floats) -> Floats:
    """NaN where there is nothing to divide by."""
    found: Floats = np.divide(above, below, out=np.full(above.shape, np.nan), where=below > 0)
    return found


class Monitor(ABC):
    """``cover``: the periods that a forecast is for."""

    name: ClassVar[str]

    def __init__(self, cover: int) -> None:
        self.cover = cover

    @abstractmethod
    def parts(self, log: ShopLog, issued: Floats, t: int) -> tuple[Floats, Floats]:
        """Two figures per row. The score is the sum of the first ones by that of the others."""

    @abstractmethod
    def drift(self, log: ShopLog, issued: Floats, t: int) -> Floats:
        """Per row, on the morning before period t. NaN where nothing can be judged."""

    def score(self, log: ShopLog, issued: Floats, t: int) -> float:
        """For all rows together, on the morning before period t. NaN if nothing can be judged."""
        above, below = (part.sum(keepdims=True) for part in self.parts(log, issued, t))
        return float(_ratio(above, below)[0])


class SalesError(Monitor):
    """The error on own sales, which most shops report: units missed per unit sold.

    It takes the record for what was wanted, also where the shelf emptied.
    """

    name = SALES

    def __init__(self, cover: int, usual: Usual) -> None:
        super().__init__(cover)
        self.usual = usual

    def _counted(self, found: Totals) -> Flags:
        return found.usable

    def _taken(self, found: Totals) -> Floats:
        """The units that are taken for what was wanted, per forecast."""
        taken: Floats = found.sold.sum(axis=2).astype(np.float64)
        return taken

    def parts(self, log: ShopLog, issued: Floats, t: int) -> tuple[Floats, Floats]:
        found = totals(log, issued, t, self.cover, self.cover)
        counted, taken = self._counted(found), self._taken(found)
        missed = np.where(counted, np.abs(taken - found.forecast), 0.0)
        return missed.sum(axis=1), np.where(counted, taken, 0.0).sum(axis=1)

    def drift(self, log: ShopLog, issued: Floats, t: int) -> Floats:
        """The sum of the misses, in units of what such a sum usually is.

        A period belongs to as many forecasts as a forecast has periods, so its luck counts that
        often. That makes the variance of the sum ``cover`` times that of separate misses.
        """
        found = totals(log, issued, t, self.cover, WINDOW)
        counted = self._counted(found)
        missed = np.where(counted, self._taken(found) - found.forecast, 0.0).sum(axis=1)
        usual = np.where(counted, self.usual(found.forecast) ** 2, 0.0).sum(axis=1)
        return _ratio(missed, np.sqrt(self.cover * usual))


class InStockError(SalesError):
    """The same error without the forecasts during which the shelf emptied.

    What is left is known to be all that was wanted. But an unusually good week is more likely to
    empty the shelf, so the weeks that are left are the weaker ones.
    """

    name = IN_STOCK

    def _counted(self, found: Totals) -> Flags:
        counted: Flags = found.usable & ~found.empty.any(axis=2)
        return counted


class CensoredError(SalesError):
    """The error that reads an empty shelf as "at least this many".

    A period that left goods counts with its sales. One that ended empty counts with the number to
    be expected behind it, E[D | D >= x]. For that, demand of one period is taken as negative
    binomial around its share of the forecast, as in ``loss.py``.

    Each period is judged by itself. To call the whole total "at least" as soon as one period ended
    empty would overshoot, because it forgets which one was cut off.
    """

    name = CENSORED

    def __init__(self, cover: int, usual: Usual, spread: float) -> None:
        super().__init__(cover, usual)
        self.spread = spread

    def _mean(self, found: Totals) -> Floats:
        """Of one period, with an axis for the periods."""
        forecast = np.maximum(np.nan_to_num(found.forecast), SMALLEST)
        mean: Floats = forecast[:, :, None] / self.cover
        return mean

    def _taken(self, found: Totals) -> Floats:
        mean = self._mean(found)
        # The gradient of the loss is that of an exact record of the units to be expected.
        gradient, _ = slopes(found.sold.astype(np.float64), found.empty, mean, self.spread)
        taken: Floats = (mean - gradient * (1 + self.spread * mean)).sum(axis=2)
        return taken


class CensoredScore(CensoredError):
    """The plain score behind that reading, which is a trap. It isn't one of the four numbers.

    It is minus the logarithm of the chance of the record: P(D = x) for a period that left goods,
    and P(D >= x) for one that ended empty. For the same forecast and week, it is lowest if the
    forecast is right. But P(D >= x) is never smaller than P(D = x). So from week to week it looks
    better the emptier the shelves are, whatever the forecast is worth.
    """

    name = SCORE

    def parts(self, log: ShopLog, issued: Floats, t: int) -> tuple[Floats, Floats]:
        found = totals(log, issued, t, self.cover, self.cover)
        sold = found.sold.astype(np.float64)
        surprise = loss(sold, found.empty, self._mean(found), self.spread).sum(axis=2)
        counted = self._counted(found)
        return np.where(counted, surprise, 0.0).sum(axis=1), counted.sum(axis=1).astype(np.float64)


class EmptyShare(Monitor):
    """The share of shelves that emptied, beside the share ``planned`` that the level aims at.

    Periods with nothing to sell are left out, as in ``ShopLog.shelf_counts``.

    The drift counts periods, so there is a most that it can reach: when all of them emptied the
    shelf. Over ``WINDOW`` periods, too many rows get there for an alarm, and above that no level is
    left. So it looks back over ``EMPTY_WINDOW``, where a shelf that stays empty goes on to stand
    out.
    """

    name = EMPTY

    def __init__(self, cover: int, planned: float) -> None:
        super().__init__(cover)
        self.planned = planned

    def parts(self, log: ShopLog, issued: Floats, t: int) -> tuple[Floats, Floats]:
        found = totals(log, issued, t, self.cover, self.cover)
        judged = found.usable[:, :, None] & ~found.nothing
        emptied = (judged & found.empty).sum(axis=(1, 2)).astype(np.float64)
        return emptied, judged.sum(axis=(1, 2)).astype(np.float64)

    def drift(self, log: ShopLog, issued: Floats, t: int) -> Floats:
        """How many more emptied than planned, in units of what such a number usually is."""
        if log.all_sales_shown:
            raise ValueError("a yardstick is shown all sales: nobody watches it")
        last = slice(max(t - EMPTY_WINDOW, 0), t)
        judged = log.open[:, last] & ~log.not_observed[:, last] & ~log.nothing_to_sell[:, last]
        emptied, count = (judged & log.ended_empty[:, last]).sum(axis=1), judged.sum(axis=1)
        usual = np.sqrt(count * self.planned * (1 - self.planned))
        return _ratio(emptied - count * self.planned, usual)


def monitors(cover: int, planned: float, usual: Usual, spread: float) -> list[Monitor]:
    """All four numbers."""
    return [
        SalesError(cover, usual),
        InStockError(cover, usual),
        EmptyShare(cover, planned),
        CensoredError(cover, usual, spread),
    ]


def diagnose(numbers: Mapping[str, Floats], levels: Levels) -> Units:
    """What the drifts of each row suspect, as a place in ``KINDS``. 0 is no alarm.

    A number that is watched alone has only its own side to go by. Several are read in this order:

    1. Even the record lies far above the forecast, and it can only be too low: demand rose.
    2. The shelf emptied far more often than planned, or its marks point to far more than was
       forecast: the shelf hides demand.
    3. Goods were left, and still far less was sold than forecast: demand fell.
    4. Far less was sold than forecast, but not where goods were left: the shelf hides demand.
    """
    size = len(next(iter(numbers.values())))
    above, below = ({name: np.zeros(size, np.bool_) for name in _ALL} for _ in range(2))
    for name, values in numbers.items():
        low, high = levels[name]
        if low is not None:
            below[name] = values < low
        if high is not None:
            above[name] = values > high
    fell, rose, hides = (KINDS.index(kind) for kind in KINDS[1:])
    if len(numbers) == 1:
        (name,) = numbers
        up = hides if name == EMPTY else rose
        return np.where(above[name], up, np.where(below[name], fell, 0)).astype(np.int64)
    rules = [
        (above[SALES] | above[IN_STOCK], rose),
        (above[EMPTY] | above[CENSORED], hides),
        (below[IN_STOCK] | below[CENSORED], fell),
        (below[SALES], hides),
    ]
    return np.select([rule for rule, _ in rules], [kind for _, kind in rules], 0).astype(np.int64)


_ALL = (SALES, IN_STOCK, EMPTY, CENSORED)


@dataclass(frozen=True)
class Alarm:
    """``kind`` is one of ``KINDS``. ``since``: the period on whose morning it went off."""

    row: int
    kind: str
    since: int


class Watch:
    """Looks at every row on every morning. It can't be used for a second run.

    ``rows`` is how many rows it could watch on the last morning.
    """

    def __init__(self, monitors: Sequence[Monitor], levels: Levels) -> None:
        missing = [monitor.name for monitor in monitors if monitor.name not in levels]
        if missing or not monitors:
            raise ValueError(f"no level for {', '.join(missing) or 'anything'}")
        self.monitors, self.levels = monitors, levels
        self.rows = 0
        self._next: int | None = None
        self._ready = np.zeros(0, np.int64)  # the morning from which a row may raise an alarm

    def look(self, log: ShopLog, issued: Floats) -> list[Alarm]:
        """The new alarms of this morning. After one, its row rests for ``REST`` periods."""
        t = log.now
        if self._next is None:
            self._ready = np.zeros(len(log.rows), np.int64)
        elif t != self._next:
            raise ValueError(f"expected period {self._next}, not {t}: look on every morning")
        self._next = t + 1
        seen = watched(log, issued, t, self.monitors[0].cover)
        self.rows = int(seen.sum())
        drifts = {one.name: one.drift(log, issued, t) for one in self.monitors}
        kinds = np.where(seen, diagnose(drifts, self.levels), 0)
        new = np.flatnonzero((kinds > 0) & (self._ready <= t))
        self._ready[new] = t + REST
        return [Alarm(int(row), KINDS[int(kinds[row])], t) for row in new]
