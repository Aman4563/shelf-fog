"""Fetch the pinned files and read the sales. Nothing else in this package uses the network.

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
from dataclasses import dataclass, fields
from datetime import date, timedelta
from enum import IntEnum
from pathlib import Path, PurePosixPath

import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

LOCK = Path(__file__).resolve().parents[2] / "data.lock"
SALES_BEFORE = "Week 0 - 2024-04-08 - Sales.csv"
SALES_ALL = "Week 8 - 2024-06-03 - Sales.csv"
IN_STOCK = "Week 0 - In Stock.csv"
MASTER = "Week 0 - Master.csv"
STATE = "Week 0 - 2024-04-08 - Initial State.csv"
LAST_BEFORE_COMPETITION = date(2024, 4, 8)

# FreshRetailNet-LT. Later days are held back for a final test, so nothing here can load them.
LT_LAST = date(2025, 1, 15)
LT_CHOICE_LAST = date(2024, 9, 30)
LT_SCALE = 1000  # Most sales are whole tenths, but a few need three decimals.
HOURS = 24
OPEN = slice(6, 22)
LT_GROUPS = (
    "city_id",
    "management_group_id",
    "first_category_id",
    "second_category_id",
    "third_category_id",
)
LT_COLUMNS = (
    "store_id",
    "product_id",
    *LT_GROUPS,
    "sale_amount",
    "hours_sale",
    "stock_hour6_22_cnt",
    "hours_stock_status",
)
USUAL_DAYS = 90
CAP = 3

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


class Basis(IntEnum):
    """Where one day's figure in ``Daily.estimated_demand`` comes from."""

    NO_RECORD = 0  # The files have no line for this day. The figure is 0 and means nothing.
    SOLD = 1  # No empty hour between 06:00 and 22:00: the sales as recorded.
    FROM_HOURS = 2  # Our estimate, from the hours with stock.
    FROM_MEAN = 3  # Our estimate: the usual day, because the hours with stock usually sell nothing.
    AT_LEAST = 4  # No earlier day to learn from: the sales, which demand can only exceed.


@dataclass(frozen=True)
class Daily:
    """Daily sales as whole numbers of 1/``LT_SCALE``. The arrays are [row, day].

    The publisher multiplied all sales by an undisclosed number, so these are not units.
    ``estimated_demand`` is recorded sales on ``known`` days and OUR ESTIMATE on the others:
    ``basis`` says which, day by day.
    """

    sold: npt.NDArray[np.int32]
    empty_hours: npt.NDArray[np.int8]  # Between 06:00 and 22:00. -1 when there is no record.
    known: npt.NDArray[np.bool_]
    estimated_demand: npt.NDArray[np.int32]
    basis: npt.NDArray[np.int8]
    rows: tuple[Row, ...]
    days: tuple[date, ...]


@dataclass(frozen=True)
class HourLines:
    """One line per row and day, in the order of the file."""

    store: npt.NDArray[np.int64]
    product: npt.NDArray[np.int64]
    groups: npt.NDArray[np.int32]  # [line, group], as in LT_GROUPS
    day: npt.NDArray[np.int32]  # days since 1970-01-01
    sold: npt.NDArray[np.int32]
    hourly: npt.NDArray[np.int32]  # [line, hour]
    empty: npt.NDArray[np.bool_]  # [line, hour]


_NO_LINES = HourLines(
    store=np.empty(0, np.int64),
    product=np.empty(0, np.int64),
    groups=np.empty((0, len(LT_GROUPS)), np.int32),
    day=np.empty(0, np.int32),
    sold=np.empty(0, np.int32),
    hourly=np.empty((0, HOURS), np.int32),
    empty=np.empty((0, HOURS), np.bool_),
)


def _whole(values: npt.NDArray[np.float64], what: str) -> npt.NDArray[np.int64]:
    """Sales as whole numbers of 1/LT_SCALE. Anything else is refused, never rounded away."""
    scaled = values * LT_SCALE
    whole = np.rint(scaled)
    # Written so that nan fails too.
    if not (np.abs(scaled - whole) < 1e-6).all() or (whole < 0).any():
        raise DataError(f"{what}: not a whole number of 1/{LT_SCALE}, or below zero")
    if (whole > np.iinfo(np.int32).max).any():
        raise DataError(f"{what}: larger than expected")
    return whole.astype(np.int64)


def _by_hour(column: pa.ChunkedArray, what: str) -> npt.NDArray[np.generic]:
    lists = column.combine_chunks()
    if not pc.all(pc.equal(pc.list_value_length(lists), HOURS)).as_py():
        raise DataError(f"{what}: a day doesn't have {HOURS} hours")
    flat = lists.flatten()
    if flat.null_count:
        raise DataError(f"{what}: an hour has no value")
    values: npt.NDArray[np.generic] = flat.to_numpy(zero_copy_only=False)
    return values.reshape(-1, HOURS)


def _lines(table: pa.Table, dates: pa.ChunkedArray) -> HourLines:
    if dates.null_count or any(column.null_count for column in table.columns):
        raise DataError("a line has an empty cell")
    if not pc.all(pc.match_substring_regex(dates, r"^\d{4}-\d{2}-\d{2}$")).as_py():
        raise DataError("a day is not written as a date")
    try:
        day = dates.to_numpy().astype(str).astype("datetime64[D]").astype(np.int32)
    except ValueError as error:
        raise DataError("a day is not a date") from error
    hourly = _whole(_by_hour(table["hours_sale"], "hours_sale").astype(np.float64), "hours_sale")
    status = _by_hour(table["hours_stock_status"], "hours_stock_status")
    if not np.isin(status, (0, 1)).all():
        raise DataError("hours_stock_status: not 0 or 1")
    empty = status == 1
    if not np.array_equal(empty[:, OPEN].sum(axis=1), table["stock_hour6_22_cnt"].to_numpy()):
        raise DataError("the empty hours and their count disagree")
    return HourLines(
        store=table["store_id"].to_numpy(),
        product=table["product_id"].to_numpy(),
        groups=np.column_stack([table[name].to_numpy() for name in LT_GROUPS]).astype(np.int32),
        day=day,
        sold=_whole(table["sale_amount"].to_numpy(), "sale_amount").astype(np.int32),
        hourly=hourly.astype(np.int32),
        empty=empty,
    )


def read_hours(
    cache: Path,
    name: str,
    since: date = date.min,
    until: date = LT_LAST,
    part: tuple[int, int] = (0, 1),
) -> HourLines:
    """Read ``fresh-lt`` or ``fresh-50k`` from ``since`` to ``until``, both included.

    The dates of a block of lines are read alone. A block with no wanted day is never opened
    further, and the other lines are dropped before anything looks at their values.

    ``part`` (i, n) keeps the products whose code leaves i when divided by n, to save memory.
    """
    if until > LT_LAST:
        raise DataError(f"days after {LT_LAST} are held back for a final test and can't be read")
    (pin,) = sources()[name].files
    path = cache / name / pin.name
    run = f"run 'shelffog fetch {name}'"
    if not path.exists():
        raise DataError(f"{name}/{pin.name} is missing: {run}")
    joined: dict[str, npt.NDArray[np.generic]] = {}
    # One open file for the check and the reading, so that it can't be swapped in between.
    with path.open("rb") as file:
        if path.stat().st_size != pin.size or (
            hashlib.file_digest(file, "sha256").hexdigest() != pin.sha256
        ):
            raise DataError(f"{name}/{pin.name}: the hash differs from data.lock: {run}")
        file.seek(0)
        try:
            parquet = pq.ParquetFile(file)
            blocks = {}
            for block in range(parquet.num_row_groups):
                dates = parquet.read_row_group(block, columns=["dt"])["dt"]
                wanted = pc.and_(
                    pc.greater_equal(dates, since.isoformat()),
                    pc.less_equal(dates, until.isoformat()),
                )
                # A line without a date stays, and is refused below.
                wanted = pc.fill_null(wanted, True)
                if pc.any(wanted).as_py() and part[1] > 1:
                    codes = parquet.read_row_group(block, columns=["product_id"])["product_id"]
                    wanted = pc.and_(wanted, pa.array(codes.to_numpy() % part[1] == part[0]))
                if pc.any(wanted).as_py():
                    blocks[block] = (wanted, dates.filter(wanted))
            # The room for all lines is reserved once: joining parts at the end would need it twice.
            total, end = sum(len(dates) for _, dates in blocks.values()), 0
            for block, (wanted, dates) in blocks.items():
                table = parquet.read_row_group(block, columns=list(LT_COLUMNS)).filter(wanted)
                found = _lines(table, dates)
                for field in fields(HourLines):
                    values = getattr(found, field.name)
                    if field.name not in joined:
                        joined[field.name] = np.empty((total, *values.shape[1:]), values.dtype)
                    joined[field.name][end : end + len(dates)] = values
                end += len(dates)
        except (pa.ArrowException, KeyError) as error:
            raise DataError(f"{name}/{pin.name} can't be read as expected") from error
    if not joined:
        return _NO_LINES
    return HourLines(**joined)  # type: ignore[arg-type]


def estimate_demand(
    sold: npt.NDArray[np.int32], hourly: npt.NDArray[np.int32], empty: npt.NDArray[np.bool_]
) -> tuple[npt.NDArray[np.int32], npt.NDArray[np.int8]]:
    """Demand of one row on its recorded days, in order, and the ``Basis`` of each figure.

    A day without an empty hour between 06:00 and 22:00 keeps its sales. For any other day we
    ESTIMATE: the sales in its hours with stock, divided by the share of a day that those hours
    usually make up. "Usually" is the last 90 such days before it, never a later one. The estimate
    is at most 3 times their mean, and never less than what was sold.
    """
    known = ~empty[:, OPEN].any(axis=1)
    totals = np.zeros((int(known.sum()) + 1, HOURS), dtype=np.int64)
    np.cumsum(hourly[known], axis=0, out=totals[1:])
    todo = np.flatnonzero(~known)
    end = np.cumsum(known)[todo]
    start = np.maximum(end - USUAL_DAYS, 0)
    usual = totals[end] - totals[start]
    count = end - start
    stocked = ~empty[todo]
    seen = (hourly[todo] * stocked).sum(axis=1)
    usual_seen = (usual * stocked).sum(axis=1)
    mean = usual.sum(axis=1) / np.maximum(count, 1)
    by_hours = seen * usual.sum(axis=1) / np.maximum(usual_seen, 1)
    estimate = np.where(usual_seen > 0, np.minimum(by_hours, CAP * mean), mean)
    basis = np.full(len(sold), Basis.SOLD, dtype=np.int8)
    basis[todo] = np.where(
        count == 0, Basis.AT_LEAST, np.where(usual_seen > 0, Basis.FROM_HOURS, Basis.FROM_MEAN)
    )
    demand = sold.copy()
    demand[todo] = np.maximum(sold[todo], np.rint(estimate).astype(np.int32))
    return demand, basis


@dataclass(frozen=True)
class _RowDays:
    """The recorded days of one row, in order."""

    row: Row
    day: npt.NDArray[np.int32]
    sold: npt.NDArray[np.int32]
    empty_hours: npt.NDArray[np.int8]
    demand: npt.NDArray[np.int32]
    basis: npt.NDArray[np.int8]


def _row_days(lines: HourLines) -> list[_RowDays]:
    order = np.lexsort((lines.day, lines.product, lines.store))
    store, product, day = lines.store[order], lines.product[order], lines.day[order]
    new_row = (np.diff(store) != 0) | (np.diff(product) != 0)
    if (~new_row & (np.diff(day) == 0)).any():
        raise DataError("a row has the same day twice")
    starts = np.concatenate([[0], np.flatnonzero(new_row) + 1])
    found = []
    for a, b in zip(starts, np.append(starts[1:], len(order)), strict=True):
        mine = order[a:b]
        groups, empty, sold = lines.groups[mine], lines.empty[mine], lines.sold[mine]
        if (groups != groups[0]).any():
            raise DataError("a row changes its groups")
        codes = dict(zip(LT_GROUPS, map(int, groups[0]), strict=True))
        row = Row(f"{store[a]}-{product[a]}", int(store[a]), int(product[a]), codes)
        empty_hours = empty[:, OPEN].sum(axis=1).astype(np.int8)
        demand, basis = estimate_demand(sold, lines.hourly[mine], empty)
        # A copy, because a slice would keep the days of every row in memory.
        found.append(_RowDays(row, day[a:b].copy(), sold, empty_hours, demand, basis))
    return found


def load_lt(cache: Path, until: date = LT_LAST) -> Daily:
    """Read FreshRetailNet-LT up to and including ``until``, which can't be after 2025-01-15.

    The hourly figures are large, so half of the products are read at a time.
    """
    found: list[_RowDays] = []
    for half in range(2):
        lines = read_hours(cache, "fresh-lt", until=until, part=(half, 2))
        if len(lines.day):
            found += _row_days(lines)
        del lines
    if not found:
        raise DataError(f"fresh-lt has no day up to {until}")
    found.sort(key=lambda one: (one.row.store, one.row.product))
    first = min(int(one.day[0]) for one in found)
    shape = (len(found), (until - date(1970, 1, 1)).days - first + 1)
    sold = np.zeros(shape, dtype=np.int32)
    empty_hours = np.full(shape, -1, dtype=np.int8)
    demand = np.zeros(shape, dtype=np.int32)
    basis = np.full(shape, Basis.NO_RECORD, dtype=np.int8)
    for i, one in enumerate(found):
        at = one.day - first
        sold[i, at], empty_hours[i, at] = one.sold, one.empty_hours
        demand[i, at], basis[i, at] = one.demand, one.basis
    known = empty_hours == 0
    for array in (sold, empty_hours, known, demand, basis):
        array.flags.writeable = False
    start = date(1970, 1, 1) + timedelta(days=first)
    days = tuple(start + timedelta(days=i) for i in range(shape[1]))
    return Daily(sold, empty_hours, known, demand, basis, tuple(one.row for one in found), days)


def qualifying(daily: Daily) -> dict[str, npt.NDArray[np.bool_]]:
    """The rows left after each rule, in order. Only days to 2024-09-30 are looked at."""
    end = sum(day <= LT_CHOICE_LAST for day in daily.days)
    recorded = (daily.empty_hours[:, :end] >= 0).sum(axis=1)
    known = daily.known[:, :end].sum(axis=1)
    enough = recorded >= 180
    return {
        "recorded": recorded > 0,
        "180 days": enough,
        # In whole numbers, so that exactly 80% passes.
        "80% known": enough & (known * 5 >= recorded * 4),
    }


def choose_rows(daily: Daily, seed: int = 7, n: int = 1000) -> tuple[Row, ...]:
    """At most ``n`` qualifying rows, drawn by a seeded hash and returned in the order of ``daily``.

    A hash gives the same draw with every version of numpy, and whatever days were loaded.
    """
    passed = np.flatnonzero(qualifying(daily)["80% known"])
    draw = sorted(
        passed, key=lambda i: hashlib.sha256(f"{seed}:{daily.rows[i].id}".encode()).digest()
    )
    return tuple(daily.rows[i] for i in sorted(draw[:n]))
