"""Four numbers that a shop can watch, and the alarms they raise. All sales here are made up."""

import hashlib
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from support.build import MONDAY, WEEK, flags, log_of, open_log, recorded, units
from support.planners import SETTINGS

from shelffog import roster
from shelffog.log import AllSalesLog, ShopLog
from shelffog.monitor import (
    CENSORED,
    EMPTY,
    IN_STOCK,
    KINDS,
    REST,
    SALES,
    CensoredError,
    CensoredScore,
    EmptyShare,
    InStockError,
    Monitor,
    SalesError,
    Usual,
    Watch,
    diagnose,
    monitors,
    watched,
)
from shelffog.planner import LevelPlanner
from shelffog.rules import VN2, Stock, Units
from shelffog.settings import FILE, LOST, Settings, read_settings
from shelffog.shop import Demand, Shop, replay_with_notes

ROOT = Path(__file__).resolve().parents[2]
LOG2 = math.log(2)
ONE = Usual(1.0, 0.0)  # every forecast usually misses by one unit
# Far out, so that only what is meant to raise an alarm does.
LEVELS = {SALES: (-3.0, 3.0), IN_STOCK: (-3.0, 3.0), EMPTY: (None, 5.0), CENSORED: (-3.0, 3.0)}


def always(forecast: float, log: ShopLog) -> np.ndarray:
    return np.full(log.sold.shape, forecast)


def every_monitor(usual: Usual = ONE, spread: float = 1.0, planned: float = 0.3) -> list[Monitor]:
    return [
        SalesError(3, usual),
        InStockError(3, usual),
        EmptyShare(3, planned),
        CensoredError(3, usual, spread),
    ]


# One number for the shop.


def test_a_forecast_is_judged_by_its_three_weeks_together() -> None:
    """Nothing in two weeks and nine in the third are nine in three weeks, as the forecast said."""
    log = log_of(units([0, 0, 9]))
    issued = np.array([[9.0, 1.0, 1.0]])
    for monitor in (SalesError(3, ONE), InStockError(3, ONE)):
        assert monitor.score(log, issued, 3) == 0
        # Before the third week is over, there is nothing to judge.
        assert math.isnan(monitor.score(log, issued, 2))


def test_the_error_on_own_sales_by_hand() -> None:
    log = log_of(units([1, 2, 3, 0], [4, 0, 0, 2]))
    issued = np.array([[9.0, 5.0, 0, 0], [3.0, 4.0, 0, 0]])
    # Weeks 0 to 2: 6 sold against 9, 4 against 3. Weeks 1 to 3: 5 against 5, 2 against 4.
    assert SalesError(3, ONE).score(log, issued, 3) == pytest.approx((3 + 1) / 10)
    assert SalesError(3, ONE).score(log, issued, 4) == pytest.approx((0 + 2) / 7)


def test_the_error_without_sold_out_weeks_leaves_out_the_whole_total() -> None:
    log = log_of(units([1, 2, 3], [4, 0, 0]), flags([0, 1, 0], [0, 0, 0]))
    issued = np.array([[9.0, 0, 0], [3.0, 0, 0]])
    assert InStockError(3, ONE).score(log, issued, 3) == pytest.approx(1 / 4)
    assert SalesError(3, ONE).score(log, issued, 3) == pytest.approx(4 / 10)


def test_the_share_of_empty_shelves_by_hand() -> None:
    """Weeks with nothing to sell are in neither number, as in the shop log."""
    log = log_of(
        units([1, 2, 0], [4, 0, 0]),
        empty=flags([1, 1, 1], [0, 0, 0]),
        nothing=flags([0, 0, 1], [0, 0, 0]),
    )
    assert EmptyShare(3, 0.3).score(log, always(1, log), 3) == pytest.approx(2 / 5)
    counts = log.shelf_counts(3)
    assert (counts.emptied.sum(), counts.judged.sum()) == (2, 5)


def test_the_censored_error_by_hand() -> None:
    """With a spread of 1, somebody who wants at least 2 wants 2 and one more usual week."""
    log = log_of(units([2, 1, 1], [0, 0, 1]), flags([1, 0, 0], [0, 0, 0]))
    # Rows: 3 + 1 + 1 against a forecast of 3, and 1 against 3.
    assert CensoredError(3, ONE, 1.0).score(log, always(3, log), 3) == pytest.approx((2 + 2) / 6)
    # Without a mark it is the error on own sales.
    log = log_of(units([2, 1, 1], [0, 0, 1]))
    found = (one.score(log, always(3, log), 3) for one in (SalesError(3, ONE), every_monitor()[3]))
    assert next(found) == pytest.approx(next(found))


def made_up_weeks(mean: float, stock: int, spread: float) -> ShopLog:
    """Three weeks of 40,000 rows that want ``mean`` a week and find ``stock`` on the shelf."""
    rng = np.random.default_rng(3)
    wanted = rng.negative_binomial(1 / spread, 1 / (1 + spread * mean), (40_000, 3))
    return log_of(np.minimum(wanted, stock), wanted >= stock)


@pytest.mark.parametrize(("mean", "shelves"), [(4.0, (4, 6, 20)), (20.0, (20, 30, 100))])
def test_the_plain_score_looks_better_the_emptier_the_shelves_are(
    mean: float, shelves: tuple[int, ...]
) -> None:
    """The forecast is right here, and only the shelf changes. docs/method.md quotes these."""
    error, plain = CensoredError(3, ONE, 0.65), CensoredScore(3, ONE, 0.65)
    logs = [made_up_weeks(mean, stock, 0.65) for stock in shelves]
    empty = [float(log.ended_empty.mean()) for log in logs]
    assert empty[0] > 0.39 and empty[2] < 0.01
    scores, errors = (
        [one.score(log, always(3 * mean, log), 3) for log in logs] for one in (plain, error)
    )
    # The lower one looks better.
    assert scores[0] < 0.63 * scores[2] and scores == sorted(scores)
    assert errors[0] > 0.8 * errors[2]
    if mean == 20:
        assert empty[0] == pytest.approx(0.41, abs=0.005)
        assert (scores[0], scores[2]) == pytest.approx((7.3, 11.9), abs=0.05)
        assert (errors[0], errors[2]) == pytest.approx((0.32, 0.38), abs=0.005)


@pytest.mark.parametrize("stock", [6, 10, 20])
def test_the_censored_error_rises_when_a_forecast_is_wrong_to_either_side(stock: int) -> None:
    log, monitor = made_up_weeks(4.0, stock, 0.65), CensoredError(3, ONE, 0.65)
    low, right, high = (monitor.score(log, always(3 * m, log), 3) for m in (2.4, 4.0, 6.4))
    assert low > 1.1 * right and high > 1.4 * right


@pytest.mark.parametrize(
    ("forecast", "sold", "chance"),
    # With a spread of 1 a week's demand is geometric. A forecast of 3 for three weeks means 1 a
    # week, so P(D >= x) is (1/2)^x. A forecast of 9 means 3 a week, and P(D >= x) is (3/4)^x.
    [(3.0, 1, 1 / 2), (3.0, 3, 1 / 8), (9.0, 2, 9 / 16)],
)
def test_the_censored_score_gives_an_empty_week_the_chance_of_at_least_its_sales(
    forecast: float, sold: int, chance: float
) -> None:
    none = 1 / (1 + forecast / 3)  # the chance that nobody wants anything, for the other two weeks
    log = log_of(units([sold, 0, 0]), flags([1, 0, 0]))
    found = CensoredScore(3, ONE, 1.0).score(log, always(forecast, log), 3)
    assert found == pytest.approx(-math.log(chance * none * none))
    # Without the mark, the week counts with the chance of exactly its sales.
    exact = CensoredScore(3, ONE, 1.0).score(log_of(units([sold, 0, 0])), always(forecast, log), 3)
    assert exact == pytest.approx(-math.log(chance * none**3))


def test_the_censored_score_is_the_mean_over_the_rows() -> None:
    log = log_of(units([1, 0, 0], [0, 0, 0]), flags([1, 0, 0], [0, 0, 0]))
    found = CensoredScore(3, ONE, 1.0).score(log, always(3, log), 3)
    assert found == pytest.approx((3 * LOG2 + 3 * LOG2) / 2)


def test_a_shelf_with_nothing_to_sell_is_no_surprise() -> None:
    """At least 0 were wanted. That says nothing."""
    bare = flags([1, 1, 1])
    log = log_of(units([0, 0, 0]), bare, nothing=bare)
    assert CensoredScore(3, ONE, 1.0).score(log, always(30, log), 3) == 0
    assert math.isnan(EmptyShare(3, 0.3).score(log, always(30, log), 3))


def test_only_open_rows_with_a_record_of_all_three_weeks_count() -> None:
    sold = units([5, 5, 5, 5], [1, 0, 1, 1])
    issued = np.full((2, 4), 15.0)
    hidden = flags([0, 0, 0, 0], [0, 1, 0, 0])
    for monitor in every_monitor():
        whole, one = (
            monitor.score(log_of(some), issued[: len(some)], 3) for some in (sold, sold[:1])
        )
        assert monitor.score(log_of(sold, hidden=hidden), issued, 3) == pytest.approx(
            one, nan_ok=True
        )
        if monitor.name != EMPTY:
            assert whole != one
        # A forecast from before the row opened is not one that this shop ordered by.
        late = log_of(sold, opened=1)
        assert math.isnan(monitor.score(late, issued, 3))
        assert not math.isnan(monitor.score(late, issued, 4))


def test_a_row_without_a_forecast_is_left_out() -> None:
    log = log_of(units([5, 5, 5], [1, 1, 1]))
    issued = np.array([[15.0, 0, 0], [np.nan, 0, 0]])
    assert SalesError(3, ONE).score(log, issued, 3) == 0


def test_a_yardstick_is_not_watched() -> None:
    """Its sales are all that was wanted, so its marks don't say "at least"."""
    log = log_of(units([1, 1, 1]))
    shown = AllSalesLog(**{name: getattr(log, name) for name in ShopLog.__slots__})
    for monitor in every_monitor():
        for ask in (monitor.score, monitor.drift):
            with pytest.raises(ValueError, match="all sales"):
                ask(shown, always(1, log), 3)


# One number for each row.


def test_misses_in_one_direction_add_up_and_others_cancel() -> None:
    weeks = 15
    steady = np.full(weeks, 3)
    log = log_of(np.stack([steady, steady + 1, np.where(np.arange(weeks) % 6 < 3, 2, 4)]))
    drift = SalesError(3, ONE).drift(log, always(9, log), weeks)
    # Eleven totals lie in the last 13 weeks, and the second row sells 3 more in each. Their sum is
    # 33, and neighbours share two of three weeks, so a sum of 11 usually misses by sqrt(3 x 11).
    assert drift[0] == 0
    assert drift[1] == pytest.approx(33 / math.sqrt(33))
    assert abs(drift[2]) < 0.6


def test_a_usual_miss_grows_with_the_forecast() -> None:
    usual = Usual(0.5, 2.0)
    assert usual(np.array([0.0, 0.2, 1.0, 4.0])).tolist() == [0.5, 0.5, 0.5, 8.0]
    log = log_of(np.full((2, 15), 3))
    issued = np.vstack([np.full(15, 9 - 1.0), np.full(15, 9 - 2.0)])
    drift = SalesError(3, Usual(1.0, 1.0)).drift(log, issued, 15)
    assert drift == pytest.approx([math.sqrt(11 / 3) / 8, 2 * math.sqrt(11 / 3) / 7])


def test_an_alarm_looks_back_over_13_weeks_and_no_further() -> None:
    sold = np.full((1, 40), 3)
    sold[0, 20] = 500
    log = log_of(sold)
    for monitor in (SalesError(3, ONE), InStockError(3, ONE), CensoredError(3, ONE, 1.0)):
        drift = [float(monitor.drift(log, always(9, log), t)[0]) for t in range(18, 41)]
        far = [t for t, one in zip(range(18, 41), drift, strict=True) if one > 5]
        # Week 20 is known on the morning of week 21, and is one of the last 13 until that of 33.
        assert (far[0], far[-1]) == (21, 33)


def test_the_share_of_empty_shelves_looks_back_over_26_weeks_and_no_further() -> None:
    empty = np.zeros((1, 60), np.bool_)
    empty[0, 30] = True
    log = log_of(np.ones((1, 60), np.int64), empty)
    drift = [float(EmptyShare(3, 0.3).drift(log, always(3, log), t)[0]) for t in range(28, 61)]
    width = math.sqrt(26 * 0.3 * 0.7)
    # Week 30 is known on the morning of week 31, and is one of the last 26 until that of 56.
    with_it = [31 <= t <= 56 for t in range(28, 61)]
    assert drift == pytest.approx([(one - 26 * 0.3) / width for one in with_it])


def test_what_was_wanted_behind_an_empty_shelf() -> None:
    """With a spread of 1, somebody who wants at least x wants x and one more usual week."""
    log = log_of(units([2, 1, 1]), flags([1, 0, 0]))
    drift = CensoredError(3, ONE, 1.0).drift(log, always(3, log), 3)
    # Expected behind the record are 2 + 1, 1 and 1, against a forecast of 3.
    assert drift[0] == pytest.approx((3 + 1 + 1 - 3) / math.sqrt(3))
    # A bare shelf says nothing, so there the forecast stands.
    bare = flags([1, 1, 1])
    log = log_of(units([0, 0, 0]), bare, nothing=bare)
    assert CensoredError(3, ONE, 1.0).drift(log, always(3, log), 3)[0] == pytest.approx(0)


def test_the_share_of_a_row_is_held_against_the_planned_one() -> None:
    empty = np.zeros((3, 13), np.bool_)
    empty[1], empty[2, :4] = True, True
    log = log_of(np.ones((3, 13), np.int64), empty)
    drift = EmptyShare(3, 0.3).drift(log, always(3, log), 13)
    width = math.sqrt(13 * 0.3 * 0.7)
    assert drift == pytest.approx([-3.9 / width, 9.1 / width, 0.1 / width])


def test_with_nothing_to_judge_there_is_no_number() -> None:
    all_empty = np.ones((1, 13), np.bool_)
    log = log_of(np.ones((1, 13), np.int64), all_empty)
    assert np.isnan(InStockError(3, ONE).drift(log, always(3, log), 13)).all()
    log = log_of(np.zeros((1, 13), np.int64), all_empty, nothing=all_empty)
    assert np.isnan(EmptyShare(3, 0.3).drift(log, always(3, log), 13)).all()
    for monitor in every_monitor():
        assert np.isnan(monitor.drift(log, always(3, log), 0)).all()


def test_only_the_censored_reading_is_right_when_the_forecast_is() -> None:
    """The forecast is the true mean here, and the shelf empties in two weeks of five."""
    spread, mean, size = 0.65, 6.0, 4000
    rng = np.random.default_rng(3)
    wanted = rng.negative_binomial(1 / spread, 1 / (1 + spread * mean), (size, 15))
    stock = rng.poisson(1.2 * mean, wanted.shape)
    empty = wanted >= stock
    log = log_of(np.minimum(wanted, stock), empty, nothing=empty & (stock == 0))
    assert 0.3 < empty.mean() < 0.5
    found = [
        # A few rows have no three weeks in a row that left goods on the shelf.
        float(np.nanmean(monitor.drift(log, always(3 * mean, log), 15)))
        for monitor in every_monitor(spread=spread)
        if monitor.name != EMPTY
    ]
    # In usual misses of one unit. The two errors say that the forecast is far too high.
    assert found[0] < -8 and found[1] < -8
    assert abs(found[2]) < 0.4


# What an alarm suspects.


def numbers(**given: float) -> dict[str, np.ndarray]:
    names = {"sales": SALES, "stock": IN_STOCK, "empty": EMPTY, "censored": CENSORED}
    return {name: np.array([given.get(short, 0.0)]) for short, name in names.items()}


@pytest.mark.parametrize(
    ("given", "kind"),
    [
        ({}, "none"),
        # Even the record, which can only be too low, is far above the forecast.
        ({"sales": 4}, "demand_rose"),
        ({"stock": 4}, "demand_rose"),
        ({"sales": 4, "empty": 6}, "demand_rose"),
        # The shelf empties far more often than planned, or the marks point to more than was sold.
        ({"empty": 6}, "shelf_hides"),
        ({"censored": 4}, "shelf_hides"),
        ({"empty": 6, "stock": -4}, "shelf_hides"),
        # Goods were left, and still less was sold than forecast.
        ({"stock": -4}, "demand_fell"),
        ({"censored": -4, "sales": -4}, "demand_fell"),
        # Less was sold than forecast, and the empty shelf explains it.
        ({"sales": -4}, "shelf_hides"),
        ({"sales": -4, "stock": float("nan")}, "shelf_hides"),
        # Exactly at a level is not beyond it.
        ({"sales": 3, "stock": -3, "empty": 5, "censored": 3}, "none"),
    ],
)
def test_the_suspicion(given: dict[str, float], kind: str) -> None:
    assert KINDS[int(diagnose(numbers(**given), LEVELS)[0])] == kind


@pytest.mark.parametrize(
    ("name", "short", "far", "kind"),
    [
        (SALES, "sales", 4, "demand_rose"),
        (SALES, "sales", -4, "demand_fell"),
        (IN_STOCK, "stock", 4, "demand_rose"),
        (IN_STOCK, "stock", -4, "demand_fell"),
        (CENSORED, "censored", 4, "demand_rose"),
        (CENSORED, "censored", -4, "demand_fell"),
        (EMPTY, "empty", 6, "shelf_hides"),
        (EMPTY, "empty", -6, "none"),
    ],
)
def test_a_number_that_is_watched_alone_has_only_itself_to_go_by(
    name: str, short: str, far: float, kind: str
) -> None:
    found = {name: numbers(**{short: far})[name]}
    assert KINDS[int(diagnose(found, {name: LEVELS[name]})[0])] == kind


def look_at_all(log: ShopLog, issued: np.ndarray, watch: Watch) -> list[tuple[int, str, int]]:
    """Every alarm of a run, as a shop would have seen it morning by morning."""
    return [
        (alarm.row, alarm.kind, alarm.since)
        for t in range(log.now + 1)
        for alarm in watch.look(log.until(t), issued[:, :t])
    ]


def a_watch(levels: object = None) -> Watch:
    return Watch(every_monitor(Usual(0.65, 0.8), 0.65), levels or LEVELS)  # type: ignore[arg-type]


def test_a_constant_series_raises_no_alarm() -> None:
    log = log_of(np.full((3, 60), 5) * np.array([[1], [0], [40]]))
    issued = np.array([[15.0], [0.0], [600.0]]) * np.ones(60)
    assert look_at_all(log, issued, a_watch()) == []


def test_a_fall_and_a_rise_are_told_apart() -> None:
    sold = np.full((2, 60), 20)
    sold[0, 30:], sold[1, 30:] = 6, 45
    log = log_of(sold)
    found = look_at_all(log, always(60, log), a_watch())
    first = {row: (kind, since) for row, kind, since in reversed(found)}
    # A forecast of 60 usually misses by 0.65 x 60^0.8 = 17.2, so 11 of them add up to 98.8, and an
    # alarm needs 3 times that. The fall brings -14 on the first morning after it, then -28, then
    # -42 each week: -336 on that of week 39. The rise brings 25, 50, then 75: 300 in week 35.
    assert first == {0: ("demand_fell", 39), 1: ("demand_rose", 35)}


def played(wanted: Units, order: int, planner_level: int) -> ShopLog:
    """A shop that is sent the same number of units every week."""
    size = len(wanted)
    stock = Stock(np.full((size, 1), planner_level), np.full((size, 2), order))
    shop = Shop(Demand(wanted, MONDAY, WEEK), VN2, stock)
    log = open_log(shop)
    for _ in range(wanted.shape[1]):
        orders = np.full(size, order)
        log = log.append(orders, shop.step(orders), shop.stock, shop.open_now)
    return log


def test_a_shelf_that_holds_half_its_demand_hides_it() -> None:
    """The forecast has learned the low sales, so no error shows. The empty shelves do."""
    log = played(np.full((1, 40), 10), order=5, planner_level=0)
    assert log.ended_empty.all() and (log.sold == 5).all()
    found = look_at_all(log, always(15, log), a_watch())
    assert found and {kind for _, kind, _ in found} == {"shelf_hides"}
    # The error on own sales alone sees nothing wrong.
    alone = Watch([SalesError(3, Usual(0.65, 0.8))], {SALES: LEVELS[SALES]})
    assert look_at_all(log, always(15, log), alone) == []


def test_after_an_alarm_a_row_rests_for_13_weeks() -> None:
    log = log_of(np.full((2, 60), 20))
    issued = np.vstack([np.full(60, 60.0), np.full(60, 20.0)])
    found = look_at_all(log, issued, a_watch())
    mornings = [since for _, _, since in found]
    assert {row for row, _, _ in found} == {1}
    assert (np.diff(mornings) == REST).all() and len(mornings) >= 3


def test_a_row_is_watched_once_six_of_its_totals_are_known() -> None:
    log = log_of(np.full((1, 30), 20), opened=4)
    issued = always(10, log)
    # The totals that begin in weeks 4 to 9 are over on the morning of week 12.
    assert [bool(watched(log, issued, t, 3)[0]) for t in (11, 12)] == [False, True]
    found = look_at_all(log, issued, a_watch())
    assert found[0][2] == 12


def test_no_morning_may_be_left_out() -> None:
    """Or the rest of a row would be counted wrongly."""
    log = log_of(np.full((1, 30), 20))
    watch = a_watch()
    watch.look(log.until(0), always(10, log)[:, :0])
    with pytest.raises(ValueError, match="every morning"):
        watch.look(log.until(2), always(10, log)[:, :2])


def test_a_watch_needs_a_level_for_each_of_its_numbers() -> None:
    with pytest.raises(ValueError, match="level"):
        Watch(every_monitor(), {SALES: (-1.0, 1.0)})


# What the numbers may not know.


def random_log(seed: int, extra: int = 0) -> tuple[ShopLog, np.ndarray, Shop]:
    """A year and a half of a planner in a made-up shop. ``extra`` more are wanted wherever the
    shelf sold out."""
    rng = np.random.default_rng(seed)
    wanted = rng.poisson(rng.uniform(1, 9, (12, 1)), (12, 80))
    wanted[:4, 45:] *= 3
    hidden = rng.random(wanted.shape) < 0.05
    wanted[hidden] = 0
    name = "average/floor/share/from-1.0"
    entry = dict(roster.entries(SETTINGS))[name]

    def play(sales: Units) -> tuple[ShopLog, np.ndarray, Shop]:
        demand = Demand(sales[:, 15:], MONDAY + 15 * WEEK, WEEK, hidden[:, 15:])
        shop = Shop(demand, VN2, Stock(np.full((12, 1), 6), np.full((12, 2), 4)))
        log = open_log(shop, recorded(sales[:, :15], hidden[:, :15]))
        with pytest.MonkeyPatch.context() as patch:
            patch.setitem(roster._roster, name, entry)
            done = replay_with_notes(shop, name, log)
        assert isinstance(done.planner, LevelPlanner)
        return done.log, done.planner.issued, shop

    log, issued, shop = play(wanted)
    if not extra:
        return log, issued, shop
    more = wanted.copy()
    more[:, 15:] += extra * log.ended_empty[:, 15:]
    return play(more)


def test_no_number_and_no_alarm_depends_on_what_an_empty_shelf_hid() -> None:
    for seed in range(4):
        log, issued, shop = random_log(seed)
        lost = shop.ledger().lost.sum()
        for extra in (1, 60):
            other, other_issued, other_shop = random_log(seed, extra)
            assert other_shop.ledger().lost.sum() > lost
            assert np.array_equal(issued, other_issued, equal_nan=True)
            for monitor in every_monitor(spread=0.65):
                for t in range(18, log.now + 1, 7):
                    for ask in ("score", "drift"):
                        one, two = (
                            getattr(monitor, ask)(*world, t)
                            for world in ((log, issued), (other, other_issued))
                        )
                        assert np.array_equal(one, two, equal_nan=True)
            low = {name: (low and -1.0, 1.0) for name, (low, _) in LEVELS.items()}
            one, two = (
                look_at_all(*world, a_watch(low))
                for world in ((log, issued), (other, other_issued))
            )
            assert one == two and one


def test_no_number_and_no_alarm_depends_on_a_later_week() -> None:
    rng = np.random.default_rng(1)
    low = {name: (low and -1.0, 1.0) for name, (low, _) in LEVELS.items()}
    for seed in range(4):
        log, issued, _ = random_log(seed)
        whole = look_at_all(log, issued, a_watch(low))
        for t in rng.integers(20, log.now, 6):
            later = np.arange(log.now) >= t
            empty = np.where(later, rng.random(log.sold.shape) < 0.5, log.ended_empty)
            other = replace(
                log,
                sold=np.where(later, rng.integers(0, 50, log.sold.shape), log.sold),
                ended_empty=empty,
                not_observed=np.where(later, False, log.not_observed),
                nothing_to_sell=np.where(later, False, log.nothing_to_sell),
            )
            forecasts = np.where(later, rng.uniform(0, 99, issued.shape), issued)
            for monitor in every_monitor(spread=0.65):
                for ask in ("score", "drift"):
                    one, two = (
                        getattr(monitor, ask)(*world, int(t))
                        for world in ((log, issued), (other, forecasts))
                    )
                    assert np.array_equal(one, two, equal_nan=True)
            changed = look_at_all(other, forecasts, a_watch(low))
            assert [a for a in changed if a[2] <= t] == [a for a in whole if a[2] <= t]
            assert changed != whole


def test_the_four_numbers_of_a_planner() -> None:
    """Made from settings: the cover of an order, the planned share and the scale of a miss."""
    made = monitors(3, planned=0.25, usual=Usual(0.7, 0.9), spread=0.4)
    assert [one.name for one in made] == [SALES, IN_STOCK, EMPTY, CENSORED]
    log, issued, _ = random_log(2)
    for one, two in zip(made, every_monitor(Usual(0.7, 0.9), 0.4, 0.25), strict=True):
        assert np.array_equal(
            one.drift(log, issued, 60), two.drift(log, issued, 60), equal_nan=True
        )


# The levels that ship.


def mute_sides(settings: Settings) -> set[tuple[str, str, str, str]]:
    """The sides of the numbers that even the strongest changes can't push past their level.

    Each row was forecast 10 units for three weeks, for half a year. The first one sells nothing and
    the second one ten times as much, and both have goods left. The third one sells out every week.
    ("empty" has one side only: a shelf that empties too rarely is no cause for alarm.)
    """
    assert settings.spread is not None
    log = log_of(np.repeat(units([0], [33], [3]), 26, 1), np.repeat(flags([0], [0], [1]), 26, 1))
    mute = set()
    for forecaster, alarms in settings.alarms.items():
        planned = settings.targets[forecaster][LOST[0]]
        for one in monitors(3, planned, alarms.usual, settings.spread):
            drift = one.drift(log, always(10, log), 26)
            for way, levels in (("alone", alarms.alone), ("together", alarms.together)):
                low, high = levels[one.name]
                if high is None or not (drift > high).any():
                    mute.add((forecaster, way, one.name, "too high"))
                if one.name != EMPTY and (low is None or not (drift < low).any()):
                    mute.add((forecaster, way, one.name, "too low"))
    return mute


def test_each_side_of_each_number_can_raise_an_alarm() -> None:
    settings = read_settings()
    assert set(settings.alarms) == {"trees", "average"}
    assert mute_sides(settings) == set()


@pytest.mark.parametrize("way", ["alone", "together"])
@pytest.mark.parametrize("name", [SALES, IN_STOCK, EMPTY, CENSORED])
def test_a_number_that_falls_silent_is_found(name: str, way: str) -> None:
    """Its levels are taken away, or moved out of reach."""
    settings = read_settings()
    alarms = settings.alarms["trees"]
    sides = ("too high",) if name == EMPTY else ("too high", "too low")
    for far in ((None, None), (-100.0, 100.0)):
        levels = {**getattr(alarms, way), name: far}
        moved = replace(settings, alarms={"trees": replace(alarms, **{way: levels})})
        assert mute_sides(moved) == {("trees", way, name, side) for side in sides}


def test_the_levels_are_those_of_the_published_run() -> None:
    """Not the older ones that the results in docs/alarms.md were made with."""
    records = ROOT / "docs/results"
    now, before = (
        json.loads((records / folder / "tuning-year.json").read_text())["files"]["settings.json"]
        for folder in ("shipped-levels", "alarms")
    )
    assert hashlib.sha256(FILE.read_bytes()).hexdigest() == now != before


@pytest.mark.parametrize(("forecaster", "weeks"), [("trees", 18), ("average", 21)])
def test_a_shelf_that_always_sells_out_is_noticed_although_its_forecast_fits(
    forecaster: str, weeks: int
) -> None:
    """The forecast has learned the low sales, so no error shows, however much the row sells.

    docs/method.md, docs/alarms.md and README.md quote these weeks.
    """
    log = log_of(np.repeat(units([1], [5], [30]), 60, 1), np.ones((3, 60), np.bool_))
    watch = roster.watch_of(read_settings(), forecaster, 3)
    found = look_at_all(log, log.sold * 3.0, watch)
    mornings = range(weeks, 61, REST)
    assert found == [(row, "shelf_hides", t) for t in mornings for row in range(3)]
    # No other number notices it.
    others = [one for one in watch.monitors if one.name != EMPTY]
    without = Watch(others, {one.name: watch.levels[one.name] for one in others})
    assert look_at_all(log, log.sold * 3.0, without) == []
