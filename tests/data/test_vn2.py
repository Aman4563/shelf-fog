"""Facts about the real files. They need `shelffog fetch vn2`, and CI never skips them."""

import os
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from shelffog.data import Vn2, load_vn2

CACHE = Path(__file__).resolve().parents[2] / ".cache"
LAST = date(2024, 6, 3)


@pytest.fixture(scope="module")
def vn2() -> Vn2:
    if not (CACHE / "vn2").exists() and not os.environ.get("CI"):
        pytest.skip("run 'shelffog fetch vn2' first")
    return load_vn2(CACHE, last=LAST)


def listed(vn2: Vn2) -> np.ndarray:
    """True from the week of a row's first sale onwards."""
    return np.logical_or.accumulate(vn2.sales > 0, axis=1)


def test_rows(vn2: Vn2) -> None:
    assert len(vn2.rows) == len({row.id for row in vn2.rows}) == 599
    assert len({row.store for row in vn2.rows}) == 67
    assert len({row.product for row in vn2.rows}) == 297
    assert set(vn2.rows[0].groups) == {
        "ProductGroup",
        "Division",
        "Department",
        "DepartmentGroup",
        "StoreFormat",
        "Format",
    }


def test_weeks(vn2: Vn2) -> None:
    assert (vn2.weeks[0], vn2.weeks[-1], len(vn2.weeks)) == (date(2021, 4, 12), LAST, 165)
    assert vn2.sales.shape == vn2.in_stock.shape == (599, 165)


def test_the_default_stops_before_the_competition(vn2: Vn2) -> None:
    before = load_vn2(CACHE)
    assert (before.weeks[-1], len(before.weeks)) == (date(2024, 4, 8), 157)
    assert before.in_stock.shape == before.sales.shape == (599, 157)
    assert before.rows == vn2.rows
    assert np.array_equal(before.sales, vn2.sales[:, :157])


def test_every_row_sells_at_some_point(vn2: Vn2) -> None:
    assert listed(vn2)[:, -1].all()


def test_flags_after_the_first_sale(vn2: Vn2) -> None:
    flagged = ~vn2.in_stock & listed(vn2)
    assert flagged.sum() == 4012
    # So a shelf that emptied part-way through a week can't be seen in these files.
    assert vn2.sales[flagged].sum() == 0


def test_flags_before_the_first_sale(vn2: Vn2) -> None:
    before = ~listed(vn2)
    assert before.sum() == 7134
    assert (~vn2.in_stock & before).sum() == 6505


def test_no_flag_in_the_competition_weeks(vn2: Vn2) -> None:
    competition = [week > date(2024, 4, 8) for week in vn2.weeks]
    assert sum(competition) == 8
    assert vn2.in_stock[:, competition].all()
