import json
from dataclasses import replace
from pathlib import Path

import pytest
from support.build import DAY, MONDAY, WEEK, demand, open_log, units
from support.planners import SETTINGS

from shelffog import roster
from shelffog.forecast import CensoredTrees, CountTrees
from shelffog.level import LEVELS, STARTS, STEP
from shelffog.monitor import Usual
from shelffog.planner import LevelPlanner
from shelffog.roster import CALENDARS, LATE, WAYS, YARDSTICK, Entry, check_label, entries, name_of
from shelffog.rules import VN2, Stock
from shelffog.settings import Settings, read_settings
from shelffog.shop import Demand, Shop, replay
from shelffog.trigger import Calendar, Trigger

ALL = dict(entries(SETTINGS))


def test_every_combination_is_an_entry() -> None:
    # 4 forecasters, 4 views each, and 3 visible tuners from 3 starting levels, or 37 fixed levels.
    # One of them also learns anew at other times: 13 other calendars and 2 ways to go by alarms.
    # The final test runs 18 of them on 3 more calendars: 16 tuned ones, and 2 at each fixed level.
    # One of the tuned ones learns every 4 weeks as well.
    later = 3 * (16 * 3 + 2 * 37 + 3)
    assert len(ALL) == 4 * 4 * (3 * 3 + 37) + 3 * (13 + 2) + later
    assert {entry.every for entry in ALL.values()} == {WEEK}


def test_the_ways_to_learn_anew() -> None:
    """Of the trees with "floor" under "share", with a lost sale at one cost. Of nothing else."""
    found = {name: entry for name, entry in ALL.items() if name.endswith((*WAYS,))}
    assert {name.rpartition("/")[0] for name in found} == {
        f"trees/floor/share/from-{start:.1f}" for start in STARTS
    }
    assert {entry.lost for entry in found.values()} == {(10,)}
    assert {entry.family.rpartition("/")[2] for entry in found.values()} == {
        "calendars",
        "on-alarms",
        "at-every-alarm",
    }
    for way, wanted in (("every-4", (4, 0)), ("shifted-1", (13, 1)), ("shifted-12", (13, 12))):
        planner = found[f"trees/floor/share/from-2.0/{way}"].make(VN2)
        assert isinstance(planner, LevelPlanner) and isinstance(planner.refits, Calendar)
        assert (planner.refits.every, planner.refits.shift) == wanted
        assert planner.level == 2.0 and planner.tuner.target == 0.15  # type: ignore[attr-defined]
    for way, weeks in (("on-alarms", 13), ("at-every-alarm", 0)):
        one, two = (found[f"trees/floor/share/from-1.0/{way}"].make(VN2) for _ in range(2))
        assert isinstance(one, LevelPlanner) and isinstance(one.refits, Trigger)
        assert one.refits.weeks == weeks
        assert one.refits.watch.levels == SETTINGS.alarms["trees"].together
        assert [monitor.name for monitor in one.refits.watch.monitors] == [
            "sales",
            "in-stock",
            "empty",
            "censored",
        ]
        # Its notes are its own.
        assert isinstance(two, LevelPlanner) and isinstance(two.refits, Trigger)
        assert one.refits is not two.refits and one.refits.watch is not two.refits.watch


def test_without_alarm_levels_only_the_calendars_are_there() -> None:
    for some in (replace(SETTINGS, alarms={}), replace(SETTINGS, spread=None)):
        ways = {name.rpartition("/")[2] for name in entries_of(some) if name.count("/") == 4}
        assert ways == {*CALENDARS, *LATE}


def later_names() -> dict[str, Entry]:
    return {name: entry for name, entry in ALL.items() if "late-" in name}


def test_who_runs_on_the_later_calendars_of_the_final_test() -> None:
    """Each of its planners, from each level, on all three. Nobody else."""
    ways = {}
    for name in later_names():
        planner, _, way = name.rpartition("/")
        assert planner in ALL
        ways.setdefault(planner, set()).add(way)
    usual = {"late-3", "late-6", "late-9"}
    faster = {f"every-4-{way}" for way in usual}
    tuned = {
        "trees": {
            "share": ("none", "drop", "floor", "all-sales"),
            "replay": ("none", "floor", "all-sales"),
            "adaptive": ("none", "floor", "all-sales"),
        },
        "average": {
            "share": ("none", "drop", "floor", "all-sales"),
            "replay": ("floor",),
            "adaptive": ("floor",),
        },
    }
    wanted = {
        name_of(forecaster, view, tuner, start): usual
        for forecaster, tuners in tuned.items()
        for tuner, views in tuners.items()
        for view in views
        for start in STARTS
    }
    wanted |= {
        name_of("trees", view, "truth", level): usual
        for view in ("none", "all-sales")
        for level in LEVELS
    }
    for start in STARTS:
        wanted[name_of("trees", "floor", "share", start)] = usual | faster
    assert ways == wanted
    assert "YARDSTICK trees/none/truth@1.375/late-3" in ALL
    assert "trees/floor/share/from-1.5/every-4-late-9" in ALL


def test_on_a_later_calendar_all_dates_move_and_nothing_else() -> None:
    for name, entry in later_names().items():
        usual, _, way = name.rpartition("/")
        planner, before = entry.make(VN2), ALL[usual].make(VN2)
        assert isinstance(planner, LevelPlanner) and isinstance(before, LevelPlanner)
        weeks, every = int(way[-1]), 4 if way.startswith("every-4") else 13
        assert planner.late == weeks and before.late == 0
        assert isinstance(planner.refits, Calendar)
        assert (planner.refits.every, planner.refits.shift) == (every, weeks % every)
        assert (planner.level, planner.view) == (before.level, before.view)
        assert vars(planner.tuner) == vars(before.tuner)
        assert type(planner.forecaster) is type(before.forecaster)
        assert replace(entry, make=len, family="") == replace(
            ALL[usual], make=len, family="", lost=(10,)
        )


def test_the_published_calendars_move_the_refits_only() -> None:
    for way in CALENDARS:
        planner = ALL[f"trees/floor/share/from-1.0/{way}"].make(VN2)
        assert isinstance(planner, LevelPlanner) and planner.late == 0


def test_only_the_count_trees_can_read_the_marks() -> None:
    """To the others, "censored" would be "none" under another name."""
    able = {name.removeprefix(YARDSTICK).split("/")[0] for name in ALL if "/censored/" in name}
    assert able == {"count-trees"}
    for view, kind in (("censored", CensoredTrees), ("floor", CountTrees), ("none", CountTrees)):
        planner = ALL[f"count-trees/{view}/share/from-1.0"].make(VN2)
        assert isinstance(planner, LevelPlanner)
        assert type(planner.forecaster) is kind and planner.view == view
        assert planner.forecaster.spread == SETTINGS.spread
        assert planner.forecaster.settings == SETTINGS.trees


def test_the_replay_tuner_needs_a_number_where_a_shelf_emptied() -> None:
    """An "at least" is none. There the forecast then in force stands in, as it does in "floor"."""
    for view, replayed in (("none", "none"), ("floor", "floor"), ("censored", "floor")):
        planner = ALL[f"count-trees/{view}/replay/from-1.0"].make(VN2)
        assert planner.tuner.how == replayed  # type: ignore[attr-defined]


def test_a_yardstick_is_named_so_and_nothing_else_is() -> None:
    for name, entry in ALL.items():
        check_label(name, entry)
        knows_more = "/all-sales/" in name or "/truth@" in name
        assert name.startswith(YARDSTICK) is knows_more is entry.yardstick
    assert "trees/floor/share/from-1.5" in ALL
    assert "YARDSTICK trees/floor/truth@1.250" in ALL
    assert "YARDSTICK average/all-sales/replay/from-2.0" in ALL


@pytest.mark.parametrize(
    ("name", "entry"),
    [
        ("trees/floor/truth@1.000", Entry(lambda rules: None, truth_tuned=True)),
        ("trees/all-sales/share", Entry(lambda rules: None, all_sales_shown=True)),
        ("YARDSTICK trees/floor/share", Entry(lambda rules: None)),
    ],
)
def test_the_shop_refuses_a_wrong_label(
    name: str, entry: Entry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(roster._roster, name, entry)
    shop = Shop(demand(units([1, 1])), VN2, Stock(units([1]), units([0, 0])))
    with pytest.raises(ValueError, match="YARDSTICK"):
        replay(shop, name, open_log(shop, all_sales_shown=entry.all_sales_shown))


def test_each_planner_begins_at_the_level_in_its_name() -> None:
    for level in (*STARTS, 0.0, 6.0):
        for tuner in ("share", "truth") if level in STARTS else ("truth",):
            planner = ALL[name_of("tsb", "none", tuner, level)].make(VN2)
            assert isinstance(planner, LevelPlanner) and planner.level == level


def test_a_planner_runs_at_its_own_pace_only() -> None:
    daily = Demand(units([1, 1]), MONDAY, DAY)
    shop = Shop(daily, VN2, Stock(units([1]), units([0, 0])))
    with pytest.raises(ValueError, match="every 1 days"):
        replay(shop, "average/none/replay/from-1.0", open_log(shop))


def test_each_replay_gets_a_fresh_planner() -> None:
    make = ALL["trees/floor/share/from-1.0"].make
    one, two = make(VN2), make(VN2)
    assert isinstance(one, LevelPlanner) and isinstance(two, LevelPlanner)
    assert one is not two and one.forecaster is not two.forecaster


def test_the_cost_of_a_lost_sale_picks_the_target() -> None:

    for tuner in ("share", "adaptive"):
        make = ALL[f"average/none/{tuner}/from-1.0"].make
        for lost, target in SETTINGS.targets["average"].items():
            planner = make(replace(VN2, lost=lost))
            assert planner.tuner.target == target  # type: ignore[attr-defined]
        with pytest.raises(ValueError, match="lost sale at 7"):
            make(replace(VN2, lost=7))
    assert planner.tuner.step == STEP  # type: ignore[attr-defined]


def test_a_missing_setting_leaves_the_planner_out() -> None:
    assert dict(entries(Settings())) == {}
    names = set(entries_of(Settings(window=13)))
    assert all("average/" in name for name in names)
    assert not any("/share" in name or "/adaptive" in name for name in names)
    # A target belongs to one cost of a lost sale, and the planner runs at no other.
    some = Settings(window=13, targets={"average": {10: 0.1, 4: 0.1}})
    for tuner in ("share", "adaptive"):
        found = {name: entry.lost for name, entry in entries(some) if f"/{tuner}" in name}
        found = {name: lost for name, lost in found.items() if "late-" not in name}
        assert len(found) == 4 * 3 and set(found.values()) == {(10, 4)}


def test_the_count_trees_need_the_settings_of_the_trees_their_rounds_and_a_spread() -> None:
    assert not entries_of(Settings(count_rounds=9, spread=0.5))
    every = Settings(trees=SETTINGS.trees, count_rounds=9, spread=0.5)
    for some in (replace(every, spread=None), replace(every, count_rounds=None), every):
        found = {name.removeprefix(YARDSTICK).split("/")[0] for name in entries_of(some)}
        assert found == ({"trees", "count-trees"} if some is every else {"trees"})


def test_the_count_trees_have_their_own_number_of_rounds() -> None:
    """Nothing else differs from the settings of the trees, and those stay as they are."""
    assert SETTINGS.trees is not None
    some = replace(SETTINGS, count_rounds=77)
    made = {name: entry.make(VN2) for name, entry in entries(some) if "/share/from-1.0" in name}
    for name, planner in made.items():
        assert isinstance(planner, LevelPlanner)
        if "trees" in name:
            rounds = 77 if "count-trees" in name else SETTINGS.trees.rounds
            found = planner.forecaster.settings  # type: ignore[attr-defined]
            assert found == replace(SETTINGS.trees, rounds=rounds), name
    assert sum("count-trees" in name for name in made) == 4


def test_a_planner_without_a_target_for_this_cost_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    some = Settings(window=13, targets={"average": {10: 0.1}})
    name = "average/none/share/from-1.0"
    monkeypatch.setitem(roster._roster, name, dict(entries(some))[name])
    for lost in (10, 2):
        rules = replace(VN2, lost=lost)
        shop = Shop(demand(units([1, 1])), rules, Stock(units([1]), units([0, 0])))
        if lost == 10:
            replay(shop, name, open_log(shop))
            continue
        with pytest.raises(ValueError, match="no settings for a lost sale at 2"):
            replay(shop, name, open_log(shop))


def entries_of(settings: Settings) -> list[str]:
    return [name for name, _ in entries(settings)]


def test_settings_are_read_from_the_file(tmp_path: Path) -> None:
    trees = {
        "rounds": 9,
        "leaves": 7,
        "rate": 0.1,
        "least_in_leaf": 5,
        "power": 1.2,
        "columns": 0.5,
        "l2": 0.0,
    }
    path = tmp_path / "settings.json"
    chosen = {"window": 26, "trees": trees, "count_rounds": 12, "spread": 0.8}
    chosen |= {"targets": {"average": {"10": 0.05}}}
    levels = {"alone": {"sales": [-3, 2.5]}, "together": {"empty": [None, 4]}}
    chosen |= {"alarms": {"trees": {"usual": {"scale": 0.6, "power": 0.8}} | levels}}
    path.write_text(json.dumps(chosen))
    found = read_settings(path)
    assert found.window == 26 and found.alpha is None and found.spread == 0.8
    assert found.trees is not None and found.trees.leaves == 7 and found.trees.rounds == 9
    assert found.count_trees == replace(found.trees, rounds=12)
    assert found.targets == {"average": {10: 0.05}}
    alarms = found.alarms["trees"]
    assert alarms.usual == Usual(0.6, 0.8)
    assert (alarms.alone, alarms.together) == ({"sales": (-3, 2.5)}, {"empty": (None, 4)})
    path.write_text(json.dumps({"windows": 3}))
    with pytest.raises(ValueError, match="unknown settings: windows"):
        read_settings(path)


def test_the_file_of_the_package_can_be_read() -> None:
    read_settings()
