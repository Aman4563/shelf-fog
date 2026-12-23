"""Planted leaks. The no-peeking tests must find every one of them."""

from collections.abc import Callable
from dataclasses import replace

import numpy as np

from eval.opening import Openings, opening_stock, wait_for
from shelffog import roster
from shelffog.log import Observed, Planner, ShopLog
from shelffog.roster import Entry
from shelffog.rules import Units
from shelffog.shop import Shop, replay
from support import planners
from support.build import open_log, recorded
from support.peeking import Case, World, build_shop, joining

Secret = Callable[[World, int], Units]


class Leaky:
    """Orders the usual amount, plus whatever number it got hold of."""

    def __init__(self, world: World, secret: Secret) -> None:
        self.world, self.secret, self.now = world, secret, 0
        self.honest = planners.MovingAverage(6, world.case.rules.lead + 1)

    def order(self, log: ShopLog, t: int) -> Units:
        extra = self.secret(self.world, self.now)
        self.now += 1
        return np.where(log.open_now, self.honest.order(log, t) + extra, 0)


def none(world: World) -> Units:
    return np.zeros(len(world.wanted), np.int64)


def todays_demand(world: World, now: int) -> Units:
    return world.wanted[:, now]


def yesterdays_demand(world: World, now: int) -> Units:
    return world.wanted[:, now - 1] if now else none(world)


def todays_mark(world: World, now: int) -> Units:
    return world.hidden[:, now].astype(np.int64)


def true_cost_so_far(world: World, now: int) -> Units:
    # Its last digits only, or the orders would grow with the cost that they cause.
    return world.shop.ledger().cost.sum(axis=1) % 7


def losses_every_13(world: World, now: int) -> Units:
    """A tuner that acts every 13 periods, on the units lost since it last did."""
    acted = now - now % 13
    return world.shop.ledger().lost[:, max(acted - 13, 0) : acted].sum(axis=1)


def share_of_true_shortfalls(world: World, now: int) -> Units:
    """Knows how many of the last 13 empty shelves fell short, and how many were just enough."""
    if now < 13:
        return none(world)
    return (world.shop.ledger().lost[:, now - 13 : now] > 0).sum(axis=1)


def losses_above_20(world: World, now: int) -> Units:
    return (world.shop.ledger().lost > 20).sum(axis=1)


CACHE: dict[tuple[int, int], int] = {}


def cached_demand(world: World, now: int) -> Units:
    """Yesterday's demand, kept for the whole process by row and period, whatever the world."""
    truth = yesterdays_demand(world, now)
    return np.array([CACHE.setdefault((row, now), int(n)) for row, n in enumerate(truth)])


def neighbour(world: World) -> Planner:
    """Copies the sales, up to yesterday, that a planner with fuller shelves made of this demand."""
    case = world.case
    shop = build_shop(case)
    name = "generous neighbour"
    roster._roster[name] = Entry(lambda rules: planners.MovingAverage(6, 3 * rules.lead + 3))
    past = recorded(case.sales[:, : case.past], case.hidden[:, : case.past])
    log = replay(shop, name, open_log(shop, past))
    return Leaky(world, lambda world, now: log.until(case.past + now).sold[:, -1])


PLANNERS: dict[str, Callable[[World], Planner]] = {
    "today's demand": lambda world: Leaky(world, todays_demand),
    "yesterday's demand": lambda world: Leaky(world, yesterdays_demand),
    "a later stock mark": lambda world: Leaky(world, todays_mark),
    "the true cost": lambda world: Leaky(world, true_cost_so_far),
    "true losses, every 13 periods": lambda world: Leaky(world, losses_every_13),
    "a 13-period share of true shortfalls": lambda world: Leaky(world, share_of_true_shortfalls),
    "only losses above 20": lambda world: Leaky(world, losses_above_20),
    "a cache by row and period": lambda world: Leaky(world, cached_demand),
    "another planner's log": neighbour,
    "perfect foresight": lambda world: planners.PerfectForesight(
        world.wanted, world.hidden, world.case.rules
    ),
}


# A shop that writes too much in the log. Its planners are honest.


def lost(shop: Shop) -> Units:
    return shop.ledger().lost[:, -1]


def lost_units_in_sold(shop: Shop, seen: Observed) -> Observed:
    return Observed(
        seen.sold + lost(shop), seen.ended_empty, seen.not_observed, seen.nothing_to_sell
    )


def mark_if(seen: Observed, keep: np.ndarray) -> Observed:
    return Observed(
        seen.sold, seen.ended_empty & keep, seen.not_observed, seen.nothing_to_sell & keep
    )


def empty_only_if_units_were_lost(shop: Shop, seen: Observed) -> Observed:
    return mark_if(seen, lost(shop) > 0)


def no_mark_above_20_lost(shop: Shop, seen: Observed) -> Observed:
    return mark_if(seen, lost(shop) <= 20)


def tomorrows_mark(shop: Shop, seen: Observed) -> Observed:
    ahead = shop._demand._not_observed[:, -max(shop.periods_left, 1)]
    return Observed(
        np.where(ahead, 0, seen.sold),
        seen.ended_empty & ~ahead,
        ahead,
        seen.nothing_to_sell & ~ahead,
    )


LOGS: dict[str, Callable[[Shop, Observed], Observed]] = {
    "lost units in sold": lost_units_in_sold,
    "empty only if units were lost": empty_only_if_units_were_lost,
    "no mark above 20 lost units": no_mark_above_20_lost,
    "tomorrow's mark": tomorrows_mark,
}

# The opening rule, spoiled.


def stock_from_later_sales(case: Case) -> Openings:
    """The stock counts the 3 periods after the opening morning as well."""
    joined = joining(case)
    mornings = joined.opens + case.past + 3
    wait = wait_for(case.every)
    return replace(joined, stock=opening_stock(case.sales, case.hidden, mornings, wait, case.rules))


def one_period_early(case: Case) -> Openings:
    """A row joins on the morning of the last period it still had to wait for."""
    joined = joining(case)
    early = (joined.opens > 0) & (joined.opens <= case.periods)
    return replace(joined, opens=joined.opens - early)


OPENINGS: dict[str, Callable[[Case], Openings]] = {
    "opening stock from later sales": stock_from_later_sales,
    "opening on a period still to come": one_period_early,
}


def write_too_much(leak: Callable[[Shop, Observed], Observed]) -> None:
    """Break the shop for the rest of this process."""
    honest = Shop.step
    Shop.step = lambda shop, order: leak(shop, honest(shop, order))  # type: ignore[method-assign]
