"""How many draws are needed: worked out on a made-up shop."""

from pathlib import Path

import numpy as np
import pytest
from support.planners import SETTINGS
from support.rehearsal import (
    WANTED,
    Expected,
    Trial,
    ceiling,
    draws_for,
    needed,
    own_levels,
    rehearse,
    shop,
    trial,
    what_to_expect,
)
from support.studies import use_test_settings

from eval import refits
from eval.changes import KINDS, Change
from eval.gate_trigger import report
from eval.pack import OPEN
from eval.periods import VALIDATE
from shelffog import roster
from shelffog.planner import LevelPlanner
from shelffog.settings import read_settings
from shelffog.trigger import Trigger


@pytest.fixture
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    for module in ("eval.refits", "eval.gate_trigger", "support.rehearsal"):
        monkeypatch.setattr(f"{module}.read_settings", lambda: SETTINGS)
    for module in ("measure", "refits"):
        monkeypatch.setattr(f"eval.{module}.commit", lambda: "made-up")


def test_the_made_up_shop_has_the_size_of_the_real_one_and_says_what_it_is() -> None:
    study = shop()
    assert len(study.rows) == 599 and study.sold.shape == (599, VALIDATE.periods)
    assert len({row.store for row in study.rows}) == 67
    assert len({row.product for row in study.rows}) == 297
    assert len({row.id for row in study.rows}) == 599
    # Whatever it gives can't get out as a result: its sales are not the open ones.
    assert study.digest not in OPEN.values()
    assert np.array_equal(shop().sold, study.sold) and not np.array_equal(shop(2).sold, study.sold)


def test_a_larger_spread_makes_demand_wilder_and_not_larger() -> None:
    calm, wild = (shop(spread=spread).sold for spread in (0.1, 1.0))
    assert calm.mean() == pytest.approx(wild.mean(), rel=0.05)
    assert np.diff(calm, axis=1).std() < 0.7 * np.diff(wild, axis=1).std()


def test_the_miss_that_a_forecast_expects_by_hand() -> None:
    """Three weeks of 4 each vary by 3 x (4 + 0.5 x 4^2) = 36."""
    assert Expected(0.5, 2.0)(np.array([12.0, 0.2])) == pytest.approx([6.0, (1 + 0.5 / 3) ** 0.5])


@pytest.mark.usefixtures("ready")
def test_a_shop_sets_its_own_levels_and_leaves_the_package_as_it_was() -> None:
    study, name = shop(size=240, spread=0.5), "trees/floor/share/from-1.0/on-alarms"
    before = roster.ROSTER[name]
    with own_levels(study) as mine:
        assert mine.alarms != SETTINGS.alarms and set(mine.alarms) == {"trees", "average"}
        assert refits.read_settings() is mine
        # The trigger in the roster goes by them too.
        trigger = roster.ROSTER[name].make(refits.VN2)
        assert isinstance(trigger, LevelPlanner) and isinstance(trigger.refits, Trigger)
        assert trigger.refits.watch.levels == mine.alarms["trees"].together
        with own_levels(study, Expected(0.5, 2.0)) as other:
            assert other.alarms["trees"].usual == Expected(0.5, 2.0)
            assert other.alarms["trees"].together != mine.alarms["trees"].together
    assert roster.ROSTER[name] is before and refits.read_settings() is SETTINGS
    # What the package holds for the real shop is untouched.
    assert read_settings().alarms["trees"].together != mine.alarms["trees"].together


@pytest.mark.usefixtures("ready")
def test_a_trial_counts_the_refits_with_and_without_a_change() -> None:
    study = shop(size=240, spread=0.5)
    found = trial(study, draws=range(2))
    assert len(found.quiet) == 3 and all(count >= 0 for count in found.quiet)
    assert set(found.after) == set(KINDS)
    assert all(len(pairs) == 2 * 3 for pairs in found.after.values())
    assert set(found.alarms) == {"usual", "expected"} and all(found.alarms.values())
    # By hand, for one start and one change.
    name, change = "trees/floor/share/from-1.5/on-alarms", Change("raised", 1)
    with own_levels(study):
        quiet, changed = (
            refits.Lives(one).of(name).planner.refitted for one in (study, change.applied(study))
        )
    assert found.quiet[1] == sum(53 <= week <= 102 for week in quiet)
    soon = [sum(change.week < w <= change.week + 13 for w in one) for one in (changed, quiet)]
    assert found.after["raised"][3 + 1] == tuple(soon)


def test_what_several_shops_did_in_words() -> None:
    one = Trial([0, 3, 5], {"thinned": [(2, 1), (1, 1)], "raised": [(3, 0)]}, {"usual": 4.0})
    two = Trial([2, 2, 7], {"thinned": [(0, 1), (1, 1)], "raised": [(1, 2)]}, {"usual": 9.0})
    text = what_to_expect([one, two])
    assert "learned anew 0 to 7 times in time to change a cost, 3.2 on average" in text
    # One start is enough for the verdict that the alarm hardly went off.
    assert "fewer than 2 times in 1 of 6 runs, so from some start in 1 of 2 shops" in text
    assert "thinned: 1.0 times within 13 weeks, against 1.0 without the change" in text
    assert "raised: 2.0 times within 13 weeks, against 1.0 without the change" in text
    assert "usual: 4.0 to 9.0, 6.5 on average" in text
    assert all(line.startswith("MADE UP | ") for line in text.splitlines())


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


@pytest.mark.usefixtures("ready")
def test_a_rehearsal_goes_through_the_whole_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
