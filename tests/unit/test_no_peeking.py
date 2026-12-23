"""No order may depend on what the shop can't know. Then the same test with leaks planted in it."""

import ast
import gc
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from support import planners
from support.build import open_log
from support.peeking import (
    PERIODS,
    Case,
    Make,
    World,
    peeks_ahead,
    peeks_behind_an_empty_shelf,
    random_case,
    run,
)

from shelffog.data import Row
from shelffog.log import Observed, Planner, ShopLog
from shelffog.rules import Units
from shelffog.shop import Demand, Shop, replay

SOURCE = Path(__file__).resolve().parents[2] / "src" / "shelffog"
HISTORIES = 50

# Every planner of this project belongs in one of these two lists.
OWN_SALES: dict[str, Make] = {
    "MovingAverage": lambda world: planners.MovingAverage(6, world.case.rules.lead + 1),
    "BoldAfterSellOut": lambda world: planners.BoldAfterSellOut(),
    "Benchmark": lambda world: planners.Benchmark(),
}
# Shown all sales, so it may react to demand behind an empty shelf, but never to the future.
ALL_SALES: dict[str, Make] = {name: OWN_SALES[name] for name in ("MovingAverage", "Benchmark")}


@pytest.fixture(scope="module")
def cases() -> list[Case]:
    rng = np.random.default_rng(2)
    return [random_case(rng) for _ in range(HISTORIES)]


def found(
    cases: list[Case], check: Callable[..., set], make: Make, all_sales_shown: bool = False
) -> set[str]:
    """What differed in any of the histories."""
    rng = np.random.default_rng(3)
    return {peek.what for case in cases for peek in check(case, make, rng, all_sales_shown)}


@pytest.mark.parametrize("name", OWN_SALES)
def test_no_order_depends_on_the_future(cases: list[Case], name: str) -> None:
    assert found(cases, peeks_ahead, OWN_SALES[name]) == set()


@pytest.mark.parametrize("name", OWN_SALES)
def test_no_order_depends_on_demand_behind_an_empty_shelf(cases: list[Case], name: str) -> None:
    assert found(cases, peeks_behind_an_empty_shelf, OWN_SALES[name]) == set()


@pytest.mark.parametrize("name", ALL_SALES)
def test_a_planner_shown_all_sales_still_does_not_know_the_future(
    cases: list[Case], name: str
) -> None:
    assert found(cases, peeks_ahead, ALL_SALES[name], True) == set()
    # It does see behind the empty shelf. That is what its label says.
    assert found(cases, peeks_behind_an_empty_shelf, ALL_SALES[name], True) >= {"sold", "order"}


def test_every_planner_in_the_package_is_tested() -> None:
    defined = {
        node.name
        for path in SOURCE.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ClassDef)
        and any(isinstance(part, ast.FunctionDef) and part.name == "order" for part in node.body)
    }
    assert defined - {"Planner"} <= set(OWN_SALES) | set(ALL_SALES)


def test_the_histories_give_the_test_something_to_find(cases: list[Case]) -> None:
    exact = short = marked = moved = 0
    for case in cases:
        shop = Shop(Demand(case.wanted, case.hidden), case.rules, case.opening)
        replay(
            shop,
            OWN_SALES["MovingAverage"](World(case, shop)),
            open_log(case.opening, case.history),
        )
        ledger = shop.ledger()
        sold_out = (ledger.left + ledger.expired == 0) & ~case.hidden
        short += int((ledger.lost > 0).sum())
        exact += int((sold_out & (ledger.lost == 0) & (case.wanted > 0)).sum())
        marked += int(case.hidden.sum())
        moved += (
            len({order.tobytes() for order in run(case, OWN_SALES["MovingAverage"]).orders}) > 1
        )
    assert min(exact, short, marked) > 100
    assert moved == HISTORIES


# Planted leaks: planners that were handed something they should not have.


class Leaky:
    """Orders the usual amount, plus whatever number it got hold of."""

    def __init__(self, world: World, secret: Callable[[World, int], Units]) -> None:
        self.world, self.secret, self.honest = world, secret, planners.MovingAverage(6, 3)

    def order(self, log: ShopLog, t: int) -> Units:
        return self.honest.order(log, t) + self.secret(self.world, t - log.opened)


def yesterdays_demand(world: World, now: int) -> Units:
    past = np.where(world.case.hidden, 0, world.case.wanted)[:, :now]
    return past[:, -1] if now else np.zeros(len(past), np.int64)


def todays_demand(world: World, now: int) -> Units:
    return world.case.wanted[:, now]


def todays_mark(world: World, now: int) -> Units:
    return world.case.hidden[:, now].astype(np.int64)


def true_cost_so_far(world: World, now: int) -> Units:
    return world.shop.ledger().cost.sum(axis=1)


def neighbour(world: World) -> Planner:
    """Copies the sales, up to yesterday, that a planner with fuller shelves made of this demand."""
    case = world.case
    shop = Shop(Demand(case.wanted, case.hidden), case.rules, case.opening)
    log = replay(shop, planners.MovingAverage(6, 9), open_log(case.opening, case.history))

    def copy(world: World, now: int) -> Units:
        return log.until(log.opened + now).sold[:, -1]

    return Leaky(world, copy)


@pytest.mark.parametrize(
    ("make", "ahead", "behind"),
    [
        (lambda world: Leaky(world, todays_demand), True, True),
        (lambda world: Leaky(world, yesterdays_demand), False, True),
        (lambda world: Leaky(world, todays_mark), True, False),
        (lambda world: Leaky(world, true_cost_so_far), False, True),
        (neighbour, False, True),
        (
            lambda world: planners.PerfectForesight(
                np.where(world.case.hidden, 0, world.case.wanted), world.case.rules
            ),
            True,
            True,
        ),
    ],
    ids=[
        "today's demand",
        "yesterday's demand",
        "a later stock mark",
        "the true cost",
        "another planner's log",
        "perfect foresight",
    ],
)
def test_a_planner_that_peeks_is_caught(
    cases: list[Case], make: Make, ahead: bool, behind: bool
) -> None:
    assert ("order" in found(cases, peeks_ahead, make)) is ahead
    assert ("order" in found(cases, peeks_behind_an_empty_shelf, make)) is behind


# Planted leaks: a shop that writes too much in the log. Its planners are honest.


def lost_units_in_sold(shop: Shop, seen: Observed) -> Observed:
    return Observed(seen.sold + shop.ledger().lost[:, -1], seen.ended_empty, seen.not_observed)


def empty_only_if_units_were_lost(shop: Shop, seen: Observed) -> Observed:
    return Observed(seen.sold, shop.ledger().lost[:, -1] > 0, seen.not_observed)


def tomorrows_mark(shop: Shop, seen: Observed) -> Observed:
    ahead = shop._demand._not_observed[:, -max(shop.periods_left, 1)]
    return Observed(np.where(ahead, 0, seen.sold), seen.ended_empty & ~ahead, ahead)


@pytest.mark.parametrize(
    ("leak", "check", "part"),
    [
        (lost_units_in_sold, peeks_behind_an_empty_shelf, "sold"),
        (empty_only_if_units_were_lost, peeks_behind_an_empty_shelf, "ended_empty"),
        (tomorrows_mark, peeks_ahead, "not_observed"),
    ],
)
def test_a_log_that_holds_too_much_is_caught(
    cases: list[Case],
    monkeypatch: pytest.MonkeyPatch,
    leak: Callable[[Shop, Observed], Observed],
    check: Callable[..., set],
    part: str,
) -> None:
    honest = Shop.step
    monkeypatch.setattr(Shop, "step", lambda shop, order: leak(shop, honest(shop, order)))
    assert found(cases, check, OWN_SALES["BoldAfterSellOut"]) >= {part, "order"}
    # Also when no planner looks at the leaked part.
    unused = planners.FixedOrders(np.full((4, PERIODS), 2))
    assert part in found(cases, check, lambda world: unused)


# What an object holds, beyond its fields.

HARMLESS = (ShopLog, Row, np.ndarray, bytes, dict, tuple, str, int, bool, date, timedelta)


def reachable(start: object) -> list[object]:
    """Everything that can be reached from an object by following references, classes aside."""
    seen: dict[int, object] = {}
    waiting = [start]
    while waiting:
        thing = waiting.pop()
        if id(thing) in seen or isinstance(thing, type) or thing is None:
            continue
        seen[id(thing)] = thing
        waiting += gc.get_referents(thing)
        if isinstance(thing, np.ndarray):
            waiting.append(thing.base)
    return list(seen.values())


def test_a_log_leads_to_nothing_else(cases: list[Case]) -> None:
    for t, log in enumerate(run(cases[0], OWN_SALES["MovingAverage"]).logs):
        assert log.now == log.opened + t
        things = reachable(log)
        assert not [thing for thing in things if not isinstance(thing, HARMLESS)]
        parts = (log.sold, log.ended_empty, log.not_observed, log.ordered, log.shelf, log.transit)
        assert sum(isinstance(thing, np.ndarray) for thing in things) == len(parts)
        assert max(len(thing) for thing in things if isinstance(thing, bytes)) == max(
            part.nbytes for part in parts
        )


def test_a_shop_hidden_inside_a_log_is_found(cases: list[Case]) -> None:
    case = cases[0]
    shop = Shop(Demand(case.wanted), case.rules, case.opening)
    log = open_log(case.opening, case.history)
    log.rows[0].groups["note"] = shop  # type: ignore[assignment]
    assert any(isinstance(thing, Demand) for thing in reachable(log))
