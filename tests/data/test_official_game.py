"""The organiser's own figures, from the organiser's own files. All costs are tenths of a euro."""

import csv
import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from support.build import recorded
from support.planners import Benchmark, FixedOrders

from shelffog import roster
from shelffog.data import STATE, Vn2, load_vn2
from shelffog.log import AllSalesLog, Planner, ShopLog
from shelffog.roster import Entry
from shelffog.rules import VN2, Stock, Units
from shelffog.shop import Demand, Shop, replay

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache"
ORDERS = ROOT / "tests" / "fixtures" / "official"
FIRST = date(2024, 4, 15)
NAME = "YARDSTICK official"
WEEKLY = [3806, 5332, 7848, 9154, 7332, 6032, 6040, 6934]


@pytest.fixture(scope="module")
def vn2() -> Vn2:
    if not (CACHE / "vn2").exists() and not os.environ.get("CI"):
        pytest.skip("run 'shelffog fetch vn2' first")
    return load_vn2(CACHE, last=date(2024, 6, 3))


def read(path: Path, vn2: Vn2, *columns: str) -> Units:
    with path.open(encoding="utf-8", newline="") as file:
        lines = list(csv.DictReader(file))
    assert [(int(line["Store"]), int(line["Product"])) for line in lines] == [
        (row.store, row.product) for row in vn2.rows
    ]
    return np.array([[int(line[column]) for column in columns] for line in lines])


@pytest.fixture(scope="module")
def official_orders(vn2: Vn2) -> Units:
    days = [FIRST + timedelta(weeks=week) for week in range(6)]
    files = [ORDERS / f"Week {i} - {day} - Order.csv" for i, day in enumerate(days, start=1)]
    return np.hstack([read(path, vn2, "Orders") for path in files])


@pytest.fixture
def shop(vn2: Vn2) -> Shop:
    path = CACHE / "vn2" / STATE
    opening = Stock(
        read(path, vn2, "End Inventory"), read(path, vn2, "In Transit W+1", "In Transit W+2")
    )
    return Shop(
        Demand(vn2.sales[:, vn2.weeks.index(FIRST) :], FIRST, timedelta(weeks=1)), VN2, opening
    )


def open_official_log(vn2: Vn2, shop: Shop) -> ShopLog:
    """The competitors saw all sales. A flagged week has no usable record."""
    known = vn2.weeks.index(FIRST)
    history = recorded(vn2.sales[:, :known], ~vn2.in_stock[:, :known])
    every = timedelta(weeks=1)
    return AllSalesLog.opening(vn2.rows, vn2.weeks[0], every, history, shop.stock, shop.open_now)


def play(vn2: Vn2, shop: Shop, planner: Planner, monkeypatch: pytest.MonkeyPatch) -> ShopLog:
    monkeypatch.setitem(roster._roster, NAME, Entry(lambda rules: planner, True))
    return replay(shop, NAME, open_official_log(vn2, shop))


def test_the_organisers_orders_cost_what_the_organiser_says(
    vn2: Vn2, shop: Shop, official_orders: Units, monkeypatch: pytest.MonkeyPatch
) -> None:
    play(vn2, shop, FixedOrders(official_orders), monkeypatch)
    weekly = shop.ledger().cost.sum(axis=0)
    assert weekly.tolist() == WEEKLY
    assert weekly[:2].sum() == 9138  # 913.8 euros of setup
    assert weekly[2:].sum() == 43340  # a score of 4,334.0 euros


class SixOrders(Benchmark):
    """The game has no order in its last two weeks."""

    def order(self, log: ShopLog, t: int) -> Units:
        order = super().order(log, t)
        return order if log.date_of(t) < FIRST + timedelta(weeks=6) else np.zeros_like(order)


def test_the_benchmark_writes_the_organisers_orders(
    vn2: Vn2, shop: Shop, official_orders: Units, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = play(vn2, shop, SixOrders(), monkeypatch)
    assert log.ordered[:, -8:-2].sum(axis=0).tolist() == [3987, 1657, 1043, 1359, 1401, 1932]
    assert np.array_equal(log.ordered[:, -8:-2], official_orders)
    assert shop.ledger().cost.sum(axis=0).tolist() == WEEKLY
