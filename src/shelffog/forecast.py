"""Forecasts of what a shop will sell. Each learns from one ``History`` and from nothing else.

A forecaster keeps no notes between two runs. What it learned in ``fit`` stays in the object, and
every replay makes its own.
"""

from dataclasses import asdict, dataclass
from typing import Any, Protocol

import numpy as np

from shelffog.repair import Floats, History, mean_before
from shelffog.rules import Units

YEAR = 52


class Forecaster(Protocol):
    def fit(self, history: History, t: int) -> None:
        """Learn from the periods before t. Called now and then, not every period."""
        ...

    def total(self, history: History, t: int, periods: int) -> Floats:
        """Units expected in all of the next ``periods`` periods together, t included, per row."""
        ...


def _check(history: History, t: int) -> None:
    if t != history.now:
        raise ValueError(f"the history ends before period {history.now}, not {t}")


def _numbers(history: History, periods: range) -> Units:
    """The weekday of each day, or the ISO week number of each week."""
    days = (history.date_of(i) for i in periods)
    if history.daily:
        return np.array([day.weekday() for day in days], np.int64)
    return np.array([day.isocalendar().week for day in days], np.int64)


def season(history: History) -> Floats:
    """A factor for each weekday or week number, averaging 1, shared by all rows.

    It is the mean of the average sales per row in the periods with that number. All factors are 1
    until every number was seen: a year of weeks, or a week of days. So is the factor of a number
    without sales, such as a rare week 53.
    """
    factors = np.ones(54)
    count = history.weight.sum(axis=0)
    seen = count > 0
    if seen.sum() < (7 if history.daily else YEAR):
        return factors
    mean = (history.value * history.weight).sum(axis=0)[seen] / count[seen]
    numbers = _numbers(history, range(history.now))[seen]
    times = np.bincount(numbers, minlength=54)
    means = np.bincount(numbers, mean, minlength=54) / np.maximum(times, 1)
    if means.any():
        known = means > 0
        factors[known] = means[known] / means[known].mean()
    return factors


class MovingAverage:
    """The mean of a row's last ``window`` usable periods, with the season taken out and put back.

    The window counts usable periods, however old: a row whose shelf is always empty still has a
    forecast after its empty periods are dropped.
    """

    def __init__(self, window: int) -> None:
        if window < 1:
            raise ValueError("the window must be 1 or more")
        self.window = window

    def fit(self, history: History, t: int) -> None:
        pass

    def total(self, history: History, t: int, periods: int) -> Floats:
        _check(history, t)
        factors = season(history)
        past = factors[_numbers(history, range(t))]
        mean = mean_before(history.value / past, history.weight > 0, self.window)[:, -1]
        coming = factors[_numbers(history, range(t, t + periods))].sum()
        total: Floats = np.nan_to_num(mean) * coming
        return total


class Tsb:
    """Teunter, Syntetos and Babai's method for slow sellers.

    It smooths two numbers: the chance that a period has a sale (``beta``) and the size of a sale
    (``alpha``). Unlike a mean of sales, the chance also falls in periods without one. Both start
    from a row's first ``WARM_UP`` usable periods. There is no season.
    """

    WARM_UP = 13

    def __init__(self, alpha: float, beta: float) -> None:
        if not (0 < alpha <= 1 and 0 < beta <= 1):
            raise ValueError("alpha and beta must be above 0 and at most 1")
        self.alpha, self.beta = alpha, beta

    def fit(self, history: History, t: int) -> None:
        pass

    def total(self, history: History, t: int, periods: int) -> Floats:
        _check(history, t)
        usable = history.weight > 0
        value = np.where(usable, history.value, 0.0)
        sale = value > 0
        early = usable & (usable.cumsum(axis=1) <= self.WARM_UP)
        sales = (sale & early).sum(axis=1)
        chance = sales / np.maximum(early.sum(axis=1), 1)
        size = (value * early).sum(axis=1) / np.maximum(sales, 1)
        for i in range(t):
            now, sold = usable[:, i], sale[:, i]
            chance = np.where(now, chance + self.beta * (sold - chance), chance)
            size = np.where(sold, size + self.alpha * (value[:, i] - size), size)
        total: Floats = chance * size * periods
        return total


@dataclass(frozen=True)
class TreeSettings:
    """The settings of the trees that a search may change. ``power`` belongs to the Tweedie loss."""

    rounds: int
    leaves: int
    rate: float
    least_in_leaf: int
    power: float
    columns: float
    l2: float


class Trees:
    """Boosted trees (LightGBM, Tweedie loss): one model for all rows.

    The target is the total over the ``cover`` periods that an order must last for. A training
    example is a row on a past morning, with only what was known then. It is used if every period of
    its total is usable. With fewer than ``LEAST`` examples, or without a sale in them, the forecast
    is the moving average.

    Fixed seeds, 2 threads and LightGBM's deterministic mode give the same trees on every run on one
    machine. Another processor or system may round differently and grow slightly different ones.
    """

    LEAST = 50

    def __init__(self, settings: TreeSettings, cover: int) -> None:
        self.settings, self.cover = settings, cover
        self._model: Any = None

    @property
    def fitted(self) -> bool:
        return self._model is not None

    def _parameters(self) -> dict[str, Any]:
        found = asdict(self.settings)
        return {
            "objective": "tweedie",
            "tweedie_variance_power": found["power"],
            "num_leaves": found["leaves"],
            "learning_rate": found["rate"],
            "min_data_in_leaf": found["least_in_leaf"],
            "feature_fraction": found["columns"],
            "lambda_l2": found["l2"],
            "seed": 1,
            "deterministic": True,
            "force_row_wise": True,
            "num_threads": 2,
            "verbosity": -1,
        }

    def fit(self, history: History, t: int) -> None:
        _check(history, t)
        self._model = None
        # Two years of weeks or half a year of days.
        first = max(t - (182 if history.daily else 2 * YEAR), 1)
        mornings = np.arange(first, t - self.cover + 1)
        if not len(mornings):
            return
        known = np.cumsum(np.pad(history.weight, ((0, 0), (1, 0))), axis=1)
        sums = np.cumsum(np.pad(history.value * history.weight, ((0, 0), (1, 0))), axis=1)
        full = known[:, mornings + self.cover] - known[:, mornings] == self.cover
        use = (full & (known[:, mornings] > 0)).ravel()
        target = (sums[:, mornings + self.cover] - sums[:, mornings]).ravel()[use]
        if len(target) < self.LEAST or not (target > 0).any():
            return
        # Imported here and not above: OpenMP doesn't survive in a process that forks after it.
        import lightgbm

        columns, groups = features(history, mornings)
        examples = lightgbm.Dataset(columns[use], target, categorical_feature=groups)
        self._model = lightgbm.train(self._parameters(), examples, self.settings.rounds)

    def total(self, history: History, t: int, periods: int) -> Floats:
        _check(history, t)
        if periods != self.cover:
            raise ValueError(f"these trees forecast {self.cover} periods together, not {periods}")
        usual = MovingAverage(28 if history.daily else 13).total(history, t, periods)
        if self._model is None:
            return usual
        columns, _ = features(history, np.array([t]))
        forecast = np.asarray(self._model.predict(columns, num_threads=2), np.float64)
        # A row without a single usable period has nothing to learn from.
        return np.where((history.weight > 0).any(axis=1), forecast, usual)


def features(history: History, mornings: Units) -> tuple[Floats, list[int]]:
    """What was known on each morning, one line per row and morning, and the columns with codes.

    NaN stands for a period or a stretch without a usable record. Whether a shelf emptied is not
    among the columns: a view that ignores it must not learn it by the back door.
    """
    now, size = history.now, len(history.rows)
    lags, stretches = (7, (7, 14, 28, 56)) if history.daily else (4, (4, 13, 26, 52))
    known = np.cumsum(np.pad(history.weight, ((0, 0), (1, 0))), axis=1)
    value = history.value * history.weight
    sums = np.cumsum(np.pad(value, ((0, 0), (1, 0))), axis=1)
    sales = np.cumsum(np.pad((value > 0).astype(np.float64), ((0, 0), (1, 0))), axis=1)
    record = np.where(history.weight > 0, history.value, np.nan)

    def mean(totals: Floats, since: Units, until: Units) -> Floats:
        count = known[:, until] - known[:, since]
        total = totals[:, until] - totals[:, since]
        return np.where(count > 0, total / np.maximum(count, 1), np.nan)

    found: list[Floats] = []
    for lag in range(1, lags + 1):
        found.append(np.where(mornings >= lag, record[:, np.maximum(mornings - lag, 0)], np.nan))
    for stretch in stretches:
        found.append(mean(sums, np.maximum(mornings - stretch, 0), mornings))
    found.append(mean(sales, np.maximum(mornings - stretches[2], 0), mornings))
    found.append(known[:, mornings])
    if not history.daily:
        # The same three weeks a year earlier.
        since = np.clip(mornings - YEAR, 0, now)
        found.append(mean(sums, since, np.minimum(np.maximum(mornings - YEAR + 3, 0), now)))
    number = [_numbers(history, range(int(t), int(t) + 1))[0] for t in mornings]
    found.append(np.broadcast_to(np.array(number, np.float64), (size, len(mornings))))
    calendar = len(found) - 1
    names = sorted({name for row in history.rows for name in row.groups})
    for name in names:
        codes = np.array([row.groups.get(name, -1) for row in history.rows])
        order = np.unique(codes, return_inverse=True)[1].astype(np.float64)
        found.append(np.broadcast_to(order[:, None], (size, len(mornings))))
    groups = list(range(calendar + 1, len(found)))
    if history.daily:
        groups = [calendar, *groups]
    return np.stack([column.ravel() for column in found], axis=1), groups
