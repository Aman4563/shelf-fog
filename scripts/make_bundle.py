#!/usr/bin/env python3
"""Write web/bundle/, the small data files that the browser page runs on.

Usage: uv run shelffog fetch vn2 && uv run python scripts/make_bundle.py

They hold 12 of the 599 rows. Which ones, and which weeks are played, follows from ``RULE``.
The rule reads only the sales before the game and which weeks have no usable record, never a
planner's result. The study had already run its planners on all 599 rows over these weeks.

The rows of a shop share the season and the level of its planner. The page's planners take both from
a shop of all 599 rows, which this script runs and puts into ``study.json``.
Nothing after the last open week is read into any of the files.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.opening import live  # noqa: E402
from eval.periods import LAST_OPEN, WEEK, Span  # noqa: E402
from eval.studies import Study, weekly_study  # noqa: E402
from shelffog.data import load_vn2, sources  # noqa: E402
from shelffog.planner import LevelPlanner  # noqa: E402
from shelffog.repair import repair  # noqa: E402
from shelffog.settings import LOST, read_settings  # noqa: E402
from shelffog.shop import replay_with_notes  # noqa: E402

BUNDLE = ROOT / "web" / "bundle"
SEED, PER_QUARTER, LIVE_BEFORE = 11, 3, 52
# The 26 played weeks. The planners and the visitor start alike on the first of them.
GAME = Span("game", date(2022, 10, 17), date(2022, 10, 17), LAST_OPEN)
START_LEVEL = 1.5
# The page's planners, by their view of an empty shelf.
PLANNERS = {
    "none": "average/none/share/from-1.5",
    "floor": "average/floor/share/from-1.5",
    "all-sales": "YARDSTICK average/all-sales/share/from-1.5",
}
RULE = (
    "A row (one product in one store) can be chosen if it has at least 52 live weeks before "
    "2022-10-17 (weeks with a usable record, from its first sale on) and no week marked as out "
    "of stock among the 26 played weeks, 2022-10-17 to 2023-04-10. These rows are ranked by "
    "their mean sales over their live weeks before 2022-10-17, ties by row code, and cut into "
    "quarters of equal size (the first quarters one larger where they can't be equal). From each "
    "quarter, the 3 rows with the smallest SHA-256 of '11:row code' are taken. They are listed "
    "in the order of the published files."
)


def choose(study: Study) -> list[int]:
    """The indices of the chosen rows, in the order of the files."""
    first = study.past(GAME)
    played = slice(first, first + GAME.periods)
    alive = live(study.sold, study.no_record)[:, :first]
    weeks = alive.sum(axis=1)
    mean = np.where(alive, study.sold[:, :first], 0).sum(axis=1) / np.maximum(weeks, 1)
    eligible = np.flatnonzero((weeks >= LIVE_BEFORE) & ~study.no_record[:, played].any(axis=1))
    ranked = sorted(eligible.tolist(), key=lambda i: (mean[i], study.rows[i].id))
    chosen: list[int] = []
    for quarter in np.array_split(np.array(ranked), 4):
        drawn = sorted(
            quarter.tolist(),
            key=lambda i: hashlib.sha256(f"{SEED}:{study.rows[i].id}".encode()).digest(),
        )
        chosen += drawn[:PER_QUARTER]
    return sorted(chosen)


def subset(study: Study, at: list[int]) -> Study:
    """A study of these rows only, without their group codes."""
    return replace(
        study,
        rows=tuple(replace(study.rows[i], groups={}) for i in at),
        sold=study.sold[at],
        not_observed=study.not_observed[at],
        no_record=study.no_record[at],
    )


def learned(study: Study, view: str, lost: int) -> dict[str, list[float]]:
    """What one planner learns from all rows of its shop together, for a planner of a few of them.

    The season factors of a morning follow from the average sales of a row in each week before it,
    as the planner reads its record. Beside them stands the level of each order.
    """
    shop, log = study.open(GAME, lost, view == "all-sales")
    done = replay_with_notes(shop, PLANNERS[view], log)
    planner = done.planner
    if not isinstance(planner, LevelPlanner):
        raise TypeError(f"{view}: not a planner with a level")
    mornings = []
    for now in range(study.past(GAME), done.log.now):
        in_force = planner.issued[:, :now] / planner.cover
        history = repair(done.log.until(now), planner.view, in_force, planner.cadence.window)
        total = (history.value * history.weight).sum(axis=0)
        mornings.append(total / history.weight.sum(axis=0))
    last = mornings[-1]
    if any(not np.array_equal(one, last[: len(one)]) for one in mornings):
        raise ValueError(f"{view}: the average of a week changed later, so one list isn't enough")
    return {"averages": last.tolist(), "levels": planner.levels}


def learned_together(study: Study) -> dict[str, dict[str, list[float]]]:
    """For each view. The page plays one game for all costs of a lost sale, so they must agree."""
    found = {}
    for view in PLANNERS:
        found[view], *others = (learned(study, view, lost) for lost in LOST)
        if any(other != found[view] for other in others):
            raise ValueError(f"{view}: something else was learned at another cost of a lost sale")
    return found


def about() -> dict[str, Any]:
    source = sources()["vn2"]
    return {
        "source": "Weekly sales of an anonymous retailer, from the VN2 Inventory Planning "
        "Challenge",
        "credit": "Vandeput, N. (2025). VN2 Inventory Planning Challenge. Organized by Nicolas "
        "Vandeput (SupChains). Sponsored by Flieber, Daybreak and SupChains. "
        "https://supchains.com/vn2-inventory-competition/",
        "files": f"https://github.com/SupChains/VN2/tree/{source.revision}",
        "licence": "CC BY 4.0",
        "licenceLink": "https://creativecommons.org/licenses/by/4.0/",
    }


CHOSEN = {
    "changes": "12 of the 599 rows, up to the week of 2023-04-10. Sales of weeks marked as out "
    "of stock are written as 0 and marked as not observed. Recorded sales stand in for demand.",
    "seed": SEED,
    "rule": RULE,
}
TOGETHER = {
    "changes": "The season that the planners expect comes from the average sales of all 599 rows, "
    "up to the week of 2023-04-03. From the week of 2022-10-17 on, these are the sales of "
    "simulated shops.",
    "what": "What the page's planners take from a shop of all 599 rows, opened on 2022-10-17 too "
    "and run by the same planner. 'averages': what a row sold in each week from 2021-04-12 on, on "
    "average over the rows with a usable record, as the planner reads it. The season factors of a "
    "morning follow from the weeks before it. 'levels': the level of each order.",
}


def _text(found: dict[str, Any]) -> str:
    return json.dumps(found, separators=(",", ":"), sort_keys=True) + "\n"


def build(cache: Path) -> dict[str, str]:
    """Each file of the bundle by its name."""
    study = weekly_study(load_vn2(cache, last=LAST_OPEN))
    mine = subset(study, choose(study))
    # The study's own opening: its stock and the real history before the first played week.
    shop, log = mine.open(GAME, LOST[0], all_sales_shown=False)
    if not shop.open_now.all():
        raise ValueError("a row isn't open on the first morning")
    first = mine.past(GAME)
    settings = read_settings()
    if settings.window is None:
        raise ValueError("the settings of the moving average are missing")
    targets = settings.targets["average"]
    public = {
        "about": {**about(), **CHOSEN},
        "rows": [row.id for row in mine.rows],
        "firstWeek": str(mine.start),
        "firstPlayed": str(GAME.play_from),
        "weeksPlayed": GAME.periods,
        "weekDays": WEEK.days,
        "history": {
            "sold": log.sold.tolist(),
            "notObserved": log.not_observed.tolist(),
        },
        "opening": {
            "shelf": shop.stock.shelf[:, 0].tolist(),
            "transit": shop.stock.transit.tolist(),
        },
        "settings": {
            "window": settings.window,
            "startLevel": START_LEVEL,
            "holdCost": mine.rules(LOST[0]).hold,
            "lostSaleCosts": list(LOST),
            "targets": {str(lost): targets[lost] for lost in LOST},
        },
    }
    # What was wanted in the played weeks, apart, so that a page can hold it back.
    hidden = {
        "about": {**about(), **CHOSEN},
        "wanted": mine.sold[:, first : first + GAME.periods].tolist(),
    }
    together = {
        "about": {**about(), **TOGETHER},
        "shelves": len(study.rows),
        "planners": learned_together(study),
    }
    return {
        "demand.json": _text(hidden),
        "shop.json": _text(public),
        "study.json": _text(together),
    }


def main() -> int:
    BUNDLE.mkdir(parents=True, exist_ok=True)
    for name, text in build(ROOT / ".cache").items():
        (BUNDLE / name).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
