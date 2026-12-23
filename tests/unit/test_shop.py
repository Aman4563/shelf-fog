import pickle
from collections.abc import Callable
from datetime import timedelta
from itertools import product

import numpy as np
import pytest
from support.build import DAY, FRESH, MONDAY, WEEK, demand, open_log, recorded, units
from support.planners import FixedOrders, PerfectForesight

from shelffog import roster
from shelffog.log import AllSalesLog, Planner, ShopLog
from shelffog.roster import ROSTER, YARDSTICK, Entry
from shelffog.rules import VN2, Rules, Stock
from shelffog.shop import Demand, Ledger, Shop, replay


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> Callable[..., ShopLog]:
    """Replay with one planner, which is in the roster for this test only."""

    def replay_with(shop: Shop, planner: Planner, log: ShopLog) -> ShopLog:
        entry = Entry(lambda rules: planner, log.all_sales_shown)
        name = f"{YARDSTICK if entry.yardstick else ''}only here"
        monkeypatch.setitem(roster._roster, name, entry)
        return replay(shop, name, log)

    return replay_with


def run_orders(shop: Shop, orders: np.ndarray) -> None:
    for order in orders.T:
        shop.step(order)


def hand_case() -> Shop:
    return Shop(demand(units([1, 4, 2, 5])), VN2, Stock(units([3]), units([0, 3])))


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
        shop = Shop(demand(units([wanted])), VN2, Stock(units([3]), units([0, 0])))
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
    shop = Shop(demand(units([0, 0, 0, 0])), FRESH, opening)
    seen = [shop.step(np.array([0])) for _ in range(4)]
    ledger = shop.ledger()
    assert ledger.expired.tolist() == [[0, 0, 5, 0]]
    assert ledger.left.tolist() == [[5, 5, 0, 0]]
    assert ledger.cost.tolist() == [[10, 10, 50, 0]]
    # Goods thrown away are not goods sold, so day 3 did not end with a sell-out.
    assert [bool(day.ended_empty[0]) for day in seen] == [False, False, False, True]


def test_a_period_without_a_record_only_receives_its_delivery() -> None:
    wanted = demand(units([4, 9, 2]), np.array([[False, True, False]]))
    shop = Shop(wanted, VN2, Stock(units([4]), units([0, 1])))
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
        shop = Shop(demand(wanted, flags), rules, opening)
        sold = np.stack([shop.step(order).sold for order in orders.T], axis=1)
        ledger = shop.ledger()
        put_in = opening.total + orders.sum(axis=1)
        taken_out = sold.sum(axis=1) + ledger.expired.sum(axis=1)
        assert np.array_equal(put_in, taken_out + shop.stock.total)
        assert np.array_equal(ledger.left[:, -1], shop.stock.shelf.sum(axis=1))
        assert np.array_equal(np.where(flags, 0, wanted), sold + ledger.lost)


@pytest.mark.parametrize("opens", [0, 1])
@pytest.mark.parametrize("rules", [VN2, FRESH, Rules(1, None, 2, 2, 0), Rules(2, 2, 2, 4, 10)])
def test_perfect_foresight_costs_what_the_cheapest_orders_cost(
    run: Callable[..., ShopLog], rules: Rules, opens: int
) -> None:
    """Every possible order is tried, up to the most that any period wants."""
    rng = np.random.default_rng(6)
    for _ in range(12):
        opening = Stock(
            rng.integers(0, 3, (1, rules.shelf_life or 1)), rng.integers(0, 3, (1, rules.lead))
        )
        wanted = rng.integers(0, 4, (1, 4 + rules.lead))
        flags = rng.random(wanted.shape) < 0.1
        choices = np.array([q for q in product(range(4), repeat=4) if not any(q[:opens])])
        many = Stock(
            np.repeat(opening.shelf, len(choices), axis=0),
            np.repeat(opening.transit, len(choices), axis=0),
        )
        every = Shop(
            demand(*(np.repeat(part, len(choices), axis=0) for part in (wanted, flags))),
            rules,
            many,
            np.full(len(choices), opens),
        )
        run_orders(every, np.pad(choices, ((0, 0), (0, rules.lead))))
        cheapest = every.ledger().cost.sum(axis=1).min()
        shop = Shop(demand(wanted, flags), rules, opening, np.array([opens]))
        run(shop, PerfectForesight(wanted, flags, rules), open_log(shop))
        assert shop.ledger().cost.sum() == cheapest


def test_the_replay_writes_what_the_shop_saw(run: Callable[..., ShopLog]) -> None:
    shop = hand_case()
    log = run(shop, FixedOrders(units([2, 1])), open_log(shop))
    assert log.now == 4
    assert log.open.tolist() == [[True] * 5]
    assert log.sold.tolist() == [[1, 4, 2, 2]]
    assert log.ended_empty.tolist() == [[False, False, False, True]]
    assert log.ordered.tolist() == [[2, 1, 0, 0]]
    assert log.shelf[0, :, 0].tolist() == [3, 2, 1, 1, 0]
    assert log.transit[0].tolist() == [[0, 3], [3, 2], [2, 1], [1, 0], [0, 0]]


def test_a_log_marked_so_shows_all_sales(run: Callable[..., ShopLog]) -> None:
    shop = hand_case()
    log = run(shop, FixedOrders(units([2, 1])), open_log(shop, all_sales_shown=True))
    assert log.sold.tolist() == [[1, 4, 2, 5]]
    # Its own shelf still emptied, and its tuner may know that.
    assert log.ended_empty.tolist() == [[False, False, False, True]]


@pytest.mark.parametrize(
    "other", [Stock(units([2]), units([0, 3])), Stock(units([3]), units([1, 3]))]
)
def test_the_replay_refuses_the_log_of_another_shop(other: Stock) -> None:
    log = open_log(Shop(demand(units([1])), VN2, other))
    with pytest.raises(ValueError, match="same stock"):
        replay(hand_case(), "test: moving average", log)


def test_the_replay_refuses_a_log_with_other_open_rows() -> None:
    nothing = Stock(units([0]), units([0, 0]))
    shop = Shop(demand(units([1, 1])), VN2, nothing, np.array([1]))
    log = open_log(Shop(demand(units([1, 1])), VN2, nothing))
    with pytest.raises(ValueError, match="open rows"):
        replay(shop, "test: moving average", log)


def test_the_replay_refuses_a_log_from_another_time() -> None:
    """Here the history already holds the three weeks that are about to be played."""
    nothing = Stock(units([0]), units([0, 0]))
    shop = Shop(demand(units([5, 6, 7])), VN2, nothing)
    past = recorded(units([1, 2, 5, 6, 7]))
    fits = ShopLog.opening(
        open_log(shop).rows, MONDAY - 5 * WEEK, WEEK, past, shop.stock, shop.open_now
    )
    for start, every in ((MONDAY - 2 * WEEK, WEEK), (MONDAY - 5 * DAY, DAY)):
        log = ShopLog.opening(fits.rows, start, every, past, shop.stock, shop.open_now)
        with pytest.raises(ValueError, match="goes on at"):
            replay(shop, "test: moving average", log)
    assert replay(shop, "test: moving average", fits).now == 8


def test_only_planners_of_the_roster_run() -> None:
    shop = hand_case()
    for stranger in ("unknown", FixedOrders(units([1])), FixedOrders, None):
        with pytest.raises(ValueError, match="roster"):
            replay(shop, stranger, open_log(shop))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ROSTER["unknown"] = Entry(lambda rules: FixedOrders(units([1])))  # type: ignore[index]
    assert shop.periods_left == 4


def test_the_label_of_the_roster_and_the_log_must_agree() -> None:
    for name, shown in (
        ("test: moving average", True),
        ("YARDSTICK test: moving average, all sales", False),
    ):
        shop = hand_case()
        with pytest.raises(ValueError, match="disagree"):
            replay(shop, name, open_log(shop, all_sales_shown=shown))


def test_a_planner_gets_a_copy_of_the_log(run: Callable[..., ShopLog]) -> None:
    class Scribbler:
        def order(self, log: ShopLog, t: int) -> np.ndarray:
            assert "note" not in log.rows[0].groups
            log.rows[0].groups["note"] = 1
            return np.array([0])

    shop = hand_case()
    log = open_log(shop)
    done = run(shop, Scribbler(), log)
    assert "note" not in log.rows[0].groups
    assert "note" not in done.rows[0].groups


def test_the_replay_keeps_the_kind_of_log(run: Callable[..., ShopLog]) -> None:
    shown = []

    class Reader:
        def order(self, log: ShopLog, t: int) -> np.ndarray:
            shown.append(log.all_sales_shown)
            return np.array([0])

    shop = hand_case()
    log = run(shop, Reader(), open_log(shop, all_sales_shown=True))
    assert shown == [True] * 4
    assert type(log) is AllSalesLog


@pytest.mark.parametrize(
    "order",
    [
        np.array([-1]),
        np.array([1.0]),
        np.array([1, 2]),
        np.array([[1]]),
        np.array([True]),
        np.array([10**9 + 1]),
        np.array([1], dtype="timedelta64[W]"),
        [1],
        1,
    ],
)
def test_a_bad_order_is_refused_and_changes_nothing(order: object) -> None:
    shop = hand_case()
    with pytest.raises(ValueError, match="order"):
        shop.step(order)  # type: ignore[arg-type]
    assert shop.stock.shelf.tolist() == [[3]]
    assert shop.ledger().cost.shape == (1, 0)


def test_a_step_that_fails_late_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(**parts: object) -> None:
        raise ValueError("no")

    shop = hand_case()
    monkeypatch.setattr("shelffog.shop.Observed", refuse)
    with pytest.raises(ValueError, match="no"):
        shop.step(np.array([1]))
    assert (shop.stock.shelf.tolist(), shop.periods_left) == ([[3]], 4)


def test_costs_stay_positive_at_the_limit() -> None:
    most = 10**9
    shop = Shop(demand(units([0, 0, most])), VN2, Stock(units([0]), units([most, 0])))
    run_orders(shop, units([0, 0, 0]))
    assert shop.ledger().cost.tolist() == [[2 * most, 2 * most, 0]]


def test_the_shop_closes_when_the_demand_ends() -> None:
    shop = hand_case()
    run_orders(shop, units([0, 0, 0, 0]))
    with pytest.raises(ValueError, match="no period left"):
        shop.step(np.array([0]))


def test_the_demand_stays_sealed() -> None:
    wanted = units([123, 4567])
    sealed = Demand(wanted, MONDAY, WEEK)
    assert "123" not in repr(sealed) and "4567" not in repr(sealed)
    public = {name for name in dir(sealed) if not name.startswith("_")}
    assert public == {"shape", "start", "every"}
    with pytest.raises(TypeError, match="sealed"):
        pickle.dumps(sealed)
    with pytest.raises(TypeError):
        vars(sealed)
    # A later change to the caller's array can't change what was wanted.
    wanted[0, 0] = 0
    shop = Shop(sealed, VN2, Stock(units([200]), units([0, 0])))
    assert shop.step(np.array([0])).sold.tolist() == [123]
    assert "4567" not in repr(shop)


def test_a_printed_ledger_shows_nothing() -> None:
    shop = Shop(demand(units([77])), VN2, Stock(units([33]), units([0, 0])))
    shop.step(np.array([0]))
    ledger = shop.ledger()
    assert ledger.lost.tolist() == [[44]]
    assert repr(ledger) == str(ledger) == "Ledger()"
    assert isinstance(ledger, Ledger)


# Rows that open later.


def two_openings() -> Shop:
    """The first row opens at once, the second on its third morning: 4 units, 1 on its way."""
    return Shop(
        demand(units([1, 1, 1, 1], [5, 6, 2, 9])),
        VN2,
        Stock(units([9], [4]), units([0, 0], [0, 1])),
        np.array([0, 2]),
    )


def test_a_row_is_history_until_it_opens(run: Callable[..., ShopLog]) -> None:
    shop = two_openings()
    log = open_log(shop)
    assert log.open_now.tolist() == [True, False]
    assert log.stock.shelf.tolist() == [[9], [0]]
    log = run(shop, FixedOrders(units([0, 0, 0, 0], [7, 7, 0, 0])), log)
    assert log.open.tolist() == [[True] * 5, [False, False, True, True, True]]
    # Two weeks of the real shop's sales, then the row's own: 2, and 3 of the 9 wanted.
    assert log.sold[1].tolist() == [5, 6, 2, 3]
    assert log.ended_empty[1].tolist() == [False, False, False, True]
    assert log.shelf[1, :, 0].tolist() == [0, 0, 4, 2, 0]
    assert log.transit[1].tolist() == [[0, 0], [0, 0], [0, 1], [1, 0], [0, 0]]
    ledger = shop.ledger()
    assert ledger.open.tolist() == [[True] * 4, [False, False, True, True]]
    assert ledger.left[1].tolist() == [0, 0, 2, 0]
    assert ledger.lost[1].tolist() == [0, 0, 0, 6]
    assert ledger.cost[1].tolist() == [0, 0, 4, 60]


def test_a_row_that_has_not_opened_cannot_be_ordered() -> None:
    shop = two_openings()
    with pytest.raises(ValueError, match=r"order: .* hasn't opened"):
        shop.step(np.array([0, 1]))
    assert shop.periods_left == 4
    shop.step(np.array([1, 0]))
    shop.step(np.array([0, 0]))
    # This is its opening morning.
    assert shop.open_now.tolist() == [True, True]
    assert (shop.stock.shelf.tolist()[1], shop.stock.transit.tolist()[1]) == ([4], [0, 1])
    shop.step(np.array([0, 1]))


def test_a_row_may_open_after_the_end() -> None:
    shop = Shop(demand(units([3])), VN2, Stock(units([5]), units([5, 5])), np.array([1]))
    assert shop.step(np.array([0])).sold.tolist() == [3]
    assert shop.ledger().cost.tolist() == [[0]]


def test_the_calendar_moves_with_the_shop() -> None:
    shop = hand_case()
    shop.step(np.array([0]))
    assert (shop.today, shop.every) == (MONDAY + timedelta(days=7), WEEK)


def test_the_shop_agrees_with_one_that_moves_unit_by_unit(run: Callable[..., ShopLog]) -> None:
    """The same rules written again, for one row, with a list that holds each unit's days left."""
    rng = np.random.default_rng(9)
    for rules in (VN2, FRESH, Rules(3, 2, 1, 4, 7)) * 25:
        life = rules.shelf_life or 1
        start = Stock(rng.integers(0, 5, (4, life)), rng.integers(0, 5, (4, rules.lead)))
        wanted, orders = rng.integers(0, 7, (2, 4, 14))
        hidden = rng.random((4, 14)) < 0.15
        opens = rng.integers(0, 9, 4)
        opens[0] = 0
        shop = Shop(demand(wanted, hidden), rules, start, opens)
        log = run(shop, FixedOrders(orders), open_log(shop))
        ledger = shop.ledger()
        for row in range(4):
            shelf: list[int] = []
            coming: list[int] = []
            for t in range(14):
                want = 0 if hidden[row, t] else int(wanted[row, t])
                if t < opens[row]:
                    expected = (want, False, False, 0, 0, 0, 0)
                else:
                    if t == opens[row]:
                        shelf = [k + 1 for k in range(life) for _ in range(start.shelf[row, k])]
                        coming = [int(n) for n in start.transit[row]]
                    coming.append(int(orders[row, t]))
                    shelf += [life] * coming.pop(0)
                    had = len(shelf)
                    sold, shelf = len(shelf[:want]), shelf[want:]
                    empty = not shelf
                    if rules.shelf_life:
                        kept = [days - 1 for days in shelf if days > 1]
                        expired, shelf = len(shelf) - len(kept), kept
                    else:
                        expired = 0
                    seen = not hidden[row, t]
                    lost = want - sold
                    cost = rules.hold * len(shelf) + rules.lost * lost + rules.expired * expired
                    expected = (
                        sold,
                        empty and seen,
                        not had and seen,
                        len(shelf),
                        lost,
                        expired,
                        cost if seen else 0,
                    )
                logged = (log.sold, log.ended_empty, log.nothing_to_sell)
                booked = (ledger.left, ledger.lost, ledger.expired, ledger.cost)
                assert tuple(part[row, t] for part in (*logged, *booked)) == expected
                assert log.open[row, t] == ledger.open[row, t] == (t >= opens[row])
