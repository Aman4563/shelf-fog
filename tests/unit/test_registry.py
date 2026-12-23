from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from support.build import demand, open_log, recorded, units

from shelffog.log import ShopLog
from shelffog.registry import Registry, Version, fingerprint, write_whole
from shelffog.rules import VN2, Stock
from shelffog.shop import Shop

VERSION = Version("trees/floor/share", "d1", "l1", {"trees": {"leaves": 7}}, "abc")


def log(shown: bool = False) -> ShopLog:
    shop = Shop(demand(units([1, 2])), VN2, Stock(units([3]), units([1, 1])))
    return open_log(shop, recorded(units([4, 5])), shown)


def test_a_version_comes_back_as_it_was(tmp_path: Path) -> None:
    registry = Registry(tmp_path / "versions")
    assert registry.load(registry.save(VERSION)) == VERSION


def test_saving_twice_changes_nothing(tmp_path: Path) -> None:
    registry = Registry(tmp_path)
    name = registry.save(VERSION)
    before = (tmp_path / f"{name}.json").stat().st_mtime_ns
    assert registry.save(VERSION) == name
    assert (tmp_path / f"{name}.json").stat().st_mtime_ns == before
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("field", ["planner", "data", "log", "settings", "commit"])
def test_any_change_is_another_version(tmp_path: Path, field: str) -> None:
    other = {"settings": {"trees": {"leaves": 8}}}.get(field, "other")
    changed = replace(VERSION, **{field: other})  # type: ignore[arg-type]
    registry = Registry(tmp_path)
    assert registry.save(changed) != registry.save(VERSION)


def test_a_changed_record_is_refused(tmp_path: Path) -> None:
    registry = Registry(tmp_path)
    name = registry.save(VERSION)
    path = tmp_path / f"{name}.json"
    path.write_text(path.read_text().replace("abc", "abd"))
    with pytest.raises(ValueError, match="changed"):
        registry.load(name)
    with pytest.raises(ValueError, match="changed"):
        registry.save(VERSION)


def test_the_fingerprint_of_a_log_is_that_of_its_content() -> None:
    assert fingerprint(log()) == fingerprint(log())
    assert fingerprint(log()) != fingerprint(log(shown=True))
    assert fingerprint(log()) != fingerprint(replace(log(), sold=np.array([[4, 6]])))
    assert fingerprint(log()) != fingerprint(replace(log(), rows=()))


def test_a_write_leaves_no_half_file(tmp_path: Path) -> None:
    write_whole(tmp_path / "a" / "b.json", "x")
    assert [path.name for path in (tmp_path / "a").iterdir()] == ["b.json"]
