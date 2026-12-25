"""Which weeks may be played and scored. Nothing else in this folder may make a ``Demand``.

A week is named by its Monday, never by a bare number. The sales from 17 April 2023 on are closed:
they are kept for a final test. No ``Span`` can reach into them without the ``Key``, which only
final.py may take. ``seal`` takes the demand of a span only, and looks for the key again. So no
other run can reach that year: a run ends with its demand. docs/final-test.md says what was seen of
that year before this repository existed.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

from shelffog.rules import Flags, Units
from shelffog.shop import Demand, Ledger

WEEK = timedelta(weeks=1)
LAST_OPEN = date(2023, 4, 10)  # the last Monday that may be played
LAST = date(2024, 4, 8)  # the last one of the final test. After it come the official game's weeks.


class ClosedError(Exception):
    """Somebody asked for a date that is kept for the final test."""


class Key:
    """Opens the year of the final test. Only final.py may take it (scripts/check_wall.py)."""


def last_day(key: object) -> date:
    """The last Monday that may be played. Nothing but the ``Key`` moves it."""
    return LAST if isinstance(key, Key) else LAST_OPEN


@dataclass(frozen=True)
class Span:
    """A run from ``play_from`` to ``end``, scored from ``score_from``. All Mondays are included.

    The stock is never restarted: what happens before ``score_from`` is played but not counted.
    """

    name: str
    play_from: date
    score_from: date
    end: date
    opened_by: Key | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        for day in (self.play_from, self.score_from, self.end):
            if day > last_day(self.opened_by):
                raise ClosedError(f"{day} is kept for the final test")
            if day.weekday() != 0:
                raise ValueError(f"{day} is not a Monday")
        if not self.play_from <= self.score_from <= self.end:
            raise ValueError("the dates are out of order")

    @property
    def periods(self) -> int:
        return (self.end - self.play_from) // WEEK + 1

    @property
    def scored(self) -> slice:
        """The scored weeks, counted from ``play_from``."""
        return slice((self.score_from - self.play_from) // WEEK, self.periods)


# The tuning year begins with the files, so rows join while it runs.
TUNE = Span("tune", date(2021, 4, 12), date(2021, 10, 18), date(2022, 4, 11))
# Played from the same morning, because stock and records carry over into the scored year.
VALIDATE = Span("validate", date(2021, 4, 12), date(2022, 4, 18), date(2023, 4, 10))


def seal(span: Span, wanted: Units, not_observed: Flags, start: date, every: timedelta) -> Demand:
    """The demand of one span, cut out of the sales whose column 0 has the date ``start``.

    ``every`` comes from the sales. Only weekly ones can be played.
    """
    if span.end > last_day(span.opened_by):
        raise ClosedError(f"{span.end} is kept for the final test")
    if every != WEEK:
        raise ValueError(f"expected weekly sales, not a period every {every.days} days")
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
