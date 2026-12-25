import numpy as np
import pytest
from support.build import demand, open_log, recorded, units

from shelffog.forecast import MovingAverage
from shelffog.level import WEEKLY, FixedLevel, ShareTuner
from shelffog.log import ShopLog
from shelffog.planner import LevelPlanner
from shelffog.repair import Floats, History
from shelffog.rules import VN2, Rules, Stock
from shelffog.shop import Shop
from shelffog.trigger import Calendar


class Counting:
    """Forecasts 6 for every row and notes when it learned."""

    def __init__(self) -> None:
        self.learned: list[int] = []
        self.seen: list[History] = []

    def fit(self, history: History, t: int) -> None:
        self.learned.append(t)

    def total(self, history: History, t: int, periods: int) -> Floats:
        self.seen.append(history)
        return np.full(len(history.rows), 6.0 * periods / 3)


class Rising:
    """Goes up a step every time it is asked."""

    def __init__(self, every: int = 4) -> None:
        self.every = every

    def next(self, log: ShopLog, level: float, issued: Floats, rules: Rules) -> float:
        assert issued.shape == log.sold.shape
        return level + 0.125


def shop_and_log(periods: int = 30) -> tuple[Shop, ShopLog]:
    shop = Shop(
        demand(np.full((2, periods), 9)),
        VN2,
        Stock(units([1], [30]), units([1, 1], [0, 0])),
        np.array([0, 0]),
    )
    return shop, open_log(shop, recorded(np.full((2, 5), 2)))


def play(planner: LevelPlanner, periods: int) -> tuple[ShopLog, list[list[int]]]:
    shop, log = shop_and_log(max(periods, 30))
    orders = []
    for _ in range(periods):
        order = planner.order(log.until(log.now), log.now)
        orders.append(order.tolist())
        log = log.append(order, shop.step(order), shop.stock, shop.open_now)
    return log, orders


def test_it_orders_up_to_the_level_times_the_forecast() -> None:
    planner = LevelPlanner(Counting(), "none", FixedLevel(), VN2, WEEKLY, level=1.5)
    _, orders = play(planner, 1)
    assert orders == [[9 - 3, 0]]


def test_it_learns_every_13_weeks_and_tunes_at_its_own_pace() -> None:
    forecaster = Counting()
    planner = LevelPlanner(forecaster, "none", Rising(), VN2, WEEKLY, 1.0)
    play(planner, 28)
    assert forecaster.learned == [5, 18, 31]
    assert planner.levels[:9] == [1, 1, 1, 1, 1.125, 1.125, 1.125, 1.125, 1.25]


# Written out by hand, counted from the first order. The first year, to 52, is the same for all.
FIRST_REFITS = [0, 13, 26, 39, 52]
FIRST_MOVES = {4: [4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52], 13: [13, 26, 39, 52]}
LATER = {  # weeks later: what comes every 4 weeks after the first year, and what comes every 13
    0: ([56, 60, 64, 68, 72, 76, 80], [65, 78]),
    3: ([55, 59, 63, 67, 71, 75, 79], [55, 68, 81]),
    6: ([54, 58, 62, 66, 70, 74, 78, 82], [58, 71]),
    9: ([53, 57, 61, 65, 69, 73, 77, 81], [61, 74]),
}


@pytest.mark.parametrize("late", LATER)
@pytest.mark.parametrize("tunes", [4, 13])
@pytest.mark.parametrize("learns", [4, 13])
def test_all_that_it_does_at_intervals_begins_later(late: int, tunes: int, learns: int) -> None:
    by_interval = dict(zip((4, 13), LATER[late], strict=True))
    planner = LevelPlanner(
        Counting(),
        "none",
        Rising(tunes),
        VN2,
        WEEKLY,
        1.0,
        refits=Calendar(learns, late % learns),
        late=late,
    )
    play(planner, 83)
    assert planner.refitted == FIRST_REFITS + by_interval[learns]
    assert planner.tuned == FIRST_MOVES[tunes] + by_interval[tunes]
    # On these mornings and on no others, the order goes by another level.
    levels = planner.levels
    moved = [week for week in range(1, 83) if levels[week] != levels[week - 1]]
    assert moved == planner.tuned


def test_a_level_that_moves_every_week_has_no_later_dates() -> None:
    for late in LATER:
        planner = LevelPlanner(Counting(), "none", Rising(1), VN2, WEEKLY, 1.0, late=late)
        play(planner, 70)
        assert planner.tuned == list(range(1, 70))


def test_it_keeps_what_it_issued_and_repairs_with_it() -> None:
    forecaster = Counting()
    planner = LevelPlanner(forecaster, "floor", FixedLevel(), VN2, WEEKLY, level=0.5)
    log, _ = play(planner, 4)
    assert planner.issued.shape == (2, 9)
    assert np.isnan(planner.issued[:, :5]).all()
    assert (planner.issued[:, 5:] == 6).all()
    # The first row had 1 or 2 units a week and sold out. In force were 6 for three weeks.
    past = forecaster.seen[-1]
    assert log.ended_empty[0, 5]
    assert past.value[0, 5] == 2


def test_a_row_that_is_not_open_gets_nothing() -> None:
    shop = Shop(
        demand(np.full((2, 9), 9)),
        VN2,
        Stock(units([1], [3]), units([1, 1], [0, 0])),
        np.array([0, 5]),
    )
    log = open_log(shop, recorded(np.full((2, 5), 2)))
    planner = LevelPlanner(MovingAverage(13), "none", FixedLevel(), VN2, WEEKLY, 1.0)
    assert planner.order(log, 5).tolist() == [3, 0]


def test_it_runs_one_shop_once() -> None:
    planner = LevelPlanner(Counting(), "none", FixedLevel(), VN2, WEEKLY, 1.0)
    play(planner, 3)
    _, log = shop_and_log()
    with pytest.raises(ValueError, match="expected period 8"):
        planner.order(log, log.now)


def test_the_planner_and_the_log_agree_on_the_label() -> None:
    shop, log = shop_and_log()
    shown = LevelPlanner(
        Counting(), "none", ShareTuner(0.2, 4, 13), VN2, WEEKLY, 1.0, all_sales_shown=True
    )
    with pytest.raises(ValueError, match="all sales"):
        shown.order(log, log.now)
    real = LevelPlanner(Counting(), "none", FixedLevel(), VN2, WEEKLY, 1.0)
    with pytest.raises(ValueError, match="all sales"):
        real.order(open_log(shop, recorded(np.full((2, 5), 2)), all_sales_shown=True), log.now)
