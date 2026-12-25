"""The levels at which a number raises an alarm. All sales here are made up."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from support.planners import SETTINGS
from support.studies import made_up, use_test_settings

from eval import alarms
from eval.alarms import (
    Mornings,
    choose,
    counted,
    level_for,
    look,
    mute,
    numbers_of,
    played,
    raised,
    usual_miss,
)
from eval.periods import TUNE
from eval.studies import Study, StudyError
from shelffog.level import STARTS
from shelffog.monitor import CENSORED, EMPTY, FALSE_ALARMS, IN_STOCK, SALES, Usual, Watch, monitors
from shelffog.planner import LevelPlanner
from shelffog.settings import AlarmSettings, read_settings
from shelffog.shop import replay_with_notes

NAMES = (SALES, IN_STOCK, EMPTY, CENSORED)


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    monkeypatch.setattr("eval.alarms.read_settings", lambda: SETTINGS)


def test_after_an_alarm_a_row_rests_for_13_mornings() -> None:
    beyond = np.zeros((2, 30), np.bool_)
    beyond[0], beyond[1, [3, 10, 16, 20]] = True, True
    assert [np.flatnonzero(row).tolist() for row in raised(beyond)] == [[0, 13, 26], [3, 16]]


def test_a_level_is_the_lowest_that_raises_no_more_than_allowed() -> None:
    never = -np.inf  # where a row isn't watched
    drift = np.array([[0.0, 5.0], [4.0, 0.0], [0.0, 3.0], [2.0, 2.0], [never, -9.0]])
    for allowed, level in ((0.5, 5.0), (1, 4.0), (2.9, 3.0), (3, 2.0), (4, 0.0)):
        assert level_for(drift, 0, allowed) == level
        assert raised(drift > level).sum() <= allowed


def test_a_level_is_rounded_so_that_it_raises_no_more_alarms() -> None:
    drift = np.array([[1.23456], [1.2349]])
    assert level_for(drift, 0, 1) == 1.235


def test_a_lower_level_that_happens_to_raise_fewer_is_not_taken() -> None:
    """The rest after an early alarm can hide later ones. That doesn't make a level a better one."""
    drift, first = np.zeros((1, 21)), 7
    drift[0, [5, 7, 20]] = 1.0, 3.0, 2.0
    counts = [int(raised(drift > level)[:, first:].sum()) for level in (2.5, 1.5, 0.5)]
    assert counts == [1, 2, 1]
    assert level_for(drift, first, 1) == 2.0


def test_how_far_a_forecast_usually_misses() -> None:
    """The scale and the power that the made-up misses were drawn with nearly come out again.

    The scale is a little high, because the mean square leans to the larger forecasts of a size. The
    levels are set afterwards, in the same units, so that doesn't matter.
    """
    rng = np.random.default_rng(1)
    forecast = np.exp(rng.uniform(np.log(0.3), np.log(200), 40_000))
    missed = rng.normal(0, Usual(0.65, 0.8)(forecast))
    found = usual_miss(forecast, missed)
    assert found.scale == pytest.approx(0.65, rel=0.05)
    assert found.power == pytest.approx(0.8, abs=0.02)
    # A few huge forecasts can't bend it, because sizes with fewer than 200 forecasts are left out.
    more = usual_miss(np.append(forecast, [5000.0] * 199), np.append(missed, [0.001] * 199))
    assert more == found


@pytest.fixture(scope="module")
def study() -> Study:
    return made_up(size=240, seed=3)


@pytest.fixture(scope="module")
def chosen(study: Study) -> tuple[AlarmSettings, dict[str, object]]:
    with pytest.MonkeyPatch.context() as patch:
        use_test_settings(patch)
        return choose(study, "average", SETTINGS)


def runs(study: Study, usual: Usual) -> list[Mornings]:
    made = numbers_of("average", SETTINGS, usual)
    done = [played(study, "average", start) for start in STARTS]
    return [look(log, issued, made, 0, first=27) for log, issued in done]


def test_the_mornings_say_what_a_watch_would_have_said(
    study: Study, chosen: tuple[AlarmSettings, dict[str, object]]
) -> None:
    """The levels are tried on tables of drifts. A shop looks at one morning after another."""
    settings, went_off = chosen[0], 0
    for start, found in zip(STARTS, runs(study, settings.usual), strict=True):
        shop, log = study.open(TUNE, 10, all_sales_shown=False)
        done = replay_with_notes(shop, f"average/floor/share/from-{start:.1f}", log)
        assert isinstance(done.planner, LevelPlanner)
        for names, levels in [
            *(([name], {name: settings.alone[name]}) for name in NAMES),
            (list(NAMES), settings.together),
        ]:
            made = monitors(3, SETTINGS.targets["average"][10], settings.usual, 0.5)
            watch = Watch([one for one in made if one.name in names], levels)
            seen, rows = [], []
            for t in range(TUNE.periods):
                seen += watch.look(done.log.until(t), done.planner.issued[:, :t])
                rows.append(watch.rows)
            assert seen == found.alarms(levels)
            went_off += len(seen)
            assert raised(found.beyond(levels)).sum() == len(seen)
            assert rows == found.seen.sum(axis=0).tolist()
    assert went_off > 50


def test_the_levels_allow_5_false_alarms_in_100_rows_and_a_year(
    study: Study, chosen: tuple[AlarmSettings, dict[str, object]]
) -> None:
    settings, _ = chosen
    found = runs(study, settings.usual)
    # The scored weeks of the tuning year, for every row that is watched by then.
    years = sum(int(one.seen[:, 27:].sum()) for one in found) / 52
    assert found[0].first == 27 and found[0].seen.shape == (240, 53)
    allowed = FALSE_ALARMS * years
    assert allowed > 3
    alone = {name: counted(found, {name: settings.alone[name]}) for name in NAMES}
    for name, count in {**alone, "together": counted(found, settings.together)}.items():
        assert allowed / 2 < count <= allowed, name
    # More was sold, less was sold: each side of a number gets half.
    for name in (SALES, IN_STOCK, CENSORED):
        low, high = settings.alone[name]
        assert low is not None and high is not None and low < 0 < high
        for side in ((low, None), (None, high)):
            assert counted(found, {name: side}) <= allowed / 2
    assert settings.alone[EMPTY][0] is settings.together[EMPTY][0] is None


def test_all_four_together_get_farther_levels(
    chosen: tuple[AlarmSettings, dict[str, object]],
) -> None:
    """Four numbers have more chances to be wrong, and the shop gets no more false alarms."""
    settings, _ = chosen
    for name in NAMES:
        for one, all_four in zip(settings.alone[name], settings.together[name], strict=True):
            if one is not None and all_four is not None:
                assert abs(all_four) >= abs(one)
    assert settings.together != settings.alone


def test_a_side_that_no_row_passes_is_mute() -> None:
    """Three rows on two mornings, and nobody watches the last row."""
    drifts = {SALES: np.array([[-2.0, 1.0], [0.0, 3.0], [-9.0, 9.0]]), EMPTY: np.array([[5.0]] * 3)}
    run = Mornings(np.array([[True, True], [True, True], [False, False]]), drifts, first=1)
    assert mute([run], {SALES: (-1.9, 2.9), EMPTY: (None, 4.9)}) == []
    # The first morning comes before those that count, and shows all the same what is in reach.
    assert mute([run], {SALES: (-2.0, 2.9), EMPTY: (None, 4.9)}) == ["sales, too low"]
    assert mute([run], {SALES: (-1.9, 3.0), EMPTY: (None, 5.0)}) == [
        "sales, too high",
        "empty, too high",
    ]
    # One run in which a level is passed is enough.
    more = replace(run, drifts=drifts | {EMPTY: np.array([[6.0]] * 3)})
    assert mute([run, more], {EMPTY: (None, 5.0)}) == []


def test_levels_with_a_mute_side_are_refused(
    study: Study,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Over 7 weeks, "empty" has a level of its own here, but none that it can reach among four.

    The real shop had the same over 13 weeks.
    """
    monkeypatch.setattr("shelffog.monitor.EMPTY_WINDOW", 7)
    with pytest.raises(StudyError, match=r"average, together: .* empty, too high"):
        choose(study, "average", SETTINGS)
    file = tmp_path / "settings.json"
    file.write_text("{}")
    monkeypatch.setattr(alarms, "loader", lambda cache: lambda name: study)
    monkeypatch.setattr(alarms, "FILE", file)
    monkeypatch.setattr("sys.argv", ["alarms.py", "--results", str(tmp_path / "out")])
    assert alarms.main() == 2
    assert "empty, too high" in capsys.readouterr().err
    assert file.read_text() == "{}" and not (tmp_path / "out").exists()


def test_nothing_after_the_tuning_year_matters() -> None:
    longer = made_up(size=240, weeks=TUNE.periods + 40, seed=3)
    sold = longer.sold.copy()
    sold[:, TUNE.periods :] = 77
    assert (
        choose(longer, "average", SETTINGS)
        == choose(replace(longer, sold=sold), "average", SETTINGS)
        == choose(longer, "average", SETTINGS)
    )


def test_the_step_writes_its_levels_and_keeps_the_other_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"window": 9, "spread": 0.5}))
    small = made_up(size=240, seed=3)
    monkeypatch.setattr(alarms, "loader", lambda cache: lambda name: small)
    monkeypatch.setattr(alarms, "FILE", file)
    monkeypatch.setattr("sys.argv", ["alarms.py", "--results", str(tmp_path / "out")])
    assert alarms.main() == 0
    found = read_settings(file)
    assert (found.window, found.spread) == (9, 0.5)
    assert set(found.alarms) == {"trees", "average"}
    assert found.alarms["average"] == choose(small, "average", SETTINGS)[0]
    # What it was chosen by lies beside it, and says which sales and which weeks it is about.
    kept = json.loads((tmp_path / "out" / "alarms.json").read_text())
    assert (kept["study"], kept["sales"], kept["span"]) == ("vn2", small.digest, "tune")
    assert (kept["scored_from"], kept["scored_to"]) == ("2021-10-18", "2022-04-11")
    for name in ("trees", "average"):
        part = kept["found"][name]
        assert part["allowed"] == pytest.approx(0.05 * part["row_years"], abs=0.01)
        assert set(part["alarms"]) == {*NAMES, "together"}
        for counts in part["alarms"].values():
            assert len(counts) == 3 and sum(counts) <= part["allowed"]
    # The log is open to everyone.
    said = capsys.readouterr().out
    assert "alarm" in said and not any(char.isdigit() for char in said)
