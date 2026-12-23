"""Reading the fresh-food sales, checked on small made-up files. No network, no real data."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import pytest
from fresh_files import Line, install, line, run_of_days

from shelffog.data import (
    Basis,
    Daily,
    DataError,
    Row,
    choose_rows,
    estimate_demand,
    load_lt,
    qualifying,
    read_hours,
)

LAST = date(2025, 1, 15)
ALL_DAY = range(24)


def same(a: Daily, b: Daily) -> bool:
    arrays = ("sold", "empty_hours", "known", "estimated_demand", "basis")
    return (a.rows, a.days) == (b.rows, b.days) and all(
        np.array_equal(getattr(a, name), getattr(b, name)) for name in arrays
    )


def load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *blocks: Sequence[Line]) -> Daily:
    return load_lt(install(tmp_path, monkeypatch, "fresh-lt", blocks))


# --- The held-back period -------------------------------------------------------------------------


def poisoned(day: date, **kwargs: Any) -> Line:
    """A later line that would be refused, or would show, if anything looked at it."""
    return line(day, **kwargs) | {
        "sale_amount": float("nan"),
        "hours_sale": [987.654321],
        "hours_stock_status": [7],
        "stock_hour6_22_cnt": 99,
        "city_id": 555,
    }


def test_later_lines_change_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    early = [*run_of_days(LAST - timedelta(days=9), 10), line(LAST, store=2)]
    clean = load(tmp_path, monkeypatch, early)
    later = LAST + timedelta(days=1)
    planted = load(
        tmp_path,
        monkeypatch,
        # In the same block as wanted days, in a block of their own, and in a row of their own.
        [poisoned(later), *early[:5], poisoned(later, store=2), poisoned(date(2025, 7, 13))],
        [poisoned(later + timedelta(days=i), store=3) for i in range(5)],
        [*early[5:], poisoned(later, store=4)],
    )
    assert same(clean, planted)
    assert planted.days[-1] == LAST
    assert planted.known[0, -1]
    assert {row.store for row in planted.rows} == {1, 2}


def test_only_the_dates_of_a_later_block_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []
    read = pq.ParquetFile.read_row_group

    def spy(self: Any, block: int, columns: list[str]) -> Any:
        asked.append((block, tuple(columns)))
        return read(self, block, columns=columns)

    monkeypatch.setattr(pq.ParquetFile, "read_row_group", spy)
    load(tmp_path, monkeypatch, [poisoned(date(2025, 1, 16))], [line(LAST)])
    assert {columns for block, columns in asked if block == 0} == {("dt",)}
    assert any("sale_amount" in columns for block, columns in asked if block == 1)


@pytest.mark.parametrize("until", [date(2025, 1, 16), date(2025, 7, 13), date.max])
def test_a_later_day_cannot_be_asked_for(tmp_path: Path, until: date) -> None:
    with pytest.raises(DataError, match="held back"):
        load_lt(tmp_path, until=until)
    with pytest.raises(DataError, match="held back"):
        read_hours(tmp_path, "fresh-50k", until=until)


def test_a_file_with_only_later_days_says_nothing_about_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(DataError, match=r"^fresh-lt has no day up to 2025-01-15$"):
        load(tmp_path, monkeypatch, [poisoned(date(2025, 3, 3))])


def test_an_earlier_end_can_be_chosen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = install(tmp_path, monkeypatch, "fresh-lt", [run_of_days(date(2024, 9, 1), 60)])
    daily = load_lt(cache, until=date(2024, 9, 30))
    assert (daily.days[0], daily.days[-1]) == (date(2024, 9, 1), date(2024, 9, 30))


# --- The estimate ---------------------------------------------------------------------------------


def estimate(*days: tuple[dict[int, int], Sequence[int]]) -> tuple[list[int], list[Basis]]:
    """Each day is (hour -> sales, empty hours)."""
    hourly = np.array([[sales.get(h, 0) for h in range(24)] for sales, _ in days], dtype=np.int32)
    empty = np.array([[h in hours for h in range(24)] for _, hours in days])
    demand, basis = estimate_demand(hourly.sum(axis=1).astype(np.int32), hourly, empty)
    return demand.tolist(), [Basis(value) for value in basis]


USUAL = ({8: 10, 12: 20, 20: 10}, ())


def test_the_hours_with_stock_are_scaled_up() -> None:
    # 08:00 and 12:00 usually make 30 of 40. They sold 15, so 15 / (30 / 40) = 20.
    assert estimate(USUAL, USUAL, ({8: 5, 12: 10}, range(13, 22))) == (
        [40, 40, 20],
        [Basis.SOLD, Basis.SOLD, Basis.FROM_HOURS],
    )


def test_the_estimate_stops_at_three_usual_days() -> None:
    # 08:00 usually makes 10 of 40, and sold 50: 200, cut to 3 x 40.
    assert estimate(USUAL, ({8: 50}, range(9, 22)))[0][1] == 120


def test_the_estimate_is_never_below_the_sales() -> None:
    assert estimate(USUAL, ({8: 500}, range(9, 22)))[0][1] == 500
    # Sales in an hour marked as empty are sales, but no sign of a normal hour.
    assert estimate(USUAL, ({8: 0, 12: 25}, range(12, 22)))[0][1] == 25


def test_no_sales_in_hours_that_usually_sell_means_no_demand() -> None:
    assert estimate(USUAL, ({}, range(13, 22))) == ([40, 0], [Basis.SOLD, Basis.FROM_HOURS])


def test_a_day_without_a_useful_hour_gets_the_usual_day() -> None:
    assert estimate(USUAL, ({}, ALL_DAY)) == ([40, 40], [Basis.SOLD, Basis.FROM_MEAN])
    assert estimate(USUAL, ({}, range(7, 24)))[1][1] == Basis.FROM_MEAN


def test_a_day_with_nothing_before_it_keeps_its_sales() -> None:
    assert estimate(({8: 5}, [21]), USUAL) == ([5, 40], [Basis.AT_LEAST, Basis.SOLD])


def test_the_estimate_rounds_half_to_even() -> None:
    # A mean of 2.5 becomes 2, and a mean of 3.5 becomes 4.
    assert estimate(({8: 2}, ()), ({8: 3}, ()), ({}, ALL_DAY))[0][2] == 2
    assert estimate(({8: 3}, ()), ({8: 4}, ()), ({}, ALL_DAY))[0][2] == 4


def test_only_the_last_ninety_known_days_count() -> None:
    days = [({8: 1000}, ()), *[({8: 10}, ())] * 90, ({}, ALL_DAY)]
    assert estimate(*days)[0][-1] == 10
    assert estimate(*days[:-2], days[-1])[0][-1] == 21  # 89 x 10 and 1000: a mean of 21


def test_a_day_that_is_not_known_teaches_nothing() -> None:
    assert estimate(USUAL, ({8: 400}, [21]), ({}, ALL_DAY))[0][2] == 40


def test_an_empty_hour_at_night_leaves_the_day_known() -> None:
    assert estimate(({8: 5}, [0, 5, 22, 23])) == ([5], [Basis.SOLD])
    for hour in (6, 21):
        assert estimate(({8: 5}, [hour]))[1] == [Basis.AT_LEAST]


def test_the_estimate_never_uses_a_later_day() -> None:
    rng = np.random.default_rng(3)
    hourly = rng.integers(0, 50, (120, 24)).astype(np.int32)
    empty = rng.random((120, 24)) < 0.02
    before = estimate_demand(hourly.sum(axis=1).astype(np.int32), hourly, empty)
    for day in range(0, 120, 7):
        changed, marks = hourly.copy(), empty.copy()
        changed[day + 1 :] = rng.integers(0, 50, changed[day + 1 :].shape)
        marks[day + 1 :] = rng.random(marks[day + 1 :].shape) < 0.5
        after = estimate_demand(changed.sum(axis=1).astype(np.int32), changed, marks)
        for old, new in zip(before, after, strict=True):
            assert np.array_equal(old[: day + 1], new[: day + 1])


# --- Reading --------------------------------------------------------------------------------------


def test_rows_days_and_marks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    daily = load(
        tmp_path,
        monkeypatch,
        [line(LAST, {9: 3}, store=2), line(date(2025, 1, 14), {9: 10}, store=1, product=9)],
        # A row's days may be out of order and in several blocks.
        [line(date(2025, 1, 13), {9: 20}, store=2), line(LAST, {}, [10, 23], store=1, product=9)],
    )
    assert [row.id for row in daily.rows] == ["1-9", "2-1"]
    assert daily.days == (date(2025, 1, 13), date(2025, 1, 14), LAST)
    assert daily.sold.tolist() == [[0, 10, 0], [20, 0, 3]]
    assert daily.empty_hours.tolist() == [[-1, 0, 1], [0, -1, 0]]
    assert daily.known.tolist() == [[False, True, False], [True, False, True]]
    assert daily.estimated_demand.tolist() == [[0, 10, 0], [20, 0, 3]]
    assert daily.basis.tolist() == [
        [Basis.NO_RECORD, Basis.SOLD, Basis.FROM_HOURS],
        [Basis.SOLD, Basis.NO_RECORD, Basis.SOLD],
    ]
    with pytest.raises(ValueError, match="read-only"):
        daily.estimated_demand[0, 0] = 1


def test_a_day_twice_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(DataError, match="twice"):
        load(tmp_path, monkeypatch, [line(LAST)], [line(LAST)])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"sale_amount": 0.1234}, "whole number"),
        ({"sale_amount": -1.0}, "below zero"),
        ({"sale_amount": float("nan")}, "whole number"),
        ({"sale_amount": None}, "empty cell"),
        ({"dt": None}, "empty cell"),
        ({"dt": "2024-1-5"}, "date"),
        ({"dt": "2024-02-31"}, "date"),
        ({"hours_sale": [1.0] * 23}, "24 hours"),
        ({"hours_sale": [None] * 24}, "no value"),
        ({"hours_sale": [3e6] * 24}, "larger"),
        ({"hours_stock_status": [2] + [0] * 23}, "0 or 1"),
        ({"stock_hour6_22_cnt": 1}, "disagree"),
    ],
)
def test_a_bad_line_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: Line, message: str
) -> None:
    with pytest.raises(DataError, match=message):
        load(tmp_path, monkeypatch, [line(LAST) | change])


def test_a_row_keeps_its_groups(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [line(LAST), line(date(2025, 1, 14)) | {"city_id": 2}]
    with pytest.raises(DataError, match="groups"):
        load(tmp_path, monkeypatch, lines)


def test_a_changed_or_missing_file_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = install(tmp_path, monkeypatch, "fresh-lt", [[line(LAST)]])
    path = cache / "fresh-lt" / "train.parquet"
    path.write_bytes(path.read_bytes()[:-1] + b"x")
    with pytest.raises(DataError, match="hash"):
        load_lt(cache)
    path.unlink()
    with pytest.raises(DataError, match="shelffog fetch fresh-lt"):
        load_lt(cache)


def test_the_parts_share_out_the_products(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [line(LAST, product=product) for product in (4, 7, 9, 10)]
    cache = install(tmp_path, monkeypatch, "fresh-lt", [lines[:2], lines[2:]])
    halves = [read_hours(cache, "fresh-lt", part=(i, 2)).product.tolist() for i in range(2)]
    assert halves == [[4, 10], [7, 9]]
    assert [row.product for row in load_lt(cache).rows] == [4, 7, 9, 10]
    assert len(read_hours(cache, "fresh-lt", until=date(2024, 1, 1)).day) == 0


# --- The choice of rows ---------------------------------------------------------------------------

CHOICE_LAST = date(2024, 9, 30)


def shop(recorded: Sequence[int], known: Sequence[int], after: int = 100) -> Daily:
    """Rows with so many recorded and known days up to 2024-09-30, then ``after`` known days."""
    count = max(recorded)
    empty_hours = np.full((len(recorded), count + after), -1, dtype=np.int8)
    for i, (total, good) in enumerate(zip(recorded, known, strict=True)):
        empty_hours[i, count - total : count] = 1
        empty_hours[i, count - good : count] = 0
        empty_hours[i, count:] = 0
    zeros = np.zeros(empty_hours.shape, dtype=np.int32)
    start = CHOICE_LAST - timedelta(days=count - 1)
    return Daily(
        zeros,
        empty_hours,
        empty_hours == 0,
        zeros,
        zeros.astype(np.int8),
        tuple(Row(f"{i}-1", i, 1, {}) for i in range(len(recorded))),
        tuple(start + timedelta(days=i) for i in range(count + after)),
    )


def test_a_row_needs_180_days_and_80_percent_known() -> None:
    daily = shop([180, 179, 180, 200, 200, 0], [144, 179, 143, 160, 159, 0])
    assert {rule: left.sum() for rule, left in qualifying(daily).items()} == {
        "recorded": 5,
        "180 days": 4,
        "80% known": 2,
    }
    assert [row.id for row in choose_rows(daily)] == ["0-1", "3-1"]


def test_the_choice_ignores_every_day_after_september() -> None:
    daily = shop([180, 170, 200], [180, 170, 100])
    end = daily.days.index(CHOICE_LAST) + 1
    empty_hours = daily.empty_hours.copy()
    empty_hours[0, end:] = 16
    changed = replace(daily, empty_hours=empty_hours, known=empty_hours == 0)
    assert [row.id for row in choose_rows(changed)] == ["0-1"]
    cut = replace(
        daily,
        empty_hours=daily.empty_hours[:, :end],
        known=daily.known[:, :end],
        days=daily.days[:end],
    )
    assert choose_rows(cut) == choose_rows(changed) == choose_rows(daily)


def test_the_sample_is_seeded() -> None:
    daily = shop([180] * 50, [180] * 50, after=0)
    chosen = choose_rows(daily, n=10)
    assert len({row.id for row in chosen}) == 10
    assert chosen == choose_rows(daily, n=10)
    assert [row.store for row in chosen] == sorted(row.store for row in chosen)
    assert chosen != choose_rows(daily, seed=8, n=10)
    assert {row.id for row in chosen} < {row.id for row in choose_rows(daily, n=20)}
    assert len(choose_rows(daily)) == 50
