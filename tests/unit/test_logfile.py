"""The file of a shop's log is checked before anybody plans by it. All shops here are made up."""

import copy
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from support.logs import played
from support.studies import SHORT, made_up, use_test_settings
from typer.testing import CliRunner

from shelffog.batch import run
from shelffog.cli import app
from shelffog.logfile import LogError, doubts, read_log, save_log
from shelffog.registry import fingerprint

FIRST, LAST = "2021-04-12", "2021-10-04"  # the 26 weeks of the shop
ROW, WEEK = 4, 20  # a row that is open in this week, which begins on DAY
DAY = "2021-08-30"
Log = dict[str, Any]


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_settings(monkeypatch)


@pytest.fixture(scope="module")
def right(tmp_path_factory: pytest.TempPathFactory) -> Log:
    """A log that is right, as it stands in its file."""
    path = tmp_path_factory.mktemp("right") / "log.json"
    with pytest.MonkeyPatch.context() as patch:
        use_test_settings(patch)
        save_log(path, played().log, 0, "MADE UP")
    found: Log = json.loads(path.read_text())
    return found


def test_a_log_comes_back_as_it_was(tmp_path: Path) -> None:
    log = played().log
    for first in (0, 13):  # nothing is open or ordered before week 13
        save_log(tmp_path / "log.json", log, first, "MADE UP")
        again, begins = read_log(tmp_path / "log.json")
        assert fingerprint(again) == fingerprint(log) and begins == first


def test_the_file_says_what_it_holds(right: Log) -> None:
    assert right["what"] == "MADE UP"
    assert (
        right["weeks"] == [str(date(2021, 4, 12) + timedelta(weeks=week)) for week in range(26)]
        and right["weeks"][-1] == LAST
    )
    assert right["first_order"] == FIRST
    assert right["rows"][0] == {"id": "0-0", "store": 0, "product": 0, "groups": {"Division": 0}}
    # One entry for each week, and for the stock one more: the morning after the last week.
    lengths = {name: {len(line) for line in right[name]} for name in right if name in LISTS}
    weekly = {"sold", "ordered", "ended_empty", "not_observed", "nothing_to_sell"}
    assert lengths == {name: {26 if name in weekly else 27} for name in LISTS}
    # The tests below change a row that is open and sells by then.
    assert right["weeks"][WEEK] == DAY and right["open"][ROW][WEEK] == 1
    assert right["sold"][ROW][WEEK] > 0


LISTS = (
    "sold",
    "ordered",
    "ended_empty",
    "not_observed",
    "nothing_to_sell",
    "open",
    "shelf",
    "transit",
)


def put(name: str, value: object, week: int = WEEK) -> Callable[[Log], None]:
    """Another value for the row in this week."""

    def change(log: Log) -> None:
        log[name][ROW][week] = value

    return change


def together(*changes: Callable[[Log], None]) -> Callable[[Log], None]:
    def change(log: Log) -> None:
        for one in changes:
            one(log)

    return change


def noted(week: int = WEEK, **values: object) -> Callable[[Log], None]:
    """What the row's lines say about one week. A mark that isn't given is 0."""
    marks: dict[str, object] = {"ended_empty": 0, "not_observed": 0, "nothing_to_sell": 0}
    return together(*(put(name, value, week) for name, value in (marks | values).items()))


def without_a_week(log: Log) -> None:
    del log["weeks"][WEEK]
    for name in LISTS:
        for line in log[name]:
            del line[WEEK]


def dated(place: int, value: object) -> Callable[[Log], None]:
    def change(log: Log) -> None:
        log["weeks"][place] = value

    return change


def named(place: int, **values: object) -> Callable[[Log], None]:
    def change(log: Log) -> None:
        log["rows"][place] |= values

    return change


def nameless(log: Log) -> None:
    del log["rows"][ROW]["id"]


def ungrouped(log: Log) -> None:
    del log["rows"][ROW]["groups"]


def shorter(name: str) -> Callable[[Log], None]:
    def change(log: Log) -> None:
        log[name][ROW].pop()

    return change


def fewer(name: str) -> Callable[[Log], None]:
    def change(log: Log) -> None:
        log[name].pop()

    return change


def whole(name: str, value: object) -> Callable[[Log], None]:
    def change(log: Log) -> None:
        log[name] = value

    return change


THIS, HERE = 'row "1-0"', f"in the week of {DAY}"
BARE = (
    f"{THIS} had nothing to sell {HERE}, "
    'so it needs a 1 there under "ended_empty" and under "nothing_to_sell"'
)
UNITS = "not a whole number from 0 to 1,000,000,000"
WRONG: dict[str, tuple[Callable[[Log], None], str]] = {
    # Weeks.
    "a week is missing": (
        without_a_week,
        f"the week of {DAY} is missing: 2021-09-06 comes right after 2021-08-23",
    ),
    "a week comes twice": (
        dated(WEEK, "2021-08-23"),
        f"the week after 2021-08-23 begins on {DAY}, not on 2021-08-23",
    ),
    "a week is short": (
        dated(WEEK, "2021-08-28"),
        f"the week after 2021-08-23 begins on {DAY}, not on 2021-08-28",
    ),
    "another way to write a date": (
        dated(0, "12.04.2021"),
        '"weeks" holds "12.04.2021", which is no date like 2021-04-12',
    ),
    "a date without dashes": (
        dated(0, "20210412"),
        '"weeks" holds "20210412", which is no date like 2021-04-12',
    ),
    "a day that never was": (
        dated(2, "2021-04-31"),
        '"weeks" holds "2021-04-31", which is no date like 2021-04-12',
    ),
    "the end of all days": (
        dated(25, "9999-12-31"),
        '"weeks" holds "9999-12-31", which is no date like 2021-04-12',
    ),
    "a number for a date": (dated(0, 7), '"weeks" holds 7, which is no date like 2021-04-12'),
    "no weeks at all": (
        whole("weeks", []),
        '"weeks" has to be a list of the dates on which the weeks begin',
    ),
    "a first order before the log": (
        whole("first_order", "2021-04-05"),
        "the first order was on 2021-04-05, when no week of this log begins",
    ),
    "a first order long after it": (
        whole("first_order", "2021-10-18"),
        "the first order was on 2021-10-18, when no week of this log begins",
    ),
    "a number for the first order": (
        whole("first_order", 0),
        '"first_order" holds 0, which is no date like 2021-04-12',
    ),
    # Rows.
    "no rows": (whole("rows", {}), '"rows" has to be a list of all products in their stores'),
    "two rows with one name": (named(7, id="1-0"), 'rows 5 and 8 are both named "1-0"'),
    "one product under two names": (
        named(5, product=0),
        'rows "1-0" and "1-1" are both product 0 in store 1',
    ),
    "a row without a name": (nameless, 'row 5 has no "id", a text that names it'),
    "a number for a name": (named(ROW, id=11), 'row 5 has no "id", a text that names it'),
    "a row without groups": (ungrouped, f'{THIS} has no "groups"'),
    "a list of groups": (named(ROW, groups=[1]), f'{THIS} has [1] as "groups", not an object'),
    "a store that isn't a number": (named(ROW, store="1"), f'{THIS} has "1" as "store", {UNITS}'),
    "a store hidden by a group": (
        named(ROW, store="1", groups={"store": 1}),
        f'{THIS} has "1" as "store", {UNITS}',
    ),
    "a group that isn't one": (
        named(ROW, groups={"Size": 1.5}),
        f'{THIS} has 1.5 as "Size", {UNITS}',
    ),
    "a name that needs care": (
        together(named(ROW, id="Müsli\n5 kg"), put("sold", -1)),
        f'row "Müsli\\n5 kg" has -1 under "sold" {HERE}, {UNITS}',
    ),
    "a line is missing": (fewer("sold"), '"sold" has to hold a line for each of the 24 rows'),
    "a week too few in a row": (
        shorter("sold"),
        f'{THIS} has 25 entries under "sold", not 26: '
        "one for each week from 2021-04-12 to 2021-10-04",
    ),
    "a morning too few": (
        shorter("open"),
        f'{THIS} has 26 entries under "open", not 27: '
        "one for each morning from 2021-04-12 to 2021-10-11",
    ),
    "a number for a line": (
        whole("sold", [3] * 24),
        'row "0-0" has no entries under "sold", not 26: '
        "one for each week from 2021-04-12 to 2021-10-04",
    ),
    # Units.
    "a part of a unit": (put("sold", 3.7), f'{THIS} has 3.7 under "sold" {HERE}, {UNITS}'),
    "less than nothing": (put("ordered", -1), f'{THIS} has -1 under "ordered" {HERE}, {UNITS}'),
    "a text": (put("sold", "3"), f'{THIS} has "3" under "sold" {HERE}, {UNITS}'),
    "a gap": (put("sold", None), f'{THIS} has null under "sold" {HERE}, {UNITS}'),
    "a mark for a number": (put("sold", True), f'{THIS} has true under "sold" {HERE}, {UNITS}'),
    "not a number": (put("sold", float("nan")), f'{THIS} has NaN under "sold" {HERE}, {UNITS}'),
    "no end": (put("sold", float("inf")), f'{THIS} has Infinity under "sold" {HERE}, {UNITS}'),
    "far too many": (
        put("sold", 10**50),
        f'{THIS} has 1{"0" * 35} ... under "sold" {HERE}, {UNITS}',
    ),
    "a list for a number": (put("sold", [3]), f'{THIS} has [3] under "sold" {HERE}, {UNITS}'),
    # Marks.
    "a mark of 2": (
        put("ended_empty", 2),
        f'{THIS} has 2 under "ended_empty" {HERE}, not 0 or 1',
    ),
    "a mark as text": (put("open", "yes"), f'{THIS} has "yes" under "open" on {DAY}, not 0 or 1'),
    # Stock.
    "a shelf below zero": (put("shelf", [-2]), f'{THIS} has -2 under "shelf" on {DAY}, {UNITS}'),
    "a shelf without its brackets": (
        put("shelf", 5),
        f'{THIS} has 5 under "shelf" on {DAY}, not a list of length 1',
    ),
    "a delivery too many": (
        put("transit", [1, 1, 1]),
        f'{THIS} has [1, 1, 1] under "transit" on {DAY}, not a list of length 2',
    ),
    "sold more than there was": (
        noted(shelf=[3], transit=[2, 9], sold=6),
        f"{THIS} sold 6 {HERE}, but had only 5 to sell",
    ),
    "sold more than there was, and marked as empty": (
        noted(shelf=[3], transit=[2, 9], sold=6, ended_empty=1),
        f"{THIS} sold 6 {HERE}, but had only 5 to sell",
    ),
    "sold out without its mark": (
        noted(shelf=[3], transit=[2, 9], sold=5),
        f'{THIS} sold 5 {HERE}, which is all it had, so it needs a 1 there under "ended_empty"',
    ),
    "nothing there and no mark": (noted(shelf=[0], transit=[0, 9], sold=0), BARE),
    "nothing there, and only marked as empty": (
        noted(shelf=[0], transit=[0, 9], sold=0, ended_empty=1),
        BARE,
    ),
    "nothing there, and not marked as empty": (
        noted(shelf=[0], transit=[0, 9], sold=0, nothing_to_sell=1),
        BARE,
    ),
    # Marks that contradict something else.
    "sold without a record": (
        together(put("not_observed", 1), put("ended_empty", 0), put("nothing_to_sell", 0)),
        f"{THIS} has sales or an empty shelf {HERE}, which is marked as not observed",
    ),
    "empty without a record": (
        together(put("not_observed", 1), put("sold", 0), put("ended_empty", 1)),
        f"{THIS} has sales or an empty shelf {HERE}, which is marked as not observed",
    ),
    "bare and not empty": (
        together(put("sold", 0), put("ended_empty", 0), put("nothing_to_sell", 1)),
        f"{THIS} had nothing to sell {HERE}, but its shelf isn't marked as empty",
    ),
    "sold from a bare shelf": (
        together(put("sold", 4), put("ended_empty", 1), put("nothing_to_sell", 1)),
        f"{THIS} sold 4 {HERE}, which is marked as one with nothing to sell",
    ),
    "ordered and not open": (
        together(put("open", 0), put("ordered", 4)),
        f"{THIS} was ordered on {DAY}, but isn't open then",
    ),
    "open before the first order": (
        whole("first_order", DAY),
        f'row "0-0" is open on 2021-07-19, before the first order on {DAY}',
    ),
    # Parts.
    "no name for the shop": (whole("what", None), '"what" has to say whose log this is'),
}


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_log_is_refused_in_one_sentence(name: str, right: Log, tmp_path: Path) -> None:
    """It names what is wrong and in which row, and the command writes nothing."""
    change, sentence = WRONG[name]
    log = copy.deepcopy(right)
    change(log)
    path = tmp_path / "log.json"
    path.write_text(json.dumps(log))
    with pytest.raises(LogError) as caught:
        read_log(path)
    assert str(caught.value) == f"log.json: {sentence}"
    assert_refused(path, str(caught.value), tmp_path)


def test_a_log_without_its_marks_is_refused(right: Log, tmp_path: Path) -> None:
    """Without them, a shelf that sold out looks like one with goods left, and gets too few."""
    none = {name: [[0] * 26 for _ in right[name]] for name in ("ended_empty", "nothing_to_sell")}
    assert any(right[name] != none[name] for name in none)
    path = tmp_path / "log.json"
    path.write_text(json.dumps(right | none))
    with pytest.raises(LogError, match='so it needs a 1 there under "ended_empty"') as caught:
        read_log(path)
    assert_refused(path, str(caught.value), tmp_path)


def assert_refused(path: Path, sentence: str, folder: Path) -> None:
    assert sentence.startswith("log.json") and "\n" not in sentence and len(sentence) < 200
    words = ["run", "--until", LAST, "--log", str(path), "--out", str(folder / "weeks")]
    result = CliRunner().invoke(app, words)
    assert result.exit_code == 1 and result.stdout == ""
    assert result.stderr == sentence + "\n"
    assert {one.name for one in folder.iterdir()} == {"log.json"}


@pytest.mark.parametrize("name", ["what", "weeks", "first_order", "rows", *LISTS])
def test_a_missing_part_is_named(name: str, right: Log, tmp_path: Path) -> None:
    path = tmp_path / "log.json"
    path.write_text(json.dumps({key: value for key, value in right.items() if key != name}))
    with pytest.raises(LogError, match=f'there is no "{name}"') as caught:
        read_log(path)
    assert_refused(path, str(caught.value), tmp_path)


@pytest.mark.parametrize(
    ("content", "words"),
    [
        (b"", "no JSON"),
        (b"row,week,sold\n1-1,2021-04-12,3\n", "no JSON"),
        (b"\xff\xfe\x00", "no JSON"),
        (b"\xef\xbb\xbf{}", "no JSON.* BOM"),
        (b"[" * 10_000, "no JSON"),
        (b"[]", "one JSON object"),
        (b"3", "one JSON object"),
        (b"{}", 'there is no "what"'),
    ],
)
def test_something_else_is_no_log(content: bytes, words: str, tmp_path: Path) -> None:
    path = tmp_path / "log.json"
    path.write_bytes(content)
    with pytest.raises(LogError, match=words) as caught:
        read_log(path)
    assert_refused(path, str(caught.value), tmp_path)


@pytest.mark.parametrize("depth", [50, 9_900, 10_000, 100_000])
def test_brackets_in_brackets_are_refused(depth: int, right: Log, tmp_path: Path) -> None:
    """However deep they go. From nearly 10,000 on, they can't even be read."""
    path = tmp_path / "log.json"
    text = json.dumps(right | {"first_order": "HERE"})
    path.write_text(text.replace('"HERE"', "[" * depth + "]" * depth))
    with pytest.raises(LogError) as caught:
        read_log(path)
    assert_refused(path, str(caught.value), tmp_path)


MESSY = json.dumps("a\nb" * 40)
TWICE = {
    # Only the second value would count. Here it is right, so nothing else is wrong.
    "at the top": (
        ('"sold": ', '"sold": [], "sold": '),
        '"sold" is there twice, the second time after {"what": "MADE UP", "weeks": ["2021- ...',
    ),
    "in a row": (
        ('{"id": "1-0", ', '{"id": "1-0", "store": 3, '),
        '"store" is there twice, the second time after {"id": "1-0", "store": 3}',
    ),
    "in the groups of a row": (
        ('"groups": {', '"groups": {"Division": 9, '),
        '"Division" is there twice, the second time after {"Division": 9}',
    ),
    "with the same value": (
        ('"what": ', '"what": "MADE UP", "what": '),
        '"what" is there twice, the second time after {"what": "MADE UP"}',
    ),
    "where nothing is read": (
        ('"what": ', '"notes": [{"by": 1, "by": 2}], "what": '),
        '"by" is there twice, the second time after {"by": 1}',
    ),
    "a key that needs care": (
        ('"what": ', f'{MESSY}: 1, {MESSY}: 2, "what": '),
        f"{MESSY[:36]} ... is there twice, the second time after {{{MESSY[:35]} ...",
    ),
}


@pytest.mark.parametrize("name", TWICE)
def test_a_key_that_is_there_twice_is_refused(name: str, right: Log, tmp_path: Path) -> None:
    """Only the second value would count, and nobody would know that there was another one."""
    (once, twice), words = TWICE[name]
    path = tmp_path / "log.json"
    path.write_text(json.dumps(right).replace(once, twice, 1))
    with pytest.raises(LogError) as caught:
        read_log(path)
    assert str(caught.value) == f"log.json: the key {words}"
    assert_refused(path, str(caught.value), tmp_path)


def test_whatever_stands_in_a_log_nothing_but_a_sentence_comes_back(
    right: Log, tmp_path: Path
) -> None:
    """Values at drawn places are swapped for drawn ones. Many of these logs are still right."""
    rng, refused = np.random.default_rng(4), 0
    junk = [None, "", "x", -1, 0, 1, 2, 3.0, 3.5, 1e400, 10**40, [], [1], {}, True, "9999-12-31"]
    for _ in range(300):
        log = copy.deepcopy(right)
        place: Any = log
        key: Any = str(rng.choice(list(log)))
        while isinstance(place[key], list | dict) and place[key] and rng.random() < 0.8:
            place = place[key]
            key = list(place)[rng.integers(len(place))] if isinstance(place, dict) else None
            key = int(rng.integers(len(place))) if key is None else key
        place[key] = junk[rng.integers(len(junk))]
        path = tmp_path / "log.json"
        path.write_text(json.dumps(log))
        try:
            read_log(path)
        except LogError as error:
            refused += 1
            assert "\n" not in str(error)
    assert 150 < refused < 300


# What a log may say.

ORDERS_FROM = whole("first_order", "2021-07-12")  # week 13, and no row opens before it
RIGHT: dict[str, Callable[[Log], None]] = {
    "sold out, with its mark": noted(shelf=[3], transit=[2, 9], sold=5, ended_empty=1),
    "one unit left": noted(shelf=[3], transit=[2, 9], sold=4),
    # What arrives on the first morning is there to be sold, so goods were left here.
    "a bare shelf and a delivery": noted(shelf=[0], transit=[4, 9], sold=0),
    "a bare shelf all week": noted(
        shelf=[0], transit=[0, 9], sold=0, ended_empty=1, nothing_to_sell=1
    ),
    # Nobody knows how such a week ended.
    "a week without a record": noted(shelf=[0], transit=[0, 9], sold=0, not_observed=1),
    "a closed row that sold all": together(
        put("open", 0), noted(ordered=0, shelf=[5], transit=[0, 0], sold=5)
    ),
    "a closed row with nothing": together(
        put("open", 0), noted(ordered=0, shelf=[0], transit=[0, 0], sold=0)
    ),
    # The stock from before the first order isn't used, so it may be there or not.
    "sold out before the first order": together(
        ORDERS_FROM, noted(2, shelf=[5], transit=[0, 0], sold=5)
    ),
    "no stock before the first order": together(
        ORDERS_FROM, noted(2, shelf=[0], transit=[0, 0], sold=5)
    ),
    "nothing before the first order": together(
        ORDERS_FROM, noted(2, shelf=[0], transit=[0, 0], sold=0)
    ),
}


@pytest.mark.parametrize("name", RIGHT)
def test_a_right_log_is_taken(name: str, right: Log, tmp_path: Path) -> None:
    log = copy.deepcopy(right)
    RIGHT[name](log)
    path = tmp_path / "log.json"
    path.write_text(json.dumps(log))
    found, _ = read_log(path)
    for part in ("sold", "ended_empty", "not_observed", "nothing_to_sell"):
        assert getattr(found, part).tolist() == log[part]


def test_a_shop_can_write_its_own_log(tmp_path: Path) -> None:
    """Two rows for three weeks, by hand. The first order is still to come for one of them."""
    log = {
        "what": "MADE UP by hand",
        "weeks": ["2024-01-01", "2024-01-08", "2024-01-15"],
        "first_order": "2024-01-08",
        "rows": [
            {"id": "tea", "store": 1, "product": 7, "groups": {"kind": 1}},
            {"id": "jam", "store": 1, "product": 8, "groups": {"kind": 2}},
        ],
        # Before the first order, a shelf held at least what was sold. Nobody has to know how much.
        "sold": [[4, 5, 0], [9, 2, 1.0]],
        "ordered": [[0, 6, 3], [0, 0, 0]],
        "ended_empty": [[0, 1, 0], [0, 0, 0]],
        "not_observed": [[0, 0, 1], [0, 0, 0]],
        "nothing_to_sell": [[0, 0, 0], [0, False, 0]],
        "open": [[0, 1, 1, 1], [0, 0, 0, True]],
        "shelf": [[[0], [3], [0], [4]], [[0], [0], [0], [4]]],
        "transit": [[[0, 0], [2, 4], [4, 6], [6, 3]], [[0, 0], [0, 0], [0, 0], [2, 0]]],
    }
    path = tmp_path / "log.json"
    path.write_text(json.dumps(log))
    found, first = read_log(path)
    assert first == 1 and [row.id for row in found.rows] == ["tea", "jam"]
    assert found.date_of(found.now) == date(2024, 1, 22) and found.sold[1].tolist() == [9, 2, 1]
    assert found.position.tolist() == [13, 6] and found.open_now.tolist() == [True, True]
    words = ["run", "--until", "2024-01-22", "--log", str(path), "--out", str(tmp_path / "weeks")]
    result = CliRunner().invoke(app, words)
    assert result.exit_code == 0 and "3 new weeks" in result.stdout and result.stderr == ""
    assert set(json.loads((tmp_path / "weeks/2024-01-22.json").read_text())["orders"]) == {
        "tea",
        "jam",
    }


# What is said of a log, though it isn't refused.


JAM, TEA = 0, 1


def by_hand(*changes: Callable[[Log], None]) -> Log:
    """Two rows for seven weeks. Five open weeks sold out and two had nothing to sell."""
    log = {
        "what": "MADE UP by hand",
        "weeks": [str(date(2024, 1, 1) + timedelta(weeks=week)) for week in range(7)],
        "first_order": "2024-01-08",
        "rows": [
            {"id": "jam", "store": 1, "product": 8, "groups": {"kind": 2}},
            {"id": "tea", "store": 1, "product": 7, "groups": {"kind": 1}},
        ],
        "sold": [[9, 2, 1, 1, 5, 0, 4], [4, 5, 4, 2, 4, 0, 0]],
        "ordered": [[0, 0, 0, 0, 4, 0, 3], [0, 6, 0, 0, 3, 5, 2]],
        # Before jam opened, it sold out once. Then it opened with 4 on its shelf.
        "ended_empty": [[0, 0, 1, 0, 1, 1, 1], [0, 1, 1, 0, 1, 1, 0]],
        "not_observed": [[0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 1]],
        "nothing_to_sell": [[0, 0, 0, 0, 0, 1, 0], [0, 0, 0, 0, 0, 1, 0]],
        "open": [[0, 0, 0, 1, 1, 1, 1, 1], [0, 1, 1, 1, 1, 1, 1, 1]],
        "shelf": [
            [[0], [0], [0], [4], [5], [0], [0], [0]],
            [[0], [3], [0], [0], [4], [0], [0], [1]],
        ],
        "transit": [
            [[0, 0], [0, 0], [0, 0], [2, 0], [0, 0], [0, 4], [4, 0], [0, 3]],
            [[0, 0], [2, 4], [4, 6], [6, 0], [0, 0], [0, 3], [3, 5], [5, 2]],
        ],
    }
    together(*changes)(log)
    return log


def found_at_a_count(row: int, morning: int) -> Callable[[Log], None]:
    def change(log: Log) -> None:
        log["shelf"][row][morning] = [1]

    return change


def one_broke(log: Log) -> None:
    """Tea sold 3 of its 4 and the last one broke. Its shelf emptied, so the mark is right."""
    log["sold"][TEA][4] = 3


def sold_out(count: str, row: str, day: str) -> str:
    return (
        f"in {count}, goods were on the shelf the next morning, before the delivery, most recently "
        f'in row "{row}" after the week of {day}. If the mark "ended_empty" is wrong there, the '
        'next orders get too large. If the goods stand under "transit" as well, they count twice, '
        "and the orders get too small."
    )


BARE_ONCE = (
    "in 1 of 2 open weeks marked as ones with nothing to sell (50%), goods were on the shelf the "
    'next morning, before the delivery, most recently in row "tea" after the week of 2024-02-05. '
    'If the marks "ended_empty" and "nothing_to_sell" are wrong there, the next orders get too '
    'large. If the goods stand under "transit" as well, they count twice, and the orders get too '
    "small."
)
UNGROUPED = (
    '"groups" is empty for 1 of 2 rows (50%), such as row "jam", and not for the others. The trees '
    "learn from it which rows are alike, so the next orders of all rows can get too large or too "
    "small."
)
SAID: dict[str, tuple[list[Callable[[Log], None]], list[str]]] = {
    # Goods are there on the morning of a week that sells out, or come on the next one.
    "nothing": ([], []),
    "nothing of a shelf that broke empty": ([one_broke], []),
    "nothing if no row has groups": ([named(TEA, groups={}), named(JAM, groups={})], []),
    "one mark": (
        [found_at_a_count(TEA, 3)],
        [sold_out("1 of 5 open weeks marked as sold out (20%)", "tea", "2024-01-15")],
    ),
    # The example is the latest week, whatever its row. Here no other week comes after it.
    "three marks": (
        [found_at_a_count(TEA, 2), found_at_a_count(TEA, 5), found_at_a_count(JAM, 7)],
        [sold_out("3 of 5 open weeks marked as sold out (60%)", "jam", "2024-02-12")],
    ),
    "a week with nothing to sell": ([found_at_a_count(TEA, 6)], [BARE_ONCE]),
    "a row without groups": ([named(JAM, groups={})], [UNGROUPED]),
    "all of it": (
        [found_at_a_count(TEA, 3), found_at_a_count(TEA, 6), named(JAM, groups={})],
        [
            sold_out("1 of 5 open weeks marked as sold out (20%)", "tea", "2024-01-15"),
            BARE_ONCE,
            UNGROUPED,
        ],
    ),
}


@pytest.mark.parametrize("name", SAID)
def test_what_can_be_right_is_said_and_not_refused(name: str, tmp_path: Path) -> None:
    changes, lines = SAID[name]
    path = tmp_path / "log.json"
    path.write_text(json.dumps(by_hand(*changes)))
    log, _ = read_log(path)
    assert doubts(log) == lines


def test_one_mark_among_thousands_is_no_share_of_0(tmp_path: Path) -> None:
    log = by_hand()
    for part in LISTS:
        log[part] = [copy.deepcopy(line) for _ in range(500) for line in log[part]]
    log["rows"] = [
        row | {"id": f"{row['id']} {store}", "store": store}
        for store in range(500)
        for row in log["rows"]
    ]
    found_at_a_count(TEA, 3)(log)
    path = tmp_path / "log.json"
    path.write_text(json.dumps(log))
    share = "1 of 2,500 open weeks marked as sold out (0.04%)"
    assert doubts(read_log(path)[0]) == [sold_out(share, "tea 0", "2024-01-15")]


def test_the_command_says_it_and_orders_all_the_same(tmp_path: Path) -> None:
    changes, lines = SAID["all of it"]
    path, last = tmp_path / "log.json", date(2024, 2, 19)
    path.write_text(json.dumps(by_hand(*changes)))
    words = ["run", "--log", str(path), "--out", str(tmp_path / "weeks"), "--until"]
    # It speaks before it goes on, so also if it can't.
    result = CliRunner().invoke(app, [*words, "2024-02-26"])
    assert result.exit_code == 1 and result.stdout == ""
    *said, refused = result.stderr.splitlines()
    assert said == [f"log.json: {line}" for line in lines] and "can order for" in refused
    result = CliRunner().invoke(app, [*words, str(last)])
    assert result.exit_code == 0 and result.stderr.splitlines() == said
    assert result.stdout == f"7 new weeks in {tmp_path / 'weeks'}, for: MADE UP by hand\n"
    # The planner alone, which knows nothing of these lines, writes the same.
    run(*read_log(path), last, tmp_path / "again")
    written, again = (
        {one.name: one.read_text() for one in (tmp_path / folder).iterdir()}
        for folder in ("weeks", "again")
    )
    assert written == again and len(written) == 7


def test_a_yardstick_has_no_shop_log(tmp_path: Path) -> None:
    study = made_up()
    _, log = study.open(SHORT, 10, all_sales_shown=True)
    with pytest.raises(LogError, match="all sales"):
        save_log(tmp_path / "log.json", log, 0, "MADE UP")
    assert not (tmp_path / "log.json").exists()


def test_only_weekly_logs_have_a_file(tmp_path: Path) -> None:
    daily = replace(played().log, every=timedelta(days=1))
    with pytest.raises(LogError, match="7 days"):
        save_log(tmp_path / "log.json", daily, 0, "MADE UP")
    assert not (tmp_path / "log.json").exists()
