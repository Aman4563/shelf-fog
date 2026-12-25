"""How many draws are needed: worked out on a made-up shop."""

from pathlib import Path

import numpy as np
import pytest
from support.planners import SETTINGS
from support.studies import use_test_settings

from eval.changes import KINDS
from eval.gate_trigger import report
from eval.pack import OPEN
from eval.periods import VALIDATE
from eval.rehearsal import WANTED, ceiling, draws_for, needed, rehearse, shop


def test_the_made_up_shop_has_the_size_of_the_real_one_and_says_what_it_is() -> None:
    study = shop()
    assert len(study.rows) == 599 and study.sold.shape == (599, VALIDATE.periods)
    assert len({row.store for row in study.rows}) == 67
    assert len({row.product for row in study.rows}) == 297
    assert len({row.id for row in study.rows}) == 599
    # Whatever it gives can't get out as a result: its sales are not the open ones.
    assert study.digest not in OPEN.values()
    assert np.array_equal(shop().sold, study.sold) and not np.array_equal(shop(2).sold, study.sold)


def test_draws_for_a_wanted_precision_by_hand() -> None:
    """A standard deviation of 2 points gives +-0.5 points with (1.96 x 2 / 0.5)^2 = 61.5 draws."""
    assert WANTED == 0.005
    values = np.array([0.0, 0.04] * 50) * 0.5  # deviation of 1 point each way
    values = values * 0.02 / values.std(ddof=1)
    assert draws_for(values) == 62
    assert draws_for(np.full(10, 0.3)) == 1


def test_what_a_perfect_alarm_could_notice() -> None:
    # Without a change, it goes off as often as allowed: 5 per 100 rows and year, for 13 weeks.
    quiet = ceiling(np.full(300, 3.0), 1.0, spread=0.65)
    assert quiet == pytest.approx(0.05 * 13 / 52, abs=0.008)
    # A row that sells much and hardly varies can't be missed. One of 1 unit a week mostly is.
    assert ceiling(np.full(300, 500.0), 0.7, spread=0.01) > 0.99
    small, large = (ceiling(np.full(300, size), 0.7, spread=0.65) for size in (1.0, 50.0))
    assert quiet < small < 0.05 < large < 0.5


def test_a_rehearsal_goes_through_the_whole_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_test_settings(monkeypatch)
    for module in ("refits", "gate_trigger"):
        monkeypatch.setattr(f"eval.{module}.read_settings", lambda: SETTINGS)
    for module in ("measure", "refits"):
        monkeypatch.setattr(f"eval.{module}.commit", lambda: "made-up")
    for module in ("gate_loop", "follow"):
        monkeypatch.setattr(f"eval.{module}.RESAMPLES", 50)
    study = shop(size=24)
    real, changed = rehearse(study, tmp_path, draws=2)
    assert len(changed) == 2 * len(KINDS)
    assert "VERDICT" in report(real, changed)
    found = needed(changed)
    # For what each other way costs, and for the rows that are noticed.
    assert set(found) == {"cost", "noticed"}
    assert all(count >= 1 for count in found.values())
