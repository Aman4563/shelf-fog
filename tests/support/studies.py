"""Made-up sales in the form that the evaluation replays, and planners that are ready to run."""

from datetime import date

import numpy as np
import pytest

from eval.measure import Run
from eval.periods import TUNE, Span
from eval.studies import Study
from shelffog import roster
from shelffog.data import Row
from shelffog.roster import entries
from support.planners import SETTINGS

SHORT = Span("short", date(2021, 4, 12), date(2021, 8, 2), date(2021, 10, 4))


def made_up(size: int = 12, weeks: int = TUNE.periods, seed: int = 6, name: str = "vn2") -> Study:
    """Three products to a store. Some rows begin late and some weeks have no record."""
    rng = np.random.default_rng(seed)
    sold = rng.poisson(rng.uniform(0.5, 9, (size, 1)), (size, weeks))
    for row in range(0, size, 5):
        sold[row, : 4 * row] = 0
    hidden = rng.random(sold.shape) < 0.04
    sold[hidden] = 0
    rows = tuple(Row(f"{i // 3}-{i % 4}", i // 3, i % 4, {"Division": i % 2}) for i in range(size))
    return Study(name, rows, TUNE.play_from, sold, hidden, hidden)


def use_test_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever is in the package's settings, the made-up ones hold here."""
    monkeypatch.setattr(roster, "_roster", roster._roster)
    for name, entry in entries(SETTINGS):
        monkeypatch.setitem(roster._roster, name, entry)
    monkeypatch.setattr("eval.measure.read_settings", lambda: SETTINGS)


def short_run(planner: str, lost: int = 10) -> Run:
    return Run("vn2", SHORT, planner, lost)
