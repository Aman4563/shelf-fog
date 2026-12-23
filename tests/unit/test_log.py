from dataclasses import FrozenInstanceError, fields, replace

import numpy as np
import pytest
from support.build import MONDAY, WEEK, flags, recorded, rows, units

from shelffog.log import AllSalesLog, Observed, ShopLog
from shelffog.rules import Stock

OPEN = np.array([True])


def week(sold: int, empty: bool = False, hidden: bool = False, nothing: bool = False) -> Observed:
    return Observed(*(np.array([part]) for part in (sold, empty, hidden, nothing)))


def two_weeks(kind: type[ShopLog] = ShopLog) -> ShopLog:
    history = recorded(units([7, 0]), flags([0, 1]))
    stock = Stock(units([3]), units([0, 3]))
    log = kind.opening(rows(1), MONDAY, WEEK, history, stock, OPEN)
    log = log.append(np.array([2]), week(1), Stock(units([2]), units([3, 2])), OPEN)
    later = Stock(units([0]), units([2, 1]))
    return log.append(np.array([1]), week(5, empty=True), later, OPEN)


def test_the_log_holds_these_fields_and_no_others() -> None:
    seen = {"sold", "ended_empty", "not_observed", "nothing_to_sell"}
    assert {field.name for field in fields(Observed)} == seen
    assert {field.name for field in fields(ShopLog)} == seen | {
        "rows",
        "start",
        "every",
        "open",
        "ordered",
        "shelf",
        "transit",
    }


def test_history_and_own_periods_share_one_calendar() -> None:
    log = two_weeks()
    assert log.now == 4
    assert log.date_of(0) == MONDAY
    assert log.date_of(log.now) == MONDAY + 4 * WEEK
    assert log.open.tolist() == [[False, False, True, True, True]]
    assert log.open_now.tolist() == [True]
    assert log.sold.tolist() == [[7, 0, 1, 5]]
    assert log.not_observed.tolist() == [[False, True, False, False]]
    assert log.ordered.tolist() == [[0, 0, 2, 1]]
    assert log.shelf[0, :, 0].tolist() == [0, 0, 3, 2, 0]
    assert log.position.tolist() == [3]


def test_until_shows_what_was_known_before_a_period() -> None:
    log = two_weeks()
    before = log.until(3)
    assert before.now == 3
    assert before.open.tolist() == [[False, False, True, True]]
    assert before.sold.tolist() == [[7, 0, 1]]
    assert before.ended_empty.tolist() == [[False, False, False]]
    assert before.nothing_to_sell.shape == (1, 3)
    assert before.ordered.tolist() == [[0, 0, 2]]
    assert before.stock.shelf.tolist() == [[2]]
    assert before.stock.transit.tolist() == [[3, 2]]
    assert log.until(2).stock.shelf.tolist() == [[3]]
    assert log.until(1).open_now.tolist() == [False]
    assert log.now == 4


@pytest.mark.parametrize("t", [5, -1])
def test_until_refuses_a_time_the_log_does_not_cover(t: int) -> None:
    with pytest.raises(ValueError, match="between"):
        two_weeks().until(t)


def test_nothing_later_can_be_reached_from_a_cut_log() -> None:
    before = two_weeks().until(3)
    for name in ("open", "sold", "ended_empty", "not_observed", "nothing_to_sell", "ordered"):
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
    longer = log.append(np.array([0]), week(0), Stock(units([2]), units([1, 0])), OPEN)
    assert (log.now, longer.now) == (4, 5)
    assert np.array_equal(longer.sold[:, :4], log.sold)


def test_a_record_of_the_wrong_shape_is_refused() -> None:
    log = two_weeks()
    stock = Stock(units([2]), units([1, 0]))
    with pytest.raises(ValueError, match="order"):
        log.append(np.array([1, 2]), week(0), stock, OPEN)
    with pytest.raises(ValueError, match="sold"):
        log.append(
            np.array([1]), Observed(np.array([1, 2]), *[np.zeros(2, np.bool_)] * 3), stock, OPEN
        )
    with pytest.raises(ValueError, match="stock"):
        log.append(np.array([1]), week(0), Stock(units([2]), units([1])), OPEN)
    with pytest.raises(ValueError, match="open"):
        log.append(np.array([1]), week(0), stock, np.array([True, True]))


def test_a_period_without_a_record_says_nothing_else() -> None:
    with pytest.raises(ValueError, match="not observed"):
        week(1, hidden=True)
    with pytest.raises(ValueError, match="not observed"):
        week(0, empty=True, hidden=True)


def test_a_bare_shelf_must_also_be_marked_empty() -> None:
    assert week(0, empty=True, nothing=True).nothing_to_sell.tolist() == [True]
    with pytest.raises(ValueError, match="nothing to sell"):
        week(0, nothing=True)


def test_an_opening_that_does_not_fit_the_rows_is_refused() -> None:
    history, stock = recorded(units([7, 0])), Stock(units([3]), units([0, 3]))
    two, more = recorded(units([7], [0])), Stock(units([3], [1]), units([0, 3], [0, 3]))
    with pytest.raises(ValueError, match="history sold"):
        ShopLog.opening(rows(1), MONDAY, WEEK, two, stock, OPEN)
    with pytest.raises(ValueError, match="stock shelf"):
        ShopLog.opening(rows(1), MONDAY, WEEK, history, more, OPEN)
    with pytest.raises(ValueError, match="open"):
        ShopLog.opening(rows(1), MONDAY, WEEK, history, stock, np.array([True, False]))


def test_the_mark_of_a_yardstick_cannot_be_lost() -> None:
    log = two_weeks(AllSalesLog)
    assert log.all_sales_shown
    assert log.until(3).all_sales_shown
    assert replace(log, sold=log.sold).all_sales_shown
    with pytest.raises(TypeError):
        replace(log, all_sales_shown=False)
    with pytest.raises((AttributeError, TypeError)):
        log.all_sales_shown = False  # type: ignore[misc]
    assert not two_weeks().all_sales_shown


def test_a_share_of_empty_shelves_leaves_out_what_says_nothing() -> None:
    """History, a missing record and a bare shelf are not judged. Bare shelves are counted apart."""
    log = two_weeks()  # after 2 weeks of history: one week with stock left, one sold out
    none = Stock(units([0]), units([0, 0]))
    log = log.append(np.array([0]), week(0, empty=True, nothing=True), none, OPEN)
    log = log.append(np.array([0]), week(0, hidden=True), none, OPEN)
    counts = log.shelf_counts(13)
    assert counts.emptied.tolist() == [1]
    assert counts.judged.tolist() == [2]
    assert counts.nothing_to_sell.tolist() == [1]
    recent = log.shelf_counts(3)
    assert (recent.emptied.tolist(), recent.judged.tolist()) == ([1], [1])
    with pytest.raises(ValueError, match="1 or more"):
        log.shelf_counts(0)
