"""When a row joins, by hand. The no-peeking tests check that its future plays no part."""

import numpy as np
import pytest
from support.build import DAY, FRESH, WEEK

from eval.opening import one_by_one, ready_on, ready_together, together, wait_for
from shelffog.rules import VN2


def none(sales: np.ndarray) -> np.ndarray:
    return np.zeros(sales.shape, np.bool_)


def test_the_wait() -> None:
    assert (wait_for(WEEK), wait_for(DAY)) == (13, 28)


def test_a_row_joins_after_13_live_weeks() -> None:
    sales = np.zeros((3, 20), np.int64)
    sales[0] = 2
    sales[1, 4] = 1  # one sale is enough to be live
    sales[2, 8:] = 1  # 12 live weeks only
    assert ready_on(sales, none(sales), 13).tolist() == [13, 17, 21]
    opening = one_by_one(sales, none(sales), 0, 13, VN2)
    assert opening.opens.tolist() == [13, 17, 21]
    assert opening.stock.shelf.tolist() == [[3], [0], [0]]
    assert opening.stock.transit.tolist() == [[2, 2], [0, 0], [0, 0]]


def test_weeks_without_a_record_do_not_count() -> None:
    sales = np.full((1, 20), 4)
    hidden = none(sales)
    hidden[0, [3, 5]] = True
    sales[hidden] = 0
    assert ready_on(sales, hidden, 13).tolist() == [15]
    # The mean is that of the 13 weeks with a record: 4, not less.
    assert one_by_one(sales, hidden, 0, 13, VN2).stock.shelf.tolist() == [[6]]


def test_the_stock_comes_from_the_latest_periods_before_the_morning() -> None:
    sales = np.array([[9, 9, 2, 4, 100, 100]])
    opening = one_by_one(sales, none(sales), 4, 2, VN2)
    assert opening.opens.tolist() == [0]
    assert opening.stock.shelf.tolist() == [[4]]  # 1.5 times 3, half to even
    assert opening.stock.transit.tolist() == [[3, 3]]


def test_a_replay_that_starts_later_opens_ready_rows_at_once() -> None:
    sales = np.ones((2, 10), np.int64)
    sales[1, :5] = 0
    assert one_by_one(sales, none(sales), 4, 3, VN2).opens.tolist() == [0, 4]


def test_all_together() -> None:
    sales = np.full((2, 8), 10)
    opening = together(sales, none(sales), 3, 3, FRESH)
    assert opening.opens.tolist() == [0, 0]
    assert opening.stock.shelf.tolist() == [[0, 0, 15], [0, 0, 15]]
    assert opening.stock.transit.tolist() == [[10], [10]]


def test_a_row_that_is_not_ready_is_refused_when_all_join_together() -> None:
    sales = np.full((2, 8), 10)
    sales[1, 0] = 0
    assert ready_together(sales, none(sales), 3, 3).tolist() == [True, False]
    with pytest.raises(ValueError, match="live periods"):
        together(sales, none(sales), 3, 3, FRESH)
