"""Does a planner know something that its shop can't?

Two worlds differ only in what the planner can't know yet, or can never know. If any order differs,
the planner peeked. The logs handed to it are compared too, so a leak in the log is found even if no
planner uses it today.

Each world is played in a new process. A cache that a planner filled in one world would otherwise
give the same answers in the other one, and hide the leak that filled it.
"""

import hashlib
import multiprocessing
import os
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, fields, replace
from datetime import timedelta
from functools import partial

import numpy as np

from eval.opening import Openings, one_by_one
from shelffog import roster
from shelffog.log import Planner, ShopLog
from shelffog.roster import YARDSTICK, Entry
from shelffog.rules import VN2, Flags, Rules, Units
from shelffog.settings import LOST
from shelffog.shop import Demand, Shop, replay
from support import planners
from support.build import DAY, FRESH, MONDAY, WEEK, open_log, recorded

ROWS, WEEKS = 5, 42
EXTRA = (1, 5, 60)  # units, wanted on top wherever the shelf sold out anyway
PROCESSES = int(os.environ.get("TEST_PROCESSES", "2"))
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


def random_case(
    rng: np.random.Generator,
    daily: bool,
    lost: int = 10,
    rows: int = ROWS,
    weeks: int = WEEKS,
    jumps: bool = False,
) -> Case:
    """Long enough for a tuner that acts every 13 weeks, or every 28 days and looks back 56.

    With ``jumps``, each row stops to sell or sells six times as much from a week of its own.
    """
    past, periods = (15, 70) if daily else (15, weeks)
    shape = (rows, past + periods)
    sales = rng.poisson(rng.uniform(0.5, 6, (rows, 1)), shape)
    # Two rows start to sell late, so that some open during the replay.
    for row in range(2):
        sales[row, : rng.integers(1, past + periods // 2)] = 0
    if jumps:
        for row, start in enumerate(rng.integers(45, 70, rows)):
            sales[row, past + start :] *= rng.choice((0, 6))
    hidden = rng.random(shape) < 0.1
    sales[hidden] = 0
    rules = replace(FRESH if daily else VN2, lost=lost)
    return Case(rules, DAY if daily else WEEK, past, sales, hidden)


def random_cases(
    count: int,
    seed: int,
    weekly_only: bool = False,
    rows: int = ROWS,
    weeks: int = WEEKS,
    jumps: bool = False,
) -> list[Case]:
    """One in three is a daily shop. Each cost of a lost sale comes up in both kinds."""
    rng = np.random.default_rng(seed)
    return [
        random_case(rng, not weekly_only and i % 3 == 2, LOST[(i + i // 3) % 3], rows, weeks, jumps)
        for i in range(count)
    ]


def joining(case: Case) -> Openings:
    """The rule of the evaluation."""
    return one_by_one(case.sales, case.hidden, case.past, case.rules)


Join = Callable[[Case], Openings]


def build_shop(case: Case, join: Join = joining) -> Shop:
    joined = join(case)
    now = case.past
    first = MONDAY + now * case.every
    demand = Demand(case.sales[:, now:], first, case.every, case.hidden[:, now:])
    return Shop(demand, case.rules, joined.stock, joined.opens)


def record(
    case: Case,
    make: Callable[[World], Planner],
    all_sales_shown: bool = False,
    join: Join = joining,
) -> tuple[Recorder, Shop, ShopLog]:
    """Play one case and keep every log that the planner was given."""
    shop = build_shop(case, join)
    recorder = Recorder(make(World(case, shop)))
    past = recorded(case.sales[:, : case.past], case.hidden[:, : case.past])
    log = open_log(shop, past, all_sales_shown)
    name = f"{YARDSTICK if all_sales_shown else ''}recorder"
    roster._roster[name] = Entry(lambda rules: recorder, all_sales_shown)
    try:
        log = replay(shop, name, log)
    finally:
        del roster._roster[name]
    return recorder, shop, log


def families() -> dict[str, list[str]]:
    """The names in the roster by family. An entry without a family is its own."""
    found: dict[str, list[str]] = {}
    for name, entry in roster.ROSTER.items():
        found.setdefault(entry.family or name, []).append(name)
    return found


def cast(family: str, cases: Sequence[Case]) -> list[str]:
    """Which member of a family plays each case. They take turns."""
    members = families()[family]
    return [members[i % len(members)] for i in range(len(cases))]


def affordable(family: str, cases: Sequence[Case]) -> list[Case]:
    """The cases, with another cost of a lost sale where the family has no settings for it."""
    lost = roster.ROSTER[families()[family][0]].lost
    if not lost:
        return list(cases)
    return [
        case
        if case.rules.lost in lost
        else replace(case, rules=replace(case.rules, lost=lost[i % len(lost)]))
        for i, case in enumerate(cases)
    ]


def digest(part: object) -> bytes:
    text = part.tobytes() if isinstance(part, np.ndarray) else repr(part).encode()
    return hashlib.blake2b(text + repr(np.shape(part)).encode(), digest_size=16).digest()


def play_worlds(name: str, cases: Sequence[Case]) -> list[Played]:
    """Play the cases with a family of the roster or with a planted leak. For a new process."""
    from support import leaks

    make: Callable[[World], Planner]
    join, entries = joining, [Entry(lambda rules: planners.BoldAfterSellOut())] * len(cases)
    if name in families():
        entries = [roster.ROSTER[member] for member in cast(name, cases)]
    elif name in leaks.PLANNERS:
        make = leaks.PLANNERS[name]
    elif name in leaks.LOGS:
        leaks.write_too_much(leaks.LOGS[name])
    else:
        join = leaks.OPENINGS[name]
    played = []
    for case, entry in zip(cases, entries, strict=True):
        if name not in leaks.PLANNERS:
            make = partial(lambda entry, world: entry.make(world.case.rules), entry)
        recorder, shop, _ = record(case, make, entry.all_sales_shown, join)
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
    with ProcessPoolExecutor(PROCESSES, context, max_tasks_per_child=1) as pool:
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
    cases = affordable(name, cases) if name in families() else cases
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
