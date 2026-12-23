from dataclasses import FrozenInstanceError, fields
from datetime import date

import numpy as np
import pytest
from support.build import open_log, units

from shelffog.log import Observed, ShopLog
from shelffog.rules import Stock


def week(sold: int, empty: bool = False, hidden: bool = False) -> Observed:
    return Observed(np.array([sold]), np.array([empty]), np.array([hidden]))


def two_weeks() -> ShopLog:
    history = Observed(units([7, 0]), np.zeros((1, 2), np.bool_), np.array([[False, True]]))
    log = open_log(Stock(units([3]), units([0, 3])), history)
    log = log.append(np.array([2]), week(1), Stock(units([2]), units([3, 2])))
    return log.append(np.array([1]), week(5, empty=True), Stock(units([0]), units([2, 1])))


def test_the_log_holds_these_fields_and_no_others() -> None:
    assert {field.name for field in fields(ShopLog)} == {
        "rows",
        "start",
        "every",
        "opened",
        "all_sales_shown",
        "sold",
        "ended_empty",
        "not_observed",
        "ordered",
        "shelf",
        "transit",
    }
    assert {field.name for field in fields(Observed)} == {"sold", "ended_empty", "not_observed"}


def test_history_and_own_periods_share_one_calendar() -> None:
    log = two_weeks()
    assert (log.opened, log.now) == (2, 4)
    assert log.date_of(0) == date(2024, 1, 1)
    assert log.date_of(log.now) == date(2024, 1, 29)
    assert log.sold.tolist() == [[7, 0, 1, 5]]
    assert log.not_observed.tolist() == [[False, True, False, False]]
    assert log.ordered.tolist() == [[2, 1]]
    assert log.position.tolist() == [3]


def test_until_shows_what_was_known_before_a_period() -> None:
    log = two_weeks()
    before = log.until(3)
    assert before.now == 3
    assert before.sold.tolist() == [[7, 0, 1]]
    assert before.ended_empty.tolist() == [[False, False, False]]
    assert before.ordered.tolist() == [[2]]
    assert before.stock.shelf.tolist() == [[2]]
    assert before.stock.transit.tolist() == [[3, 2]]
    assert log.until(2).ordered.shape == (1, 0)
    assert log.until(2).stock.shelf.tolist() == [[3]]
    assert log.now == 4


@pytest.mark.parametrize("t", [1, 5, -1])
def test_until_refuses_a_time_the_log_does_not_cover(t: int) -> None:
    with pytest.raises(ValueError, match="between"):
        two_weeks().until(t)


def test_nothing_later_can_be_reached_from_a_cut_log() -> None:
    before = two_weeks().until(3)
    for name in ("sold", "ended_empty", "not_observed", "ordered", "shelf", "transit"):
        part = getattr(before, name)
        assert isinstance(part.base, bytes)
        assert len(part.base) == part.nbytes


def test_a_planner_cannot_leave_a_note_in_the_rows() -> None:
    log = two_weeks()
    log.until(4).rows[0].groups["note"] = 1
    assert "note" not in log.rows[0].groups
    assert "note" not in log.until(4).rows[0].groups


def test_the_past_cannot_be_rewritten() -> None:
    log = two_weeks()
    with pytest.raises(ValueError, match="read-only"):
        log.sold[0, 0] = 9
    with pytest.raises(ValueError, match="WRITEABLE"):
        log.sold.flags.writeable = True
    with pytest.raises(FrozenInstanceError):
        log.sold = units([9, 9, 9, 9])  # type: ignore[misc]
    longer = log.append(np.array([0]), week(0), Stock(units([2]), units([1, 0])))
    assert (log.now, longer.now) == (4, 5)
    assert np.array_equal(longer.sold[:, :4], log.sold)


def test_a_record_of_the_wrong_shape_is_refused() -> None:
    log = two_weeks()
    stock = Stock(units([2]), units([1, 0]))
    with pytest.raises(ValueError, match="order"):
        log.append(np.array([1, 2]), week(0), stock)
    with pytest.raises(ValueError, match="sold"):
        log.append(np.array([1]), Observed(np.array([1, 2]), *[np.zeros(2, np.bool_)] * 2), stock)
    with pytest.raises(ValueError, match="stock"):
        log.append(np.array([1]), week(0), Stock(units([2]), units([1])))


def test_a_period_without_a_record_says_nothing_else() -> None:
    with pytest.raises(ValueError, match="not observed"):
        week(1, hidden=True)
    with pytest.raises(ValueError, match="not observed"):
        week(0, empty=True, hidden=True)
