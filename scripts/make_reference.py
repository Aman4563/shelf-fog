#!/usr/bin/env python3
"""Write what Python's own shop and planners do, for the TypeScript engine to equal.

Usage: uv run python scripts/make_reference.py web/.reference

The files are made again for every test run and never committed. ``histories.json`` holds 200
made-up shops and one case worked out by hand, ``game.json`` the 12 rows of the data file, and
``page.json`` a half year of a page's visitor for each of them.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from make_bundle import GAME, PLANNERS, choose, subset  # noqa: E402

from eval.measure import forecast_errors  # noqa: E402
from eval.periods import LAST_OPEN, WEEK, seal  # noqa: E402
from eval.studies import Study, weekly_study  # noqa: E402
from shelffog.data import Row, load_vn2  # noqa: E402
from shelffog.forecast import season  # noqa: E402
from shelffog.log import AllSalesLog, Observed, ShopLog  # noqa: E402
from shelffog.planner import LevelPlanner  # noqa: E402
from shelffog.repair import Floats, History, repair  # noqa: E402
from shelffog.roster import ROSTER  # noqa: E402
from shelffog.rules import VN2, Rules, Stock, Units  # noqa: E402
from shelffog.settings import LOST, read_settings  # noqa: E402
from shelffog.shop import Demand, Shop, replay_with_notes  # noqa: E402

HISTORIES, SEED = 200, 20260110


def rules(lost: int) -> Rules:
    return Rules(VN2.lead, VN2.shelf_life, VN2.hold, lost, VN2.expired)


def logged(log: ShopLog, past: int) -> dict[str, Any]:
    """What the log holds from the first played week on, [row][week]."""
    return {
        "sold": log.sold[:, past:].tolist(),
        "endedEmpty": log.ended_empty[:, past:].tolist(),
        "notObserved": log.not_observed[:, past:].tolist(),
        "nothingToSell": log.nothing_to_sell[:, past:].tolist(),
        "ordered": log.ordered[:, past:].tolist(),
        "shelf": log.shelf[:, past:, 0].tolist(),
        "transit": log.transit[:, past:].tolist(),
    }


def ledger_of(shop: Shop) -> dict[str, Any]:
    ledger = shop.ledger()
    return {name: getattr(ledger, name).tolist() for name in ("left", "lost", "cost")}


class Case:
    """One shop: recorded history, hidden demand, opening stock and the visitor's orders."""

    def __init__(
        self,
        names: list[str],
        first: date,
        history: Observed,
        wanted: Units,
        hidden: np.ndarray,
        stock: Stock,
        lost: int,
        orders: Units,
    ) -> None:
        self.rows = tuple(Row(name, i, 1, {}) for i, name in enumerate(names))
        self.first, self.history, self.wanted, self.hidden = first, history, wanted, hidden
        self.stock, self.lost, self.orders = stock, lost, orders

    def open(self, demand: Demand, all_sales: bool) -> tuple[Shop, ShopLog]:
        shop = Shop(demand, rules(self.lost), self.stock)
        past = self.history.sold.shape[1]
        kind = AllSalesLog if all_sales else ShopLog
        log = kind.opening(
            self.rows, self.first - past * WEEK, WEEK, self.history, shop.stock, shop.open_now
        )
        return shop, log

    def visitor(self, demand: Demand) -> dict[str, Any]:
        shop, log = self.open(demand, False)
        for week in self.orders.T:
            seen = shop.step(week)
            log = log.append(week, seen, shop.stock, shop.open_now)
        return {"log": logged(log, self.history.sold.shape[1]), "ledger": ledger_of(shop)}

    def planners(self, demand: Demand, seen: Counter[str]) -> dict[str, Any]:
        past = self.history.sold.shape[1]
        found = {}
        for view, name in PLANNERS.items():
            shop, log = self.open(demand, view == "all-sales")
            done = replay_with_notes(shop, name, log)
            planner = done.planner
            assert isinstance(planner, LevelPlanner)  # noqa: S101
            issued = planner.issued[:, past:]
            found[view] = {
                "log": logged(done.log, past),
                "ledger": ledger_of(shop),
                "forecast": issued.tolist(),
                "level": planner.levels,
            }
            count(seen, view, planner, done.log, past)
        return found

    def public(self) -> dict[str, Any]:
        return {
            "rows": [row.id for row in self.rows],
            "firstWeek": str(self.first - self.history.sold.shape[1] * WEEK),
            "firstPlayed": str(self.first),
            "history": {
                "sold": self.history.sold.tolist(),
                "notObserved": self.history.not_observed.tolist(),
            },
            "opening": {
                "shelf": self.stock.shelf[:, 0].tolist(),
                "transit": self.stock.transit.tolist(),
            },
            "wanted": self.wanted.tolist(),
            "hidden": self.hidden.tolist(),
            "orders": self.orders.tolist(),
            "lost": self.lost,
        }


def count(seen: Counter[str], view: str, planner: LevelPlanner, log: ShopLog, past: int) -> None:
    """How often the shops reach the places where the two languages could part."""
    issued, levels = planner.issued[:, past:], np.array(planner.levels)
    position = (log.shelf[:, past:-1].sum(axis=2)) + log.transit[:, past:-1].sum(axis=2)
    exact = issued * levels - position
    # Above an even number, rounding half up and half to even differ. Above an odd one they agree.
    half = (exact > 0) & (exact % 1 == 0.5)
    seen["halves above an even number"] += int((half & (exact % 2 == 0.5)).sum())
    seen["halves above an odd number"] += int((half & (exact % 2 == 1.5)).sum())
    steps = np.diff(levels)
    seen["level up"] += int((steps > 0).sum())
    seen["level down"] += int((steps < 0).sum())
    seen["level at 0"] += int((levels == 0).sum())
    seen["level at 6"] += int((levels == 6).sum())
    seen["nothing to sell"] += int(log.nothing_to_sell[:, past:].sum())
    seen["weeks without a record"] += int(log.not_observed[:, past:].sum())
    current = np.full(log.sold.shape, np.nan)
    current[:, past:] = issued / planner.cover
    history = repair(log, planner.view, current, planner.cadence.window)
    factors = season(history)
    seen["season"] += int((factors != 1).any())
    weeks = [history.date_of(i).isocalendar().week for i in range(history.now)]
    seen["week 53 with a season"] += int((factors != 1).any() and 53 in weeks)
    if view == "floor":
        seen["floor above sales"] += int((history.value > log.sold).sum())


def made_up(number: int) -> Case:
    rng = np.random.default_rng([SEED, number])
    size = int(rng.integers(1, 17))
    long = number % 10 == 0
    past = int(rng.integers(0, 4)) if number % 7 == 0 else int(rng.integers(4, 131))
    weeks = 200 if long else int(rng.integers(1, 61))
    first = date(2019, 1, 7) + int(rng.integers(0, 150)) * WEEK
    mean = rng.choice([0.0, 0.2, 1.0, 4.0, 25.0, 300.0], size)
    total = past + weeks
    wave = 1 + rng.uniform(0, 0.8) * np.sin(2 * np.pi * (np.arange(total) / 52 + rng.random()))
    change = np.ones((size, total))
    change[:, int(rng.integers(0, total)) :] = rng.choice([0.0, 0.3, 1.0, 3.0])
    if number % 20 == 10:
        # Demand that keeps growing: the level climbs to the end of its range.
        change = np.tile(1.04 ** np.maximum(np.arange(total) - past, 0), (size, 1))
    sold = rng.poisson(mean[:, None] * wave * change * rng.gamma(2, 0.5, (size, total)))
    sold = np.minimum(sold, 100_000).astype(np.int64)
    if number % 20 == 0:
        sold[:, past:] = 0  # Nobody wants anything more: the level falls to 0.
    gaps = rng.random((size, total)) < (0.08 if number % 3 else 0)
    record = np.where(gaps, 0, sold)[:, :past]
    none = np.zeros((size, past), np.bool_)
    history = Observed(record, none, gaps[:, :past], none)
    stock = Stock(
        rng.integers(0, 9, (size, 1)), rng.integers(0, 6, (size, 2)) * (rng.random() < 0.8)
    )
    orders = rng.integers(0, 2 * np.maximum(mean, 1).astype(np.int64) + 1, (weeks, size)).T
    return Case(
        [f"{i}-1" for i in range(size)],
        first,
        history,
        sold[:, past:],
        gaps[:, past:],
        stock,
        LOST[number % 3],
        orders.astype(np.int64),
    )


def halves() -> Case:
    """Steady sales, so that level times forecast lands on a half, above odd and even numbers.

    Sales of 2 a week give 6 units for three weeks, and 4 a week give 12. The levels 1.25 and 1.375
    then give 7.5 and 16.5.
    """
    sold = np.repeat(np.array([2, 2, 2, 4, 4, 4]), 30).reshape(6, 30).astype(np.int64)
    none = np.zeros((6, 20), np.bool_)
    history = Observed(sold[:, :20], none, none, none)
    shelf = np.array([[0], [1], [2], [0], [1], [2]])
    stock = Stock(shelf, np.array([[0, 0], [0, 0], [1, 0]] * 2))
    orders = np.zeros((6, 10), np.int64)
    hidden = np.zeros((6, 10), np.bool_)
    names = [f"{i}-1" for i in range(6)]
    return Case(names, date(2024, 1, 1), history, sold[:, 20:], hidden, stock, 10, orders)


def hand() -> Case:
    """End 3, transit 0 and 3; demand 1, 4, 2, 5; orders 2, 1, 0, 0. The cost is 3.8 euros."""
    none = np.zeros((1, 0), np.bool_)
    history = Observed(np.zeros((1, 0), np.int64), none, none, none)
    return Case(
        ["1-1"],
        date(2024, 1, 1),
        history,
        np.array([[1, 4, 2, 5]]),
        np.zeros((1, 4), np.bool_),
        Stock(np.array([[3]]), np.array([[0, 3]])),
        10,
        np.array([[2, 1, 0, 0]]),
    )


def play(case: Case, seen: Counter[str]) -> dict[str, Any]:
    demand = Demand(case.wanted, case.first, WEEK, case.hidden)
    return {
        **case.public(),
        "visitor": case.visitor(demand),
        "planners": case.planners(demand, seen),
    }


def sums() -> dict[str, Any]:
    """NumPy does not always add from left to right. These show how it does."""
    rng = np.random.default_rng(SEED)
    lines = [rng.random(n) * 10 ** rng.uniform(-3, 3, n) for n in range(1, 129)]
    tables = [rng.random((n, 70)) * 10 ** rng.uniform(-3, 3, (n, 70)) for n in range(1, 21)]
    return {
        "lines": [
            {"values": v.tolist(), "sum": float(v.sum()), "mean": float(v.mean())} for v in lines
        ],
        "tables": [{"values": t.tolist(), "down": t.sum(axis=0).tolist()} for t in tables],
    }


@contextmanager
def noted_seasons() -> Iterator[list[Floats]]:
    """The factors that the study's own forecaster works out meanwhile, one set for each morning."""
    found: list[Floats] = []

    def noting(history: History) -> Floats:
        found.append(season(history))
        return found[-1]

    with patch("shelffog.forecast.season", noting):
        yield found


def among_all(study: Study, at: list[int], lost: int) -> dict[str, Any]:
    """What the same planners do with these rows in a shop of all 599, opened on the same day."""
    past, found = study.past(GAME), {}
    for view, name in PLANNERS.items():
        shop, log = study.open(GAME, lost, view == "all-sales")
        with noted_seasons() as seasons:
            done = replay_with_notes(shop, name, log)
        assert isinstance(done.planner, LevelPlanner)  # noqa: S101
        whole = {"log": logged(done.log, past), "ledger": ledger_of(shop)}
        found[view] = {
            what: {part: [rows[i] for i in at] for part, rows in parts.items()}
            for what, parts in whole.items()
        } | {
            "forecast": done.planner.issued[at][:, past:].tolist(),
            "level": done.planner.levels,
            "season": [factors.tolist() for factors in seasons],
        }
    return found


def game(cache: Path) -> list[dict[str, Any]]:
    """The 12 rows, for each cost of a lost sale, with made-up orders as the visitor's."""
    study = weekly_study(load_vn2(cache, last=LAST_OPEN))
    at = choose(study)
    mine = subset(study, at)
    settings = read_settings()
    assert settings.window is not None  # noqa: S101
    past = mine.past(GAME)
    found = []
    for number, lost in enumerate(LOST):
        shop, log = mine.open(GAME, lost, False)
        history = Observed(log.sold, log.ended_empty, log.not_observed, log.nothing_to_sell)
        orders = np.random.default_rng([SEED, number]).integers(0, 12, (12, GAME.periods))
        case = Case(
            [row.id for row in mine.rows],
            GAME.play_from,
            history,
            mine.sold[:, past : past + GAME.periods],
            mine.not_observed[:, past : past + GAME.periods],
            shop.stock,
            lost,
            orders,
        )
        demand = seal(GAME, mine.sold, mine.not_observed, mine.start, WEEK)
        found.append(
            {
                "lost": lost,
                "orders": orders.tolist(),
                "visitor": case.visitor(demand),
                "planners": case.planners(demand, Counter()),
                "amongAll": among_all(study, at, lost),
            }
        )
    return found


def page(cache: Path) -> list[dict[str, Any]]:
    """Half a year of a page's visitor, once for each of the 12 products.

    The visitor runs this one shelf. Beside them, a planner that believes its record reads their
    log, and it expects the season that the same planner saw among all 599 rows on that morning.
    Only its forecasts count, and the study's own function measures their error.
    """
    study = weekly_study(load_vn2(cache, last=LAST_OPEN))
    past, weeks = study.past(GAME), GAME.periods
    whole = study.open(GAME, LOST[0], False)
    with noted_seasons() as seasons:
        replay_with_notes(whole[0], PLANNERS["none"], whole[1])
    found = []
    for number, row in enumerate(choose(study)):
        mine = subset(study, [row])
        shop, log = mine.open(GAME, LOST[0], False)
        average = shop.stock.transit[0, 0]
        wish = np.random.default_rng([SEED, number]).integers(0, 2 * average + 3, weeks)
        orders = np.where(np.arange(weeks) < weeks - VN2.lead, wish, 0)
        planner = ROSTER[PLANNERS["none"]].make(rules(LOST[0]))
        assert isinstance(planner, LevelPlanner)  # noqa: S101
        with patch("shelffog.forecast.season", lambda history: seasons[history.now - past]):
            for units in orders:
                order = np.array([units])
                planner.order(log.until(log.now), log.now)
                log = log.append(order, shop.step(order), shop.stock, shop.open_now)
        error, _ = forecast_errors(log, planner, past, GAME)
        ledger, issued = shop.ledger(), planner.issued[0, past:]
        wanted = np.lib.stride_tricks.sliding_window_view(
            mine.sold[0, past : past + weeks], planner.cover
        ).sum(axis=1)
        found.append(
            {
                "product": mine.rows[0].id,
                "orders": orders.tolist(),
                "sold": log.sold[0, past:].tolist(),
                "left": int(ledger.left.sum()),
                "missed": int(ledger.lost.sum()),
                "forecast": issued.tolist(),
                "forecasts": len(wanted),
                "errorBySales": float(error[0]),
                "errorByDemand": float(np.abs(issued[: len(wanted)] - wanted).sum()),
            }
        )
    return found


def main(folder: str) -> int:
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    seen: Counter[str] = Counter()
    histories = [play(made_up(number), seen) for number in range(HISTORIES)]
    steady: Counter[str] = Counter()
    special = {"hand": play(hand(), Counter()), "halves": play(halves(), steady)}
    if not steady["halves above an even number"]:
        raise SystemExit("the steady shop never reaches a half above an even number")
    wanted = (
        "halves above an even number",
        "halves above an odd number",
        "level up",
        "level down",
        "level at 0",
        "level at 6",
        "nothing to sell",
        "weeks without a record",
        "season",
        "week 53 with a season",
        "floor above sales",
    )
    missing = [name for name in wanted if not seen[name]]
    if missing:
        raise SystemExit(f"the made-up shops never reach: {', '.join(missing)}")
    print(dict(seen))
    found = {"histories": histories, **special, "sums": sums()}
    (out / "histories.json").write_text(json.dumps(found, allow_nan=False), encoding="utf-8")
    for name, games in (("game.json", game), ("page.json", page)):
        text = json.dumps(games(ROOT / ".cache"), allow_nan=False)
        (out / name).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
