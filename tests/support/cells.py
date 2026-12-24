"""Made-up results of the grid. None of these numbers comes from real sales."""

from typing import Any

from eval.arms import Cell, TruthLevels
from eval.measure import Run, code_digest, settings_of
from eval.periods import VALIDATE

ROWS = 60


def labels(cell: Cell, truth: TruthLevels) -> dict[str, Any]:
    """All that a result says about itself, without its numbers."""
    planner = cell.planner(truth)
    return {
        "all_sales_shown": cell.view == "all-sales",
        "truth_tuned": cell.tuner == "truth",
        "study": cell.study,
        "span": "validate",
        "scored_from": "2022-04-18",
        "scored_to": "2023-04-10",
        "planner": planner,
        "lost_sale": cell.lost,
        "commit": "made-up",
        "libraries": {"numpy": "1"},
        "machine": "made-up",
        "code": code_digest(),
        "sales": cell.study,
        "settings": settings_of(Run(cell.study, VALIDATE, planner, cell.lost)),
        "stamp": "made-up",
        "rows": [f"row {i}" for i in range(ROWS)],
        "products": [i % 20 for i in range(ROWS)],
        "stores": [i % 6 for i in range(ROWS)],
        "opened": [True] * ROWS,
        "opened_without_stock": [i < 2 for i in range(ROWS)],
        "periods": 52,
    }
