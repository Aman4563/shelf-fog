"""The planner: a forecast, a view of the empty shelf and a level.

Before each period it orders up to ``level x forecast``, where the forecast covers the periods until
the next order can arrive, minus what is on the shelf and on its way.
"""

import numpy as np

from shelffog.forecast import Forecaster
from shelffog.level import Cadence, Tuner
from shelffog.log import ShopLog
from shelffog.repair import Floats, How, repair
from shelffog.rules import Rules, Units, whole_units
from shelffog.trigger import Calendar, Refits


class LevelPlanner:
    """Runs one shop, one period after another. It can't be used for a second run.

    ``all_sales_shown`` must agree with the log: it says that this is a yardstick.

    It keeps the forecasts it issued, because the "floor" repair and the replay tuner need them.
    ``issued`` is [row, period], in units over the protection period, NaN before its first order.
    ``levels`` is the level of each period since then.

    ``refits`` says when the forecaster learns anew. By default, that is every ``cadence.refit``
    periods. ``refitted`` lists these periods, counted from the first order.
    """

    def __init__(
        self,
        forecaster: Forecaster,
        view: How,
        tuner: Tuner,
        rules: Rules,
        cadence: Cadence,
        level: float,
        all_sales_shown: bool = False,
        refits: Refits | None = None,
    ) -> None:
        self.forecaster, self.view, self.tuner = forecaster, view, tuner
        self.rules, self.cadence, self.level = rules, cadence, level
        self.all_sales_shown = all_sales_shown
        self.cover = rules.lead + 1
        self.refits: Refits = refits or Calendar(cadence.refit)
        self.refitted: list[int] = []
        self.levels: list[float] = []
        self._first = 0
        self._totals: list[Floats] = []

    @property
    def issued(self) -> Floats:
        size = len(self._totals[0]) if self._totals else 0
        before = np.full((size, self._first), np.nan)
        return np.hstack([before, *(total[:, None] for total in self._totals)])

    def order(self, log: ShopLog, t: int) -> Units:
        if log.all_sales_shown != self.all_sales_shown:
            raise ValueError("the planner and the log disagree on whether all sales are shown")
        asked = len(self._totals)
        if asked == 0:
            self._first = t
        if t != self._first + asked or t != log.now:
            raise ValueError(f"expected period {self._first + asked}, not {t}")
        issued = self.issued if asked else np.full(log.sold.shape, np.nan)
        history = repair(log, self.view, issued / self.cover, self.cadence.window)
        if asked and asked % self.tuner.every == 0:
            self.level = self.tuner.next(log, self.level, issued, self.rules)
        if self.refits.due(log, issued, asked):
            self.forecaster.fit(history, t)
            self.refitted.append(asked)
        total = self.forecaster.total(history, t, self.cover)
        self._totals.append(total)
        self.levels.append(self.level)
        return whole_units(np.where(log.open_now, self.level * total - log.position, 0.0))
