"""No order may depend on what the shop can't know. Then the same test with leaks planted in it."""

import gc
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, timedelta
from itertools import combinations

import numpy as np
import pytest
from support import leaks, planners
from support.build import DAY, WEEK, open_log
from support.peeking import (
    Case,
    affordable,
    build_shop,
    cast,
    differences,
    families,
    find_peeks,
    new_processes,
    play_worlds,
    random_cases,
    record,
    with_more_wanted,
)

from shelffog.data import Row
from shelffog.forecast import CensoredTrees, CountTrees, Trees
from shelffog.log import ShopLog
from shelffog.planner import LevelPlanner
from shelffog.repair import repair
from shelffog.roster import BY_ALARM, ROSTER, entries
from shelffog.settings import LOST
from shelffog.shop import Demand
from shelffog.trigger import Trigger

HISTORIES = 50
WEEKLY = 78  # each of the 37 fixed levels plays two of them or three
TREE_ROWS = 25  # enough sales for trees that want up to 200 examples in a leaf
LONG = 80  # weeks. Planners that differ in their dates part after 52, and demand jumps around then.


@pytest.fixture(scope="module")
def cases() -> list[Case]:
    return random_cases(HISTORIES, seed=2)


@pytest.fixture(scope="module")
def pool() -> Iterator[ProcessPoolExecutor]:
    with new_processes() as started:
        yield started


@pytest.fixture(scope="module")
def weekly_cases() -> list[Case]:
    """For the planners of the package, which are made for weekly sales."""
    return random_cases(WEEKLY, seed=4, weekly_only=True)


@pytest.fixture(scope="module")
def tree_cases() -> list[Case]:
    return random_cases(WEEKLY, seed=5, weekly_only=True, rows=TREE_ROWS)


@pytest.fixture(scope="module")
def long_cases() -> list[Case]:
    return random_cases(WEEKLY, seed=6, weekly_only=True, rows=TREE_ROWS, weeks=LONG, jumps=True)


def test_every_planner_plays_in_the_test(cases: list[Case], weekly_cases: list[Case]) -> None:
    """Each one plays two shops or more, and a tuned one meets each cost of a lost sale."""
    turns = {family: cast(family, weekly_cases) for family in families()}
    played = Counter(name for names in turns.values() for name in names)
    assert set(played) == set(ROSTER) and min(played.values()) >= 2
    for family, names in turns.items():
        met = affordable(family, weekly_cases)
        costs = {(name, case.rules.lost) for name, case in zip(names, met, strict=True)}
        for name in names:
            entry = ROSTER[name]
            if entry.lost and not entry.truth_tuned:
                assert {lost for one, lost in costs if one == name} == set(entry.lost)
    assert {case.rules.lost for case in weekly_cases} == set(LOST)
    for every in (WEEK, DAY):
        assert {case.rules.lost for case in cases if case.every == every} == set(LOST)


@pytest.mark.parametrize("family", families())
def test_no_planner_of_the_roster_peeks(
    pool: ProcessPoolExecutor,
    cases: list[Case],
    weekly_cases: list[Case],
    tree_cases: list[Case],
    long_cases: list[Case],
    family: str,
) -> None:
    if all(ROSTER[name].every is None for name in families()[family]):
        shops = cases
    elif family.count("/") == 3:
        shops = long_cases
    else:
        shops = tree_cases if "trees/" in family else weekly_cases
    peeks = find_peeks(pool, family, shops)
    assert peeks.ahead == set()
    shown = {ROSTER[name].all_sales_shown for name in families()[family]}
    assert len(shown) == 1, "a family is shown all sales, or it isn't"
    for extra, changed in peeks.behind.items():
        if shown == {True}:
            # It does see behind the empty shelf. That is what its label says.
            assert changed >= {"sold", "order"}, extra
        else:
            assert changed == set(), extra


# For each leak: whether another future changes the orders, and which extra demand does.
FOUND_BY = {
    "today's demand": (True, {1, 5, 60}),
    "yesterday's demand": (False, {1, 5, 60}),
    "a later stock mark": (True, set()),
    "the true cost": (False, {1, 5, 60}),
    "true losses, every 13 periods": (False, {1, 5, 60}),
    "a 13-period share of true shortfalls": (False, {1, 5, 60}),
    # No shelf here falls short by 16 or more, so an extra 5 doesn't reach it.
    "only losses above 20": (False, {60}),
    # It also hands what the first shop wanted to all later shops of its process.
    "a cache by row and period": (True, {1, 5, 60}),
    "another planner's log": (False, {1, 5, 60}),
    "perfect foresight": (True, {1, 5, 60}),
}


@pytest.mark.parametrize("name", leaks.PLANNERS)
def test_a_planner_that_peeks_is_caught(
    pool: ProcessPoolExecutor, cases: list[Case], name: str
) -> None:
    peeks = find_peeks(pool, name, cases)
    ahead, behind = FOUND_BY[name]
    assert ("order" in peeks.ahead) is ahead
    assert {extra for extra, changed in peeks.behind.items() if "order" in changed} == behind


@pytest.mark.parametrize(
    ("name", "part", "behind"),
    [
        ("lost units in sold", "sold", {1, 5, 60}),
        ("empty only if units were lost", "ended_empty", {1, 5, 60}),
        ("no mark above 20 lost units", "ended_empty", {60}),
        ("tomorrow's mark", "not_observed", set()),
    ],
)
def test_a_log_that_holds_too_much_is_caught(
    pool: ProcessPoolExecutor, cases: list[Case], name: str, part: str, behind: set[int]
) -> None:
    peeks = find_peeks(pool, name, cases)
    caught = {extra for extra, changed in peeks.behind.items() if changed >= {part, "order"}}
    assert caught == behind
    assert (part in peeks.ahead) is (not behind)


def test_opening_stock_from_later_sales_is_caught(
    pool: ProcessPoolExecutor, cases: list[Case]
) -> None:
    peeks = find_peeks(pool, "opening stock from later sales", cases)
    assert {"shelf", "transit", "order"} <= peeks.ahead


def test_opening_on_a_period_still_to_come_is_caught(
    pool: ProcessPoolExecutor, cases: list[Case]
) -> None:
    peeks = find_peeks(pool, "opening on a period still to come", cases)
    assert {"open", "shelf", "transit"} <= peeks.ahead


def test_a_cache_hides_its_leak_when_both_worlds_share_a_process(
    pool: ProcessPoolExecutor, cases: list[Case]
) -> None:
    """Why each world gets a process of its own."""
    name = "a cache by row and period"
    base = pool.submit(play_worlds, name, cases[:1]).result()[0]
    other = with_more_wanted(cases[0], base.sold_out, 5)
    one, two = pool.submit(play_worlds, name, [cases[0], other]).result()
    assert differences(one, two, cases[0].periods) == set()
    apart = pool.submit(play_worlds, name, [other]).result()[0]
    assert "order" in differences(base, apart, cases[0].periods)


def test_the_histories_give_the_test_something_to_find(cases: list[Case]) -> None:
    exact = short = joined = never_sold = tuned = 0
    for case in cases:
        assert case.periods == (42 if case.every == WEEK else 70)
        _, shop, log = record(case, lambda world: planners.MovingAverage(6, 3))
        ledger = shop.ledger()
        replayed = log.ended_empty[:, case.past :] & ~log.nothing_to_sell[:, case.past :]
        short += int((replayed & (ledger.lost > 0)).sum())
        exact += int((replayed & (ledger.lost == 0)).sum())
        joined += int((ledger.open[:, -1] & ~ledger.open[:, 0]).sum())
        never_sold += int(log.nothing_to_sell.sum())
        tuner = ROSTER["test: share tuner"].make(case.rules)
        assert isinstance(tuner, planners.ShareTuner)
        record(case, lambda world, tuner=tuner: tuner)
        tuned += tuner.level != 1
    assert min(exact, short, never_sold) > 100
    assert joined > 50
    assert tuned > 40


def test_the_planners_do_their_work_in_these_shops(tree_cases: list[Case]) -> None:
    """Trees that never learn, levels that never move or repairs that change nothing can't peek."""
    learned = moved = repaired = 0
    for tuner in ("share", "replay"):
        for case in affordable(f"trees/floor/{tuner}", tree_cases[:12]):
            planner = ROSTER[f"trees/floor/{tuner}/from-1.0"].make(case.rules)
            assert isinstance(planner, LevelPlanner)
            _, _, log = record(case, lambda world, planner=planner: planner)
            assert isinstance(planner.forecaster, Trees)
            # Trees that can't split say the same about every row.
            learned += planner.forecaster.fitted and len(set(planner.issued[:, -1])) > 1
            moved += len(set(planner.levels)) > 1
            issued = planner.issued / planner.cover
            repaired += (repair(log, "floor", issued).value != log.sold).any()
    assert repaired == 24
    assert learned > 18
    assert moved > 18


def test_alarms_lead_to_refits_in_these_shops(long_cases: list[Case]) -> None:
    """A trigger that never fires after its first year couldn't be caught peeking."""
    for way in BY_ALARM:
        fired, suspected = 0, set()
        for case in affordable(f"trees/floor/share/{way}", long_cases[:12]):
            planner = ROSTER[f"trees/floor/share/from-1.0/{way}"].make(case.rules)
            assert isinstance(planner, LevelPlanner)
            record(case, lambda world, planner=planner: planner)
            assert planner.refitted[:5] == [0, 13, 26, 39, 52]
            fired += len(planner.refitted) > 5
            assert isinstance(planner.refits, Trigger)
            suspected |= {alarm.kind for alarm in planner.refits.alarms}
        assert fired == 12
        assert suspected == {"demand_fell", "demand_rose", "shelf_hides"}


@pytest.mark.parametrize("planner", ["trees/floor/share", "average/floor/share"])
def test_the_four_calendars_part_after_a_year_in_these_shops(
    long_cases: list[Case], planner: str
) -> None:
    """If they ordered alike, only one of them would have been tested for peeking."""
    for case in affordable(f"{planner}/late", long_cases[:2]):
        lives = []
        for way in ("", "/late-3", "/late-6", "/late-9"):
            fresh = ROSTER[f"{planner}/from-1.0{way}"].make(case.rules)
            recorder, _, _ = record(case, lambda world, fresh=fresh: fresh)
            lives.append(np.stack(recorder.orders))
        for one, two in combinations(lives, 2):
            assert (one[:53] == two[:53]).all() and (one[53:] != two[53:]).any()


def test_the_marks_are_read_in_these_shops(tree_cases: list[Case]) -> None:
    """Trees that never read one couldn't be caught reading too much into them."""
    moved = 0
    for case in affordable("count-trees/censored/adaptive", tree_cases[:12]):
        planner = ROSTER["count-trees/censored/adaptive/from-1.0"].make(case.rules)
        assert isinstance(planner, LevelPlanner)
        _, _, log = record(case, lambda world, planner=planner: planner)
        moved += len(set(planner.levels)) > 20
        reading = planner.forecaster
        assert isinstance(reading, CensoredTrees) and reading.fitted
        history = repair(log, "censored", planner.issued / planner.cover)
        believing = CountTrees(reading.settings, reading.spread, reading.cover)
        totals = []
        for trees in (reading, believing):
            trees.fit(history, history.now)
            totals.append(trees.total(history, history.now, planner.cover))
        assert (totals[0] != totals[1]).all() and totals[0].sum() > totals[1].sum()
    assert moved == 12


@pytest.mark.parametrize("least", [100, 200])
def test_trees_with_large_leaves_learn_in_the_larger_shops(
    tree_cases: list[Case], least: int
) -> None:
    """In a shop of 5 rows they could never split, and then they say nothing that could peek."""
    settings = replace(planners.SETTINGS.trees, least_in_leaf=least)
    some = replace(planners.SETTINGS, trees=settings)
    make = dict(entries(some))["trees/floor/share/from-1.0"].make
    for case in tree_cases[:6]:
        planner = make(replace(case.rules, lost=10))
        assert isinstance(planner, LevelPlanner)
        record(case, lambda world, planner=planner: planner)
        assert isinstance(planner.forecaster, Trees) and planner.forecaster.fitted
        assert len(set(planner.issued[:, -1])) > 1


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
    recorder, _, _ = record(cases[0], lambda world: planners.MovingAverage(6, 3))
    names = [name for name in ShopLog.__slots__ if name not in ("rows", "start", "every")]
    for t, log in enumerate(recorder.logs):
        assert log.now == cases[0].past + t
        things = reachable(log)
        assert not [thing for thing in things if not isinstance(thing, HARMLESS)]
        parts = [getattr(log, name) for name in names]
        assert sum(isinstance(thing, np.ndarray) for thing in things) == len(parts)
        assert sum(len(thing) for thing in things if isinstance(thing, bytes)) <= sum(
            part.nbytes for part in parts
        )


def test_a_shop_hidden_inside_a_log_is_found(cases: list[Case]) -> None:
    shop = build_shop(cases[0])
    log = open_log(shop)
    log.rows[0].groups["note"] = shop  # type: ignore[assignment]
    assert any(isinstance(thing, Demand) for thing in reachable(log))
