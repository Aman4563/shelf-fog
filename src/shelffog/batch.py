"""Order for one week after another from a shop's own log, and write each week down.

A weekly job calls this again and again with a longer log. Every time, all weeks are worked out
from the beginning, each one from the log as it was on its own Monday morning. So a week that was
written before comes out the same. If it doesn't, the log, the settings or the code have changed
since, and nothing is overwritten.

The planner learns anew on fixed dates. Alarms are written down for a person to read. They change
no order.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import lightgbm
import numpy as np

from shelffog import __version__
from shelffog.data import Row
from shelffog.level import STARTS
from shelffog.log import Observed, ShopLog
from shelffog.monitor import Watch
from shelffog.planner import LevelPlanner
from shelffog.registry import fingerprint, write_whole
from shelffog.roster import REFITTED, ROSTER, name_of, watch_of
from shelffog.rules import VN2, Stock
from shelffog.settings import FILE, read_settings

PLANNER = name_of(*REFITTED, STARTS[0])
MARKS = ("open", "ended_empty", "not_observed", "nothing_to_sell")
UNITS = ("sold", "ordered", "shelf", "transit")


class BatchError(Exception):
    """The weeks can't be written as asked."""


def save_log(path: Path, log: ShopLog, first: int, what: str) -> None:
    """Write a log as JSON. ``first``: the period of the first order. ``what``: whose log it is."""
    if log.all_sales_shown:
        raise BatchError("this log shows all sales, so it is not a shop's own")
    found = {
        "what": what,
        "start": str(log.start),
        "days": log.every.days,
        "first_order": first,
        "rows": [asdict(row) for row in log.rows],
    }
    arrays = {name: getattr(log, name).astype(np.int64).tolist() for name in (*MARKS, *UNITS)}
    write_whole(path, json.dumps(found | arrays) + "\n")


def read_log(path: Path) -> tuple[ShopLog, int]:
    """A log and the period of its first order. It is built up again week by week, and checked."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        arrays = {name: np.array(found[name], np.int64) for name in UNITS}
        arrays |= {name: np.array(found[name], np.int64) == 1 for name in MARKS}
        return _rebuilt(found, arrays), int(found["first_order"])
    except KeyError as error:
        raise BatchError(f"{path.name} has no {error}") from error
    except (ValueError, TypeError, IndexError) as error:
        raise BatchError(f"{path.name} is not the log of a shop: {error}") from error


def _rebuilt(found: Mapping[str, Any], arrays: Mapping[str, Any]) -> ShopLog:
    first, now = int(found["first_order"]), arrays["sold"].shape[1]
    if not 0 <= first <= now:
        raise ValueError(f"first_order must lie between 0 and {now}")
    for name in ("ordered", *MARKS[1:]):
        if arrays[name].shape != arrays["sold"].shape:
            raise ValueError(f"{name} doesn't have the same rows and periods as sold")
    if arrays["ordered"][:, :first].any() or arrays["open"][:, :first].any():
        raise ValueError("there are open rows or orders before the first order")

    def seen(at: slice | int) -> Observed:
        names = ("sold", "ended_empty", "not_observed", "nothing_to_sell")
        return Observed(*(arrays[name][:, at] for name in names))

    def stock(period: int) -> Stock:
        return Stock(arrays["shelf"][:, period], arrays["transit"][:, period])

    log = ShopLog.opening(
        tuple(Row(**row) for row in found["rows"]),
        date.fromisoformat(found["start"]),
        timedelta(days=int(found["days"])),
        seen(slice(first)),
        stock(first),
        arrays["open"][:, first],
    )
    for period in range(first, now):
        after = (stock(period + 1), arrays["open"][:, period + 1])
        log = log.append(arrays["ordered"][:, period], seen(period), *after)
    return log


def _hash(parts: list[bytes]) -> str:
    return hashlib.sha256(b"\0".join(parts)).hexdigest()[:16]


def _code() -> str:
    """Of all modules of this package. Git may not be there where a shop runs it."""
    files = sorted(Path(__file__).parent.glob("*.py"))
    return _hash([part for path in files for part in (path.name.encode(), path.read_bytes())])


def _settings() -> str:
    return _hash([FILE.read_bytes()])


def _watch(name: str) -> Watch | None:
    """All four numbers, if alarm levels are known for this planner."""
    settings = read_settings()
    forecaster, *rest = name.split("/")
    known = forecaster in settings.alarms and tuple(rest[:2]) == REFITTED[1:]
    return watch_of(settings, forecaster, VN2.lead + 1) if known else None


def run(log: ShopLog, first: int, until: date, out: Path, name: str = PLANNER) -> int:
    """Write one file per week up to the one that holds the date ``until``.

    Returns how many weeks are new.
    """
    if name not in ROSTER or ROSTER[name].yardstick or ROSTER[name].every != log.every:
        raise BatchError(f"no shop can run {name!r} with this log")
    last = (until - log.start) // log.every
    if not first <= last <= log.now:
        raise BatchError(
            f"this log can order for the weeks from {log.date_of(first)} to {log.date_of(log.now)}"
        )
    planner, watch = ROSTER[name].make(VN2), _watch(name)
    if not isinstance(planner, LevelPlanner):
        raise BatchError(f"{name} keeps no forecasts")
    libraries = {"numpy": np.__version__, "lightgbm": lightgbm.__version__}
    version = {"package": __version__, "code": _code(), "settings": _settings()}
    new = 0
    for t in range(first, last + 1):
        morning = log.until(t)
        issued = planner.issued if t > first else np.full(morning.sold.shape, np.nan)
        alarms = watch.look(morning, issued) if watch else None
        orders = planner.order(morning, t)
        week = {
            "week": str(log.date_of(t)),
            "planner": name,
            "version": version | {"libraries": libraries},
            "log": fingerprint(morning)[:16],
            "learned_anew": planner.refitted[-1:] == [t - first],
            "level": planner.levels[-1],
            "orders": {row.id: int(units) for row, units in zip(log.rows, orders, strict=True)},
            "alarms": None
            if alarms is None
            else [{"row": log.rows[one.row].id, "suspects": one.kind} for one in alarms],
        }
        new += _save(out / f"{week['week']}.json", json.dumps(week, indent=1) + "\n")
    return new


def _save(path: Path, text: str) -> bool:
    """Whether the file is new."""
    if not path.exists():
        write_whole(path, text)
        return True
    if path.read_text(encoding="utf-8") != text:
        raise BatchError(
            f"{path.name} would come out differently now: it was written from another log, or by "
            "other code, settings or libraries. Nothing was overwritten. Choose another folder."
        )
    return False
