"""The runs on the comparing year, on made-up sales."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from support.planners import SETTINGS
from support.studies import made_up, use_test_settings

from eval import refits
from eval.changes import KINDS, Change
from eval.periods import VALIDATE
from eval.refits import (
    COMPARED,
    Lives,
    play_all,
    real_result,
    real_runs,
    share_of,
    simulated_result,
)
from eval.studies import Study
from shelffog.level import STARTS
from shelffog.monitor import (
    CENSORED,
    EMPTY,
    IN_STOCK,
    SALES,
    SCORE,
    CensoredScore,
    Usual,
    monitors,
)
from shelffog.monitor import KINDS as SUSPECTS
from shelffog.registry import Registry
from shelffog.roster import ROSTER

BASE = "trees/floor/share/from-1.0"
NUMBERS = (SALES, IN_STOCK, EMPTY, CENSORED)
SCORED = slice(53, 105)


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    for module in ("measure", "refits"):
        monkeypatch.setattr(f"eval.{module}.commit", lambda: "made-up")
    monkeypatch.setattr("eval.refits.read_settings", lambda: SETTINGS)


@pytest.fixture(scope="module")
def study() -> Study:
    return made_up(size=24, weeks=VALIDATE.periods)


@pytest.fixture(scope="module")
def lives(study: Study) -> Lives:
    return Lives(study)


def test_the_runs_on_the_real_sales() -> None:
    runs = dict(real_runs())
    names = [run.planner for run in runs.values()]
    assert len(set(names)) == len(names) == len(runs) and set(names) <= set(ROSTER)
    assert {(run.study, run.span, run.lost) for run in runs.values()} == {("vn2", VALIDATE, 10)}
    # One planner learns anew in 16 ways. Three more are only watched, and two are yardsticks.
    found = Counter(name.partition("/from-")[0] for name in names)
    assert found == {
        "trees/floor/share": 3 * 16,
        "trees/none/share": 3,
        "average/none/share": 3,
        "average/floor/share": 3,
        "YARDSTICK trees/all-sales/share": 3,
        "YARDSTICK average/all-sales/share": 3,
    }
    for start in STARTS:
        assert f"trees/floor/share/from-{start:.1f}/on-alarms" in names
    # The name of a file says what is in it.
    assert all(
        key.startswith("YARDSTICK") is run.planner.startswith("YARDSTICK")
        for key, run in runs.items()
    )


def test_all_ways_lead_the_same_life_for_a_year(lives: Lives) -> None:
    """Up to the week before the scored year. So its costs differ by the later refits only."""
    usual = lives.of(BASE)
    assert VALIDATE.scored == SCORED
    parted = 0
    for way in ("every-4", "shifted-1", "shifted-12", "on-alarms", "at-every-alarm"):
        other = lives.of(f"{BASE}/{way}")
        assert other.planner.refitted[:5] == usual.planner.refitted[:5] == [0, 13, 26, 39, 52]
        assert other.planner.levels[:53] == usual.planner.levels[:53]
        for name in ("ordered", "sold", "ended_empty"):
            one, two = (getattr(life.log, name)[:, :53] for life in (usual, other))
            assert np.array_equal(one, two), (way, name)
        assert np.array_equal(other.ledger.cost[:, :53], usual.ledger.cost[:, :53])
        parted += not np.array_equal(other.log.ordered, usual.log.ordered)
    assert parted == 5


def test_a_watched_planner_says_what_its_numbers_are_made_of(study: Study, tmp_path: Path) -> None:
    run = dict(real_runs())["trees.floor.share.from-1.0"]
    result = real_result(run, study, Registry(tmp_path))
    life = Lives(study).of(BASE)
    weekly = result["weekly"]
    assert np.array_equal(weekly["cost"], life.ledger.cost[:, SCORED])
    assert np.sum(weekly["cost"], axis=1).tolist() == result["cost"]
    # On these mornings all three weeks lie in the scored year. They begin in weeks 53 to 102.
    usual, spread = SETTINGS.alarms["trees"].usual, SETTINGS.spread or 0
    made = {one.name: one for one in monitors(3, 0.15, usual, spread)}
    made[SCORE] = CensoredScore(3, Usual(1, 0), spread)
    assert set(weekly["numbers"]) == {*NUMBERS, SCORE}
    for name, parts in weekly["numbers"].items():
        above, below = np.array(parts["above"]), np.array(parts["below"])
        assert above.shape == below.shape == (24, 50)
        for morning in range(50):
            score = made[name].score(life.log, life.planner.issued, 56 + morning)
            whole = above[:, morning].sum() / below[:, morning].sum()
            assert whole == pytest.approx(score, abs=1e-3), name
    # The levels of the alarms are made up here, and low, so that some go off.
    assert set(result["alarms"]) == {*NUMBERS, "together"}
    went_off = [alarm for found in result["alarms"].values() for alarm in found]
    assert len(went_off) > 10
    assert all(53 <= week <= 104 and kind in SUSPECTS[1:] for _, week, kind in went_off)
    assert 0 < result["watched_row_years"] <= 24


def test_a_planner_that_believes_its_record_has_scores_but_no_alarm_levels(
    study: Study, tmp_path: Path
) -> None:
    result = real_result(
        dict(real_runs())["average.none.share.from-1.5"], study, Registry(tmp_path)
    )
    assert set(result["weekly"]["numbers"]) == {*NUMBERS, SCORE} and "alarms" not in result


def test_a_yardstick_has_its_weekly_cost_and_nothing_to_watch(study: Study, tmp_path: Path) -> None:
    result = real_result(
        dict(real_runs())["YARDSTICK.trees.all-sales.share.from-2.0"], study, Registry(tmp_path)
    )
    assert result["what"].startswith("YARDSTICK")
    assert set(result["weekly"]) == {"cost"} and "alarms" not in result


def test_a_trigger_tells_the_alarms_that_it_went_by(study: Study, tmp_path: Path) -> None:
    result = real_result(
        dict(real_runs())["trees.floor.share.from-1.0.at-every-alarm"], study, Registry(tmp_path)
    )
    weeks = {week for _, week, _ in result["trigger_alarms"]}
    assert [week for week in result["refits"] if week > 52] == sorted(w for w in weeks if w > 52)
    assert "weekly" not in result


# SIMULATED changes.


@pytest.fixture(scope="module")
def changed(lives: Lives) -> dict[str, dict[str, Any]]:
    with pytest.MonkeyPatch.context() as patch:
        use_test_settings(patch)
        patch.setattr("eval.measure.commit", lambda: "made-up")
        patch.setattr("eval.refits.commit", lambda: "made-up")
        patch.setattr("eval.refits.read_settings", lambda: SETTINGS)
        return {kind: simulated_result(Change(kind, 2), lives) for kind in KINDS}


def test_a_simulated_result_says_so(study: Study, changed: dict[str, dict[str, Any]]) -> None:
    for kind, result in changed.items():
        assert result["what"].startswith("SIMULATED")
        change = Change(kind, 2)
        assert result["change"] == {
            "kind": kind,
            "draw": 2,
            "week": change.week,
            "sales": change.applied(study).digest,
        }
        # Which sales were changed: the lock at the door asks for that.
        assert (result["study"], result["sales"]) == ("vn2", study.digest)
        assert (result["span"], result["scored_from"], result["scored_to"]) == (
            "validate",
            "2022-04-18",
            "2023-04-10",
        )
        assert json.loads(json.dumps(result)) == result


def test_every_way_meets_the_same_change(
    lives: Lives, study: Study, changed: dict[str, dict[str, Any]]
) -> None:
    for kind, result in changed.items():
        names = {
            f"trees/floor/share/from-{start:.1f}{'/' if way else ''}{way}"
            for start in STARTS
            for way in COMPARED
        }
        assert set(result["cost"]) == set(result["refits"]) == names
        change = Change(kind, 2)
        world = Lives(change.applied(study))
        for name in (BASE, f"{BASE}/on-alarms"):
            life = world.of(name)
            # Only what comes after the change is counted.
            assert result["cost"][name] == life.ledger.cost[:, change.week :].sum(axis=1).tolist()
            assert result["refits"][name] == life.planner.refitted
            # Before it, nothing is different.
            before = lives.of(name)
            assert np.array_equal(
                life.log.ordered[:, : change.week + 1], before.log.ordered[:, : change.week + 1]
            )
            assert not np.array_equal(life.log.sold, before.log.sold)


def test_what_was_noticed_is_counted_beside_what_goes_off_anyway(
    lives: Lives, study: Study, changed: dict[str, dict[str, Any]]
) -> None:
    for kind, result in changed.items():
        change = Change(kind, 2)
        world = Lives(change.applied(study))
        assert set(result["alarms"]) == {
            f"{forecaster}/floor/share/from-{start:.1f}"
            for forecaster in ("trees", "average")
            for start in STARTS
        }
        name, week = "average/floor/share/from-1.5", change.week
        found = result["alarms"][name]
        with_, without = (one.mornings(name) for one in (world, lives))
        assert found["rows"] == np.flatnonzero(with_.seen[:, week]).tolist()
        assert np.array_equal(with_.seen[:, week], without.seen[:, week])
        for what in (*NUMBERS, "together"):
            levels = SETTINGS.alarms["average"].together
            levels = levels if what == "together" else {what: levels[what]}
            later = [
                {a.row for a in one.alarms(levels) if week < a.since <= week + 13}
                & set(np.flatnonzero(one.seen[:, week]).tolist())
                for one in (with_, without)
            ]
            part = found["numbers"][what]
            assert [part["noticed"], part["without"]] == [sorted(rows) for rows in later]
            for kinds, one, those in zip(
                (part["kinds"], part["kinds_without"]), (with_, without), later, strict=True
            ):
                soon = [a for a in one.alarms(levels) if week < a.since <= week + 13]
                assert kinds == dict(Counter(a.kind for a in soon if a.row in those))
                assert sum(kinds.values()) == len(those)
            size = world.of(name).size(week)
            for share, rows in zip((part["units"], part["units_without"]), later, strict=True):
                whole = size[with_.seen[:, week]].sum()
                assert share == pytest.approx(size[sorted(rows)].sum() / whole, abs=1e-4)


# The whole step.


def test_it_plays_everything_once_and_shows_no_result(
    study: Study,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    some = [one for one in real_runs() if one[0] in ("average.none.share.from-1.0",)]
    monkeypatch.setattr(refits, "real_runs", lambda: some)
    assert play_all(study, tmp_path, draws=1) == 3
    said = capsys.readouterr().out.splitlines()
    assert [line.partition(": ")[2] for line in said] == [
        "average.none.share.from-1.0",
        "SIMULATED.thinned.draw-000",
        "SIMULATED.raised.draw-000",
    ]
    assert all(line.startswith("done in ") for line in said)
    files = {path.name: path.read_bytes() for path in tmp_path.glob("*.json")}
    assert set(files) == {f"{line.partition(': ')[2]}.json" for line in said}
    # Again: all is there, and nothing changes.
    assert play_all(study, tmp_path, draws=1) == 3
    assert capsys.readouterr().out == ""
    assert files == {path.name: path.read_bytes() for path in tmp_path.glob("*.json")}
    # Other code means other results.
    monkeypatch.setattr("eval.refits.code_digest", lambda: "other")
    monkeypatch.setattr("eval.measure.code_digest", lambda: "other")
    play_all(study, tmp_path, draws=1)
    assert len(capsys.readouterr().out.splitlines()) == 3


def test_three_processes_share_the_work() -> None:
    jobs = list(range(20))
    parts = [share_of(jobs, f"{k}/3") for k in (1, 2, 3)]
    assert sorted(job for part in parts for job in part) == jobs
    assert max(map(len, parts)) - min(map(len, parts)) <= 1
    assert share_of(jobs, "") == jobs
    for wrong in ("0/3", "4/3", "x", "1/0"):
        with pytest.raises(ValueError, match="part"):
            share_of(jobs, wrong)
