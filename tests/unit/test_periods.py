from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from eval.periods import (
    LAST,
    LAST_OPEN,
    TUNE,
    VALIDATE,
    ClosedError,
    Key,
    Span,
    last_day,
    scored_cost,
    seal,
)
from shelffog.rules import VN2, Stock
from shelffog.shop import Shop

WEEK, DAY = timedelta(weeks=1), timedelta(days=1)


def test_the_closed_dates() -> None:
    assert date(2023, 4, 10) == LAST_OPEN
    assert date(2024, 4, 8) == LAST


@pytest.mark.parametrize("day", [date(2023, 4, 17), date(2024, 4, 8), date(2024, 6, 3)])
def test_no_span_reaches_a_closed_date(day: date) -> None:
    start = date(2022, 4, 18)
    for dates in ((start, start, day), (start, day, day), (day, day, day)):
        with pytest.raises(ClosedError):
            Span("test", *dates)


THE_YEAR = (date(2021, 4, 12), date(2023, 4, 17), date(2024, 4, 8))


def test_only_the_key_opens_the_year_of_the_final_test() -> None:
    span = Span("final", *THE_YEAR, Key())
    assert (span.periods, span.scored) == (157, slice(105, 157))
    for other in (None, True, "key", object(), Key):
        with pytest.raises(ClosedError, match="2023-04-17"):
            Span("final", *THE_YEAR, other)  # type: ignore[arg-type]
    with pytest.raises(ClosedError):
        replace(VALIDATE, end=date(2023, 4, 17))


def test_the_key_opens_nothing_after_that_year() -> None:
    """The eight weeks of the official game stay out of reach."""
    with pytest.raises(ClosedError, match="2024-04-15"):
        Span("final", *THE_YEAR[:2], date(2024, 4, 15), Key())
    assert last_day(Key()) == LAST and last_day(None) == last_day("key") == LAST_OPEN


def test_a_span_is_not_printed_with_its_key() -> None:
    """What a result is known by contains the span in words."""
    assert repr(VALIDATE) == (
        "Span(name='validate', play_from=datetime.date(2021, 4, 12), "
        "score_from=datetime.date(2022, 4, 18), end=datetime.date(2023, 4, 10))"
    )
    assert "ey" not in repr(Span("final", *THE_YEAR, Key()))


class Unchecked(Span):
    """It doesn't look at its dates."""

    def __post_init__(self) -> None:
        pass


def without_a_check() -> Span:
    span = object.__new__(Span)
    for name, value in zip(("play_from", "score_from", "end"), THE_YEAR, strict=True):
        object.__setattr__(span, name, value)
    object.__setattr__(span, "name", "final")
    return span


@pytest.mark.parametrize("span", [Unchecked("final", *THE_YEAR), without_a_check()])
def test_no_demand_is_made_for_a_span_without_the_key(span: Span) -> None:
    """However it was made, and even if somebody holds the sales."""
    wanted, hidden = np.ones((1, 157), np.int64), np.zeros((1, 157), np.bool_)
    with pytest.raises(ClosedError, match="2024-04-08"):
        seal(span, wanted, hidden, span.play_from, WEEK)
    assert seal(Span("final", *THE_YEAR, Key()), wanted, hidden, span.play_from, WEEK).shape == (
        1,
        157,
    )


def test_the_last_open_date_is_allowed() -> None:
    assert Span("x", date(2023, 4, 3), date(2023, 4, 3), date(2023, 4, 10)).periods == 2


@pytest.mark.parametrize(
    "dates",
    [
        (date(2022, 4, 19), date(2022, 4, 26), date(2022, 5, 3)),
        (date(2022, 4, 18), date(2022, 4, 20), date(2022, 5, 2)),
        (date(2022, 4, 18), date(2022, 5, 9), date(2022, 5, 2)),
    ],
)
def test_dates_that_make_no_sense(dates: tuple[date, date, date]) -> None:
    with pytest.raises(ValueError, match=r"Monday|order"):
        Span("x", *dates)


def test_the_weekly_spans() -> None:
    tune, validate = TUNE, VALIDATE
    assert (tune.play_from, tune.score_from, tune.end, tune.periods) == (
        date(2021, 4, 12),
        date(2021, 10, 18),
        date(2022, 4, 11),
        53,
    )
    assert (validate.score_from, validate.end) == (date(2022, 4, 18), date(2023, 4, 10))
    assert validate.scored == slice(53, 105)
    assert tune.end + WEEK == validate.score_from


def test_a_demand_ends_with_its_span() -> None:
    start = date(2023, 3, 27)
    wanted = np.arange(12).reshape(2, 6)  # up to 1 May 2023, which is closed
    span = Span("x", date(2023, 4, 3), date(2023, 4, 10), date(2023, 4, 10))
    demand = seal(span, wanted, np.zeros((2, 6), np.bool_), start, WEEK)
    assert (demand.start, demand.shape) == (date(2023, 4, 3), (2, 2))
    assert demand._wanted.tolist() == [[1, 2], [7, 8]]


def test_daily_sales_cannot_be_played() -> None:
    span = Span("x", date(2022, 4, 18), date(2022, 4, 18), date(2022, 4, 25))
    with pytest.raises(ValueError, match="weekly"):
        seal(span, np.ones((1, 9), np.int64), np.zeros((1, 9), np.bool_), span.play_from, DAY)


def test_sales_that_are_too_short() -> None:
    span = TUNE
    wanted, hidden = np.ones((1, 52), np.int64), np.zeros((1, 52), np.bool_)
    with pytest.raises(ValueError, match="cover"):
        seal(span, wanted, hidden, span.play_from, WEEK)
    with pytest.raises(ValueError, match="cover"):
        seal(span, wanted, hidden, span.play_from + WEEK, WEEK)


def test_only_the_scored_periods_cost_something() -> None:
    span = Span("x", date(2022, 1, 3), date(2022, 1, 17), date(2022, 1, 24))
    wanted = np.array([[1, 1, 2, 3]])
    demand = seal(span, wanted, np.zeros((1, 4), np.bool_), span.play_from, WEEK)
    shop = Shop(demand, VN2, Stock(np.array([[0]]), np.array([[0, 0]])))
    for _ in range(3):
        shop.step(np.array([0]))
    with pytest.raises(ValueError, match="ledger"):
        scored_cost(span, demand.start, shop.ledger())
    shop.step(np.array([0]))
    assert scored_cost(span, demand.start, shop.ledger()).tolist() == [50]
