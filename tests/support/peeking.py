"""Does a planner know something that its shop can't?

Two worlds differ only in what the planner can't know yet, or can never know. If any order differs,
the planner peeked. The logs handed to it are compared too, so a leak in the log is found even if no
planner uses it today.

Each world is played in a new process. A cache that a planner filled in one world would otherwise
give the same answers in the other one, and hide the leak that filled it.
"""

import hashlib
import multiprocessing
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, fields, replace
from datetime import timedelta

import numpy as np

from shelffog import roster
from shelffog.log import Planner, ShopLog
from shelffog.roster import Entry
from shelffog.rules import VN2, Flags, Rules, Stock, Units, whole_units
from shelffog.shop import Demand, Shop, replay
from support import planners
from support.build import DAY, FRESH, MONDAY, WEEK, open_log, recorded

ROWS = 5
WAIT = 6  # periods between a row's first sale and the morning it opens
EXTRA = (1, 5, 60)  # units, wanted on top wherever the shelf sold out anyway
SAMPLES = 4  # moments per shop from which the future is changed


@dataclass(frozen=True)
class Case:
    """Real sales and missing records, [row, period]. The first ``past`` periods are history."""

    rules: Rules
    every: timedelta
    past: int
    sales: Units
    hidden: Flags

    @property
    def periods(self) -> int:
        return self.sales.shape[1] - self.past


@dataclass(frozen=True)
class World:
    """All that a careless evaluation could hand to a planner."""

    case: Case
    shop: Shop

    @property
    def wanted(self) -> Units:
        return self.case.sales[:, self.case.past :]

    @property
    def hidden(self) -> Flags:
        return self.case.hidden[:, self.case.past :]


@dataclass(frozen=True)
class Played:
    """A digest of each part of each log and each order, by period, and where the shelf sold out."""

    seen: list[dict[str, bytes]]
    sold_out: Flags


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


def random_case(rng: np.random.Generator, daily: bool) -> Case:
    """Long enough for a tuner that acts every 13 weeks, or every 28 days and looks back 56."""
    past, periods = (12, 70) if daily else (12, 42)
    shape = (ROWS, past + periods)
    sales = rng.poisson(rng.uniform(0.5, 6, (ROWS, 1)), shape)
    # Two rows start to sell late, so that some open during the replay.
    for row in range(2):
        sales[row, : rng.integers(past - WAIT + 1, past + periods // 2)] = 0
    hidden = rng.random(shape) < 0.1
    sales[hidden] = 0
    return Case(FRESH if daily else VN2, DAY if daily else WEEK, past, sales, hidden)


def random_cases(count: int, seed: int) -> list[Case]:
    rng = np.random.default_rng(seed)
    return [random_case(rng, daily=i % 3 == 2) for i in range(count)]


def joining(case: Case, late: int = 0) -> tuple[Units, Stock]:
    """When each row opens, and its stock then: 1.5 periods of sales on the shelf, 1 per delivery.

    The average is of the last periods before the opening morning. ``late`` periods of it are later
    ones, which is a leak.
    """
    opens = np.full(ROWS, case.periods, np.int64)
    mean = np.zeros(ROWS)
    for row, sales in enumerate(case.sales):
        if sales.any():
            morning = max(int(np.argmax(sales > 0)) + WAIT, case.past)
            opens[row] = min(morning - case.past, case.periods)
            mean[row] = sales[morning - WAIT + late : morning + late].sum() / WAIT
    shelf = np.zeros((ROWS, case.rules.shelf_columns), np.int64)
    shelf[:, -1] = whole_units(1.5 * mean)
    transit = np.repeat(whole_units(mean)[:, None], case.rules.lead, axis=1)
    return opens, Stock(shelf, transit)


def build_shop(case: Case, late: int = 0) -> Shop:
    opens, start = joining(case, late)
    now = case.past
    first = MONDAY + now * case.every
    demand = Demand(case.sales[:, now:], first, case.every, case.hidden[:, now:])
    return Shop(demand, case.rules, start, opens)


def record(
    case: Case, make: Callable[[World], Planner], all_sales_shown: bool = False, late: int = 0
) -> tuple[Recorder, Shop, ShopLog]:
    """Play one case and keep every log that the planner was given."""
    shop = build_shop(case, late)
    recorder = Recorder(make(World(case, shop)))
    past = recorded(case.sales[:, : case.past], case.hidden[:, : case.past])
    log = open_log(shop, past, all_sales_shown)
    name = "recorder"
    roster._roster[name] = Entry(lambda rules: recorder, all_sales_shown)
    try:
        log = replay(shop, name, log)
    finally:
        del roster._roster[name]
    return recorder, shop, log


def digest(part: object) -> bytes:
    text = part.tobytes() if isinstance(part, np.ndarray) else repr(part).encode()
    return hashlib.blake2b(text + repr(np.shape(part)).encode(), digest_size=16).digest()


def play_worlds(name: str, cases: Sequence[Case]) -> list[Played]:
    """Play the cases with a planner of the roster or with a planted leak. For a new process."""
    from support import leaks

    make: Callable[[World], Planner]
    late, all_sales_shown = 0, False
    if name in roster.ROSTER:
        entry = roster.ROSTER[name]
        make, all_sales_shown = lambda world: entry.make(world.case.rules), entry.all_sales_shown
    elif name in leaks.PLANNERS:
        make = leaks.PLANNERS[name]
    elif name in leaks.LOGS:
        leaks.write_too_much(leaks.LOGS[name])
        make = lambda world: planners.BoldAfterSellOut()  # noqa: E731
    else:
        make, late = lambda world: planners.BoldAfterSellOut(), leaks.OPENINGS[name]
    played = []
    for case in cases:
        recorder, shop, _ = record(case, make, all_sales_shown, late)
        ledger = shop.ledger()
        # From the ledger and not from the log, because the log's own mark may be the leak.
        sold_out = ledger.open & (ledger.left + ledger.expired == 0)
        sold_out &= ~case.hidden[:, case.past :]
        seen = [
            {field.name: digest(getattr(log, field.name)) for field in fields(ShopLog)}
            | {"order": digest(order)}
            for log, order in zip(recorder.logs, recorder.orders, strict=True)
        ]
        played.append(Played(seen, sold_out))
    return played


@contextmanager
def new_processes() -> Iterator[ProcessPoolExecutor]:
    """One process per task, started from a clean server that has never run a planner."""
    context = multiprocessing.get_context("forkserver")
    context.set_forkserver_preload(["support.leaks"])
    with ProcessPoolExecutor(4, context, max_tasks_per_child=1) as pool:
        yield pool


def with_another_future(case: Case, t: int, rng: np.random.Generator) -> Case:
    """New sales and new marks from period t of the replay onwards."""
    sales, hidden = case.sales.copy(), case.hidden.copy()
    changed = sales[:, case.past + t :].shape
    sales[:, case.past + t :] = rng.integers(0, 15, changed)
    hidden[:, case.past + t :] = rng.random(changed) < 0.5
    sales[hidden] = 0
    return replace(case, sales=sales, hidden=hidden)


def with_more_wanted(case: Case, sold_out: Flags, extra: int) -> Case:
    sales = case.sales.copy()
    sales[:, case.past :] += extra * sold_out
    return replace(case, sales=sales)


def differences(one: Played, two: Played, periods: int) -> set[str]:
    """ "order", or the parts of the log that differ, in the first periods of the replay."""
    pairs = list(zip(one.seen, two.seen, strict=True))[:periods]
    return {what for a, b in pairs for what in a if a[what] != b[what]}


@dataclass(frozen=True)
class Peeks:
    """``ahead``: what changed with the future. ``behind``: what changed with extra demand."""

    ahead: set[str]
    behind: dict[int, set[str]]


def find_peeks(pool: ProcessPoolExecutor, name: str, cases: Sequence[Case]) -> Peeks:
    rng = np.random.default_rng(3)
    base = pool.submit(play_worlds, name, cases)
    futures: list[tuple[list[int], Future[list[Played]]]] = []
    for part in range(SAMPLES):
        # One moment in each quarter of the replay, another one in each shop.
        moments = [int(case.periods * (part + rng.random()) / SAMPLES) for case in cases]
        changed = [with_another_future(c, t, rng) for c, t in zip(cases, moments, strict=True)]
        futures.append((moments, pool.submit(play_worlds, name, changed)))
    played = base.result()
    more = {
        extra: pool.submit(
            play_worlds,
            name,
            [with_more_wanted(c, p.sold_out, extra) for c, p in zip(cases, played, strict=True)],
        )
        for extra in EXTRA
    }
    ahead = {
        what
        for moments, future in futures
        for t, one, two in zip(moments, played, future.result(), strict=True)
        for what in differences(one, two, t + 1)
    }
    behind = {
        extra: {
            what
            for case, one, two in zip(cases, played, future.result(), strict=True)
            for what in differences(one, two, case.periods)
        }
        for extra, future in more.items()
    }
    return Peeks(ahead, behind)
