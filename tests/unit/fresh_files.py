"""Small made-up files in the shape of the fresh-food sales. Nothing here is real data."""

import hashlib
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from shelffog import data
from shelffog.data import Pin, Source

Line = dict[str, Any]
SCHEMA = pa.schema(
    [
        *[(name, pa.int64()) for name in ("store_id", "product_id", *data.LT_GROUPS)],
        ("dt", pa.string()),
        ("sale_amount", pa.float64()),
        ("hours_sale", pa.list_(pa.float64())),
        ("stock_hour6_22_cnt", pa.int32()),
        ("hours_stock_status", pa.list_(pa.int32())),
    ]
)


def line(
    day: date | str,
    sales: dict[int, int] | None = None,
    empty: Sequence[int] = (),
    store: int = 1,
    product: int = 1,
) -> Line:
    """One day of one row. ``sales`` gives hour -> thousandths; ``empty`` lists the empty hours."""
    sales = {9: 100, 18: 100} if sales is None else sales
    return {
        "store_id": store,
        "product_id": product,
        **{name: 1 for name in data.LT_GROUPS},
        "dt": str(day),
        "sale_amount": sum(sales.values()) / data.LT_SCALE,
        "hours_sale": [sales.get(hour, 0) / data.LT_SCALE for hour in range(24)],
        "stock_hour6_22_cnt": sum(6 <= hour < 22 for hour in empty),
        "hours_stock_status": [int(hour in empty) for hour in range(24)],
    }


def run_of_days(first: date, count: int, **kwargs: Any) -> list[Line]:
    return [line(first + timedelta(days=i), **kwargs) for i in range(count)]


def install(
    cache: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    blocks: Sequence[Sequence[Line]],
) -> Path:
    """Write one block of the file per list of lines, and pin the result."""
    path = cache / name / "train.parquet"
    path.parent.mkdir(exist_ok=True)
    with pq.ParquetWriter(path, SCHEMA) as writer:
        for block in blocks:
            writer.write_table(pa.Table.from_pylist(list(block), schema=SCHEMA))
    body = path.read_bytes()
    pin = Pin("data/train.parquet", len(body), hashlib.sha256(body).hexdigest())
    source = Source("https://example.org", "r", "https://example.org/r/", "none", (pin,))
    known = {**data.sources(), name: source}
    monkeypatch.setattr(data, "sources", lambda: known)
    return cache
