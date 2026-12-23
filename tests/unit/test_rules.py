import numpy as np
import pytest
from support.build import FRESH, units

from shelffog.rules import VN2, Rules, Stock, play, whole_units


def test_the_vn2_rules() -> None:
    assert (VN2.lead, VN2.shelf_life, VN2.hold, VN2.lost, VN2.expired) == (2, None, 2, 10, 0)


@pytest.mark.parametrize(
    "bad",
    [
        {"lead": 0},
        {"shelf_life": 0},
        {"hold": -1},
        {"lost": 0.5},
        {"expired": 1.0},
        {"lead": True},
    ],
)
def test_rules_that_make_no_sense_are_refused(bad: dict[str, int]) -> None:
    good = {"lead": 2, "shelf_life": None, "hold": 2, "lost": 10, "expired": 0}
    with pytest.raises(ValueError, match=next(iter(bad))):
        Rules(**{**good, **bad})


def test_rounding_is_half_to_even_and_never_below_zero() -> None:
    values = np.array([0.5, 1.5, 2.5, 3.5, 2.4, 2.6, -0.5, -7.2])
    assert whole_units(values).tolist() == [0, 2, 2, 4, 2, 3, 0, 0]


@pytest.mark.parametrize("value", [np.nan, np.inf])
def test_an_order_that_is_no_number_is_refused(value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        whole_units(np.array([1.0, value]))


@pytest.mark.parametrize(
    "shelf", [np.array([[-1]]), np.array([[1.0]]), np.array([1]), np.array([[True]])]
)
def test_stock_holds_whole_units_only(shelf: np.ndarray) -> None:
    with pytest.raises(ValueError, match="shelf"):
        Stock(shelf, units([0, 0]))


def test_stock_must_fit_the_rules() -> None:
    with pytest.raises(ValueError, match="transit"):
        play(VN2, Stock(units([1]), units([0])), np.array([0]), np.array([0]))
    with pytest.raises(ValueError, match="shelf"):
        play(FRESH, Stock(units([1]), units([0])), np.array([0]), np.array([0]))


def test_stock_cannot_be_edited_even_through_its_flags() -> None:
    mine = units([5])
    stock = Stock(mine, units([0, 0]))
    mine[0, 0] = 9
    assert stock.shelf.tolist() == [[5]]
    with pytest.raises(ValueError, match="read-only"):
        stock.shelf[0, 0] = 9
    with pytest.raises(ValueError, match="WRITEABLE"):
        stock.shelf.flags.writeable = True


def test_the_oldest_units_are_sold_first() -> None:
    # Units that may be sold for 1, 2 and 3 more days, and 4 that arrive fresh.
    stock = Stock(units([2, 3, 0]), units([4]))
    day = play(FRESH, stock, np.array([4]), np.array([6]))
    assert day.sold.tolist() == [4]
    assert day.expired.tolist() == [0]
    # The 2 oldest and 2 of the next. What is left has one day less.
    assert day.stock.shelf.tolist() == [[1, 4, 0]]
    assert day.stock.transit.tolist() == [[6]]


def test_a_shelf_cleared_of_expired_goods_did_not_sell_out() -> None:
    day = play(FRESH, Stock(units([2, 0, 0]), units([0])), np.array([1]), np.array([0]))
    assert (day.sold.tolist(), day.expired.tolist()) == ([1], [1])
    assert day.stock.shelf.sum() == 0
    assert day.sold_out.tolist() == [False]
