"""When a planner learns anew: on fixed dates, or once enough alarms have come in.

Every way keeps to the usual calendar until the planner has worked for a year. By then it has seen
each season once. So two planners that differ only in this lead the same life for a year, and what
they cost afterwards differs by the later refits alone.
"""

from typing import Protocol

from shelffog.level import WEEKLY
from shelffog.log import ShopLog
from shelffog.monitor import FALSE_ALARMS, Alarm, Watch
from shelffog.repair import Floats

YEAR = 52
USUAL = WEEKLY.refit


def falls_due(asked: int, every: int, late: int = 0) -> bool:
    """Whether a thing done every ``every`` weeks is due before this order.

    From the end of the first year on, all its dates come ``late`` weeks later. The first of them is
    moved by the remainder only, so there is never a longer wait than ``every`` weeks.
    """
    return (asked - (late if asked > YEAR else 0)) % every == 0


class Refits(Protocol):
    def due(self, log: ShopLog, issued: Floats, asked: int) -> bool:
        """Whether to learn anew before this morning's order. It must be asked on every morning.

        ``issued`` holds the forecast of each past order, [row, period]. ``asked`` is how many
        orders the planner has made before.
        """
        ...


class Calendar:
    """Every ``every`` weeks, counted from the end of the first year or ``shift`` weeks later."""

    def __init__(self, every: int, shift: int = 0) -> None:
        if every < 1 or not 0 <= shift < every:
            raise ValueError("a calendar needs 1 week or more, and a shift shorter than that")
        self.every, self.shift = every, shift

    def due(self, log: ShopLog, issued: Floats, asked: int) -> bool:
        if asked <= YEAR:
            return asked % USUAL == 0
        return (asked - YEAR - self.shift) % self.every == 0


class Trigger:
    """As soon as there are as many alarms since the last refit as ``weeks`` quiet weeks bring.

    One model serves all rows, while alarms go off row by row. The levels allow ``FALSE_ALARMS`` per
    row and year where nothing has changed. With 599 rows that is one in almost every second week,
    so a refit at every alarm (``weeks`` = 0) would mostly be a refit more often. With ``weeks`` =
    13 it takes 7.5 of them, and a quiet shop is refitted about as often as by the usual calendar.

    ``alarms`` are all that went off, those of the first year too.
    """

    def __init__(self, watch: Watch, weeks: int) -> None:
        self.watch, self.weeks = watch, weeks
        self.alarms: list[Alarm] = []
        self._new = 0

    def due(self, log: ShopLog, issued: Floats, asked: int) -> bool:
        found = self.watch.look(log, issued)
        self.alarms += found
        self._new += len(found)
        quiet = FALSE_ALARMS * self.watch.rows * self.weeks / YEAR
        due = asked % USUAL == 0 if asked <= YEAR else self._new >= max(quiet, 1)
        if due:
            self._new = 0
        return due
