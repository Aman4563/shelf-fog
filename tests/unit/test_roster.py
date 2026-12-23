import json
from pathlib import Path

import pytest
from support.build import DAY, FRESH, WEEK, demand, open_log, units
from support.planners import SETTINGS

from shelffog import roster
from shelffog.level import LEVELS
from shelffog.planner import LevelPlanner
from shelffog.roster import YARDSTICK, Entry, check_label, entries, name_of
from shelffog.rules import VN2, Stock
from shelffog.settings import Settings, read_settings
from shelffog.shop import Shop, replay

ALL = dict(entries({"vn2": SETTINGS, "lt": SETTINGS}))


def test_every_combination_is_an_entry() -> None:
    # 3 forecasters, 4 views, and 2 visible tuners or 21 fixed levels.
    assert len(ALL) == 2 * 3 * 4 * (2 + len(LEVELS))
    assert {entry.every for name, entry in ALL.items() if "vn2/" in name} == {WEEK}
    assert {entry.every for name, entry in ALL.items() if "lt/" in name} == {DAY}


def test_a_yardstick_is_named_so_and_nothing_else_is() -> None:
    for name, entry in ALL.items():
        check_label(name, entry)
        knows_more = "/all-sales/" in name or "/truth@" in name
        assert name.startswith(YARDSTICK) is knows_more is entry.yardstick
    assert "vn2/trees/floor/share" in ALL
    assert "YARDSTICK vn2/trees/floor/truth@1.250" in ALL
    assert "YARDSTICK lt/average/all-sales/replay" in ALL


@pytest.mark.parametrize(
    ("name", "entry"),
    [
        ("vn2/trees/floor/truth@1.000", Entry(lambda rules: None, truth_tuned=True)),
        ("vn2/trees/all-sales/share", Entry(lambda rules: None, all_sales_shown=True)),
        ("YARDSTICK vn2/trees/floor/share", Entry(lambda rules: None)),
    ],
)
def test_the_shop_refuses_a_wrong_label(
    name: str, entry: Entry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(roster._roster, name, entry)
    shop = Shop(demand(units([1, 1])), VN2, Stock(units([1]), units([0, 0])))
    with pytest.raises(ValueError, match="YARDSTICK"):
        replay(shop, name, open_log(shop, all_sales_shown=entry.all_sales_shown))


def test_only_the_truth_has_a_level_in_its_name() -> None:
    for tuner, level in (("share", 1.0), ("truth", None)):
        with pytest.raises(ValueError, match="level"):
            name_of("vn2", "tsb", "none", tuner, level)


def test_a_planner_runs_at_its_own_pace_only() -> None:
    shop = Shop(demand(units([1, 1])), VN2, Stock(units([1]), units([0, 0])))
    with pytest.raises(ValueError, match="every 7 days"):
        replay(shop, "lt/average/none/replay", open_log(shop))


def test_each_replay_gets_a_fresh_planner() -> None:
    make = ALL["vn2/trees/floor/share"].make
    one, two = make(VN2), make(VN2)
    assert isinstance(one, LevelPlanner) and isinstance(two, LevelPlanner)
    assert one is not two and one.forecaster is not two.forecaster


def test_the_cost_of_a_lost_sale_picks_the_target() -> None:
    from dataclasses import replace

    make = ALL["vn2/average/none/share"].make
    for lost, target in SETTINGS.targets["average"].items():
        planner = make(replace(VN2, lost=lost))
        assert planner.tuner.target == target  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="lost sale at 7"):
        make(replace(FRESH, lost=7))


def test_a_missing_setting_leaves_the_planner_out() -> None:
    assert dict(entries({"vn2": Settings()})) == {}
    names = set(entries_of(Settings(window=13)))
    assert all("/average/" in name for name in names)
    assert not any(name.endswith("/share") for name in names)
    # A target for two of the three costs is not enough.
    some = Settings(window=13, targets={"average": {10: 0.1, 4: 0.1}})
    assert not any(name.endswith("/share") for name in entries_of(some))


def entries_of(settings: Settings) -> list[str]:
    return [name for name, _ in entries({"vn2": settings})]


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
    vn2 = {"window": 26, "trees": trees, "targets": {"average": {"10": 0.05}}}
    path.write_text(json.dumps({"vn2": vn2, "lt": {}}))
    found = read_settings(path)
    assert found["lt"] == Settings()
    assert found["vn2"].window == 26 and found["vn2"].alpha is None
    assert found["vn2"].trees is not None and found["vn2"].trees.leaves == 7
    assert found["vn2"].targets == {"average": {10: 0.05}}
    for wrong in ({"vn2": vn2}, {"vn2": {"windows": 3}, "lt": {}}):
        path.write_text(json.dumps(wrong))
        with pytest.raises(ValueError, match="settings"):
            read_settings(path)


def test_the_file_of_the_package_can_be_read() -> None:
    assert set(read_settings()) == {"vn2", "lt"}
