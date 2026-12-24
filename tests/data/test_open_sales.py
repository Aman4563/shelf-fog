"""The hash that lets a result out belongs to the real sales up to the last open week."""

import os
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from eval.pack import OPEN
from eval.studies import load_study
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
