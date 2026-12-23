"""Fetching and reading, checked on small made-up files. No network."""

import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from shelffog import data
from shelffog.data import DataError, Pin, Source, fetch, load_vn2, sources

WEEKS = ["2024-04-01", "2024-04-08", "2024-04-15"]
SALES = [["0", "7", "0.0", "3.0", "1.0"], ["2", "5", "4.0", "0.0", "2.0"]]
FLAGS = [["0", "7", "False", "True", "True"], ["2", "5", "True", "False", "True"]]
MASTER = [["0", "7", "10", "1"], ["2", "5", "20", "3"]]
STATE = [["0", "7", "1"], ["2", "5", "2"]]
Tables = dict[str, list[list[str]]]


def tables() -> Tables:
    key = ["Store", "Product"]
    return {
        data.SALES_BEFORE: [key + WEEKS[:2], *[row[:4] for row in SALES]],
        data.SALES_ALL: [key + WEEKS, *SALES],
        data.IN_STOCK: [key + WEEKS, *FLAGS],
        data.MASTER: [[*key, "ProductGroup", "Format"], *MASTER],
        data.STATE: [[*key, "End Inventory"], *STATE],
    }


def install(folder: Path, monkeypatch: pytest.MonkeyPatch, content: Tables) -> Path:
    """Write the tables with the line endings of the real files, and pin them."""
    pins = []
    (folder / "vn2").mkdir(exist_ok=True)
    for name, table in content.items():
        body = "".join(",".join(row) + "\r\n" for row in table).encode()
        (folder / "vn2" / name).write_bytes(body)
        pins.append(Pin(f"Data/{name}", len(body), hashlib.sha256(body).hexdigest()))
    source = Source("https://example.org", "r", "https://example.org/r/", "none", tuple(pins))
    monkeypatch.setattr(data, "sources", lambda: {"vn2": source})
    return folder


def test_the_history_stops_before_the_competition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vn2 = load_vn2(install(tmp_path, monkeypatch, tables()))
    assert vn2.weeks == (date(2024, 4, 1), date(2024, 4, 8))
    assert vn2.sales.tolist() == [[0, 3], [4, 0]]
    assert vn2.in_stock.tolist() == [[False, True], [True, False]]
    assert [(row.id, row.store, row.product) for row in vn2.rows] == [("0-7", 0, 7), ("2-5", 2, 5)]
    assert vn2.rows[1].groups == {"ProductGroup": 20, "Format": 3}
    assert np.issubdtype(vn2.sales.dtype, np.integer)


def test_the_last_week_is_chosen_by_its_monday(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = install(tmp_path, monkeypatch, tables())
    vn2 = load_vn2(cache, last=date(2024, 4, 15))
    assert vn2.weeks[-1] == date(2024, 4, 15)
    assert vn2.sales.shape == vn2.in_stock.shape == (2, 3)
    assert load_vn2(cache, last=date(2024, 4, 1)).sales.tolist() == [[0], [4]]
    with pytest.raises(DataError, match="2024-04-16"):
        load_vn2(cache, last=date(2024, 4, 16))


def test_the_arrays_cannot_be_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vn2 = load_vn2(install(tmp_path, monkeypatch, tables()))
    with pytest.raises(ValueError, match="read-only"):
        vn2.sales[0, 0] = 9
    with pytest.raises(ValueError, match="read-only"):
        vn2.in_stock[0, 0] = True


@pytest.mark.parametrize("value", ["1.5", "-1.0", "", "nan", "inf", "x"])
def test_sales_must_be_whole_units(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    content = tables()
    content[data.SALES_ALL][1] = ["0", "7", value, "3.0", "1.0"]
    with pytest.raises(DataError):
        load_vn2(install(tmp_path, monkeypatch, content))


@pytest.mark.parametrize("value", ["1", "", "true"])
def test_a_flag_is_true_or_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    content = tables()
    content[data.IN_STOCK][1] = ["0", "7", value, "True", "True"]
    with pytest.raises(DataError, match="flag"):
        load_vn2(install(tmp_path, monkeypatch, content))


@pytest.mark.parametrize(
    "name", [data.SALES_BEFORE, data.SALES_ALL, data.IN_STOCK, data.MASTER, data.STATE]
)
def test_every_file_must_have_the_same_row_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    content = tables()
    header, *rows = content[name]
    content[name] = [header, *reversed(rows)]
    with pytest.raises(DataError, match="row order"):
        load_vn2(install(tmp_path, monkeypatch, content))


def test_a_row_cannot_appear_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    content = {name: [*table, table[-1]] for name, table in tables().items()}
    with pytest.raises(DataError, match="twice"):
        load_vn2(install(tmp_path, monkeypatch, content))


def test_a_short_line_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    content = tables()
    content[data.MASTER][2] = ["2", "5", "20"]
    with pytest.raises(DataError, match="columns"):
        load_vn2(install(tmp_path, monkeypatch, content))


@pytest.mark.parametrize("wrong", ["2024-04-16", "2024-04-22"])
def test_weeks_are_consecutive_mondays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wrong: str
) -> None:
    content = tables()
    for name in (data.SALES_ALL, data.IN_STOCK):
        content[name][0] = ["Store", "Product", *WEEKS[:2], wrong]
    with pytest.raises(DataError, match="Monday"):
        load_vn2(install(tmp_path, monkeypatch, content))


def test_flags_and_sales_must_name_the_same_weeks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = tables()
    content[data.IN_STOCK] = [row[:-1] for row in content[data.IN_STOCK]]
    with pytest.raises(DataError, match="same weeks"):
        load_vn2(install(tmp_path, monkeypatch, content))


def test_the_earlier_sales_file_must_agree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    content = tables()
    content[data.SALES_BEFORE][1] = ["0", "7", "0.0", "2.0"]
    with pytest.raises(DataError, match="disagree"):
        load_vn2(install(tmp_path, monkeypatch, content))


def test_a_changed_file_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = install(tmp_path, monkeypatch, tables())
    with (cache / "vn2" / data.MASTER).open("a") as file:
        file.write("\n")
    with pytest.raises(DataError, match="hash"):
        load_vn2(cache)


def test_a_missing_file_says_what_to_run(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="shelffog fetch vn2"):
        load_vn2(tmp_path)


def one_file(body: bytes) -> Source:
    pin = Pin("Data/A file.csv", len(body), hashlib.sha256(body).hexdigest())
    return Source("https://example.org", "r", "https://example.org/r/", "none", (pin,))


def test_fetch_saves_a_file_once(tmp_path: Path) -> None:
    asked = []

    def download(url: str, limit: int) -> bytes:
        asked.append((url, limit))
        return b"good"

    for _ in range(2):
        assert fetch("x", tmp_path, one_file(b"good"), download) == tmp_path / "x"
    assert (tmp_path / "x" / "A file.csv").read_bytes() == b"good"
    assert asked == [("https://example.org/r/Data/A%20file.csv", 4)]


def test_fetch_replaces_a_damaged_file(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "A file.csv").write_bytes(b"bad!")
    fetch("x", tmp_path, one_file(b"good"), lambda url, limit: b"good")
    assert (tmp_path / "x" / "A file.csv").read_bytes() == b"good"


def test_fetch_keeps_nothing_with_the_wrong_hash(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="hash"):
        fetch("x", tmp_path, one_file(b"good"), lambda url, limit: b"evil")
    assert list((tmp_path / "x").iterdir()) == []


def test_every_source_is_pinned() -> None:
    assert set(sources()) == {"vn2", "fresh-lt", "fresh-50k", "browser-model"}
    for source in sources().values():
        assert source.base.startswith("https://")
        assert len(source.revision) == 40
        assert source.revision in source.base
        assert source.licence
        for pin in source.files:
            assert len(pin.sha256) == 64
            assert pin.size > 0


def test_the_later_file_of_the_fresh_food_sales_is_not_pinned() -> None:
    """The publisher's evaluation file lies wholly in the period that is held back."""
    assert [pin.path for pin in sources()["fresh-lt"].files] == ["data/train.parquet"]


def test_the_lock_is_plain_json() -> None:
    lock = json.loads((Path(__file__).resolve().parents[2] / "data.lock").read_text())
    found = {pin["path"]: pin["sha256"] for pin in lock["vn2"]["files"]}
    assert found["Data/Week 8 - 2024-06-03 - Sales.csv"] == (
        "d991624e74091de36a594dc00faead9543d50d3652f0248154df09a4def79789"
    )
    assert found["Data/Week 0 - In Stock.csv"] == (
        "d936be3cdc3114912c0621941c5af4cf79d3aff40bf7a29e9085d66c15d8d2aa"
    )
