"""Facts about the real fresh-food sales, up to 15 January 2025.

They need `shelffog fetch fresh-lt` (315 MB) and about a minute. CI does not download the file, so
it skips them.
"""

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from shelffog.data import Basis, Daily, choose_rows, load_lt, qualifying

CACHE = Path(__file__).resolve().parents[2] / ".cache"


@pytest.fixture(scope="module")
def daily() -> Daily:
    if not (CACHE / "fresh-lt").exists():
        pytest.skip("run 'shelffog fetch fresh-lt' first")
    return load_lt(CACHE)


def test_the_days_stop_before_the_held_back_period(daily: Daily) -> None:
    assert (daily.days[0], daily.days[-1], len(daily.days)) == (
        date(2023, 6, 5),
        date(2025, 1, 15),
        591,
    )


def test_rows_and_known_days(daily: Daily) -> None:
    assert daily.sold.shape == (20_566, 591)
    assert (daily.empty_hours >= 0).sum() == 5_973_807
    assert daily.known.sum() == 3_149_499


def test_known_days_keep_their_sales(daily: Daily) -> None:
    assert np.array_equal(daily.estimated_demand[daily.known], daily.sold[daily.known])
    assert np.array_equal(daily.known, daily.basis == Basis.SOLD)
    assert (daily.estimated_demand >= daily.sold).all()


def test_few_rows_pass_the_rules(daily: Daily) -> None:
    assert [int(left.sum()) for left in qualifying(daily).values()] == [19_134, 11_070, 198]
    assert len(choose_rows(daily)) == 198
