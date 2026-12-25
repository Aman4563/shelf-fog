"""Made-up results of the refits step. None of these numbers comes from real sales."""

import json
from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

import numpy as np

from eval.alarms import watching
from eval.changes import KINDS, Change
from eval.measure import code_digest, settings_of
from eval.refits import COMPARED, WATCHING, YARDSTICKS, real_runs
from shelffog.level import STARTS
from shelffog.monitor import CENSORED, EMPTY, IN_STOCK, SALES, SCORE
from shelffog.roster import REFITTED, name_of
from support.planners import SETTINGS

ROWS, DRAWS = 60, 4
PRODUCTS, STORES = [i % 20 for i in range(ROWS)], [i % 6 for i in range(ROWS)]
NUMBERS = (SALES, IN_STOCK, EMPTY, CENSORED)
USUAL = 1000  # what a row costs with refits every 13 weeks
REFITS = {
    "": [0, 13, 26, 39, 52, 65, 78, 91, 104],
    "every-4": [0, 13, 26, 39, 52, *range(56, 105, 4)],
    "on-alarms": [0, 13, 26, 39, 52, 60, 71, 88],
    "at-every-alarm": [0, 13, 26, 39, 52, *range(53, 105)],
}
Files = dict[str, dict[str, Any]]


def common() -> dict[str, Any]:
    return {
        "study": "vn2",
        "sales": "made-up",
        "span": "validate",
        "scored_from": "2022-04-18",
        "scored_to": "2023-04-10",
        "lost_sale": 10,
        "commit": "made-up",
        "code": code_digest(),
        "libraries": {"numpy": "1"},
        "machine": "made-up",
        "stamp": "made-up",
    }


def way_of(name: str) -> str:
    return name.partition("/from-")[2].partition("/")[2]


def real(
    costs: Mapping[str, int | list[int]] | None = None, follows: tuple[str, ...] = ()
) -> Files:
    """``costs``: per row, by the way to learn anew. ``follows``: numbers that follow the cost.

    The plain score falls when more shelves empty.
    """
    given = {"on-alarms": USUAL, "every-4": USUAL, **(costs or {})}
    rng = np.random.default_rng(3)
    wave = np.sin(np.arange(52) * 1.3)
    found = {}
    for _, run in real_runs():
        name, way = run.planner, way_of(run.planner)
        cost = given.get(way, USUAL)
        yardstick = name in YARDSTICKS
        result = common() | {
            "what": "YARDSTICK, not a planner that a shop could run" if yardstick else "planner",
            "all_sales_shown": yardstick,
            "truth_tuned": False,
            "planner": name,
            "settings": settings_of(run),
            "rows": [f"row {i}" for i in range(ROWS)],
            "products": PRODUCTS,
            "stores": STORES,
            "opened": [True] * ROWS,
            "opened_without_stock": [False] * ROWS,
            "cost": [cost] * ROWS if isinstance(cost, int) else cost,
            "lost_units": [40] * ROWS,
            "refits": REFITS.get(way, REFITS[""]),
        }
        if name in WATCHING or yardstick:
            extra = 0 if yardstick else np.round(20 * wave + rng.normal(0, 5, (ROWS, 52)))
            result["weekly"] = {"cost": (100 + extra * np.ones((ROWS, 52))).tolist()}
        if name in WATCHING:
            three = np.convolve(wave, np.ones(3), "valid")
            slow = np.cos(np.arange(50) * 0.9)
            result["weekly"]["numbers"] = {
                number: {
                    "above": (
                        5
                        + (three if number in follows else 0)
                        + {EMPTY: 0.5, SCORE: -0.5}.get(number, 0) * slow
                        + rng.normal(0, 0.5, (ROWS, 50))
                    ).tolist(),
                    "below": np.full((ROWS, 50), 10.0).tolist(),
                }
                for number in (*NUMBERS, SCORE)
            }
        if name in WATCHING and "/floor/" in name:
            result["watched_row_years"] = 50.0
            result["alarms"] = {
                what: [[3, 60, "demand_fell"], [4, 61, "demand_rose"]]
                for what in watching(SETTINGS.alarms["trees"])
            }
        found[name] = result
    return found


def simulated(costs: Mapping[str, int] | None = None, noticed: int = 6) -> list[dict[str, Any]]:
    """``costs``: per row, by the way. ``noticed``: rows with an alarm, where 2 have one anyway."""
    given, found = {way: USUAL for way in COMPARED} | dict(costs or {}), []
    for draw in range(DRAWS):
        for kind in KINDS:
            change = Change(kind, draw)
            names = {name_of(*REFITTED, start, way): way for start in STARTS for way in COMPARED}
            suspicion = "demand_fell" if kind == "thinned" else "demand_rose"
            found.append(
                common()
                | {
                    "what": "SIMULATED: made-up",
                    "settings": json.loads(json.dumps(asdict(SETTINGS))),
                    "change": {"kind": kind, "draw": draw, "week": change.week, "sales": "other"},
                    "cost": {name: [given[way] + draw] * ROWS for name, way in names.items()},
                    "refits": {name: REFITS[way] for name, way in names.items()},
                    "alarms": {
                        name: {
                            "rows": list(range(ROWS - 10)),
                            "numbers": {
                                what: {
                                    "noticed": list(range(noticed)),
                                    "without": [0, 1],
                                    "units": 0.2,
                                    "units_without": 0.1,
                                    "kinds": {suspicion: noticed},
                                    "kinds_without": {"demand_rose": 2},
                                }
                                for what in (*NUMBERS, "together")
                            },
                        }
                        for name in WATCHING
                        if "/floor/" in name
                    },
                }
            )
    return found
