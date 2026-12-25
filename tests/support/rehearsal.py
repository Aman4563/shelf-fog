"""What to expect of the refits, worked out on MADE UP shops before the real one is played.

Usage: uv run python tests/support/rehearsal.py [--shops 4] [--draws 12] [--results FOLDER]

Each made-up shop sets its alarm levels on its own tuning year, as the real one did. No number of
this comes from real sales. It prints:

- On a few shops of each of three spreads: how often the trigger learns anew in a year without a
  change, and soon after a SIMULATED one. And how many alarms go off in the later year, also if a
  miss were held against the spread that a forecast expects.
- For one shop, the whole step of eval/refits.py and its judge with a few draws, and how many draws
  would bring the interval by draw down to half a point on either side.
- How many of the changed rows a perfect alarm would notice.
"""

import argparse
import math
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path[:0] = [str(Path(__file__).resolve().parents[k]) for k in (2, 1)]

from eval.alarms import TUNER, VIEW, WATCHED, choose
from eval.changes import KEPT, KINDS, MORE, Change
from eval.gate_trigger import (
    FEWEST,
    IN_TIME,
    NUMBERS,
    TOGETHER,
    TRIGGER,
    USUAL,
    read,
    refits_of,
    report,
)
from eval.grid import CACHE
from eval.periods import VALIDATE
from eval.refits import COMPARED, SOON, Lives, levels_of, play_all
from eval.studies import Study
from shelffog import roster
from shelffog.data import Row
from shelffog.level import STARTS
from shelffog.monitor import FALSE_ALARMS, Usual
from shelffog.repair import Floats
from shelffog.roster import REFITTED, entries, name_of
from shelffog.rules import VN2, Flags
from shelffog.settings import Settings, read_settings
from shelffog.trigger import YEAR

WANTED = 0.005
ROWS, PRODUCTS, STORES = 599, 297, 67
SPREADS = (0.3, 0.5, 0.65)  # of a week's demand. The last one is that of the package's settings.
TRIES = 2  # draws of each kind of change on each of the few shops


def shop(seed: int = 1, size: int = ROWS, spread: float = SPREADS[0]) -> Study:
    """A MADE UP shop with as many rows, products, stores and weeks as the real one.

    Rows sell 2 units a week in the middle and far more at the top. Demand has a season, wanders a
    little from week to week, and is negative binomial around that, with this ``spread``. One row in
    ten begins to sell later, and 3% of the weeks have no record.
    """
    rng, weeks = np.random.default_rng(seed), VALIDATE.periods
    division = np.arange(size) % PRODUCTS % 5
    usual = sizes(rng, size)
    turn = 2 * np.pi * (np.arange(weeks) / 52 + division[:, None] / 5)
    wander = np.cumsum(rng.normal(0, 0.04, (size, weeks)), axis=1)
    mean = usual[:, None] * (1 + 0.25 * np.sin(turn)) * np.exp(wander)
    sold = rng.poisson(mean * rng.gamma(1 / spread, spread, (size, weeks)))
    late = np.where(rng.random(size) < 0.1, rng.integers(1, weeks // 2, size), 0)
    hidden = rng.random((size, weeks)) < 0.03
    sold[hidden | (np.arange(weeks) < late[:, None])] = 0
    rows = tuple(
        Row(f"{(7 * i + i // PRODUCTS) % STORES}-{i % PRODUCTS}", (7 * i + i // PRODUCTS) % STORES,
            i % PRODUCTS, {"Division": int(division[i])})
        for i in range(size)
    )  # fmt: skip
    return Study("vn2", rows, VALIDATE.play_from, sold, hidden, hidden)


def sizes(rng: np.random.Generator, size: int = ROWS) -> Floats:
    """What each row usually sells in a week."""
    found: Floats = np.minimum(rng.lognormal(np.log(2), 1.1, size), 80)
    return found


@dataclass(frozen=True)
class Expected(Usual):
    """The miss that a negative binomial forecast expects of itself.

    ``scale`` is its spread, and the power is always 2. This was tried as a measure for the misses
    of a row, and isn't used.
    """

    def __call__(self, forecast: Floats) -> Floats:
        total = np.maximum(forecast, 1.0)
        found: Floats = np.sqrt(total + self.scale * total**self.power / (VN2.lead + 1))
        return found


@contextmanager
def own_levels(study: Study, usual: Usual | None = None) -> Iterator[Settings]:
    """The package as if this shop had set its alarm levels itself, on its own tuning year."""
    before = read_settings()
    alarms = {name: choose(study, name, before, usual)[0] for name in WATCHED}
    mine = replace(before, alarms=alarms)
    measure, refits, judge = (
        patch(f"eval.{module}.read_settings", lambda: mine)
        for module in ("measure", "refits", "gate_trigger")
    )
    with patch.dict(roster._roster, dict(entries(mine))), measure, refits, judge:
        yield mine


@dataclass(frozen=True)
class Trial:
    """What the trigger did on one shop.

    ``quiet``: its refits in the scored year that come in time to change a cost, from each start.
    ``after``: for each kind of change, its refits soon after it, and in the same weeks without it,
    for each draw and start. ``alarms``: per 100 watched rows and year in the scored year, by the
    measure for a usual miss.
    """

    quiet: list[int]
    after: dict[str, list[tuple[int, int]]]
    alarms: dict[str, float]


def refitted(study: Study) -> list[list[int]]:
    """The weeks in which the trigger learns anew, from each start."""
    lives = Lives(study)
    return [lives.of(name_of(*REFITTED, start, TRIGGER)).planner.refitted for start in STARTS]


def later_alarms(study: Study) -> float:
    """Of the trees on the usual calendar, per 100 watched rows and year in the scored year."""
    lives, first = Lives(study), VALIDATE.scored.start
    count, watched = 0, 0
    for name in (name_of(WATCHED[0], VIEW, TUNER, start) for start in STARTS):
        found = lives.mornings(name)
        count += sum(one.since >= first for one in found.alarms(levels_of(name).together))
        watched += int(found.seen[:, first:].sum())
    return 100 * count / (watched / YEAR)


def trial(study: Study, draws: Sequence[int]) -> Trial:
    after: dict[str, list[tuple[int, int]]] = {kind: [] for kind in KINDS}
    with own_levels(study):
        quiet, alarms = refitted(study), {"usual": later_alarms(study)}
        for draw in draws:
            for kind in KINDS:
                change = Change(kind, draw)
                soon = range(change.week + 1, change.week + SOON + 1)
                after[kind] += [
                    (sum(week in soon for week in one), sum(week in soon for week in other))
                    for one, other in zip(refitted(change.applied(study)), quiet, strict=True)
                ]
    with own_levels(study, Expected(read_settings().spread or 1.0, 2.0)):
        alarms["expected"] = later_alarms(study)
    return Trial([refits_of({"refits": weeks}, IN_TIME) for weeks in quiet], after, alarms)


def what_to_expect(trials: Sequence[Trial]) -> str:
    counts = np.array([one.quiet for one in trials])
    few = counts < FEWEST
    lines = [
        f"{len(trials)} shops, each with alarm levels from its own tuning year, from {len(STARTS)} "
        "starts:",
        f"In the scored year without a change, the trigger learned anew {counts.min()} to "
        f"{counts.max()} times in time to change a cost, {counts.mean():.1f} on average, and fewer "
        f"than {FEWEST} times in {few.sum()} of {few.size} runs, so from some start in "
        f"{few.any(axis=1).sum()} of {len(trials)} shops",
    ]
    for kind in KINDS:
        changed, same = np.array([pair for one in trials for pair in one.after[kind]]).mean(axis=0)
        lines.append(
            f"SIMULATED, {kind}: {changed:.1f} times within {SOON} weeks, against {same:.1f} "
            "without the change"
        )
    for measure in trials[0].alarms:
        rates = [one.alarms[measure] for one in trials]
        lines.append(
            f"Alarms per 100 rows and year in the scored year without a change, with the miss that "
            f"is {measure}: {min(rates):.1f} to {max(rates):.1f}, {np.mean(rates):.1f} on average"
        )
    return "\n".join(f"MADE UP | {line}" for line in lines)


def ceiling(usual: Floats, factor: float, spread: float, seed: int = 1) -> float:
    """The share of rows in which a perfect alarm notices a change within 13 weeks.

    It knows what a row usually sells and by which ``factor`` that changes, and it sees all demand,
    negative binomial with this spread. Week by week it adds up how much better the change explains
    the demand, never below zero (Page's CUSUM, 1954). Its level allows as many false alarms as
    those of the shop's numbers.
    """
    rng, mean = np.random.default_rng(seed), usual[:, None]
    size, knows = 1 / spread, factor if factor != 1 else 0.7

    def gains(real: float, weeks: int) -> Floats:
        sold = rng.negative_binomial(size, 1 / (1 + spread * real * mean), (len(mean), weeks))
        before, after = size + mean, size + knows * mean
        found: Floats = sold * np.log(knows) - (sold + size) * np.log(after / before)
        return found

    def alarms(gain: Floats, level: float) -> Flags:
        total, found = np.zeros(len(gain)), np.zeros(gain.shape, np.bool_)
        for week in range(gain.shape[1]):
            total = np.maximum(total + gain[:, week], 0)
            found[:, week] = total > level
            total[found[:, week]] = 0
        return found

    quiet, low, high = gains(1, 40 * YEAR), 0.0, 50.0
    for _ in range(20):
        level = (low + high) / 2
        often = alarms(quiet, level).mean() * YEAR > FALSE_ALARMS
        low, high = (level, high) if often else (low, level)
    noticed = [
        alarms(np.hstack([gains(1, YEAR), gains(factor, SOON)]), high)[:, YEAR:].any(axis=1).mean()
        for _ in range(20)
    ]
    return float(np.mean(noticed))


def rehearse(
    study: Study, folder: Path, draws: int
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    play_all(study, folder, draws)
    return read(folder, draws)


def draws_for(values: Floats) -> int:
    """How many draws give a mean of such values with an interval of ``WANTED`` to either side."""
    return max(math.ceil((1.96 * float(values.std(ddof=1)) / WANTED) ** 2), 1)


def needed(changed: Sequence[dict[str, Any]]) -> dict[str, int]:
    """The most draws that any figure of its kind needs."""
    costs, noticed = [], []
    for kind in KINDS:
        some = [one for one in changed if one["change"]["kind"] == kind]
        for start in STARTS:
            cost = {
                way: np.array([sum(one["cost"][name_of(*REFITTED, start, way)]) for one in some])
                for way in COMPARED
            }
            usual = cost.pop(USUAL)
            costs += [draws_for((mine - usual) / usual.mean()) for mine in cost.values()]
            for forecaster in WATCHED:
                found = [one["alarms"][name_of(forecaster, VIEW, TUNER, start)] for one in some]
                for what in (*NUMBERS, TOGETHER):
                    parts = [(one["numbers"][what], len(one["rows"])) for one in found]
                    more = [(len(p["noticed"]) - len(p["without"])) / rows for p, rows in parts]
                    noticed.append(draws_for(np.array(more)))
    return {"cost": max(costs), "noticed": max(noticed)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Rehearse the refits on made-up shops.")
    parser.add_argument("--shops", type=int, default=4, help="of each spread")
    parser.add_argument("--draws", type=int, default=12, help="on the shop with the whole step")
    parser.add_argument("--results", type=Path, default=CACHE / "rehearsal")
    asked = parser.parse_args()
    trials: list[Trial] = []
    for spread in SPREADS:
        for seed in range(1, asked.shops + 1):
            first = TRIES * len(trials)
            trials.append(trial(shop(seed, spread=spread), range(first, first + TRIES)))
            print(f"MADE UP | spread {spread}, shop {seed}: {trials[-1]}", flush=True)
    print(what_to_expect(trials), flush=True)
    study = shop(spread=SPREADS[1])
    with own_levels(study):
        real, changed = rehearse(study, asked.results, asked.draws)
        print("\n".join(f"MADE UP | {line}" for line in report(real, changed).splitlines()))
    found = needed(changed)
    print(
        f"MADE UP | For +-{100 * WANTED:g} points, by {asked.draws} draws of each kind: "
        f"{found['cost']} draws for what a way costs, {found['noticed']} for the rows that are "
        "noticed"
    )
    usual, spread = sizes(np.random.default_rng(1)), read_settings().spread or 1.0
    ends = [f"{ceiling(usual, factor, spread):.1%}" for factor in (KEPT, 1 + MORE)]
    print(
        f"MADE UP | A perfect alarm notices {ends[0]} of the rows within {SOON} weeks if demand is "
        f"thinned, and {ends[1]} if it is raised"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
