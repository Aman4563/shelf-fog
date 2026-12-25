"""The trials of how far the share of empty shelves should look back. All shops here are made up."""

import json
import re
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from support import look_back
from support.build import log_of
from support.look_back import (
    YEARS,
    by_the_highest,
    filled,
    levels,
    needed,
    noticed,
    plays,
    rates,
    shelves,
)
from support.planners import SETTINGS
from support.studies import made_up, use_test_settings

from eval import pack
from eval.alarms import choose
from eval.periods import TUNE, VALIDATE
from eval.studies import Study
from shelffog.level import STARTS


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    monkeypatch.setattr(look_back, "read_settings", lambda: SETTINGS)


@pytest.fixture(scope="module")
def study() -> Study:
    return made_up(size=240, weeks=VALIDATE.periods, seed=3)


def test_how_many_sold_out_weeks_pass_a_level_by_hand() -> None:
    """If half of the weeks are planned to sell out, n of n lie sqrt(n) above that."""
    assert needed(0.5, 2.99, 9) == (9, 9)
    # Of 26 weeks, 13 are planned, with a usual miss of sqrt(26) / 2 = 2.55 weeks.
    assert needed(0.5, 2.99, 26) == (9, 21)
    assert needed(0.5, 3.0, 9) is None


def test_the_alarms_of_shelves_that_sold_out_all_the_time_by_hand() -> None:
    """One row always sells out, one all but once, in week 30, and one every other week."""
    empty = np.ones((3, 45), np.bool_)
    empty[1, 30] = empty[2, ::2] = False
    log = log_of(np.ones((3, 45), np.int64), empty)
    done = dict.fromkeys(STARTS, (log, np.full((3, 45), 3.0)))
    # With 6 weeks, the first row goes off on the mornings of the weeks 8, 21 and 34, and the second
    # one on those of 8, 21 and 37. What counts begins with week 27.
    assert by_the_highest("average", done, 6) == [2, 2, 2]
    # With 26 weeks, both go off in week 26, and then only the first one, in week 39.
    assert by_the_highest("average", done, 26) == [1, 1, 1]


def test_how_often_a_row_has_the_whole_look_back_behind_it_by_hand() -> None:
    """One row is open from the first week on, and one from week 20 on."""
    log = log_of(np.ones((2, 45), np.int64))
    opened = np.arange(46) >= np.array([[0], [20]])
    done = {1.0: (replace(log, open=opened), np.where(opened[:, :-1], 3.0, np.nan))}
    # Of the 18 mornings from week 27 on, the first row is watched on all. The second one has 6
    # forecasts that can be judged from week 28 on, so on 17, and 13 weeks from week 33 on.
    assert filled(done, 13) == pytest.approx((18 + 12) / (18 + 17))
    assert filled(done, 26) == pytest.approx(18 / (18 + 17))
    assert filled(done, 52) == 0


def test_the_levels_are_those_of_the_step_or_none_if_a_side_stays_mute(study: Study) -> None:
    done = plays(study, TUNE, "average")
    assert levels(study, "average", done, 26) == choose(study, "average", SETTINGS)[0]
    assert levels(study, "average", done, 6) is None


def test_a_shelf_that_always_sells_out_is_noticed_and_a_usual_one_is_not() -> None:
    usual, often, always = (shelves(chance, 0.3) for chance in (0.3, 0.9, 1.0))
    found = [noticed(log, 0.3, 6.4, 26) for log in (usual, often, always)]
    assert found[0] < 0.001 and 0.5 < found[1] < 1 and found[2] == 1
    # In the first half year, all shelves empty as planned.
    assert np.array_equal(usual.ended_empty[:, :26], always.ended_empty[:, :26])
    assert always.ended_empty[:, 26:].sum() == (~always.not_observed[:, 26:]).sum()


def test_the_alarms_of_two_years_by_the_levels_of_the_first(study: Study) -> None:
    done = plays(study, VALIDATE, "average")
    # The year after it changes no level.
    assert levels(study, "average", done, 26) == choose(study, "average", SETTINGS)[0]
    found = rates(study, "average", done, 26)
    assert found is not None and set(found) == set(YEARS)
    before, after = (found[year] for year in YEARS)
    # Of "empty" alone and of all four, per 100 rows. The levels allow 5 in the first year.
    assert 0 < before[0] <= before[1] <= 5 and 0 <= after[0] <= after[1]
    assert rates(study, "average", done, 6) is None


def test_the_record_says_what_it_was_made_from_and_the_log_shows_nothing_of_it(
    study: Study,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    played = []

    def noted(one: Study, span: object, forecaster: str) -> look_back.Plays:
        played.append((one.name, span))
        return plays(one, span, forecaster)

    monkeypatch.setattr(look_back, "plays", noted)
    monkeypatch.setattr(look_back, "WATCHED", ("average",))
    monkeypatch.setattr(look_back, "ALL", (6, 26))
    monkeypatch.setattr(look_back, "SOME", (6, 26))
    monkeypatch.setattr(look_back, "SPREADS", (0.5,))
    monkeypatch.setattr(look_back, "loader", lambda cache: lambda name: study)
    invented = made_up(name="invented", size=240, weeks=VALIDATE.periods, seed=4)
    monkeypatch.setattr(look_back, "shop", lambda seed, spread: invented)
    monkeypatch.setattr(sys, "argv", ["", "--shops", "1", "--results", str(tmp_path)])
    assert look_back.main() == 0

    # Of the real sales, only the tuning year is played.
    assert played == [("vn2", TUNE), ("invented", VALIDATE)]
    record = json.loads((tmp_path / "look-back.json").read_text())
    monkeypatch.setitem(pack.OPEN, "vn2", study.digest)
    assert pack.refusal(record, "look-back") is None

    mute, found = record["tuning_year"]
    assert set(mute) == {"forecaster", "weeks", "filled", "by_the_highest", "level"}
    assert mute["filled"] > found["filled"] > 0
    assert (mute["weeks"], mute["level"]) == (6, None) and sum(mute["by_the_highest"]) > 0
    chosen, counts = choose(study, "average", SETTINGS)
    assert (found["weeks"], found["level"]) == (26, chosen.together["empty"][1])
    assert found["alarms"] == counts["alarms"]["together"]
    assert sum(found["by_empty"]) <= sum(found["alarms"])
    in_a_row, of_all = found["sold_out_in_a_row"], found["sold_out_of_all"]
    assert 0 < in_a_row <= of_all <= 26

    (simulated,) = record["simulated_shelves"]
    assert simulated["weeks"] == 26 and list(simulated["noticed"]) == ["0.5", "0.8", "0.9", "1.0"]
    first, second = record["made_up_shops"]
    assert (first["weeks"], first["per_100_rows"]) == (6, None)
    assert (second["spread"], second["shop"], second["weeks"]) == (0.5, 1, 26)
    assert set(second["per_100_rows"]) == set(YEARS)

    printed = capsys.readouterr().out.replace(str(tmp_path), "")
    assert "average" in printed and not re.search(r"\d", printed)
