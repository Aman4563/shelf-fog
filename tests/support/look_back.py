"""How far the share of empty shelves should look back: what was tried before 26 weeks were chosen.

Usage: uv run python tests/support/look_back.py [--shops 4] [--results FOLDER]

It tries look backs from 13 weeks to a year with the forecasts of the trees and of the moving
average, and writes ``look-back.json``:

- ``tuning_year``: on that year of the real sales, and nothing later, how often a row has the whole
  look back behind it, and how many alarms go off if only shelves raise one that sold out all that
  time. Then the level of ``empty`` among all four numbers, how many sold-out weeks pass it, and how
  many alarms go off by it.
- ``simulated_shelves``: the share of SIMULATED shelves that ``empty`` notices within a year, by how
  often they sell out.
- ``made_up_shops``: on MADE UP shops with levels from their own tuning year, how many alarms go off
  in that year and in the one after it.

Where there is no level or no alarms, a side of some number stays mute, and ``eval/alarms.py`` would
refuse. The log shows no result.
"""

import argparse
import json
import math
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path[:0] = [str(Path(__file__).resolve().parents[k]) for k in (2, 1)]

from eval.alarms import (
    TUNER,
    VIEW,
    WATCHED,
    YEAR,
    Mornings,
    choose,
    counted,
    look,
    numbers_of,
    raised,
)
from eval.grid import CACHE, loader
from eval.periods import TUNE, VALIDATE, Span
from eval.studies import Study, StudyError
from shelffog.level import STARTS
from shelffog.log import ShopLog
from shelffog.monitor import EMPTY, EmptyShare, Levels, watched
from shelffog.planner import LevelPlanner
from shelffog.registry import write_whole
from shelffog.repair import Floats
from shelffog.roster import name_of
from shelffog.rules import VN2
from shelffog.settings import LOST, AlarmSettings, read_settings
from shelffog.shop import replay_with_notes
from support.build import log_of
from support.rehearsal import SPREADS, shop

RESULTS = CACHE / "look-back"
ALL = (*range(13, 31), 39, 52)  # weeks, on the tuning year
SOME = (13, 18, 20, 26, 39, 52)  # on simulated shelves and made-up shops
COVER = VN2.lead + 1
YEARS = {"tuning": TUNE.scored, "later": VALIDATE.scored}
CHANCES = (0.5, 0.8, 0.9, 1.0)  # of selling out in a week
UNSEEN = 0.03  # the share of weeks without a record
Plays = Mapping[float, tuple[ShopLog, Floats]]  # the log and the forecasts from each start


def plays(study: Study, span: Span, forecaster: str) -> Plays:
    """The runs that the levels are set on. Nothing in them depends on a level."""
    found = {}
    for start in STARTS:
        shop, log = study.open(span, LOST[0], all_sales_shown=False)
        done = replay_with_notes(shop, name_of(forecaster, VIEW, TUNER, start), log)
        assert isinstance(done.planner, LevelPlanner)
        found[start] = done.log, done.planner.issued
    return found


@contextmanager
def looking_back(weeks: int) -> Iterator[None]:
    with patch("shelffog.monitor.EMPTY_WINDOW", weeks):
        yield


def levels(study: Study, forecaster: str, done: Plays, weeks: int) -> AlarmSettings | None:
    """What ``eval/alarms.py`` sets with this look back. None if a side stays mute."""

    def played(_: Study, __: str, start: float) -> tuple[ShopLog, Floats]:
        log, issued = done[start]
        return log.until(TUNE.periods), issued[:, : TUNE.periods]

    with looking_back(weeks), patch("eval.alarms.played", played):
        try:
            return choose(study, forecaster, read_settings())[0]
        except StudyError:
            return None


def mornings(forecaster: str, done: Plays, found: AlarmSettings, weeks: int) -> list[Mornings]:
    made = numbers_of(forecaster, read_settings(), found.usual)
    with looking_back(weeks):
        return [look(*done[start], made, 0, TUNE.scored.start) for start in STARTS]


def filled(done: Plays, weeks: int) -> float:
    """On which share of the watched mornings that count, a row has been open for so many weeks."""
    found = []
    for log, issued in done.values():
        for t in range(TUNE.scored.start, log.now):
            count = log.open[:, max(t - weeks, 0) : t].sum(axis=1)
            found.append(count[watched(log, issued, t, COVER)] == weeks)
    return float(np.concatenate(found).mean())


def by_the_highest(forecaster: str, done: Plays, weeks: int) -> list[int]:
    """The alarms from each start if only the most that ``empty`` can reach raised one."""
    share = planned_share(forecaster)
    highest = math.sqrt(weeks * (1 - share) / share)
    found = []
    with looking_back(weeks):
        for start in STARTS:
            run = look(*done[start], [EmptyShare(COVER, share)], 0, TUNE.scored.start)
            found.append(counted([run], {EMPTY: (None, highest - 1e-9)}))
    return found


def drifts(log: ShopLog, planned: float, weeks: int, times: Sequence[int]) -> Floats:
    """``empty`` on these mornings, [row, morning]."""
    with looking_back(weeks):
        one, none = EmptyShare(COVER, planned), np.zeros(log.sold.shape)
        return np.stack([one.drift(log, none, t) for t in times], axis=1)


def needed(planned: float, level: float, weeks: int) -> tuple[int, int] | None:
    """How many sold-out weeks pass this level: in a row from the first week on, and of a full look
    back. None if no number does."""
    empty = np.arange(weeks) < np.arange(1, weeks + 1)[:, None]  # line n: n of them, and then none
    log = log_of(np.ones(empty.shape, np.int64), empty)
    beyond = drifts(log, planned, weeks, range(1, weeks + 1)) > level
    if not beyond[:, -1].any():
        return None
    return int(beyond.diagonal().argmax()) + 1, int(beyond[:, -1].argmax()) + 1


def shelves(chance: float, planned: float, size: int = 4000) -> ShopLog:
    """SIMULATED: they sell out as planned for 26 weeks, and with this chance for the next 52."""
    rng, weeks = np.random.default_rng(5), 26 + YEAR
    drawn, hidden = rng.random((size, weeks)), rng.random((size, weeks)) < UNSEEN
    empty = (drawn < np.where(np.arange(weeks) < 26, planned, chance)) & ~hidden
    return log_of(np.where(hidden, 0, 1), empty, hidden)


def noticed(log: ShopLog, planned: float, level: float, weeks: int) -> float:
    """The share of these shelves that pass the level within the year."""
    found = drifts(log, planned, weeks, range(27, log.now + 1)) > level
    return float(found.any(axis=1).mean())


def rates(
    study: Study, forecaster: str, done: Plays, weeks: int
) -> dict[str, tuple[float, float]] | None:
    """Alarms per 100 watched rows in each of the ``YEARS``: of ``empty`` alone and of all four."""
    found = levels(study, forecaster, done, weeks)
    if found is None:
        return None
    runs = mornings(forecaster, done, found, weeks)

    def rate(some: Levels, year: slice) -> float:
        alarms = sum(int(raised(run.beyond(some))[:, year].sum()) for run in runs)
        return 100 * alarms * YEAR / sum(int(run.seen[:, year].sum()) for run in runs)

    ways = {EMPTY: found.together[EMPTY]}, found.together
    return {name: (rate(ways[0], year), rate(ways[1], year)) for name, year in YEARS.items()}


def on_the_tuning_year(study: Study) -> Iterator[dict[str, Any]]:
    for forecaster in WATCHED:
        done = plays(study, TUNE, forecaster)
        for weeks in ALL:
            label = {
                "forecaster": forecaster,
                "weeks": weeks,
                "filled": round(filled(done, weeks), 3),
                "by_the_highest": by_the_highest(forecaster, done, weeks),
            }
            found = levels(study, forecaster, done, weeks)
            if found is None:
                yield label | {"level": None}
                continue
            level = found.together[EMPTY][1] or 0.0
            in_a_row, of_all = needed(planned_share(forecaster), level, weeks) or (0, 0)
            runs = mornings(forecaster, done, found, weeks)
            ways = {EMPTY: found.together[EMPTY]}, found.together
            by_empty, alarms = ([counted([run], way) for run in runs] for way in ways)
            yield label | {
                "level": level,
                "sold_out_in_a_row": in_a_row,
                "sold_out_of_all": of_all,
                "by_empty": by_empty,
                "alarms": alarms,
            }
        print(f"tried on the tuning year: {forecaster}", flush=True)


def planned_share(forecaster: str) -> float:
    """The share of weeks in which its shelves should sell out."""
    return read_settings().targets[forecaster][LOST[0]]


def on_simulated_shelves(tried: Sequence[Mapping[str, Any]]) -> Iterator[dict[str, Any]]:
    """With the levels that were found on the tuning year."""
    for one in tried:
        if one["weeks"] in SOME and one["level"] is not None:
            usual = planned_share(one["forecaster"])
            yield {name: one[name] for name in ("forecaster", "weeks")} | {
                "noticed": {
                    str(chance): noticed(shelves(chance, usual), usual, one["level"], one["weeks"])
                    for chance in CHANCES
                }
            }
    print("tried on simulated shelves", flush=True)


def on_made_up_shops(count: int) -> Iterator[dict[str, Any]]:
    """``count`` for each spread of demand."""
    for spread in SPREADS:
        for seed in range(1, count + 1):
            study = shop(seed, spread=spread)
            for forecaster in WATCHED:
                done = plays(study, VALIDATE, forecaster)
                for weeks in SOME:
                    yield {
                        "forecaster": forecaster,
                        "spread": spread,
                        "shop": seed,
                        "weeks": weeks,
                        "per_100_rows": rates(study, forecaster, done, weeks),
                    }
            print("tried on a made-up shop", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Try how far the empty shelves should look back.")
    parser.add_argument("--shops", type=int, default=4, help="made-up ones of each spread")
    parser.add_argument("--results", type=Path, default=RESULTS)
    asked = parser.parse_args()
    study = loader(CACHE)("vn2")
    tried = list(on_the_tuning_year(study))
    record = {
        "study": study.name,
        "sales": study.digest,
        "span": TUNE.name,
        "scored_from": str(TUNE.score_from),
        "scored_to": str(TUNE.end),
        "starts": STARTS,
        "tuning_year": tried,
        "simulated_shelves": list(on_simulated_shelves(tried)),
        "made_up_shops": list(on_made_up_shops(asked.shops)),
    }
    path = asked.results / "look-back.json"
    write_whole(path, json.dumps(record, indent=1) + "\n")
    print(f"what came of it is in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
