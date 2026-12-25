"""The file of a shop's log, for ``shelffog run``.

It holds one JSON object. ``what`` says whose log it is. ``weeks`` has the date on which each week
on record begins, 7 days apart. ``first_order`` is the one on which the first order was placed, or
the next one if that is still to come. ``rows`` has the ``id``, ``store``, ``product`` and
``groups`` of each product in a store, as in ``Row``, and none twice. All other parts have one line
per row, in the same order:

- One entry for each week: the units ``sold`` and ``ordered``, and the marks 0 or 1 that
  ``Observed`` explains, ``ended_empty``, ``not_observed`` and ``nothing_to_sell``.
- One entry for each morning on which a week begins, also for the one after the last week: the mark
  ``open``, which says that the row may be ordered, and the stock before the delivery. ``shelf`` is
  a list of one number, and ``transit`` one of two: what arrives on that day, and a week later.
  Stock from before the first order isn't used.

A file is checked before anything is made of it. What is wrong is said in one sentence, with the row
and the week.

- An open row that sold all it had, or had nothing, needs the mark ``ended_empty`` for that week,
  unless the week is ``not_observed``. Without the mark, its shelf looks like one with goods left,
  and the next orders get too small. If it had nothing, the week needs the mark ``nothing_to_sell``
  too. Without that, it counts as a shelf that sold out, and the next orders get too large.
- A byte-order mark at the front of the file is refused, and so is a key that is there twice, or a
  code above 1,000,000,000, such as a bar code of 13 digits for a ``product``.
- Not checked is whether the stock of two mornings fits what was delivered and sold between them,
  because real goods also break or get lost. So nothing asks for the mark ``ended_empty`` where a
  shelf emptied that way, nor before the first order, though such weeks need it just as much.
- Two things can be right, so ``doubts`` only says them: goods on the shelf on the morning after a
  week marked ``ended_empty``, which a count may have found, and rows without ``groups`` among
  others that have some.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from shelffog.data import Row
from shelffog.log import Observed, ShopLog
from shelffog.registry import write_whole
from shelffog.rules import MOST_UNITS, VN2, Stock, Units

WEEK = timedelta(weeks=1)
WEEKLY = ("sold", "ordered", "ended_empty", "not_observed", "nothing_to_sell")
MORNINGS = ("open", "shelf", "transit")  # one entry more than the weeks
COLUMNS = {"shelf": VN2.shelf_columns, "transit": VN2.lead}
UNITS = ("sold", "ordered", *COLUMNS)  # the others are marks
PARTS = ("what", "weeks", "first_order", "rows", *WEEKLY, *MORNINGS)
WHOLE = f"a whole number from 0 to {MOST_UNITS:,}"


class LogError(Exception):
    """This is not the log of a shop. The message says why, and where."""


def save_log(path: Path, log: ShopLog, first: int, what: str) -> None:
    """``first``: the period of the first order. ``what``: whose log it is."""
    if log.all_sales_shown:
        raise LogError("this log shows all sales, so it is not a shop's own")
    if log.every != WEEK:
        raise LogError("only a log with periods of 7 days has a file")
    found = {
        "what": what,
        "weeks": [str(log.date_of(period)) for period in range(log.now)],
        "first_order": str(log.date_of(first)),
        "rows": [asdict(row) for row in log.rows],
    }
    lines = {name: getattr(log, name).astype(np.int64).tolist() for name in (*WEEKLY, *MORNINGS)}
    write_whole(path, json.dumps(found | lines) + "\n")


def read_log(path: Path) -> tuple[ShopLog, int]:
    """A log that was checked, and the period of its first order."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object)
    except (OSError, ValueError, RecursionError) as error:
        raise LogError(f"{path.name} holds no JSON: {error}") from error
    except LogError as error:
        raise LogError(f"{path.name}: {error}") from error
    try:
        return _checked(found)
    except LogError as error:
        raise LogError(f"{path.name}: {error}") from error


def doubts(log: ShopLog) -> list[str]:
    """What looks wrong in a log that was checked, but can be right: one line for each kind.

    A count can find goods on a shelf that everybody took for empty. Only open weeks are looked at,
    because stock from before a row opens isn't this shop's.
    """
    empty, nothing = log.open[:, :-1] & log.ended_empty, log.nothing_to_sell
    left = log.shelf[:, 1:].sum(axis=2) > 0
    lines = []
    for marked, kind, marks in [
        (empty & ~nothing, "sold out", 'the mark "ended_empty" is'),
        (
            empty & nothing,
            "ones with nothing to sell",
            'the marks "ended_empty" and "nothing_to_sell" are',
        ),
    ]:
        odd = np.argwhere((marked & left).T)  # [week, row], so that the latest week is the last
        if len(odd):
            week, row = odd[-1].tolist()
            lines.append(
                f"in {_of(len(odd), int(marked.sum()), f'open weeks marked as {kind}')}, goods "
                "were on the shelf the next morning, before the delivery, most recently in row "
                f"{_shown(log.rows[row].id)} after the week of {log.date_of(week)}. If {marks} "
                "wrong there, the next orders get too large. If the goods stand under "
                '"transit" as well, they count twice, and the orders get too small.'
            )
    bare = [row.id for row in log.rows if not row.groups]
    if 0 < len(bare) < len(log.rows):
        lines.append(
            f'"groups" is empty for {_of(len(bare), len(log.rows), "rows")}, such as row '
            f"{_shown(bare[0])}, and not for the others. The trees learn from it which rows are "
            "alike, so the next orders of all rows can get too large or too small."
        )
    return lines


def _of(part: int, whole: int, what: str) -> str:
    return f"{part:,} of {whole:,} {what} ({100 * part / whole:.3g}%)"


def _object(pairs: Sequence[tuple[str, object]]) -> dict[str, object]:
    """Of two equal keys, only the last one would count, and nobody would know of the other."""
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise LogError(
                f"the key {_shown(key)} is there twice, the second time after {_shown(found)}"
            )
        found[key] = value
    return found


def _checked(found: object) -> tuple[ShopLog, int]:
    if not isinstance(found, dict):
        raise LogError("this is not one JSON object")
    for name in PARTS:
        if name not in found:
            raise LogError(f'there is no "{name}"')
    if not isinstance(found["what"], str):
        raise LogError('"what" has to say whose log this is')
    weeks = _weeks(found["weeks"])
    mornings = [*weeks, weeks[-1] + WEEK]
    ordered = _date("first_order", found["first_order"])
    if ordered not in mornings:
        raise LogError(f"the first order was on {ordered}, when no week of this log begins")
    first, rows = mornings.index(ordered), _rows(found["rows"])
    lines = {name: _lines(name, found[name], rows, weeks) for name in WEEKLY}
    lines |= {name: _lines(name, found[name], rows, mornings) for name in MORNINGS}
    arrays = {name: line if name in UNITS else line == 1 for name, line in lines.items()}
    _refuse_contradictions(arrays, rows, mornings, first)
    return _built(arrays, rows, weeks[0], first), first


def _shown(value: object) -> str:
    """As it stands in the file, or how it begins."""
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 40 else f"{text[:36]} ..."


def _date(part: str, value: object) -> date:
    text = value if isinstance(value, str) else ""
    try:
        # The pattern keeps out other ways to write a date, and a year after which there is no next.
        if re.fullmatch(r"[12]\d{3}-\d\d-\d\d", text, re.ASCII):
            return date.fromisoformat(text)
    except ValueError:
        pass
    raise LogError(f'"{part}" holds {_shown(value)}, which is no date like 2021-04-12')


def _weeks(found: object) -> list[date]:
    if not isinstance(found, list) or not found:
        raise LogError('"weeks" has to be a list of the dates on which the weeks begin')
    weeks = [_date("weeks", one) for one in found]
    for one, two in pairwise(weeks):
        if two > one + WEEK and (two - one).days % WEEK.days == 0:
            raise LogError(f"the week of {one + WEEK} is missing: {two} comes right after {one}")
        if two != one + WEEK:
            raise LogError(f"the week after {one} begins on {one + WEEK}, not on {two}")
    return weeks


def _is_whole(value: object) -> bool:
    """Whether this is a number of units. 3.0 is one, and true is none."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return 0 <= value <= MOST_UNITS and value == int(value)


def _rows(found: object) -> tuple[Row, ...]:
    if not isinstance(found, list) or not found:
        raise LogError('"rows" has to be a list of all products in their stores')
    rows: dict[str, Row] = {}
    names: dict[tuple[int, int], str] = {}  # of each product in a store
    for place, one in enumerate(found, 1):
        name = one.get("id") if isinstance(one, dict) else None
        if not isinstance(name, str) or not name:
            raise LogError(f'row {place} has no "id", a text that names it')
        if name in rows:
            other = list(rows).index(name) + 1
            raise LogError(f"rows {other} and {place} are both named {_shown(name)}")
        for part in ("store", "product", "groups"):
            if part not in one:
                raise LogError(f'row {_shown(name)} has no "{part}"')
        store, product, groups = one["store"], one["product"], one["groups"]
        if not isinstance(groups, dict):
            raise LogError(f'row {_shown(name)} has {_shown(groups)} as "groups", not an object')
        for part, code in [("store", store), ("product", product), *groups.items()]:
            if not _is_whole(code):
                raise LogError(f'row {_shown(name)} has {_shown(code)} as "{part}", not {WHOLE}')
        codes = {part: int(code) for part, code in groups.items()}
        rows[name] = row = Row(name, int(store), int(product), codes)
        other_name = names.setdefault((row.store, row.product), name)
        if other_name != name:
            both = f"{_shown(other_name)} and {_shown(name)}"
            raise LogError(f"rows {both} are both product {row.product} in store {row.store}")
    return tuple(rows.values())


def _lines(name: str, found: object, rows: Sequence[Row], days: Sequence[date]) -> Units:
    """[row, period], and a third axis for stock, once each entry is known to be right."""
    if not isinstance(found, list) or len(found) != len(rows):
        raise LogError(f'"{name}" has to hold a line for each of the {len(rows)} rows')
    unit, when = ("morning", "on") if name in MORNINGS else ("week", "in the week of")
    for row, line in zip(rows, found, strict=True):
        if not isinstance(line, list) or len(line) != len(days):
            entries = len(line) if isinstance(line, list) else "no"
            raise LogError(
                f'row {_shown(row.id)} has {entries} entries under "{name}", not {len(days)}: '
                f"one for each {unit} from {days[0]} to {days[-1]}"
            )
        for day, entry in zip(days, line, strict=True):
            if fault := _fault(name, entry):
                value, wanted = fault
                raise LogError(
                    f'row {_shown(row.id)} has {_shown(value)} under "{name}" {when} {day}, '
                    f"not {wanted}"
                )
    return np.array(found, np.int64)


def _fault(name: str, entry: Any) -> tuple[object, str] | None:
    """What is wrong in one entry, and what should be there."""
    columns = COLUMNS.get(name)
    if columns and not (isinstance(entry, list) and len(entry) == columns):
        return entry, f"a list of length {columns}"
    for value in entry if columns else [entry]:
        if name in UNITS and not _is_whole(value):
            return value, WHOLE
        if name not in UNITS and value not in (0, 1):
            return value, "0 or 1"
    return None


def _refuse_contradictions(
    arrays: Mapping[str, Any], rows: Sequence[Row], days: Sequence[date], first: int
) -> None:
    """Between the marks, the units and the stock of a row."""
    sold, ordered, empty, unseen, nothing = (arrays[name] for name in WEEKLY)
    is_open = arrays["open"]
    there = arrays["shelf"].sum(axis=2) + arrays["transit"][..., 0]
    sold_all = is_open[:, :-1] & ~unseen & (sold == there[:, :-1])
    for wrong, words in [
        (is_open[:, :first], "is open on {day}, before the first order on {first}"),
        (~is_open[:, :-1] & (ordered > 0), "was ordered on {day}, but isn't open then"),
        (
            unseen & ((sold > 0) | empty | nothing),
            "has sales or an empty shelf in the week of {day}, which is marked as not observed",
        ),
        (
            sold_all & (sold == 0) & ~(empty & nothing),
            'had nothing to sell in the week of {day}, so it needs a 1 there under "ended_empty" '
            'and under "nothing_to_sell"',
        ),
        (
            nothing & ~empty,
            "had nothing to sell in the week of {day}, but its shelf isn't marked as empty",
        ),
        (
            nothing & (sold > 0),
            "sold {sold} in the week of {day}, which is marked as one with nothing to sell",
        ),
        (
            sold_all & ~empty,
            "sold {sold} in the week of {day}, which is all it had, so it needs a 1 there under "
            '"ended_empty"',
        ),
        (
            is_open[:, :-1] & (sold > there[:, :-1]),
            "sold {sold} in the week of {day}, but had only {there} to sell",
        ),
    ]:
        for row, week in np.argwhere(wrong)[:1].tolist():
            facts = {"sold": sold[row, week], "there": there[row, week]}
            said = words.format(day=days[week], first=days[first], **facts)
            raise LogError(f"row {_shown(rows[row].id)} {said}")


def _built(arrays: Mapping[str, Any], rows: tuple[Row, ...], start: date, first: int) -> ShopLog:
    """The log, built up again from the morning of the first order, week by week."""

    def seen(at: slice | int) -> Observed:
        names = ("sold", "ended_empty", "not_observed", "nothing_to_sell")
        return Observed(*(arrays[name][:, at] for name in names))

    def stock(period: int) -> Stock:
        return Stock(arrays["shelf"][:, period], arrays["transit"][:, period])

    is_open = arrays["open"]
    log = ShopLog.opening(rows, start, WEEK, seen(slice(first)), stock(first), is_open[:, first])
    for period in range(first, arrays["sold"].shape[1]):
        after = stock(period + 1), is_open[:, period + 1]
        log = log.append(arrays["ordered"][:, period], seen(period), *after)
    return log
