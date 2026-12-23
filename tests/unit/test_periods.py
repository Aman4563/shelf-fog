from datetime import date, timedelta

import numpy as np
import pytest

from eval.periods import LAST_OPEN, SPANS, ClosedError, Span, scored_cost, seal
from shelffog.rules import VN2, Stock
from shelffog.shop import Shop

WEEK, DAY = timedelta(weeks=1), timedelta(days=1)


def test_the_closed_dates() -> None:
    assert {"vn2": date(2023, 4, 10), "lt": date(2025, 1, 15)} == LAST_OPEN


@pytest.mark.parametrize(
    ("dataset", "day"),
    [("vn2", date(2023, 4, 17)), ("vn2", date(2024, 4, 8)), ("lt", date(2025, 1, 16))],
)
def test_no_span_reaches_a_closed_date(dataset: str, day: date) -> None:
    start = date(2022, 4, 18) if dataset == "vn2" else date(2024, 10, 1)
    for dates in ((start, start, day), (start, day, day), (day, day, day)):
        with pytest.raises(ClosedError):
            Span("test", dataset, *dates)


def test_the_last_open_date_is_allowed() -> None:
    assert Span("x", "vn2", date(2023, 4, 3), date(2023, 4, 3), date(2023, 4, 10)).periods == 2
    assert Span("x", "lt", date(2025, 1, 14), date(2025, 1, 15), date(2025, 1, 15)).periods == 2


@pytest.mark.parametrize(
    "dates",
    [
        (date(2022, 4, 19), date(2022, 4, 26), date(2022, 5, 3)),
        (date(2022, 4, 18), date(2022, 4, 20), date(2022, 5, 2)),
        (date(2022, 4, 18), date(2022, 5, 9), date(2022, 5, 2)),
    ],
)
def test_dates_that_make_no_sense(dates: tuple[date, date, date]) -> None:
    with pytest.raises(ValueError, match=r"Monday|period|order"):
        Span("x", "vn2", *dates)


def test_the_weekly_spans() -> None:
    tune, validate = SPANS["tune"]["vn2"], SPANS["validate"]["vn2"]
    assert (tune.play_from, tune.score_from, tune.end, tune.periods) == (
        date(2021, 4, 12),
        date(2021, 10, 18),
        date(2022, 4, 11),
        53,
    )
    assert (validate.score_from, validate.end) == (date(2022, 4, 18), date(2023, 4, 10))
    assert validate.scored == slice(53, 105)
    assert tune.end + WEEK == validate.score_from


def test_the_daily_spans() -> None:
    tune, validate = SPANS["tune"]["lt"], SPANS["validate"]["lt"]
    assert (validate.score_from, validate.end) == (date(2024, 10, 1), date(2025, 1, 15))
    assert validate.scored.stop - validate.scored.start == 107
    assert tune.end + DAY == validate.score_from


def test_a_demand_ends_with_its_span() -> None:
    start = date(2023, 3, 27)
    wanted = np.arange(12).reshape(2, 6)  # up to 1 May 2023, which is closed
    span = Span("x", "vn2", date(2023, 4, 3), date(2023, 4, 10), date(2023, 4, 10))
    demand = seal(span, wanted, np.zeros((2, 6), np.bool_), start, WEEK)
    assert (demand.start, demand.shape) == (date(2023, 4, 3), (2, 2))
    assert demand._wanted.tolist() == [[1, 2], [7, 8]]


def test_weekly_sales_cannot_pass_as_daily_ones() -> None:
    span = Span("x", "lt", date(2023, 4, 17), date(2023, 4, 17), date(2023, 4, 18))
    with pytest.raises(ValueError, match="every"):
        seal(span, np.ones((1, 9), np.int64), np.zeros((1, 9), np.bool_), date(2023, 4, 17), WEEK)


def test_sales_that_are_too_short() -> None:
    span = SPANS["tune"]["vn2"]
    wanted, hidden = np.ones((1, 52), np.int64), np.zeros((1, 52), np.bool_)
    with pytest.raises(ValueError, match="cover"):
        seal(span, wanted, hidden, span.play_from, WEEK)
    with pytest.raises(ValueError, match="cover"):
        seal(span, wanted, hidden, span.play_from + WEEK, WEEK)


def test_only_the_scored_periods_cost_something() -> None:
    span = Span("x", "vn2", date(2022, 1, 3), date(2022, 1, 17), date(2022, 1, 24))
    wanted = np.array([[1, 1, 2, 3]])
    demand = seal(span, wanted, np.zeros((1, 4), np.bool_), span.play_from, WEEK)
    shop = Shop(demand, VN2, Stock(np.array([[0]]), np.array([[0, 0]])))
    for _ in range(3):
        shop.step(np.array([0]))
    with pytest.raises(ValueError, match="ledger"):
        scored_cost(span, demand.start, shop.ledger())
    shop.step(np.array([0]))
    assert scored_cost(span, demand.start, shop.ledger()).tolist() == [50]
