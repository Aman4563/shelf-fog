"""Made-up runs of the final test. None of these numbers comes from real sales."""

from collections.abc import Callable, Mapping
from typing import Any

import numpy as np

from eval.rule import SHOWN, Cell, Rule

ROWS = 60
PRODUCTS, STORES = [i % 20 for i in range(ROWS)], [i % 6 for i in range(ROWS)]
FACTS = {"kind": "final", "door": "made-up", "merged": True, "reason": "", "earlier": []}
Costs = Callable[[Cell], Any]

# Written out by hand: what is done every 1, 4 or 13 weeks in a run of 157, by how much later.
YEAR = {4: list(range(4, 53, 4)), 13: [13, 26, 39, 52], 1: list(range(1, 53))}
LATER = {
    (13, 0): [65, 78, 91, 104, 117, 130, 143, 156],
    (13, 3): [55, 68, 81, 94, 107, 120, 133, 146],
    (13, 6): [58, 71, 84, 97, 110, 123, 136, 149],
    (13, 9): [61, 74, 87, 100, 113, 126, 139, 152],
    (4, 0): list(range(56, 157, 4)),
    (4, 3): list(range(55, 157, 4)),
    (4, 6): list(range(54, 157, 4)),
    (4, 9): list(range(53, 157, 4)),
} | {(1, weeks): list(range(53, 157)) for weeks in (0, 3, 6, 9)}
MOVES = {"share": 4, "replay": 13, "adaptive": 1, "truth": 1}


def on(every: int, weeks: int, first: int) -> list[int]:
    """All dates of a thing done every so many weeks, but every ``first`` in the first year."""
    return YEAR[first] + LATER[every, weeks]


def flat(costs: Mapping[str, float], usual: float = 1000) -> Costs:
    """Every row costs the same, by the name of the planner without level and calendar."""
    return lambda cell: [int(costs.get(str(cell.arm), usual))] * ROWS


def made_up_runs(rule: Rule, cost: Costs, **door: Any) -> dict[Cell, dict[str, Any]]:
    """All runs that the rule asks for. ``cost``: what each row costs in a run."""
    found = {}
    for cell in rule.cells():
        costs = np.asarray(cost(cell)).tolist()
        found[cell] = {
            "stamp": "made-up",
            "study": cell.study,
            "sales": f"made-up {cell.study}",
            "span": "final",
            "scored_from": "2023-04-17",
            "scored_to": "2024-04-08",
            "periods": 52,
            "planner": cell.planner,
            "all_sales_shown": cell.arm.view == SHOWN,
            "truth_tuned": cell.arm.tuner == "truth",
            "lost_sale": 10,
            "commit": "made-up",
            "code": "made-up",
            "libraries": {"numpy": "1"},
            "machine": "made-up",
            "rows": [f"row {i}" for i in range(ROWS)],
            "products": PRODUCTS,
            "stores": STORES,
            "opened": [True] * ROWS,
            "cost": costs,
            "lost_units": [40] * ROWS,
            "forecast_error": [30.0] * ROWS,
            "own_sales": [100] * ROWS,
            "dead": [i < 2 for i in range(ROWS)],
            "dead_but_wanted": [i < 1 for i in range(ROWS)],
            "refits": [0, *on(4 if cell.arm.way else 13, cell.weeks, 13)],
            "tuned": on(MOVES[cell.arm.tuner], cell.weeks, MOVES[cell.arm.tuner]),
            "door": FACTS | {"rule": rule.sha, "digest": rule.digest} | door,
        }
    return found
