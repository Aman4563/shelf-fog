"""Does a planner know something that its shop can't?

Two runs of the same shop differ only in what the planner can't know yet, or can never know. If any
order differs, the planner peeked. The logs handed to it are compared too, so a leak in the log is
found even if no planner uses it today.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, fields, replace

import numpy as np

from shelffog.log import Observed, Planner, ShopLog
from shelffog.rules import VN2, Flags, Rules, Stock, Units
from shelffog.shop import Demand, Shop, replay
from support.build import FRESH, open_log

ROWS, HISTORY, PERIODS = 4, 8, 12


@dataclass(frozen=True)
class Case:
    rules: Rules
    opening: Stock
    history: Observed
    wanted: Units
    hidden: Flags


@dataclass(frozen=True)
class World:
    """All that a careless evaluation could hand over. Honest planners use only the rules."""

    case: Case
    shop: Shop


Make = Callable[[World], Planner]


@dataclass(frozen=True)
class Run:
    logs: list[ShopLog]
    orders: list[Units]
    sold_out: Flags


@dataclass(frozen=True)
class Peek:
    """``what`` is "order", or the part of the log that differed before replay period ``t``."""

    what: str
    t: int


class Recorder:
    """Notes what a planner was given and what it answered."""

    def __init__(self, planner: Planner) -> None:
        self.planner = planner
        self.logs: list[ShopLog] = []
        self.orders: list[Units] = []

    def order(self, log: ShopLog, t: int) -> Units:
        self.logs.append(log)
        order = self.planner.order(log, t)
        self.orders.append(order.copy())
        return order


def random_case(rng: np.random.Generator) -> Case:
    rules = VN2 if rng.random() < 0.5 else FRESH
    level = rng.uniform(0.5, 6, (ROWS, 1))
    no_record = rng.random((ROWS, HISTORY)) < 0.15
    return Case(
        rules=rules,
        opening=Stock(
            rng.integers(0, 8, (ROWS, rules.shelf_columns)), rng.integers(0, 6, (ROWS, rules.lead))
        ),
        history=Observed(
            np.where(no_record, 0, rng.poisson(level, (ROWS, HISTORY))),
            ~no_record & (rng.random((ROWS, HISTORY)) < 0.2),
            no_record,
        ),
        wanted=rng.poisson(level, (ROWS, PERIODS)),
        hidden=rng.random((ROWS, PERIODS)) < 0.1,
    )


def run(case: Case, make: Make, all_sales_shown: bool = False) -> Run:
    shop = Shop(Demand(case.wanted, case.hidden), case.rules, case.opening)
    recorder = Recorder(make(World(case, shop)))
    replay(shop, recorder, open_log(case.opening, case.history, all_sales_shown))
    ledger = shop.ledger()
    # From the ledger and not from the log, because the log's own mark may be the leak.
    sold_out = (ledger.left + ledger.expired == 0) & ~case.hidden
    return Run(recorder.logs, recorder.orders, sold_out)


def differences(one: Run, two: Run, periods: int) -> Iterator[Peek]:
    for t in range(periods):
        for field in fields(ShopLog):
            a, b = getattr(one.logs[t], field.name), getattr(two.logs[t], field.name)
            if not (np.array_equal(a, b) if isinstance(a, np.ndarray) else a == b):
                yield Peek(field.name, t)
        if not np.array_equal(one.orders[t], two.orders[t]):
            yield Peek("order", t)


def with_another_future(case: Case, t: int, rng: np.random.Generator) -> Case:
    """New demand and new marks from period t of the replay onwards."""
    wanted, hidden = case.wanted.copy(), case.hidden.copy()
    wanted[:, t:] = rng.integers(0, 15, wanted[:, t:].shape)
    hidden[:, t:] = rng.random(hidden[:, t:].shape) < 0.5
    return replace(case, wanted=wanted, hidden=hidden)


def peeks_ahead(
    case: Case, make: Make, rng: np.random.Generator, all_sales_shown: bool = False
) -> set[Peek]:
    """Change the future at every t. Orders up to and including t must stay the same."""
    base = run(case, make, all_sales_shown)
    return {
        peek
        for t in range(PERIODS)
        for peek in differences(
            base, run(with_another_future(case, t, rng), make, all_sales_shown), t + 1
        )
    }


def peeks_behind_an_empty_shelf(
    case: Case, make: Make, rng: np.random.Generator, all_sales_shown: bool = False
) -> set[Peek]:
    """Want more only where the shelf sold out anyway. Nothing may change, ever."""
    base = run(case, make, all_sales_shown)
    more = np.where(base.sold_out, rng.integers(1, 10, case.wanted.shape), 0)
    other = run(replace(case, wanted=case.wanted + more), make, all_sales_shown)
    return set(differences(base, other, PERIODS))
