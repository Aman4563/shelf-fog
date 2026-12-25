"""The sales that are replayed.

This module alone reads the files and builds a ``Shop``. It asks for no date after the last open
one, and ``periods.seal`` checks that again. Only with the key of the final test does it read the
year that is kept for it, and nothing after that year.
"""

import hashlib
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import numpy as np

from eval.opening import one_by_one
from eval.periods import WEEK, Span, last_day, seal
from shelffog.data import Row, Vn2, load_vn2
from shelffog.log import AllSalesLog, Observed, ShopLog
from shelffog.rules import VN2, Flags, Rules, Units
from shelffog.shop import Shop


class StudyError(Exception):
    """The sales can't be replayed as asked."""


@dataclass(frozen=True, eq=False)
class Study:
    """Weekly sales to replay, [row, week], from the Monday ``start``.

    Recorded sales stand in for demand. ``not_observed`` marks weeks without a usable record in the
    replay, ``no_record`` those that don't count towards joining.
    """

    name: str
    rows: tuple[Row, ...]
    start: date
    sold: Units
    not_observed: Flags
    no_record: Flags

    @property
    def digest(self) -> str:
        found = hashlib.sha256(repr((self.name, self.rows, self.start)).encode())
        for part in (self.sold, self.not_observed, self.no_record):
            found.update(repr((part.dtype.str, part.shape)).encode() + part.tobytes())
        return found.hexdigest()

    def rules(self, lost: int) -> Rules:
        return replace(VN2, lost=lost)

    def past(self, span: Span) -> int:
        """Recorded periods before the replay."""
        return (span.play_from - self.start) // WEEK

    def open(self, span: Span, lost: int, all_sales_shown: bool) -> tuple[Shop, ShopLog]:
        """The shop and its log on the morning before the first order of the span."""
        demand = seal(span, self.sold, self.not_observed, self.start, WEEK)
        rules, first = self.rules(lost), self.past(span)
        end = first + span.periods
        joined = one_by_one(self.sold[:, :end], self.no_record[:, :end], first, rules)
        shop = Shop(demand, rules, joined.stock, joined.opens)
        none = np.zeros((len(self.rows), first), np.bool_)
        history = Observed(self.sold[:, :first], none, self.not_observed[:, :first], none)
        kind = AllSalesLog if all_sales_shown else ShopLog
        log = kind.opening(self.rows, self.start, WEEK, history, shop.stock, shop.open_now)
        return shop, log


def weekly_study(vn2: Vn2, flagged_as_zero: bool = False, key: object = None) -> Study:
    """Recorded sales stand in for demand. A week marked as out of stock has no usable record.

    With ``flagged_as_zero``, nobody wanted anything in those weeks instead. The same rows join on
    the same mornings.
    """
    if vn2.weeks[-1] > last_day(key):
        raise StudyError(f"these sales go on until {vn2.weeks[-1]}")
    no_record = ~vn2.in_stock
    # Before the first sale a mark mostly means "not sold here yet", and nothing counts there.
    sold = np.where(no_record, 0, vn2.sales)
    return Study(
        name="vn2-zeros" if flagged_as_zero else "vn2",
        rows=vn2.rows,
        start=vn2.weeks[0],
        sold=sold,
        not_observed=np.zeros(sold.shape, np.bool_) if flagged_as_zero else no_record,
        no_record=no_record,
    )


def load_study(name: str, cache: Path, key: object = None) -> Study:
    if name in ("vn2", "vn2-zeros"):
        vn2 = load_vn2(cache, last=last_day(key))
        return weekly_study(vn2, name == "vn2-zeros", key)
    raise StudyError(f"no study is called {name!r}")
