"""Which dates may be played and scored. Nothing else in this folder may make a ``Demand``.

A period is named by its date, never by a bare number. Two stretches of time are closed: the weekly
sales from 17 April 2023 and the daily ones from 16 January 2025. They are kept for a final test.
No ``Span`` can reach into them, and ``seal`` takes the demand of a span only. So no planner can be
run there: a run ends with its demand.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import numpy as np

from shelffog.rules import Flags, Units
from shelffog.shop import Demand, Ledger

Dataset = Literal["vn2", "lt"]
EVERY: dict[Dataset, timedelta] = {"vn2": timedelta(weeks=1), "lt": timedelta(days=1)}
# The last date that may be played, by dataset.
LAST_OPEN: dict[Dataset, date] = {"vn2": date(2023, 4, 10), "lt": date(2025, 1, 15)}


class ClosedError(Exception):
    """Somebody asked for a date that is kept for the final test."""


@dataclass(frozen=True)
class Span:
    """A run from ``play_from`` to ``end``, scored from ``score_from``. All dates are included.

    The stock is never restarted: what happens before ``score_from`` is played but not counted.
    """

    name: str
    dataset: Dataset
    play_from: date
    score_from: date
    end: date

    def __post_init__(self) -> None:
        if self.dataset not in LAST_OPEN:
            raise ValueError(f"no dataset is called {self.dataset!r}")
        for day in (self.play_from, self.score_from, self.end):
            if day > LAST_OPEN[self.dataset]:
                raise ClosedError(f"{self.dataset}: {day} is kept for the final test")
            if (day - self.play_from) % EVERY[self.dataset]:
                raise ValueError(f"{self.dataset}: no period starts on {day}")
        if self.dataset == "vn2" and self.play_from.weekday() != 0:
            raise ValueError("a week starts on a Monday")
        if not self.play_from <= self.score_from <= self.end:
            raise ValueError("the dates are out of order")

    @property
    def every(self) -> timedelta:
        return EVERY[self.dataset]

    @property
    def periods(self) -> int:
        return (self.end - self.play_from) // self.every + 1

    @property
    def scored(self) -> slice:
        """The scored periods, counted from ``play_from``."""
        return slice((self.score_from - self.play_from) // self.every, self.periods)


# The weekly tuning year begins with the files, so rows join while it runs.
TUNE: dict[Dataset, Span] = {
    "vn2": Span("tune", "vn2", date(2021, 4, 12), date(2021, 10, 18), date(2022, 4, 11)),
    "lt": Span("tune", "lt", date(2024, 7, 1), date(2024, 8, 1), date(2024, 9, 30)),
}
# Played from the same morning, because stock and records carry over into the scored year.
VALIDATE: dict[Dataset, Span] = {
    "vn2": Span("validate", "vn2", date(2021, 4, 12), date(2022, 4, 18), date(2023, 4, 10)),
    "lt": Span("validate", "lt", date(2024, 7, 1), date(2024, 10, 1), date(2025, 1, 15)),
}
SPANS = {"tune": TUNE, "validate": VALIDATE}


def seal(span: Span, wanted: Units, not_observed: Flags, start: date, every: timedelta) -> Demand:
    """The demand of one span, cut out of the sales whose column 0 has the date ``start``.

    ``every`` comes from the data. It must be the dataset's own, so that weekly sales can't pass as
    daily ones, whose dates stay open for longer.
    """
    if every != span.every:
        raise ValueError(f"{span.dataset} has a period every {span.every}, not every {every}")
    first, rest = divmod(span.play_from - start, every)
    last = first + span.periods
    if rest or first < 0 or last > wanted.shape[1]:
        raise ValueError(f"the sales don't cover {span.play_from} to {span.end}")
    return Demand(wanted[:, first:last], span.play_from, every, not_observed[:, first:last])


def scored_cost(span: Span, demand_start: date, ledger: Ledger) -> Units:
    """Each row's true cost over the scored periods, once the whole span was played."""
    if demand_start != span.play_from or ledger.cost.shape[1] != span.periods:
        raise ValueError("the ledger is not that of this span")
    cost: Units = ledger.cost[:, span.scored].sum(axis=1, dtype=np.int64)
    return cost
