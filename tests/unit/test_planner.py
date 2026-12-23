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

    every = 4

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
    shop, log = shop_and_log()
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
