"""The small data files of the browser page: made again from the pinned sales, and compared."""

import hashlib
import json
import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from eval.opening import live, opening_stock
from eval.periods import LAST_OPEN, WEEK
from eval.studies import Study, weekly_study
from scripts.make_bundle import GAME, PLANNERS, build
from shelffog.data import Row, load_vn2
from shelffog.forecast import season
from shelffog.planner import LevelPlanner
from shelffog.repair import Floats, History
from shelffog.rules import VN2
from shelffog.settings import LOST
from shelffog.shop import replay_with_notes

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache"
BUNDLE = ROOT / "web" / "bundle"
FIRST = date(2022, 10, 17)


@pytest.fixture(scope="module")
def study() -> Study:
    if not (CACHE / "vn2").exists() and not os.environ.get("CI"):
        pytest.skip("run 'shelffog fetch vn2' first")
    return weekly_study(load_vn2(CACHE, last=LAST_OPEN))


def read(name: str) -> dict:
    return json.loads((BUNDLE / name).read_text(encoding="utf-8"))


def test_the_files_are_what_the_script_makes(study: Study) -> None:
    made = build(CACHE)
    assert sorted(made) == sorted(path.name for path in BUNDLE.iterdir())
    for name, text in made.items():
        assert (BUNDLE / name).read_text(encoding="utf-8") == text, name


def test_the_rows_follow_the_rule(study: Study) -> None:
    shop = read("shop.json")
    first = (FIRST - study.start) // timedelta(weeks=1)
    weeks = slice(first, first + 26)
    assert study.start + timedelta(weeks=weeks.stop - 1) == LAST_OPEN
    alive = live(study.sold, study.no_record)[:, :first]
    enough = alive.sum(axis=1) >= 52
    eligible = np.flatnonzero(enough & ~study.no_record[:, weeks].any(axis=1))
    mean = np.where(alive, study.sold[:, :first], 0).sum(axis=1) / np.maximum(alive.sum(axis=1), 1)
    ranked = sorted(eligible, key=lambda i: (mean[i], study.rows[i].id))
    expected = []
    for quarter in np.array_split(ranked, 4):
        ids = [study.rows[i].id for i in quarter]
        expected += sorted(ids, key=lambda x: hashlib.sha256(f"11:{x}".encode()).digest())[:3]
    order = [row.id for row in study.rows]
    assert shop["rows"] == sorted(expected, key=order.index)
    assert len(shop["rows"]) == 12


def test_the_played_weeks_are_in_their_own_part(study: Study) -> None:
    shop, demand = read("shop.json"), read("demand.json")
    at = [[row.id for row in study.rows].index(name) for name in shop["rows"]]
    first = (FIRST - study.start) // timedelta(weeks=1)
    assert np.array_equal(shop["history"]["sold"], study.sold[at, :first])
    assert np.array_equal(shop["history"]["notObserved"], study.no_record[at, :first])
    assert np.array_equal(demand["wanted"], study.sold[at, first : first + 26])
    assert set(demand) == {"about", "wanted"}
    assert "wanted" not in shop
    stock = opening_stock(study.sold[at], study.no_record[at], np.full(12, first), VN2)
    assert shop["opening"]["shelf"] == stock.shelf[:, 0].tolist()
    assert shop["opening"]["transit"] == stock.transit.tolist()


@pytest.mark.parametrize("lost", LOST)
@pytest.mark.parametrize("view", PLANNERS)
def test_the_averages_give_each_morning_the_season_of_all_599_rows(
    study: Study, monkeypatch: pytest.MonkeyPatch, view: str, lost: int
) -> None:
    used: list[Floats] = []

    def noting(history: History) -> Floats:
        used.append(season(history))
        return used[-1]

    monkeypatch.setattr("shelffog.forecast.season", noting)
    shop, log = study.open(GAME, lost, view == "all-sales")
    planner = replay_with_notes(shop, PLANNERS[view], log).planner
    assert isinstance(planner, LevelPlanner)
    found = read("study.json")
    assert found["shelves"] == len(study.rows) == 599
    kept = found["planners"][view]
    assert kept["levels"] == planner.levels
    assert len(used) == GAME.periods
    before = study.past(GAME)
    assert len(kept["averages"]) == before + GAME.periods - 1  # The last week follows all orders.
    for week, factors in enumerate(used):
        # One row that sold the average has the season of them all.
        value = np.array([kept["averages"][: before + week]])
        row = (Row("1-1", 1, 1, {}),)
        one = History(row, study.start, WEEK, value, np.ones_like(value), value < 0)
        assert np.array_equal(season(one), factors), week


def test_the_settings_are_those_of_the_study() -> None:
    shop = read("shop.json")
    chosen = json.loads((ROOT / "src/shelffog/settings.json").read_text(encoding="utf-8"))
    assert shop["settings"] == {
        "window": chosen["window"],
        "startLevel": 1.5,
        "holdCost": 2,
        "lostSaleCosts": [10, 4, 2],
        "targets": chosen["targets"]["average"],
    }


def test_the_file_says_where_it_comes_from() -> None:
    for name in ("shop.json", "demand.json"):
        about = read(name)["about"]
        assert about["licence"] == "CC BY 4.0"
        assert "VN2" in about["source"] and "Vandeput" in about["credit"]
        assert about["seed"] == 11 and "quarter" in about["rule"]
    about = read("study.json")["about"]
    assert about["licence"] == "CC BY 4.0"
    assert "Vandeput" in about["credit"] and "average sales of all 599 rows" in about["changes"]
