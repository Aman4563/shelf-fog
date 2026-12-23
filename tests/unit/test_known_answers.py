"""Made-up shops with a known answer, played week by week and judged by the whole printout.

The moving average stands in for the trees too, so that this stays quick. The verdict treats both
models alike.
"""

from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from support.planners import SETTINGS

from eval.arms import Cell
from eval.gate_loop import cells, report
from eval.measure import Run, measure
from eval.periods import TUNE, VALIDATE, WEEK
from eval.studies import Study
from eval.tune import cheapest
from shelffog import roster
from shelffog.data import Row
from shelffog.roster import entries, name_of
from shelffog.rules import Units

ROWS, WEEKS = 42, TUNE.periods + VALIDATE.scored.stop - VALIDATE.scored.start
LEVELS = (0.75, 1.0, 1.25, 1.5, 2.0, 3.0)


def printout(patch: pytest.MonkeyPatch, sold: Units, target: float) -> str:
    settings = replace(SETTINGS, targets={"average": {10: target}})
    patch.setattr(roster, "_roster", roster._roster)
    for name, entry in entries(settings):
        if name.removeprefix("YARDSTICK ").startswith("average/"):
            patch.setitem(roster._roster, name, entry)
    patch.setattr("eval.measure.read_settings", lambda: settings)
    patch.setattr("eval.measure.commit", lambda: "made-up")
    none = np.zeros(sold.shape, np.bool_)
    rows = tuple(Row(str(i), i // 3, i % 7, {"Division": 0}) for i in range(ROWS))
    study = Study("vn2", rows, TUNE.play_from, sold, none, none)

    def cheapest_level(view: str) -> float:
        costs = {
            level: sum(
                measure(Run("vn2", TUNE, name_of("average", view, "truth", level), 10), study)[
                    "cost"
                ]
            )
            for level in LEVELS
        }
        return cheapest(costs).level

    truth = {"average": {view: {"10": cheapest_level(view)} for view in ("none", "all-sales")}}
    known: dict[str, dict[str, Any]] = {}
    results = {}
    for cell in cells():
        played = replace(cell, study="vn2", forecaster="average").planner(truth)
        if played not in known:
            known[played] = measure(Run("vn2", VALIDATE, played, 10), study)
        results[cell] = known[played] | {
            "study": cell.study,
            "planner": played.replace("average", cell.forecaster),
        }
    return report(results)


@pytest.fixture
def patch() -> Iterator[pytest.MonkeyPatch]:
    with pytest.MonkeyPatch.context() as found:
        yield found


def about(text: str, start: str) -> str:
    return next(x for x in text.splitlines() if x.startswith(f"   share, trees, start {start}: "))


def test_the_cells_are_about_the_whole_validation_year() -> None:
    assert (VALIDATE.end - TUNE.play_from) // WEEK + 1 == WEEKS
    assert Cell("vn2", "trees", "none", "share", 10, 1.0) in cells()


def test_without_lost_sales_there_is_no_damage(patch: pytest.MonkeyPatch) -> None:
    """Sales hardly vary and the tuner allows no empty shelf, so nothing stays hidden."""
    rng = np.random.default_rng(1)
    mean = 20 + np.arange(ROWS)[:, None] % 6
    text = printout(patch, mean + rng.integers(-3, 4, (ROWS, WEEKS)), target=0.0)
    for start in ("1", "1.5", "2"):
        share = float(about(text, start).split(": ")[1].split("%")[0])
        assert abs(share) < 1
        assert "lost sales €0.0; lost units 0 against 0" in about(text, start)
    assert "share, trees: surely below 10% from every start, and no damage is claimed" in text
    assert "share, trees, cause: none named" in text
    assert "damage surely below 10% for both models, from every start: yes" in text


def test_heavy_losses_do_damage_from_every_start(patch: pytest.MonkeyPatch) -> None:
    """People want four times as much in the second year, and half the shelves may be empty."""
    rng = np.random.default_rng(1)
    more = np.where(np.arange(WEEKS) >= 52, 4, 1)
    text = printout(patch, rng.poisson(rng.uniform(3, 12, (ROWS, 1)) * more), target=0.5)
    assert "share, trees: DAMAGE from every start" in text
    assert "   trees: damage surely above 0% from every start: yes; surely above 10%: yes" in text
    line = next(x for x in text.splitlines() if x.startswith("   share, trees, cause: "))
    assert "ORDERING TOO MUCH" not in line and "none named" not in line
    assert "STOP CONDITIONS NOT MET" in text


def test_ordering_too_much_is_not_put_down_to_hidden_demand(patch: pytest.MonkeyPatch) -> None:
    """Four times as much every other quarter. The tuner overshoots, and the goods stay behind."""
    rng = np.random.default_rng(1)
    more = np.where(np.arange(WEEKS) // 13 % 2, 4, 1)
    text = printout(patch, rng.poisson(rng.uniform(3, 12, (ROWS, 1)) * more), target=0.05)
    assert "share, trees: DAMAGE from every start" in text
    assert "share, trees, cause: ORDERING TOO MUCH" in text
    assert "share, trees, cause: HIDDEN" not in text
