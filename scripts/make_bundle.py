#!/usr/bin/env python3
"""Write web/bundle/, the small data files that the browser page runs on.

Usage: uv run shelffog fetch vn2 && uv run python scripts/make_bundle.py

They hold 12 of the 599 rows. Which ones, and which weeks are played, follows from ``RULE``.
The rule reads only the sales before the game and which weeks have no usable record, never a
planner's result. The study had already run its planners on all 599 rows over these weeks.

The rows of a shop share the season and the level of its planner. The page's planners take both from
a shop of all 599 rows, which this script runs and puts into ``study.json``. Beside them stand sums
over all rows that opened on the first morning, for the page to put its one shelf in its place.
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
from shelffog.forecast import MovingAverage  # noqa: E402
from shelffog.log import ShopLog  # noqa: E402
from shelffog.planner import LevelPlanner  # noqa: E402
from shelffog.repair import Floats, History, mean_before, repair  # noqa: E402
from shelffog.roster import ROSTER  # noqa: E402
from shelffog.rules import Flags, Rules, Units  # noqa: E402
from shelffog.settings import LOST, read_settings  # noqa: E402
from shelffog.shop import Shop, replay_with_notes  # noqa: E402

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


def learned(study: Study, view: str, lost: int) -> tuple[dict[str, list[float]], Shop]:
    """What one planner learns from all rows of its shop together, for a planner of a few of them.

    The season factors of a morning follow from the average sales of a row in each week before it,
    as the planner reads its record. Beside them stands the level of each order. The shop comes
    along as the planner left it.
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
    return {"averages": last.tolist(), "levels": planner.levels}, shop


def learned_together(study: Study) -> dict[str, tuple[dict[str, list[float]], Shop]]:
    """For each view. The page plays one game for all costs of a lost sale, so they must agree."""
    found = {}
    for view in PLANNERS:
        found[view], *others = (learned(study, view, lost) for lost in LOST)
        if any(other != found[view][0] for other, _ in others):
            raise ValueError(f"{view}: something else was learned at another cost of a lost sale")
    return found


class NoSeason(MovingAverage):
    """The same moving average, if every week of the year sold alike."""

    def total(self, history: History, t: int, periods: int) -> Floats:
        mean = mean_before(history.value, history.weight > 0, self.window)[:, -1]
        total: Floats = np.nan_to_num(mean) * periods
        return total


class Noted:
    """The levels that a planner had in another run, order by order."""

    every = 1

    def __init__(self, levels: list[float]) -> None:
        self._coming = iter(levels[1:])

    def next(self, log: ShopLog, level: float, issued: Floats, rules: Rules) -> float:
        return next(self._coming)


def without_season(study: Study, view: str, levels: list[float]) -> Shop:
    """All rows run by the same planner at the same levels, but it expects no season."""
    shop, log = study.open(GAME, LOST[0], view == "all-sales")
    planner = ROSTER[PLANNERS[view]].make(study.rules(LOST[0]))
    if not isinstance(planner, LevelPlanner) or not isinstance(planner.forecaster, MovingAverage):
        raise TypeError(f"{view}: not a planner with a moving average and a level")
    planner.forecaster, planner.tuner = NoSeason(planner.forecaster.window), Noted(levels)
    while shop.periods_left:
        order = planner.order(log.until(log.now), log.now)
        seen = shop.step(order)
        if log.all_sales_shown:
            seen = replace(seen, sold=seen.sold + shop.ledger().lost[:, -1])
        log = log.append(order, seen, shop.stock, shop.open_now)
    return shop


def same_order(study: Study) -> Shop:
    """Each row of the first morning orders one number every week: its average before the game."""
    shop, _ = study.open(GAME, LOST[0], all_sales_shown=False)
    usual = np.where(shop.open_now, shop.stock.transit[:, 0], 0)
    while shop.periods_left:
        shop.step(usual)
    return shop


def units(study: Study, shop: Shop, rows: Flags | Units) -> dict[str, int]:
    """Units left over and missed on these rows in the whole game.

    What lies on a shelf in a week without a record isn't counted, because it costs nothing either.
    """
    first, ledger = study.past(GAME), shop.ledger()
    seen = ~study.not_observed[:, first : first + GAME.periods]
    return {
        "left": int(np.where(seen, ledger.left, 0)[rows].sum()),
        "missed": int(ledger.lost[rows].sum()),
    }


def together(study: Study, chosen: list[int]) -> dict[str, Any]:
    """What the page's planners learn among all rows, and what each way to order comes to there."""
    found = learned_together(study)
    planners = {view: shop for view, (_, shop) in found.items()}
    flat = {view: without_season(study, view, kept["levels"]) for view, (kept, _) in found.items()}
    opened = study.open(GAME, LOST[0], all_sales_shown=False)[0].open_now
    return {
        "shelves": len(study.rows),
        "planners": {view: kept for view, (kept, _) in found.items()},
        "opened": {
            "shelves": int(opened.sum()),
            "sameOrder": units(study, same_order(study), opened),
            "planners": {view: units(study, shop, opened) for view, shop in planners.items()},
            "withoutSeason": {view: units(study, shop, opened) for view, shop in flat.items()},
        },
        "withoutSeason": {
            study.rows[i].id: {
                view: units(study, shop, np.array([i])) for view, shop in flat.items()
            }
            for i in chosen
        },
    }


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
    "simulated shops. The sums over 573 rows are those of simulated shops too, up to the week of "
    "2023-04-10.",
    "what": "What the page's planners take from a shop of all 599 rows, opened on 2022-10-17 too "
    "and run by the same planner. 'averages': what a row sold in each week from 2021-04-12 on, on "
    "average over the rows with a usable record, as the planner reads it. The season factors of a "
    "morning follow from the weeks before it. 'levels': the level of each order. 'opened': units "
    "left over and missed in the 26 played weeks, added up over all rows that opened on "
    "2022-10-17. With 'sameOrder', each row orders one number every week: its average over the "
    "last 13 weeks with a usable record before, as a whole number. 'planners' are those of the "
    "page. 'withoutSeason' are the same ones at the same levels, if they expect every week to sell "
    "alike. The last part holds this for each of the 12 rows. A week without a usable record "
    "counts nothing.",
}


def _text(found: dict[str, Any]) -> str:
    return json.dumps(found, separators=(",", ":"), sort_keys=True) + "\n"


def build(cache: Path) -> dict[str, str]:
    """Each file of the bundle by its name."""
    study = weekly_study(load_vn2(cache, last=LAST_OPEN))
    chosen = choose(study)
    mine = subset(study, chosen)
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
    return {
        "demand.json": _text(hidden),
        "shop.json": _text(public),
        "study.json": _text({"about": {**about(), **TOGETHER}, **together(study, chosen)}),
    }


def main() -> int:
    BUNDLE.mkdir(parents=True, exist_ok=True)
    for name, text in build(ROOT / ".cache").items():
        (BUNDLE / name).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
