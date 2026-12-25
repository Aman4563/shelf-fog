"""The weekly run from a shop's own log. The shops here are made up."""

import json
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from support.planners import SETTINGS
from support.studies import SHORT, made_up, use_test_settings
from typer.testing import CliRunner

from eval.periods import VALIDATE
from eval.shop_log import write
from shelffog import batch
from shelffog.batch import PLANNER, BatchError, read_log, run, save_log
from shelffog.cli import app
from shelffog.planner import LevelPlanner
from shelffog.registry import fingerprint
from shelffog.shop import Replayed, replay_with_notes

FIRST, LAST = date(2021, 4, 12), date(2021, 10, 4)  # of 26 weeks


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)
    monkeypatch.setattr("shelffog.batch.read_settings", lambda: SETTINGS)


def played(size: int = 24, seed: int = 6) -> Replayed:
    """A made-up shop that a planner of the roster has run for 26 weeks."""
    study = made_up(size=size, seed=seed)
    shop, log = study.open(SHORT, 10, all_sales_shown=False)
    return replay_with_notes(shop, PLANNER, log)


def weeks(folder: Path) -> dict[str, dict[str, Any]]:
    return {path.stem: json.loads(path.read_text()) for path in sorted(folder.glob("*.json"))}


def test_a_log_comes_back_as_it_was(tmp_path: Path) -> None:
    log = played().log
    save_log(tmp_path / "log.json", log, 0, "MADE UP")
    again, first = read_log(tmp_path / "log.json")
    assert fingerprint(again) == fingerprint(log) and first == 0
    assert json.loads((tmp_path / "log.json").read_text())["what"] == "MADE UP"


def test_one_file_per_week_with_the_orders_of_that_morning(tmp_path: Path) -> None:
    """They are what the planner ordered when it ran the shop itself."""
    done = played()
    assert isinstance(done.planner, LevelPlanner)
    assert run(done.log, 0, date(2021, 9, 27), tmp_path) == 25
    found = weeks(tmp_path)
    assert list(found) == [str(done.log.date_of(t)) for t in range(25)]
    for t, week in enumerate(found.values()):
        assert week["week"] == str(done.log.date_of(t)) and week["planner"] == PLANNER
        assert list(week["orders"].values()) == done.log.ordered[:, t].tolist()
        assert list(week["orders"]) == [row.id for row in done.log.rows]
        assert week["level"] == done.planner.levels[t]
        assert week["learned_anew"] is (t in done.planner.refitted) is (t % 13 == 0)
    assert sum(sum(week["orders"].values()) for week in found.values()) > 100


def test_the_next_order_can_be_asked_for_too(tmp_path: Path) -> None:
    """The log ends with a Sunday evening. The order for Monday is not in it yet."""
    log = played().log
    assert log.date_of(log.now) == date(2021, 10, 11)
    assert run(log, 0, date(2021, 10, 11), tmp_path) == 27
    assert sum(weeks(tmp_path)["2021-10-11"]["orders"].values()) > 0


def test_each_week_names_its_version(tmp_path: Path) -> None:
    log = played().log
    run(log, 0, FIRST, tmp_path)
    run(log, 0, LAST, tmp_path)
    found = weeks(tmp_path)
    versions = {json.dumps(week["version"]) for week in found.values()}
    assert len(versions) == 1
    assert set(json.loads(versions.pop())) == {"package", "code", "settings", "libraries"}
    # The log grows by a week, so each file was made from another one.
    assert len({week["log"] for week in found.values()}) == len(found)
    assert found["2021-06-07"]["log"] == fingerprint(log.until(8))[:16]


def test_a_second_call_gives_the_same_again(tmp_path: Path) -> None:
    log = played().log
    assert run(log, 0, date(2021, 8, 2), tmp_path) == 17
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in tmp_path.iterdir()}
    assert run(log, 0, date(2021, 8, 2), tmp_path) == 0
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.iterdir()} == before
    # A later date adds weeks and leaves the others alone.
    assert run(log, 0, date(2021, 8, 9), tmp_path) == 1
    assert {path: before.get(path) for path in tmp_path.iterdir() if path in before} == before


def test_a_week_depends_on_nothing_that_came_later(tmp_path: Path) -> None:
    log = played().log
    run(log, 0, date(2021, 9, 27), tmp_path / "long")
    run(log.until(24), 0, date(2021, 9, 27), tmp_path / "short")
    found = weeks(tmp_path / "long")
    assert found == weeks(tmp_path / "short") and len(found) == 25
    assert any(week["alarms"] for week in found.values())


def test_an_alarm_names_its_row_and_what_it_suspects(tmp_path: Path) -> None:
    log = played().log
    run(log, 0, LAST, tmp_path)
    alarms = [alarm for week in weeks(tmp_path).values() for alarm in week["alarms"]]
    assert alarms and {alarm["row"] for alarm in alarms} <= {row.id for row in log.rows}
    assert {alarm["suspects"] for alarm in alarms} <= {"demand_fell", "demand_rose", "shelf_hides"}


@pytest.mark.parametrize("change", ["code", "settings", "log", "file"])
def test_a_week_that_would_come_out_differently_is_not_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    log, second = played().log, tmp_path / "2021-04-19.json"
    run(log, 0, date(2021, 4, 26), tmp_path)
    if change in ("code", "settings"):
        monkeypatch.setattr(batch, f"_{change}", lambda: "another")
    elif change == "log":
        log = replace(log, sold=np.where(np.arange(log.now) == 0, log.sold + 1, log.sold))
    else:
        second.write_text(second.read_text().replace("2021", "2022"))
    before = {path: path.read_bytes() for path in tmp_path.iterdir()}
    with pytest.raises(BatchError, match="Nothing was overwritten"):
        run(log, 0, date(2021, 5, 3), tmp_path)
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == before


@pytest.mark.parametrize(
    ("until", "planner", "words"),
    [
        (date(2021, 10, 18), PLANNER, "2021-04-12 to 2021-10-11"),
        (date(2021, 4, 11), PLANNER, "2021-04-12 to 2021-10-11"),
        (LAST, "YARDSTICK trees/all-sales/share/from-1.0", "no shop can run"),
        (LAST, "nobody", "no shop can run"),
    ],
)
def test_what_can_t_be_done_is_said(tmp_path: Path, until: date, planner: str, words: str) -> None:
    with pytest.raises(BatchError, match=words):
        run(played().log, 0, until, tmp_path / "out", planner)
    assert not (tmp_path / "out").exists()


def test_a_planner_without_alarm_levels_says_so(tmp_path: Path) -> None:
    run(played().log, 0, FIRST, tmp_path, "tsb/drop/share/from-1.5")
    assert weeks(tmp_path)["2021-04-12"]["alarms"] is None


@pytest.mark.parametrize(
    ("name", "value", "words"),
    [
        ("sold", [[-1] * 26] * 24, "sold"),
        ("ordered", [[0] * 25] * 24, "ordered"),
        ("shelf", None, "shelf"),
        ("nothing_to_sell", [[1] * 26] * 24, "empty"),
        ("first_order", 27, "first_order"),
    ],
)
def test_a_log_that_can_t_be_is_refused(
    tmp_path: Path, name: str, value: object, words: str
) -> None:
    path = tmp_path / "log.json"
    save_log(path, played().log, 0, "MADE UP")
    found = json.loads(path.read_text())
    del found[name]
    path.write_text(json.dumps(found if value is None else found | {name: value}))
    with pytest.raises(BatchError, match=words):
        read_log(path)


def test_orders_from_before_the_first_one_are_refused(tmp_path: Path) -> None:
    """Else they would be dropped without a word."""
    log = played().log
    save_log(tmp_path / "log.json", log, 0, "MADE UP")
    text = (tmp_path / "log.json").read_text().replace('"first_order": 0', '"first_order": 20')
    (tmp_path / "log.json").write_text(text)
    with pytest.raises(BatchError, match="before the first order"):
        read_log(tmp_path / "log.json")


def test_a_yardstick_has_no_shop_log(tmp_path: Path) -> None:
    study = made_up()
    _, log = study.open(SHORT, 10, all_sales_shown=True)
    with pytest.raises(BatchError, match="all sales"):
        save_log(tmp_path / "log.json", log, 0, "MADE UP")


def test_the_log_of_a_simulated_shop_says_what_it_is(tmp_path: Path) -> None:
    study = made_up(weeks=VALIDATE.periods)
    write(study, tmp_path / "log.json")
    what = json.loads((tmp_path / "log.json").read_text())["what"]
    assert "a SIMULATED shop" in what and "CC-BY-4.0" in what
    log, first = read_log(tmp_path / "log.json")
    assert (log.date_of(first), log.date_of(log.now - 1)) == (FIRST, date(2023, 4, 10))
    # It holds the shop's own sales, which are lower than what was wanted.
    assert (log.sold <= study.sold).all() and log.sold.sum() < study.sold.sum()


# The command.


def test_the_command_writes_the_weeks_and_says_where(tmp_path: Path) -> None:
    save_log(tmp_path / "log.json", played().log, 0, "MADE UP")
    words = ["run", "--until", "2021-05-03", "--log", str(tmp_path / "log.json")]
    words += ["--out", str(tmp_path / "weeks")]
    for new in (4, 0):
        result = CliRunner().invoke(app, words)
        assert result.exit_code == 0, result.output
        assert f"{new} new weeks" in result.output and "MADE UP" in result.output
        assert len(weeks(tmp_path / "weeks")) == 4


def test_the_command_says_how_to_get_a_log(tmp_path: Path) -> None:
    words = ["run", "--until", "2021-05-03", "--log", str(tmp_path / "none.json")]
    result = CliRunner().invoke(app, words)
    assert result.exit_code == 1 and "eval/shop_log.py" in result.output
    result = CliRunner().invoke(app, ["run"])
    # On GitHub's machines the text is coloured, in the middle of the option too.
    assert result.exit_code == 2 and "--until" in re.sub(r"\x1b\[[\d;]*m", "", result.output)
