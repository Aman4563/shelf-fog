from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from support.build import rows
from support.studies import SHORT, made_up

from eval.periods import LAST, LAST_OPEN, TUNE, WEEK, Key
from eval.studies import StudyError, load_study, weekly_study
from shelffog.data import Vn2


def files(last: date = LAST_OPEN) -> Vn2:
    """Row 0 sells from the start and has one flagged week. Row 1 is listed after 20 weeks."""
    count = (last - TUNE.play_from) // WEEK + 1
    weeks = tuple(TUNE.play_from + i * timedelta(weeks=1) for i in range(count))
    sales, in_stock = np.full((2, count), 4), np.ones((2, count), np.bool_)
    sales[0, 5], in_stock[0, 5] = 0, False
    sales[1, :20], in_stock[1, :20] = 0, False
    return Vn2(sales, in_stock, rows(2), weeks)


def test_a_flagged_week_has_no_record() -> None:
    shop, log = weekly_study(files()).open(TUNE, 10, all_sales_shown=False)
    assert (log.now, log.start, log.open_now.tolist()) == (0, TUNE.play_from, [False, False])
    seen = [shop.step(np.zeros(2, np.int64)) for _ in range(6)]
    assert seen[5].not_observed.tolist() == [True, True]
    assert seen[4].sold.tolist() == [4, 0]


def test_rows_join_after_13_weeks_with_a_record() -> None:
    study = weekly_study(files())
    shop, _ = study.open(TUNE, 10, all_sales_shown=False)
    opened = {}
    for week in range(40):
        for row in np.flatnonzero(shop.open_now):
            opened.setdefault(int(row), (week, shop.stock.shelf[row].tolist()))
        shop.step(np.zeros(2, np.int64))
    assert opened == {0: (14, [6]), 1: (33, [6])}


def test_flagged_weeks_as_zero_change_the_demand_and_nothing_else() -> None:
    one, two = weekly_study(files()), weekly_study(files(), flagged_as_zero=True)
    assert (one.name, two.name) == ("vn2", "vn2-zeros")
    assert not two.not_observed.any()
    assert one.digest != two.digest
    starts = [
        study.open(TUNE, 10, all_sales_shown=False)[0]._opens.tolist() for study in (one, two)
    ]
    assert starts[0] == starts[1]


def test_files_that_reach_the_closed_weeks_are_refused() -> None:
    with pytest.raises(StudyError, match="2023-04-17"):
        weekly_study(files(date(2023, 4, 17)))
    for key in (True, "key"):
        with pytest.raises(StudyError, match="2024-04-08"):
            weekly_study(files(LAST), key=key)


def test_with_the_key_they_end_before_the_official_weeks() -> None:
    assert weekly_study(files(LAST), key=Key()).sold.shape == (2, 157)
    with pytest.raises(StudyError, match="2024-04-15"):
        weekly_study(files(date(2024, 4, 15)), key=Key())


def test_the_reader_is_asked_for_open_weeks_only(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def load(cache: Path, last: date) -> Vn2:
        asked.append(last)
        return files(last)

    monkeypatch.setattr("eval.studies.load_vn2", load)
    assert load_study("vn2", Path()).name == "vn2"
    assert load_study("vn2-zeros", Path()).name == "vn2-zeros"
    assert asked == [date(2023, 4, 10)] * 2
    assert load_study("vn2", Path(), Key()).sold.shape == (2, 157)
    assert load_study("vn2", Path(), "key").sold.shape == (2, 105)
    assert asked[2:] == [date(2024, 4, 8), date(2023, 4, 10)]
    with pytest.raises(StudyError, match="no study"):
        load_study("lt", Path())


def test_the_shop_ends_with_the_span() -> None:
    study = made_up(weeks=80)
    shop, log = study.open(SHORT, 4, all_sales_shown=True)
    assert shop.periods_left == SHORT.periods == 26
    assert log.all_sales_shown


def test_what_comes_after_the_span_does_not_matter() -> None:
    study = made_up(weeks=80)
    sold = study.sold.copy()
    sold[:, SHORT.periods :] = 999
    one, _ = study.open(SHORT, 10, all_sales_shown=False)
    two, _ = replace(study, sold=sold).open(SHORT, 10, all_sales_shown=False)
    assert np.array_equal(one._opens, two._opens)
    assert np.array_equal(one._start.shelf, two._start.shelf)
    assert one.periods_left == two.periods_left
