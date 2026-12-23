"""What is written down about a run, checked against the shop itself."""

from dataclasses import replace

import numpy as np
import pytest
from support.build import flags, units
from support.studies import SHORT, made_up, short_run, use_test_settings

from eval.measure import dead_rows, forecast_errors, measure, stamp
from shelffog.level import WEEKLY, FixedLevel
from shelffog.planner import LevelPlanner
from shelffog.rules import VN2
from shelffog.shop import Ledger, replay_with_notes


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    monkeypatch.setattr("eval.measure.commit", lambda: "made-up")


def test_only_scored_weeks_cost_something() -> None:
    study = made_up()
    result = measure(short_run("average/none/share"), study)
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    replay_with_notes(shop, "average/none/share", log)
    ledger = shop.ledger()
    assert SHORT.scored == slice(16, 26)
    assert result["cost"] == ledger.cost[:, 16:].sum(axis=1).tolist()
    assert result["lost_units"] == ledger.lost[:, 16:].sum(axis=1).tolist()
    assert ledger.cost[:, :16].any()
    assert (result["scored_from"], result["scored_to"]) == ("2021-08-02", "2021-10-04")


def test_a_yardstick_says_so() -> None:
    study = made_up()
    for name, shown, tuned in (
        ("average/floor/share", False, False),
        ("YARDSTICK average/all-sales/share", True, False),
        ("YARDSTICK average/floor/truth@1.250", False, True),
        ("YARDSTICK average/all-sales/truth@1.250", True, True),
    ):
        result = measure(short_run(name), study)
        assert (result["all_sales_shown"], result["truth_tuned"]) == (shown, tuned)
        assert result["what"].startswith("YARDSTICK") is (shown or tuned)
        assert result["planner"] == name


def test_empty_shelves_are_counted_by_the_log() -> None:
    study = made_up()
    result = measure(short_run("average/drop/replay"), study)
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    counts = replay_with_notes(shop, "average/drop/replay", log).log.shelf_counts(10)
    assert result["emptied"] == counts.emptied.tolist()
    assert result["judged"] == counts.judged.tolist()
    assert result["periods"] == 10


def test_errors_are_those_of_three_weeks_together_inside_the_scored_ones() -> None:
    study = made_up()
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    done = replay_with_notes(shop, "average/none/share", log)
    assert isinstance(done.planner, LevelPlanner)
    error, sold = forecast_errors(done.log, done.planner, 0, SHORT)
    want_error, want_sold = np.zeros(12), np.zeros(12)
    for row in range(12):
        for t in range(16, 24):
            weeks = [t, t + 1, t + 2]
            if done.log.open[row, t] and not done.log.not_observed[row, weeks].any():
                total = done.log.sold[row, weeks].sum()
                want_error[row] += abs(done.planner.issued[row, t] - total)
                want_sold[row] += total
    assert error == pytest.approx(want_error)
    assert sold.tolist() == want_sold.tolist()


def test_a_dead_row_stays_bare_without_an_order() -> None:
    study = made_up(4)
    _, log = study.open(SHORT, 10, all_sales_shown=False)
    none = np.zeros((4, 6), np.bool_)
    bare = flags([1] * 6, [0, 0, 1, 1, 1, 1], [1] * 6, [1, 1, 1, 0, 1, 1])
    log = replace(
        log,
        open=np.ones((4, 7), np.bool_),
        sold=np.zeros((4, 6), np.int64),
        not_observed=np.array([[0] * 6, [0] * 6, [0] * 6, [0, 0, 0, 1, 0, 0]], np.bool_),
        nothing_to_sell=bare,
        ended_empty=bare,
        ordered=units([0] * 6, [0] * 6, [0, 0, 0, 0, 0, 1], [0] * 6),
    )
    zeros = np.zeros((4, 6), np.int64)
    lost = units([0, 0, 0, 0, 2, 0], [0] * 6, [0] * 6, [3, 0, 0, 0, 0, 0])
    ledger = Ledger(~none, zeros, lost, zeros, zeros)
    dead, wanted = dead_rows(log, ledger, 0, 4)
    # Row 2 has an order on its way. Row 3 has a week without a record, which proves nothing.
    assert dead.tolist() == [True, True, False, True]
    assert wanted.tolist() == [True, False, False, False]


def test_a_stamp_changes_with_whatever_changes_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    study, run = made_up(), short_run("average/none/share")
    first = stamp(run, study)
    assert stamp(run, made_up()) == first
    assert stamp(run, made_up(seed=7)) != first
    assert stamp(replace(run, lost=4), study) != first
    assert stamp(replace(run, planner="average/none/replay"), study) != first
    monkeypatch.setattr("eval.measure.code_digest", lambda: "other code")
    assert stamp(run, study) != first


def test_a_stamp_depends_on_the_settings_that_the_planner_uses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from support.planners import SETTINGS

    study = made_up()
    names = ("average/none/share", "average/none/replay", "tsb/none/replay")
    before = [stamp(short_run(name), study) for name in names]
    targets = {"average": {10: 0.9, 4: 0.9, 2: 0.9}}
    monkeypatch.setattr("eval.measure.read_settings", lambda: replace(SETTINGS, targets=targets))
    after = [stamp(short_run(name), study) for name in names]
    assert [one == two for one, two in zip(before, after, strict=True)] == [False, True, True]
    monkeypatch.setattr("eval.measure.read_settings", lambda: replace(SETTINGS, window=20))
    after = [stamp(short_run(name), study) for name in names]
    assert [one == two for one, two in zip(before, after, strict=True)] == [False, False, True]


def test_the_fixed_level_is_what_a_truth_tuned_yardstick_runs() -> None:
    from shelffog.roster import ROSTER

    planner = ROSTER["YARDSTICK tsb/floor/truth@2.500"].make(VN2)
    assert isinstance(planner, LevelPlanner)
    assert planner.level == 2.5 and isinstance(planner.tuner, FixedLevel)
    assert WEEKLY.window == 13
