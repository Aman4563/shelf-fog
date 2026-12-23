"""Fetch the pinned files and read the VN2 sales. Nothing else in this package uses the network.

Every file is untrusted data: its size and SHA-256 must match ``data.lock`` before it is kept, and
again each time it is read.
"""

import csv
import hashlib
import io
import json
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path, PurePosixPath

import numpy as np
import numpy.typing as npt

LOCK = Path(__file__).resolve().parents[2] / "data.lock"
SALES_BEFORE = "Week 0 - 2024-04-08 - Sales.csv"
SALES_ALL = "Week 8 - 2024-06-03 - Sales.csv"
IN_STOCK = "Week 0 - In Stock.csv"
MASTER = "Week 0 - Master.csv"
STATE = "Week 0 - 2024-04-08 - Initial State.csv"
LAST_BEFORE_COMPETITION = date(2024, 4, 8)

Key = tuple[int, int]


class DataError(Exception):
    """A file is missing, changed or not what this package expects."""


@dataclass(frozen=True)
class Pin:
    path: str
    size: int
    sha256: str

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).name

    def matches(self, body: bytes) -> bool:
        return len(body) == self.size and hashlib.sha256(body).hexdigest() == self.sha256


@dataclass(frozen=True)
class Source:
    source: str
    revision: str
    base: str
    licence: str
    files: tuple[Pin, ...]


@dataclass(frozen=True)
class Row:
    """One product in one store. The groups are the publisher's codes for both."""

    id: str
    store: int
    product: int
    groups: dict[str, int]


@dataclass(frozen=True)
class Vn2:
    """Weekly sales. Both arrays are [row, week], and each week is named by its Monday.

    ``in_stock`` is the publisher's flag. False means an empty shelf at the end of the week, or,
    before a row's first sale, mostly a product that the store did not sell yet.
    """

    sales: npt.NDArray[np.int64]
    in_stock: npt.NDArray[np.bool_]
    rows: tuple[Row, ...]
    weeks: tuple[date, ...]


def sources() -> dict[str, Source]:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    return {
        name: Source(**{**entry, "files": tuple(Pin(**pin) for pin in entry["files"])})
        for name, entry in lock.items()
    }


def _download(url: str, limit: int) -> bytes:
    """At most one byte more than expected, so a file that grew is refused without reading it."""
    try:
        with urllib.request.urlopen(url, timeout=120) as reply:  # noqa: S310
            body: bytes = reply.read(limit + 1)
    except OSError as error:
        raise DataError(f"{url}: {error}") from error
    return body


def fetch(
    name: str, cache: Path, source: Source, download: Callable[[str, int], bytes] = _download
) -> Path:
    """Put the files of one source in ``cache/name``, and return that folder."""
    folder = cache / name
    folder.mkdir(parents=True, exist_ok=True)
    for pin in source.files:
        path = folder / pin.name
        if path.exists() and pin.matches(path.read_bytes()):
            continue
        body = download(source.base + urllib.parse.quote(pin.path), pin.size)
        if not pin.matches(body):
            raise DataError(f"{pin.name}: the size or hash differs from data.lock, not saved")
        part = path.with_suffix(".part")
        part.write_bytes(body)
        part.replace(path)
    return folder


def _table(folder: Path, name: str) -> tuple[list[str], list[Key], list[list[str]]]:
    """The names of the columns after Store and Product, the key of each row, and the cells."""
    pin = next(pin for pin in sources()["vn2"].files if pin.name == name)
    try:
        body = (folder / name).read_bytes()
    except FileNotFoundError as error:
        raise DataError(f"{name} is missing: run 'shelffog fetch vn2'") from error
    if not pin.matches(body):
        raise DataError(f"{name}: the hash differs from data.lock: run 'shelffog fetch vn2'")
    header, *lines = csv.reader(io.StringIO(body.decode("utf-8"), newline=""))
    if header[:2] != ["Store", "Product"]:
        raise DataError(f"{name}: expected the columns Store and Product")
    if any(len(line) != len(header) for line in lines):
        raise DataError(f"{name}: a line has the wrong number of columns")
    try:
        keys = [(int(line[0]), int(line[1])) for line in lines]
    except ValueError as error:
        raise DataError(f"{name}: {error}") from error
    if len(set(keys)) != len(keys):
        raise DataError(f"{name}: a row appears twice")
    return header[2:], keys, [line[2:] for line in lines]


def _weeks(names: list[str]) -> tuple[date, ...]:
    try:
        weeks = tuple(date.fromisoformat(name) for name in names)
    except ValueError as error:
        raise DataError(f"a week is not a date: {error}") from error
    expected = tuple(weeks[0] + timedelta(weeks=i) for i in range(len(weeks)))
    if weeks[0].weekday() != 0 or weeks != expected:
        raise DataError("the weeks are not consecutive Mondays")
    return weeks


def _units(cell: str) -> int:
    """Sales are written as "3.0"."""
    try:
        value = float(cell)
        units = int(value)
    except (ValueError, OverflowError) as error:
        raise DataError(f"sales of {cell!r}") from error
    if units != value or units < 0:
        raise DataError(f"sales of {cell!r} are not whole units")
    return units


def _flag(cell: str) -> bool:
    if cell not in ("True", "False"):
        raise DataError(f"a flag of {cell!r}")
    return cell == "True"


def _groups(cells: list[str], names: list[str]) -> dict[str, int]:
    try:
        return {name: int(cell) for name, cell in zip(names, cells, strict=True)}
    except ValueError as error:
        raise DataError(f"{MASTER}: {error}") from error


def load_vn2(cache: Path, last: date = LAST_BEFORE_COMPETITION) -> Vn2:
    """Read the weeks up to and including the one that starts on the Monday ``last``.

    The flag file also covers the eight competition weeks. The default leaves them out, so that
    nobody learns from flags that weren't known then. Ask for 2024-06-03 to get every week.
    """
    folder = cache / "vn2"
    names, keys, sales_cells = _table(folder, SALES_ALL)
    before_names, before_keys, before_cells = _table(folder, SALES_BEFORE)
    flag_names, flag_keys, flag_cells = _table(folder, IN_STOCK)
    group_names, master_keys, master_cells = _table(folder, MASTER)
    state_keys = _table(folder, STATE)[1]
    if any(other != keys for other in (before_keys, flag_keys, master_keys, state_keys)):
        raise DataError("the files don't share one row order")
    if flag_names != names:
        raise DataError("the sales and the flags don't cover the same weeks")
    weeks = _weeks(names)
    sales = np.array([[_units(cell) for cell in line] for line in sales_cells], dtype=np.int64)
    before = np.array([[_units(cell) for cell in line] for line in before_cells], dtype=np.int64)
    count = len(before_names)
    if before_names != names[:count] or not np.array_equal(before, sales[:, :count]):
        raise DataError("the two sales files disagree")
    in_stock = np.array([[_flag(cell) for cell in line] for line in flag_cells], dtype=np.bool_)
    if last not in weeks:
        raise DataError(f"no week starts on {last}: choose a Monday, {weeks[0]} to {weeks[-1]}")
    end = weeks.index(last) + 1
    # Copies, so that the later weeks can't be reached through the array's base.
    sales, in_stock = sales[:, :end].copy(), in_stock[:, :end].copy()
    sales.flags.writeable = False
    in_stock.flags.writeable = False
    rows = tuple(
        Row(f"{store}-{product}", store, product, _groups(cells, group_names))
        for (store, product), cells in zip(keys, master_cells, strict=True)
    )
    return Vn2(sales, in_stock, rows, weeks[:end])
