"""What is written down about a run, checked against the shop itself."""

import json
import platform
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from support.build import flags, units
from support.studies import SHORT, made_up, short_run, use_test_settings

from eval.measure import (
    CODE,
    ROOT,
    bare_openings,
    commit,
    dead_rows,
    forecast_errors,
    machine,
    measure,
    processor,
    settings_of,
    stamp,
)
from shelffog.level import WEEKLY, FixedLevel
from shelffog.planner import LevelPlanner
from shelffog.rules import VN2
from shelffog.shop import Ledger, replay_with_notes

REAL_COMMIT = commit.__wrapped__


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    monkeypatch.setattr("eval.measure.commit", lambda: "made-up")


def test_only_scored_weeks_cost_something() -> None:
    study = made_up()
    result = measure(short_run("average/none/share/from-1.0"), study)
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    replay_with_notes(shop, "average/none/share/from-1.0", log)
    ledger = shop.ledger()
    assert SHORT.scored == slice(16, 26)
    assert result["cost"] == ledger.cost[:, 16:].sum(axis=1).tolist()
    assert result["lost_units"] == ledger.lost[:, 16:].sum(axis=1).tolist()
    assert ledger.cost[:, :16].any()
    assert (result["scored_from"], result["scored_to"]) == ("2021-08-02", "2021-10-04")


def test_a_yardstick_says_so() -> None:
    study = made_up()
    for name, shown, tuned in (
        ("average/floor/share/from-1.0", False, False),
        ("YARDSTICK average/all-sales/share/from-1.0", True, False),
        ("YARDSTICK average/floor/truth@1.250", False, True),
        ("YARDSTICK average/all-sales/truth@1.250", True, True),
    ):
        result = measure(short_run(name), study)
        assert (result["all_sales_shown"], result["truth_tuned"]) == (shown, tuned)
        assert result["what"].startswith("YARDSTICK") is (shown or tuned)
        assert result["planner"] == name


def test_empty_shelves_are_counted_by_the_log() -> None:
    study = made_up()
    result = measure(short_run("average/drop/replay/from-1.0"), study)
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    counts = replay_with_notes(shop, "average/drop/replay/from-1.0", log).log.shelf_counts(10)
    assert result["emptied"] == counts.emptied.tolist()
    assert result["judged"] == counts.judged.tolist()
    assert result["periods"] == 10


def test_errors_are_those_of_three_weeks_together_inside_the_scored_ones() -> None:
    study = made_up()
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    done = replay_with_notes(shop, "average/none/share/from-1.0", log)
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
    study, run = made_up(), short_run("average/none/share/from-1.0")
    first = stamp(run, study)
    assert stamp(run, made_up()) == first
    assert stamp(run, made_up(seed=7)) != first
    assert stamp(replace(run, lost=4), study) != first
    assert stamp(replace(run, planner="average/none/replay/from-1.0"), study) != first
    for name, other in (
        ("version", lambda library: "0"),
        ("machine", lambda: "another kind"),
        ("commit", lambda: "another commit"),
        ("code_digest", lambda: "other code"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(f"eval.measure.{name}", other)
            assert stamp(run, study) != first, name
    assert stamp(run, study) == first


def test_the_code_of_a_stamp_is_all_code_that_makes_results() -> None:
    assert {"src/shelffog", "eval/measure.py", "eval/tune.py"} <= set(CODE)
    assert all((ROOT / place).exists() for place in CODE)


def test_a_result_says_what_made_it_and_which_rows_opened_bare() -> None:
    study = made_up()
    sold = study.sold.copy()
    # Sells once and then not for long: ready after 13 weeks, with a mean that rounds to nothing.
    sold[1], sold[1, 0] = 0, 1
    result = measure(short_run("average/none/share/from-1.5"), replace(study, sold=sold))
    assert set(result["libraries"]) == {"numpy", "lightgbm"} and result["machine"]
    assert result["opened_without_stock"][1] is True
    assert sum(result["opened_without_stock"]) == 1
    # Rows 5 and 10 begin too late to open in this span.
    assert result["opened"] == [row not in (5, 10) for row in range(12)]


ARM = """processor\t: 0
BogoMIPS\t: 2000.00
CPU implementer\t: 0x41
CPU architecture: 8
CPU part\t: 0xd49

"""
X86 = "processor\t: 0\nmodel\t\t: 1\nmodel name\t: Some 64-Core Processor\n\n"


@pytest.mark.parametrize(
    ("text", "name"), [(4 * ARM, "0x41 0xd49"), (2 * X86, "Some 64-Core Processor"), ("", "")]
)
def test_a_machine_is_known_by_its_processor(text: str, name: str) -> None:
    """Machines of one architecture may still round differently. Linux names the processor."""
    assert processor(text) == name
    assert machine().startswith(f"{platform.system()} {platform.machine()}")


def test_the_commit_is_marked_if_any_file_is_not_in_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def git(*words: str) -> None:
        who = ("-c", "user.name=t", "-c", "user.email=t@example.com")
        subprocess.run(["git", *who, *words], cwd=tmp_path, check=True, capture_output=True)

    monkeypatch.setattr("eval.measure.ROOT", tmp_path)
    git("init")
    (tmp_path / "one").write_text("1")
    git("add", "one")
    git("commit", "-m", "one")
    assert len(REAL_COMMIT()) == 40
    (tmp_path / "two").write_text("2")
    assert REAL_COMMIT().endswith("-changed")
    (tmp_path / "two").unlink()
    (tmp_path / "one").write_text("2")
    assert REAL_COMMIT().endswith("-changed")


def test_a_stamp_depends_on_the_settings_that_the_planner_uses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from support.planners import SETTINGS

    study = made_up()
    names = (
        "average/none/share/from-1.0",
        "average/none/adaptive/from-1.0",
        "average/none/replay/from-1.0",
        "trees/none/replay/from-1.0",
        "count-trees/none/replay/from-1.0",
    )
    before = [stamp(short_run(name), study) for name in names]
    targets = {"average": {10: 0.9, 4: 0.9, 2: 0.9}}
    others = replace(SETTINGS.trees, rounds=13)
    for changed, same in (
        (replace(SETTINGS, targets=targets), [False, False, True, True, True]),
        (replace(SETTINGS, window=20), [False, False, False, True, True]),
        (replace(SETTINGS, spread=0.6), [True, True, True, True, False]),
        (replace(SETTINGS, count_rounds=13), [True, True, True, True, False]),
        (replace(SETTINGS, trees=others), [True, True, True, False, False]),
    ):
        monkeypatch.setattr("eval.measure.read_settings", lambda changed=changed: changed)
        after = [stamp(short_run(name), study) for name in names]
        assert [one == two for one, two in zip(before, after, strict=True)] == same


def test_only_the_ways_that_go_by_alarms_depend_on_their_levels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from support.planners import SETTINGS

    study, base = made_up(), "trees/floor/share/from-1.0"
    names = [base, f"{base}/every-4", f"{base}/on-alarms", f"{base}/at-every-alarm"]
    before = [stamp(short_run(name), study) for name in names]
    assert len(set(before)) == 4
    levels = replace(SETTINGS.alarms["trees"], together={"sales": (-1.0, 1.0)})
    for changed in (
        replace(SETTINGS, alarms={**SETTINGS.alarms, "trees": levels}),
        replace(SETTINGS, spread=0.6),
    ):
        monkeypatch.setattr("eval.measure.read_settings", lambda changed=changed: changed)
        after = [stamp(short_run(name), study) for name in names]
        same = [one == two for one, two in zip(before, after, strict=True)]
        assert same == [True, True, False, False]
    # What is written down is what a file can hold.
    found = settings_of(short_run(names[2]))
    assert json.loads(json.dumps(found)) == found
    assert found["alarms"]["usual"] == {"scale": 0.8, "power": 0.7}


def test_a_result_says_when_the_planner_learned_and_what_else_was_asked_for() -> None:
    study = made_up()
    result = measure(
        short_run("trees/floor/share/from-1.0"),
        study,
        more=lambda done, ledger: {"weeks": done.log.now, "cost": int(ledger.cost.sum())},
    )
    assert result["refits"] == [0, 13]
    assert result["weeks"] == 26 and isinstance(result["cost"], int)


def test_a_result_holds_the_level_of_each_scored_week() -> None:
    study = made_up()
    result = measure(short_run("average/none/adaptive/from-1.5"), study)
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    planner = replay_with_notes(shop, "average/none/adaptive/from-1.5", log).planner
    assert isinstance(planner, LevelPlanner)
    assert result["levels"] == planner.levels[16:] and len(result["levels"]) == 10
    assert len(set(result["levels"])) > 5


def test_the_fixed_level_is_what_a_truth_tuned_yardstick_runs() -> None:
    from shelffog.roster import ROSTER

    planner = ROSTER["YARDSTICK tsb/floor/truth@2.500"].make(VN2)
    assert isinstance(planner, LevelPlanner)
    assert planner.level == 2.5 and isinstance(planner.tuner, FixedLevel)
    assert WEEKLY.window == 13


def test_a_row_with_goods_on_their_way_did_not_open_bare() -> None:
    _, log = made_up(4).open(SHORT, 10, all_sales_shown=False)
    log = replace(
        log,
        open=np.array([[1, 1], [0, 1], [1, 1], [0, 0]], np.bool_),
        shelf=np.array([[[0], [5]], [[9], [0]], [[1], [0]], [[0], [0]]]),
        transit=np.array([[[0, 1], [0, 0]], [[0, 0], [0, 0]], [[0, 0], [0, 0]], [[0, 0], [0, 0]]]),
    )
    assert bare_openings(log).tolist() == [False, True, False, False]
