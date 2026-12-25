"""The hashes that let a result out belong to the real sales, up to the last week of each kind."""

import os
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from eval.pack import CLOSED, OPEN
from eval.studies import Study, load_study
from shelffog.data import load_vn2

CACHE = Path(__file__).resolve().parents[2] / ".cache"


@pytest.mark.parametrize("name", OPEN)
def test_the_open_sales_are_known_by_their_hash(name: str) -> None:
    if not (CACHE / "vn2").exists() and not os.environ.get("CI"):
        pytest.skip("run 'shelffog fetch vn2' first")
    study = load_study(name, CACHE)
    assert study.digest == OPEN[name]
    # They end with the week of 10 April 2023, and are those of the files.
    whole = load_vn2(CACHE)
    assert whole.weeks[study.sold.shape[1] - 1] == date(2023, 4, 10)
    seen = whole.in_stock[:, : study.sold.shape[1]]
    assert np.array_equal(study.sold, np.where(seen, whole.sales[:, : study.sold.shape[1]], 0))


@pytest.mark.parametrize("name", CLOSED)
def test_the_sales_of_the_final_test_are_known_by_their_hash_too(name: str) -> None:
    """Only counted and hashed. Without the key, no planner can be played on this ``Study``."""
    if not (CACHE / "vn2").exists() and not os.environ.get("CI"):
        pytest.skip("run 'shelffog fetch vn2' first")
    vn2 = load_vn2(CACHE, last=date(2024, 4, 8))
    marked = ~vn2.in_stock
    unseen = np.zeros(marked.shape, np.bool_) if name == "vn2-zeros" else marked
    sold = np.where(marked, 0, vn2.sales)
    study = Study(name, vn2.rows, vn2.weeks[0], sold, unseen, marked)
    assert study.digest == CLOSED[name]
    assert (vn2.weeks[0], vn2.weeks[-1], len(vn2.weeks)) == (
        date(2021, 4, 12),
        date(2024, 4, 8),
        157,
    )
