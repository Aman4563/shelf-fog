import numpy as np
import pytest
from support.build import MONDAY, WEEK, flags, rows, units

from shelffog.log import AllSalesLog, Observed, ShopLog
from shelffog.repair import mean_before, repair
from shelffog.rules import Stock


def log_of(
    sold: np.ndarray,
    empty: np.ndarray,
    hidden: np.ndarray | None = None,
    nothing: np.ndarray | None = None,
    kind: type[ShopLog] = ShopLog,
) -> ShopLog:
    none = np.zeros(sold.shape, np.bool_)
    seen = Observed(
        sold, empty, none if hidden is None else hidden, none if nothing is None else nothing
    )
    size = len(sold)
    stock = Stock(np.zeros((size, 1), np.int64), np.zeros((size, 2), np.int64))
    return kind.opening(rows(size), MONDAY, WEEK, seen, stock, np.ones(size, np.bool_))


SOLD_4_AND_EMPTY = log_of(units([5, 4]), flags([0, 1]))


@pytest.mark.parametrize(
    ("how", "forecast", "value", "weight"),
    [
        ("none", 6.5, 4, 1),
        ("drop", 6.5, 4, 0),
        ("floor", 6.5, 6.5, 1),
        ("floor", 3.0, 4, 1),
        ("censored", 6.5, 4, 1),
    ],
)
def test_sold_4_and_empty(how: str, forecast: float, value: float, weight: float) -> None:
    history = repair(SOLD_4_AND_EMPTY, how, np.array([forecast]))
    if weight:
        assert history.value[0, 1] == value
    assert history.weight.tolist() == [[1, weight]]
    assert history.value[0, 0] == 5
    assert history.at_least.tolist() == [[False, True]]


def test_each_period_gets_the_forecast_then_in_force() -> None:
    log = log_of(units([1, 1, 1]), flags([1, 0, 1]))
    assert repair(log, "floor", np.array([[2.5, 9, 7.5]])).value.tolist() == [[2.5, 1, 7.5]]


@pytest.mark.parametrize("missing", [np.nan, -1.0])
def test_a_missing_or_negative_forecast_falls_back_to_the_moving_average(missing: float) -> None:
    log = log_of(units([90, 4, 8, 1, 1, 50]), flags([0, 0, 0, 1, 1, 0]))
    history = repair(log, "floor", np.full((1, 6), missing), window=2)
    # The two periods before that did not end empty, and never a later one.
    assert history.value.tolist() == [[90, 4, 8, 6, 6, 50]]


def test_a_forecast_of_exactly_0_is_a_forecast() -> None:
    # The mean that stands in for a missing one would give 4. The browser's engine has this case too.
    log = log_of(units([4, 2]), flags([0, 1]))
    assert repair(log, "floor", np.zeros(1)).value.tolist() == [[4, 2]]


def test_without_any_earlier_period_the_sales_stay() -> None:
    log = log_of(units([3, 9]), flags([1, 0]))
    assert repair(log, "floor", np.array([np.nan])).value.tolist() == [[3, 9]]


def test_a_bare_shelf_wanted_at_least_nothing() -> None:
    log = log_of(units([2, 0]), flags([0, 1]), nothing=flags([0, 1]))
    assert repair(log, "none", np.array([2.0])).weight.tolist() == [[1, 1]]
    assert repair(log, "drop", np.array([2.0])).weight.tolist() == [[1, 0]]
    assert repair(log, "floor", np.array([2.0])).value.tolist() == [[2, 2]]
    bare = repair(log, "censored", np.array([2.0]))
    assert (bare.value.tolist(), bare.at_least.tolist()) == ([[2, 0]], [[False, True]])


@pytest.mark.parametrize("how", ["none", "drop", "floor", "censored"])
def test_nothing_counts_before_the_first_sale_or_without_a_record(how: str) -> None:
    log = log_of(units([0, 0, 3, 0, 0]), flags([0, 0, 0, 0, 0]), hidden=flags([0, 1, 0, 1, 0]))
    assert repair(log, how, np.array([5.0])).weight.tolist() == [[0, 0, 1, 0, 1]]


def test_a_log_that_shows_all_sales_is_never_repaired() -> None:
    log = log_of(units([5, 4]), flags([0, 1]), kind=AllSalesLog)
    history = repair(log, "none", np.array([9.0]))
    assert history.value.tolist() == [[5, 4]]
    assert not history.at_least.any()
    for how in ("drop", "floor", "censored"):
        with pytest.raises(ValueError, match="nothing to repair"):
            repair(log, how, np.array([9.0]))


def test_an_unknown_repair() -> None:
    with pytest.raises(ValueError, match="no repair"):
        repair(SOLD_4_AND_EMPTY, "guess", np.array([1.0]))


def test_the_log_is_not_changed() -> None:
    log = log_of(units([5, 4]), flags([0, 1]))
    repair(log, "floor", np.array([8.0]))
    assert log.sold.tolist() == [[5, 4]]


def test_the_mean_before_each_period_against_a_plain_loop() -> None:
    rng = np.random.default_rng(4)
    value, usable = rng.random((6, 30)) * 9, rng.random((6, 30)) < 0.6
    found = mean_before(value, usable, 5)
    for row in range(6):
        for t in range(31):
            last = [value[row, i] for i in range(t) if usable[row, i]][-5:]
            assert (
                found[row, t] == pytest.approx(np.mean(last)) if last else np.isnan(found[row, t])
            )
