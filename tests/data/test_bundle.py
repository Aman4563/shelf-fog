"""The small data files of the browser page: made again from the pinned sales, and compared."""

import hashlib
import json
import os
from collections.abc import Callable
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from unittest.mock import patch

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
from shelffog.shop import Shop, replay_with_notes

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache"
BUNDLE = ROOT / "web" / "bundle"
FIRST = date(2022, 10, 17)

# Units left over and missed on all shelves that opened on the first morning. Separate code worked
# them out from the raw sales before this script did.
OPENED = {
    "sameOrder": (116_165, 10_360),
    "planners": {"none": (93_232, 8_386), "floor": (93_755, 8_161), "all-sales": (94_818, 7_847)},
    "withoutSeason": {
        "none": (47_407, 13_089),
        "floor": (49_436, 12_570),
        "all-sales": (57_479, 10_957),
    },
}


@pytest.fixture(scope="module")
def study() -> Study:
    if not (CACHE / "vn2").exists() and not os.environ.get("CI"):
        pytest.skip("run 'shelffog fetch vn2' first")
    return weekly_study(load_vn2(CACHE, last=LAST_OPEN))


Run = Callable[[str, int], tuple[Shop, LevelPlanner, list[Floats]]]


@pytest.fixture(scope="module")
def run(study: Study) -> Run:
    """All 599 rows run by one of the planners, with the season that it saw on each morning."""

    @cache
    def play(view: str, lost: int) -> tuple[Shop, LevelPlanner, list[Floats]]:
        used: list[Floats] = []

        def noting(history: History) -> Floats:
            used.append(season(history))
            return used[-1]

        shop, log = study.open(GAME, lost, view == "all-sales")
        with patch("shelffog.forecast.season", noting):
            planner = replay_with_notes(shop, PLANNERS[view], log).planner
        assert isinstance(planner, LevelPlanner)
        return shop, planner, used

    return play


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
    study: Study, run: Run, view: str, lost: int
) -> None:
    _, planner, used = run(view, lost)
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


def pair(units: dict[str, int]) -> tuple[int, int]:
    return units["left"], units["missed"]


def test_the_sums_of_the_first_morning_are_those_that_other_code_found(study: Study) -> None:
    opened = read("study.json")["opened"]
    shop, _ = study.open(GAME, LOST[0], all_sales_shown=False)
    assert opened["shelves"] == shop.open_now.sum() == 573
    assert pair(opened["sameOrder"]) == OPENED["sameOrder"]
    for part in ("planners", "withoutSeason"):
        assert {view: pair(units) for view, units in opened[part].items()} == OPENED[part]


@pytest.mark.parametrize("lost", LOST)
@pytest.mark.parametrize("view", PLANNERS)
def test_the_sums_cost_what_the_study_counts(study: Study, run: Run, view: str, lost: int) -> None:
    # A shelf can hold goods in a week without a record. The study charges nothing for them.
    left, missed = pair(read("study.json")["opened"]["planners"][view])
    shop, _, _ = run(view, lost)
    first = study.open(GAME, lost, all_sales_shown=False)[0].open_now
    ledger = shop.ledger()
    assert 2 * left + lost * missed == ledger.cost[first].sum()
    assert left < ledger.left[first].sum()


def by_hand(study: Study, view: str | None, levels: list[float]) -> tuple[Floats, Floats]:
    """Units left over and missed on each row of the study, if it was open on the first morning.

    A planner that expects no season is written anew here. Without a view, each shelf orders what it
    sold in an average week before the game.
    """
    first = study.past(GAME)
    counts = live(study.sold, study.no_record)
    record = study.sold.astype(np.float64)
    stock = opening_stock(study.sold, study.no_record, np.full(len(study.rows), first), VN2)
    shelf, (soon, later) = stock.shelf[:, 0], stock.transit.T
    left, missed = np.zeros(len(study.rows)), np.zeros(len(study.rows))
    for week, level in enumerate(levels):
        now = first + week
        past = zip(record[:, :now], counts[:, :now], strict=True)
        mean = np.array([sold[used][-26:].mean() if used.any() else 0 for sold, used in past])
        order = np.rint(np.maximum(3 * level * mean - shelf - soon - later, 0))
        if view is None:
            order = stock.transit[:, 0]
        start, wanted = shelf + soon, study.sold[:, now]
        sold = np.minimum(start, wanted)
        shelf, soon, later = start - sold, later, order
        seen = ~study.no_record[:, now]
        left += shelf * seen
        missed += wanted - sold
        if view != "all-sales":
            emptied = seen & (shelf == 0)
            record[:, now] = np.where(emptied & (view == "floor"), np.maximum(sold, mean), sold)
    opened = study.open(GAME, LOST[0], all_sales_shown=False)[0].open_now
    return left * opened, missed * opened


def test_the_same_order_every_week_by_hand(study: Study) -> None:
    left, missed = by_hand(study, None, [1.0] * GAME.periods)
    assert pair(read("study.json")["opened"]["sameOrder"]) == (left.sum(), missed.sum())


@pytest.mark.parametrize("view", PLANNERS)
def test_a_planner_that_expects_no_season_by_hand(study: Study, view: str) -> None:
    found = read("study.json")
    left, missed = by_hand(study, view, found["planners"][view]["levels"])
    assert pair(found["opened"]["withoutSeason"][view]) == (left.sum(), missed.sum())
    at = {row.id: i for i, row in enumerate(study.rows)}
    assert sorted(found["withoutSeason"]) == sorted(read("shop.json")["rows"])
    for name, planners in found["withoutSeason"].items():
        assert pair(planners[view]) == (left[at[name]], missed[at[name]]), name


def test_the_method_gives_the_bills_of_the_opening_shelf(study: Study, run: Run) -> None:
    text = " ".join((ROOT / "docs" / "method.md").read_text(encoding="utf-8").split())
    at = [row.id for row in study.rows].index("4-124")
    left, missed = by_hand(study, None, [1.0] * GAME.periods)
    same = (2 * left[at] + LOST[0] * missed[at]) / 10
    paid = [run(view, LOST[0])[0].ledger().cost[at].sum() / 10 for view in PLANNERS]
    assert (
        f"the same order every week costs €{same:.2f} and the planners €{min(paid):.2f} to "
        f"€{max(paid):.2f}, with a missed sale at €1."
    ) in text


def test_the_method_gives_the_sums_of_the_data_file() -> None:
    found, text = read("study.json"), (ROOT / "docs" / "method.md").read_text(encoding="utf-8")
    opened, seen = found["opened"], " ".join(text.split())

    def euros(units: dict[str, int], lost: int) -> float:
        return (2 * units["left"] + lost * units["missed"]) / 10

    for lost in LOST:
        ways = [opened["sameOrder"], *(opened["planners"][view] for view in PLANNERS)]
        flat = [opened["withoutSeason"][view] for view in PLANNERS]
        for row in (ways, flat):
            cells = [f"€{euros(units, lost):,.0f}" for units in row]
            assert f"| €{lost / 10:.2f} | {' | '.join(cells)} |" in seen
    assert f"on all {opened['shelves']} shelves that opened on 17 October 2022" in seen
    here = found["withoutSeason"]["4-124"]
    none, floor, everything = (f"€{euros(here[view], LOST[0]):.2f}" for view in PLANNERS)
    assert f"On 4-124 they would have paid {none}, {floor} and {everything} at €1." in seen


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
    assert "The sums over 573 rows" in about["changes"]
