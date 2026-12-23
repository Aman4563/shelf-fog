"""When a row joins the shop, and with what stock. Worked out from the morning's past only.

These functions are given all sales, later ones too, so they are not for planners. The no-peeking
tests change the later sales and check that nothing moves.
"""

from dataclasses import dataclass

import numpy as np

from shelffog.rules import Flags, Rules, Stock, Units, whole_units

WAIT = 13  # live weeks with a usable record that a row needs before it joins
ON_SHELF = 1.5  # periods of average sales on the shelf; each delivery on its way holds 1


@dataclass(frozen=True, eq=False)
class Openings:
    """``opens``: the replay period on whose morning each row opens. ``stock``: its stock then.

    A row that isn't ready before the sales end gets a period that never comes.
    """

    opens: Units
    stock: Stock


def live(sales: Units, hidden: Flags) -> Flags:
    """Periods with a usable record, from a row's first sale onwards."""
    since: Flags = np.logical_or.accumulate(np.where(hidden, 0, sales) > 0, axis=1) & ~hidden
    return since


def ready_on(sales: Units, hidden: Flags) -> Units:
    """The period on whose morning each row has ``WAIT`` live periods behind it."""
    enough = live(sales, hidden).cumsum(axis=1) >= WAIT
    never = sales.shape[1] + 1
    morning: Units = np.where(enough.any(axis=1), enough.argmax(axis=1) + 1, never)
    return morning


def opening_stock(sales: Units, hidden: Flags, mornings: Units, rules: Rules) -> Stock:
    """Stock for the mean of each row's last ``WAIT`` live periods before its morning."""
    usable = live(sales, hidden)
    usable &= np.arange(sales.shape[1]) < mornings[:, None]
    # Counted back from the morning, so that only the latest ones stay.
    usable &= usable[:, ::-1].cumsum(axis=1)[:, ::-1] <= WAIT
    mean = np.where(usable, sales, 0).sum(axis=1) / np.maximum(usable.sum(axis=1), 1)
    mean[mornings > sales.shape[1]] = 0
    shelf = np.zeros((len(sales), rules.shelf_columns), np.int64)
    shelf[:, -1] = whole_units(ON_SHELF * mean)
    return Stock(shelf, np.repeat(whole_units(mean)[:, None], rules.lead, axis=1))


def one_by_one(sales: Units, hidden: Flags, first: int, rules: Rules) -> Openings:
    """Each row joins when it is ready, but not before the replay starts at period ``first``."""
    mornings = np.maximum(ready_on(sales, hidden), first)
    return Openings(mornings - first, opening_stock(sales, hidden, mornings, rules))
