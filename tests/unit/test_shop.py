import pickle
from itertools import product

import numpy as np
import pytest
from support.build import FRESH, open_log, units
from support.planners import FixedOrders, MovingAverage, PerfectForesight

from shelffog.rules import VN2, Rules, Stock
from shelffog.shop import Demand, Shop, replay


def run_orders(shop: Shop, orders: np.ndarray) -> None:
    for order in orders.T:
        shop.step(order)


def hand_case() -> Shop:
    return Shop(Demand(units([1, 4, 2, 5])), VN2, Stock(units([3]), units([0, 3])))


def test_the_hand_case() -> None:
    shop = hand_case()
    seen = [shop.step(np.array([q])) for q in (2, 1, 0, 0)]
    ledger = shop.ledger()
    assert ledger.left.tolist() == [[2, 1, 1, 0]]
    assert ledger.lost.tolist() == [[0, 0, 0, 3]]
    assert ledger.cost.tolist() == [[4, 2, 2, 30]]
    assert ledger.cost.sum() == 38  # 3.8 euros
    assert [int(week.sold[0]) for week in seen] == [1, 4, 2, 2]
    assert [bool(week.ended_empty[0]) for week in seen] == [False, False, False, True]


def test_an_exact_sell_out_looks_like_a_short_shelf() -> None:
    seen = []
    for wanted in (3, 8):
        shop = Shop(Demand(units([wanted])), VN2, Stock(units([3]), units([0, 0])))
        seen.append(shop.step(np.array([0])))
    assert [int(week.sold[0]) for week in seen] == [3, 3]
    assert [bool(week.ended_empty[0]) for week in seen] == [True, True]


@pytest.mark.parametrize(
    "opening",
    [
        Stock(units([0, 0, 5]), units([0])),  # on the shelf since this morning
        Stock(units([0, 0, 0]), units([5])),  # delivered this morning
    ],
)
def test_goods_expire_at_the_end_of_their_third_day(opening: Stock) -> None:
    shop = Shop(Demand(units([0, 0, 0, 0])), FRESH, opening)
    seen = [shop.step(np.array([0])) for _ in range(4)]
    ledger = shop.ledger()
    assert ledger.expired.tolist() == [[0, 0, 5, 0]]
    assert ledger.left.tolist() == [[5, 5, 0, 0]]
    assert ledger.cost.tolist() == [[10, 10, 50, 0]]
    # Goods thrown away are not goods sold, so day 3 did not end with a sell-out.
    assert [bool(day.ended_empty[0]) for day in seen] == [False, False, False, True]


def test_a_period_without_a_record_only_receives_its_delivery() -> None:
    demand = Demand(units([4, 9, 2]), np.array([[False, True, False]]))
    shop = Shop(demand, VN2, Stock(units([4]), units([0, 1])))
    seen = [shop.step(np.array([q])) for q in (3, 0, 0)]
    assert [int(week.sold[0]) for week in seen] == [4, 0, 2]
    assert [bool(week.not_observed[0]) for week in seen] == [False, True, False]
    assert [bool(week.ended_empty[0]) for week in seen] == [True, False, False]
    ledger = shop.ledger()
    assert ledger.left.tolist() == [[0, 1, 2]]
    assert ledger.lost.tolist() == [[0, 0, 0]]
    assert ledger.cost.tolist() == [[0, 0, 4]]


@pytest.mark.parametrize("rules", [VN2, FRESH, Rules(3, 2, 1, 4, 7)])
def test_units_are_conserved(rules: Rules) -> None:
    rng = np.random.default_rng(5)
    for _ in range(40):
        opening = Stock(
            rng.integers(0, 6, (4, rules.shelf_life or 1)), rng.integers(0, 6, (4, rules.lead))
        )
        wanted, orders = rng.integers(0, 9, (2, 4, 15))
        flags = rng.random((4, 15)) < 0.1
        shop = Shop(Demand(wanted, flags), rules, opening)
        sold = np.stack([shop.step(order).sold for order in orders.T], axis=1)
        ledger = shop.ledger()
        put_in = opening.total + orders.sum(axis=1)
        taken_out = sold.sum(axis=1) + ledger.expired.sum(axis=1)
        assert np.array_equal(put_in, taken_out + shop.stock.total)
        assert np.array_equal(ledger.left[:, -1], shop.stock.shelf.sum(axis=1))
        assert np.array_equal(np.where(flags, 0, wanted), sold + ledger.lost)


@pytest.mark.parametrize("rules", [VN2, FRESH, Rules(1, None, 2, 2, 0), Rules(2, 2, 2, 4, 10)])
def test_perfect_foresight_costs_what_the_cheapest_orders_cost(rules: Rules) -> None:
    """Every possible order is tried, up to the most that any period wants."""
    rng = np.random.default_rng(6)
    for _ in range(12):
        opening = Stock(
            rng.integers(0, 3, (1, rules.shelf_life or 1)), rng.integers(0, 3, (1, rules.lead))
        )
        wanted = rng.integers(0, 4, (1, 4 + rules.lead))
        flags = rng.random(wanted.shape) < 0.1
        choices = np.array(list(product(range(4), repeat=4)))
        many = Stock(
            np.repeat(opening.shelf, len(choices), axis=0),
            np.repeat(opening.transit, len(choices), axis=0),
        )
        every = Shop(
            Demand(*(np.repeat(part, len(choices), axis=0) for part in (wanted, flags))),
            rules,
            many,
        )
        run_orders(every, np.pad(choices, ((0, 0), (0, rules.lead))))
        cheapest = every.ledger().cost.sum(axis=1).min()
        shop = Shop(Demand(wanted, flags), rules, opening)
        planner = PerfectForesight(np.where(flags, 0, wanted), rules)
        replay(shop, planner, open_log(opening))
        assert shop.ledger().cost.sum() == cheapest


def test_the_replay_writes_what_the_shop_saw() -> None:
    shop = hand_case()
    log = replay(shop, FixedOrders(units([2, 1])), open_log(shop.stock))
    assert (log.opened, log.now) == (0, 4)
    assert log.sold.tolist() == [[1, 4, 2, 2]]
    assert log.ended_empty.tolist() == [[False, False, False, True]]
    assert log.ordered.tolist() == [[2, 1, 0, 0]]
    assert log.shelf[0, :, 0].tolist() == [3, 2, 1, 1, 0]
    assert log.transit[0].tolist() == [[0, 3], [3, 2], [2, 1], [1, 0], [0, 0]]


def test_a_log_marked_so_shows_all_sales() -> None:
    shop = hand_case()
    log = replay(shop, FixedOrders(units([2, 1])), open_log(shop.stock, all_sales_shown=True))
    assert log.sold.tolist() == [[1, 4, 2, 5]]
    # Its own shelf still emptied, and its tuner may know that.
    assert log.ended_empty.tolist() == [[False, False, False, True]]


def test_the_replay_refuses_the_log_of_another_shop() -> None:
    with pytest.raises(ValueError, match="stock"):
        replay(hand_case(), MovingAverage(4, 3), open_log(Stock(units([2]), units([0, 3]))))


@pytest.mark.parametrize("order", [[-1], [1.0], [1, 2], [[1]], [True]])
def test_a_bad_order_is_refused_and_changes_nothing(order: list[int]) -> None:
    shop = hand_case()
    with pytest.raises(ValueError, match="order"):
        shop.step(np.array(order))
    assert shop.stock.shelf.tolist() == [[3]]
    assert shop.ledger().cost.shape == (1, 0)


def test_the_shop_closes_when_the_demand_ends() -> None:
    shop = hand_case()
    run_orders(shop, units([0, 0, 0, 0]))
    with pytest.raises(ValueError, match="no period left"):
        shop.step(np.array([0]))


def test_the_demand_stays_sealed() -> None:
    wanted = units([123, 4567])
    demand = Demand(wanted)
    assert "123" not in repr(demand) and "4567" not in repr(demand)
    assert not [name for name in dir(demand) if not name.startswith("_") and name != "shape"]
    with pytest.raises(TypeError, match="sealed"):
        pickle.dumps(demand)
    with pytest.raises(TypeError):
        vars(demand)
    # A later change to the caller's array can't change what was wanted.
    wanted[0, 0] = 0
    shop = Shop(demand, VN2, Stock(units([200]), units([0, 0])))
    assert shop.step(np.array([0])).sold.tolist() == [123]
    assert "4567" not in repr(shop)
    assert "123" not in repr(shop.ledger())
