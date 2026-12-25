"""Set the levels at which a number raises an alarm, on the tuning year alone.

Usage: uv run python eval/alarms.py [--results FOLDER]

Watched are two forecasters, the trees and the moving average, with the view "floor" and the tuner
"share", for a lost sale at €1. Each plays the tuning year from its three starting levels, as in the
grid, and these three runs are taken together. For each forecaster:

1. How far does a forecast of so many units usually miss the shop's own sales? The forecasts of the
   scored weeks are sorted by size, in steps that double. A straight line through the logarithms of
   their root mean square misses gives a scale and a power.
2. A number that is watched alone gets the lowest levels that raise no more than 5 alarms per 100
   rows and year in the scored weeks. Of these, a number with two sides gets half for each side.
3. For all four together, every side of every number gets the level at which it would raise k alarms
   by itself. k is the highest number for which all of them raise no more than 5 per 100.
4. If no row passes the level of some side in that year, nothing is written. Such a side could stay
   mute for good, and nobody would notice.

Nobody knows whether anything changed in the tuning year, so all of its alarms count as false. The
levels go into the package's settings. The log shows no result.
"""

import argparse
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.grid import CACHE, loader
from eval.periods import TUNE
from eval.studies import Study, StudyError
from eval.tune import update
from shelffog.data import DataError
from shelffog.level import STARTS
from shelffog.log import ShopLog
from shelffog.monitor import (
    EMPTY,
    FALSE_ALARMS,
    KINDS,
    REST,
    Alarm,
    CensoredScore,
    Levels,
    Monitor,
    Usual,
    diagnose,
    monitors,
    totals,
    watched,
)
from shelffog.planner import LevelPlanner
from shelffog.registry import write_whole
from shelffog.repair import Floats
from shelffog.roster import name_of
from shelffog.rules import VN2, Flags
from shelffog.settings import FILE, LOST, AlarmSettings, Settings, read_settings
from shelffog.shop import replay_with_notes

RESULTS = CACHE / "alarms"
WATCHED = ("trees", "average")
VIEW, TUNER = "floor", "share"
ENOUGH = 200  # forecasts of one size, or it says nothing about their usual miss
YEAR = 52


@dataclass(frozen=True, eq=False)
class Mornings:
    """What a watch would have looked at, [row, morning], from a planner's first order on.

    ``seen``: the rows that could be watched. Alarms count from the morning ``first``.
    """

    seen: Flags
    drifts: Mapping[str, Floats]
    first: int

    def beyond(self, levels: Levels) -> Flags:
        """Where any of these levels is passed."""
        found = np.zeros_like(self.seen)
        for name, (low, high) in levels.items():
            if low is not None:
                found |= self.drifts[name] < low
            if high is not None:
                found |= self.drifts[name] > high
        return found & self.seen

    def alarms(self, levels: Levels) -> list[Alarm]:
        """What a watch with these levels says, one morning after another."""
        found = []
        for row, morning in zip(*np.nonzero(raised(self.beyond(levels))), strict=True):
            here = {name: self.drifts[name][[row], morning] for name in levels}
            kind = KINDS[int(diagnose(here, levels)[0])]
            found.append(Alarm(int(row), kind, int(morning)))
        return sorted(found, key=lambda alarm: (alarm.since, alarm.row))


def raised(beyond: Flags) -> Flags:
    """The mornings on which an alarm goes off: after one, its row rests."""
    ready, found = np.zeros(len(beyond), np.int64), np.zeros_like(beyond)
    for morning in range(beyond.shape[1]):
        found[:, morning] = beyond[:, morning] & (ready <= morning)
        ready[found[:, morning]] = morning + REST
    return found


def counted(runs: Sequence[Mornings], levels: Levels) -> int:
    """The alarms of these levels that count."""
    return sum(int(raised(run.beyond(levels))[:, run.first :].sum()) for run in runs)


def level_for(drift: Floats, first: int, allowed: float) -> float:
    """The lowest level, 0 or more, that raises no more alarms than allowed, nor does a higher one.

    It is rounded up to a thousandth, so that other machines find the same alarms.
    """
    level = math.inf
    for value in [*np.unique(drift[drift > 0])[::-1], 0.0]:
        if raised(drift > value)[:, first:].sum() > allowed:
            break
        level = float(value)
    if level == math.inf:
        raise StudyError("no level raises as few alarms as allowed")
    return math.ceil(level * 1000) / 1000


def usual_miss(forecast: Floats, missed: Floats) -> Usual:
    """The scale and the power that give the root mean square miss of each size of forecast."""
    forecast = np.maximum(forecast, 1.0)
    size = np.floor(np.log2(forecast))
    points = [
        (np.log(forecast[size == one]).mean(), np.log((missed[size == one] ** 2).mean()) / 2)
        for one in np.unique(size)
        if (size == one).sum() >= ENOUGH
    ]
    if len(points) < 2:
        raise StudyError("too few forecasts to learn how far they usually miss")
    sizes, usual = np.array(points).T
    power, scale = np.polyfit(sizes, usual, 1)
    return Usual(round(math.exp(scale), 3), round(float(power), 3))


def played(study: Study, forecaster: str, start: float) -> tuple[ShopLog, Floats]:
    """The log of the tuning year and the forecasts that were ordered by."""
    name = name_of(forecaster, VIEW, TUNER, start)
    shop, log = study.open(TUNE, LOST[0], all_sales_shown=False)
    done = replay_with_notes(shop, name, log)
    if not isinstance(done.planner, LevelPlanner):
        raise TypeError(f"{name} keeps no forecasts")
    return done.log, done.planner.issued


def misses(log: ShopLog, issued: Floats, first: int, cover: int) -> tuple[Floats, Floats]:
    """The forecasts of the scored weeks and how far they missed the shop's own sales."""
    found = totals(log, issued, log.now, cover, log.now - first)
    missed = found.sold.sum(axis=2) - found.forecast
    return found.forecast[found.usable], missed[found.usable]


def numbers_of(
    forecaster: str, settings: Settings, usual: Usual, with_score: bool = False
) -> list[Monitor]:
    """The four numbers for a planner with this forecaster and the tuner "share".

    ``with_score`` adds the plain score, which nobody should watch.
    """
    if settings.spread is None:
        raise StudyError("reading an empty shelf as 'at least' needs a spread")
    planned, cover = settings.targets[forecaster][LOST[0]], VN2.lead + 1
    made = monitors(cover, planned, usual, settings.spread)
    return [*made, CensoredScore(cover, usual, settings.spread)] if with_score else made


def look(
    log: ShopLog, issued: Floats, made: Sequence[Monitor], past: int, first: int = 0
) -> Mornings:
    """Every morning of a finished run, from the first order in period ``past`` on."""
    times = range(past, log.now)
    return Mornings(
        np.stack([watched(log, issued, t, made[0].cover) for t in times], axis=1),
        {one.name: np.stack([one.drift(log, issued, t) for t in times], axis=1) for one in made},
        first,
    )


def sides(name: str) -> tuple[int, ...]:
    """1 for "too high", -1 for "too low". A shelf that empties too rarely is no cause for alarm."""
    return (1,) if name == EMPTY else (-1, 1)


def levels_at(runs: Sequence[Mornings], name: str, allowed: float) -> tuple[float | None, float]:
    """The levels of a number at which each of its sides raises no more alarms than allowed."""
    found: dict[int, float] = {}
    for side in sides(name):
        drift = np.vstack(
            [np.where(run.seen, np.nan_to_num(side * run.drifts[name], nan=-np.inf), -np.inf)
             for run in runs]
        )  # fmt: skip
        found[side] = side * level_for(drift, runs[0].first, allowed)
    return found.get(-1), found[1]


def mute(runs: Sequence[Mornings], levels: Levels) -> list[str]:
    """The sides of these numbers whose level no watched row ever passes."""
    found = []
    for name, (low, high) in levels.items():
        for side in sides(name):
            one: Levels = {name: (low, None) if side < 0 else (None, high)}
            if not any(run.beyond(one).any() for run in runs):
                found.append(f"{name}, too {'low' if side < 0 else 'high'}")
    return found


def watching(alarms: AlarmSettings) -> dict[str, Levels]:
    """The ways to watch: each number alone, and all four together."""
    return {name: {name: level} for name, level in alarms.alone.items()} | {
        "together": alarms.together
    }


def choose(
    study: Study, forecaster: str, settings: Settings, usual: Usual | None = None
) -> tuple[AlarmSettings, dict[str, Any]]:
    """The levels of one forecaster, and the numbers that they were chosen by.

    How far a forecast usually misses is learned here too, unless it is given.
    """
    done = [played(study, forecaster, start) for start in STARTS]
    past, first = study.past(TUNE), TUNE.scored.start
    if usual is None:
        pairs = [misses(log, issued, past + first, VN2.lead + 1) for log, issued in done]
        usual = usual_miss(*(np.concatenate(part) for part in zip(*pairs, strict=True)))
    made = numbers_of(forecaster, settings, usual)
    runs = [look(log, issued, made, past, first) for log, issued in done]
    years = sum(int(run.seen[:, run.first :].sum()) for run in runs) / YEAR
    allowed = FALSE_ALARMS * years
    names = tuple(runs[0].drifts)
    alone = {name: levels_at(runs, name, allowed / len(sides(name))) for name in names}
    together: Levels = {}
    for k in range(1, math.floor(allowed) + 1):
        tried = {name: levels_at(runs, name, k) for name in names}
        if counted(runs, tried) > allowed:
            break
        together = tried
    if not together:
        raise StudyError("all four numbers together raise too many alarms at any level")
    levels = AlarmSettings(usual, alone, together)
    for what, some in watching(levels).items():
        if silent := "; ".join(mute(runs, some)):
            raise StudyError(f"{forecaster}, {what}: no row passes the level of {silent}")
    found = {
        "row_years": round(years, 1),
        "allowed": round(allowed, 2),
        "alarms": {
            what: [counted([run], some) for run in runs] for what, some in watching(levels).items()
        },
    }
    return levels, found


def main() -> int:
    parser = argparse.ArgumentParser(description="Set the alarm levels on the tuning year.")
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--cache", type=Path, default=CACHE)
    asked = parser.parse_args()
    try:
        study, settings = loader(asked.cache)("vn2"), read_settings()
        chosen = {name: choose(study, name, settings) for name in WATCHED}
    except (DataError, StudyError) as error:
        print(f"alarms: {error}", file=sys.stderr)
        return 2
    update(FILE, {"alarms": {name: asdict(levels) for name, (levels, _) in chosen.items()}})
    record = {
        "study": study.name,
        "sales": study.digest,
        "span": TUNE.name,
        "scored_from": str(TUNE.score_from),
        "scored_to": str(TUNE.end),
        "starts": STARTS,
        "found": {name: found for name, (_, found) in chosen.items()},
    }
    write_whole(asked.results / "alarms.json", json.dumps(record, indent=1) + "\n")
    print(f"the alarm levels of {' and '.join(WATCHED)} are in {FILE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
