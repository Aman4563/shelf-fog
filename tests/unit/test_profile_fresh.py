"""The profile, checked on small made-up files. No network, no real data."""

import importlib.util
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType

import pytest
from fresh_files import Line, install, line, run_of_days

from shelffog.data import load_lt, read_hours

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "profile_fresh.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("profile_fresh", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


profile_fresh = load()
START = date(2024, 3, 28)


def telling(store: int, count: int, pattern: int, scale: int = 1) -> list[Line]:
    """Days whose sales are different for every pattern and day."""
    return [
        line(
            START + timedelta(days=i),
            {hour: (1 + (pattern * 7 + i * 3 + hour * hour) % 40) * scale for hour in range(7, 20)},
            store=store,
        )
        for i in range(count)
    ]


def test_rows_are_recognised_by_their_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = [
        *telling(1, 20, pattern=1),
        *telling(2, 20, pattern=2),
        *telling(3, 5, pattern=3),
        *run_of_days(START, 20, store=4),
    ]
    # The same sales under another code, and one row that shares half of its days.
    other = [
        *telling(71, 20, pattern=1),
        *telling(72, 10, pattern=2),
        *telling(73, 5, pattern=3),
        *run_of_days(START, 20, store=74),
    ]
    cache = install(tmp_path, monkeypatch, "fresh-lt", [mine])
    install(cache, monkeypatch, "fresh-50k", [other])
    same, compared = profile_fresh.matched_rows(
        profile_fresh.prints([read_hours(cache, "fresh-lt")]),
        profile_fresh.prints([read_hours(cache, "fresh-50k")]),
    )
    # Store 3 has too few days, and store 4 sells in too few hours.
    assert compared == {(1, 1), (2, 1)}
    assert same == {(1, 1)}


def test_the_profile_does_not_change_with_later_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    early = [
        *run_of_days(date(2024, 3, 1), 321, store=1),
        *run_of_days(date(2024, 3, 1), 100, store=2),
        *run_of_days(date(2024, 3, 1), 321, store=3, empty=[20, 21]),
    ]
    later = run_of_days(date(2025, 1, 16), 30, store=1) + run_of_days(date(2025, 2, 1), 9, store=9)
    texts = []
    for blocks in ([early], [later, early + later]):
        daily = load_lt(install(tmp_path, monkeypatch, "fresh-lt", blocks))
        texts.append(profile_fresh.profile(daily, {(1, 1)}, {(1, 1), (3, 1)}))
    assert texts[0] == texts[1]
    for expected in (
        "| Days | 2024-03-01 to 2025-01-15 (321) |",
        "| At least one recorded day | 3 |",
        "| At least 180 recorded days | 2 |",
        "| At least 80% of them known | 1 |",
        "| Drawn, seed 7 | 1 |",
        "| All rows | 2 of 3 | 1 of 2 (50.0%) |",
        "| Drawn rows | 1 of 1 | 1 of 1 (100.0%) |",
    ):
        assert expected in texts[0]


def test_no_qualifying_row_still_gives_a_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = install(tmp_path, monkeypatch, "fresh-lt", [run_of_days(date(2024, 3, 1), 9)])
    text = profile_fresh.profile(load_lt(cache), set(), set())
    assert "| Drawn, seed 7 | 0 |" in text
    assert "| Drawn rows | 0 of 0 | none |" in text


def test_the_marks_at_night_are_counted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [
        line(START, {9: 60, 23: 40}, empty=[23]),
        line(START, {9: 100}, store=2),
        line(START, {}, empty=[9, 10], store=3),
    ]
    text = profile_fresh.marks(
        read_hours(install(tmp_path, monkeypatch, "fresh-lt", [lines]), "fresh-lt")
    )
    assert "| Known days with an empty hour at night | 1 of 2 (50.0%) |" in text
    assert "| Sales made at night, 22:00 to 06:00 | 20.0% |" in text
    assert "| Hours marked empty that still have sales | 1 of 3 (33.3%) |" in text


def test_the_shared_days_are_read_once_each(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = run_of_days(START - timedelta(days=2), 100)
    cache = install(tmp_path, monkeypatch, "fresh-lt", [lines])
    days = [day for part in profile_fresh.shared_days(cache, "fresh-lt") for day in part.day]
    assert len(days) == len(set(days)) == 90
    assert date(1970, 1, 1) + timedelta(days=int(min(days))) == START
