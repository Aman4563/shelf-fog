"""What happens on a shelf in one period. Open to planners: nothing here is about a real shop.

All stock is in whole units and all costs are integers. Under the VN2 rules, a cost is in tenths of
a euro.
"""

from dataclasses import dataclass, fields
from typing import Any

import numpy as np
import numpy.typing as npt

Units = npt.NDArray[np.int64]
Flags = npt.NDArray[np.bool_]

# Far above any shop, and far below the point where a sum of costs would no longer fit in 64 bits.
MOST_UNITS = 1_000_000_000
MOST_COST = 1_000


def fixed[T: np.generic](values: npt.NDArray[T]) -> npt.NDArray[T]:
    """A copy that nobody can edit, and that leads to no other array."""
    return np.ndarray(values.shape, values.dtype, buffer=values.tobytes())


def counts(name: str, values: npt.NDArray[Any], shape: tuple[int | None, ...]) -> Units:
    """A fixed copy of whole numbers, 0 or more. ``None`` in the shape accepts any length."""
    _check_array(name, values)
    # Not np.issubdtype: for NumPy, a span of time is a kind of integer.
    if values.dtype.kind not in "iu":
        raise ValueError(f"{name}: expected whole numbers, not {values.dtype}")
    _check_shape(name, values, shape)
    if (values < 0).any():
        raise ValueError(f"{name}: a number is below zero")
    if (values > MOST_UNITS).any():
        raise ValueError(f"{name}: {values.max()} is above the limit of {MOST_UNITS}")
    return fixed(values.astype(np.int64))


def marks(name: str, values: npt.NDArray[Any], shape: tuple[int | None, ...]) -> Flags:
    """A fixed copy of true and false marks."""
    _check_array(name, values)
    if values.dtype != np.bool_:
        raise ValueError(f"{name}: expected true or false, not {values.dtype}")
    _check_shape(name, values, shape)
    return fixed(values.astype(np.bool_))


def _check_array(name: str, values: object) -> None:
    # Subclasses too: a masked array would lose its mask without a word.
    if type(values) is not np.ndarray:
        raise ValueError(f"{name}: expected a NumPy array, not {type(values).__name__}")


def _check_shape(name: str, values: npt.NDArray[Any], shape: tuple[int | None, ...]) -> None:
    fits = len(shape) == values.ndim and all(
        want is None or want == have for want, have in zip(shape, values.shape, strict=True)
    )
    if not fits:
        raise ValueError(f"{name}: the shape is {values.shape}, expected {shape}")


def whole_units(values: npt.NDArray[np.float64]) -> Units:
    """Round half to even, and never below zero: 0.5 gives 0, 2.5 gives 2 and 3.5 gives 4."""
    _check_array("order", values)
    if values.dtype.kind not in "iuf":
        raise ValueError(f"order: expected numbers, not {values.dtype}")
    if not np.isfinite(values).all():
        raise ValueError("order: expected finite numbers")
    if (values > MOST_UNITS).any():
        raise ValueError(f"order: {values.max():g} is above the limit of {MOST_UNITS}")
    return np.rint(np.maximum(values, 0)).astype(np.int64)


@dataclass(frozen=True)
class Rules:
    """How a shop works and what mistakes cost.

    ``lead``: an order placed before period t arrives at the start of period t + lead.
    ``shelf_life``: periods during which a unit can be sold, its first one included. None: forever.
    ``hold``: per unit left at the end of a period. Goods in transit cost nothing.
    ``lost``: per unit that was wanted and not there.
    ``expired``: per unit thrown away. It isn't charged for holding in that period as well.
    """

    lead: int
    shelf_life: int | None
    hold: int
    lost: int
    expired: int

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name == "shelf_life" and value is None:
                continue
            least = 1 if field.name in ("lead", "shelf_life") else 0
            if type(value) is not int or not least <= value <= MOST_COST:
                raise ValueError(f"{field.name} must be a whole number, {least} to {MOST_COST}")

    @property
    def shelf_columns(self) -> int:
        return self.shelf_life or 1


VN2 = Rules(lead=2, shelf_life=None, hold=2, lost=10, expired=0)


@dataclass(frozen=True, eq=False, slots=True)
class Stock:
    """What a shop owns between two periods, one line per row.

    ``shelf[:, k]`` can still be sold for k + 1 periods, so the oldest goods come first. Where goods
    never expire there is one column. ``transit[:, 0]`` arrives at the start of the next period,
    ``transit[:, 1]`` one period later.
    """

    shelf: Units
    transit: Units

    def __post_init__(self) -> None:
        shelf = counts("shelf", self.shelf, (None, None))
        object.__setattr__(self, "shelf", shelf)
        object.__setattr__(self, "transit", counts("transit", self.transit, (len(shelf), None)))

    @property
    def total(self) -> Units:
        """Units on the shelf and on their way."""
        total: Units = self.shelf.sum(axis=1) + self.transit.sum(axis=1)
        return total

    def check(self, rules: Rules) -> None:
        counts("shelf", self.shelf, (None, rules.shelf_columns))
        counts("transit", self.transit, (None, rules.lead))


@dataclass(frozen=True, eq=False, slots=True)
class Period:
    """The outcome of one period, one number per row.

    ``sold_out`` is about sales only: false when the shelf is bare because old goods were thrown
    away, since nobody left without what they wanted then. It is true when there was
    ``nothing_to_sell``: no unit on the shelf after the delivery.
    """

    stock: Stock
    sold: Units
    lost: Units
    expired: Units
    sold_out: Flags
    nothing_to_sell: Flags


def play(rules: Rules, stock: Stock, wanted: Units, order: Units) -> Period:
    """Receive the delivery, sell the oldest goods first, then throw away what expires.

    ``order`` was placed before the period began. There are no back-orders.
    """
    stock.check(rules)
    size = (len(stock.shelf),)
    wanted, order = counts("wanted", wanted, size), counts("order", order, size)
    shelf = stock.shelf.copy()
    shelf[:, -1] += stock.transit[:, 0]
    start = shelf.sum(axis=1)
    sold = np.minimum(start, wanted)
    older = np.cumsum(shelf, axis=1) - shelf
    shelf -= np.clip(sold[:, None] - older, 0, shelf)
    expired = np.zeros(size, np.int64)
    if rules.shelf_life is not None:
        expired = shelf[:, 0].copy()
        shelf = np.hstack([shelf[:, 1:], np.zeros((*size, 1), np.int64)])
    transit = np.hstack([stock.transit[:, 1:], order[:, None]])
    return Period(Stock(shelf, transit), sold, wanted - sold, expired, sold == start, start == 0)
