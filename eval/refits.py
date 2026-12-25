"""Play the comparing year with a planner that learns anew at different times, and watch it.

Usage: uv run python eval/refits.py [--part K/N] [--results FOLDER] [--list]

docs/method.md says what is compared and how it is judged. There are two kinds of results, and they
never share a file:

- The real sales. The trees with "floor" under "share" learn anew by the usual calendar, every 4
  weeks, by alarms, and by the usual calendar begun on other dates. Beside them run the planners
  that are only watched, and the same ones shown all sales, which are yardsticks.
- SIMULATED changes of the real sales, from ``changes.py``. Every way to learn anew meets the same.

What is there already is skipped, unless the sales, the code, the settings, the machine or the
commit have changed. The log shows which runs are done and never what they cost.
"""

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.alarms import TUNER, VIEW, WATCHED, Mornings, look, numbers_of, watching
from eval.changes import DRAWS, KINDS, Change
from eval.grid import CACHE, Todo, loader, run_all
from eval.measure import (
    Run,
    code_digest,
    commit,
    libraries,
    machine,
    measure,
    read_result,
    save_result,
)
from eval.periods import VALIDATE
from eval.studies import Study, StudyError
from shelffog.data import DataError
from shelffog.level import STARTS
from shelffog.log import ShopLog
from shelffog.monitor import WINDOW, Alarm, Usual
from shelffog.planner import LevelPlanner
from shelffog.registry import Registry
from shelffog.repair import Floats
from shelffog.roster import BY_ALARM, REFITTED, WAYS, name_of
from shelffog.rules import VN2
from shelffog.settings import LOST, AlarmSettings, read_settings
from shelffog.shop import Ledger, Replayed, replay_with_notes
from shelffog.trigger import Trigger

RESULTS = CACHE / "refits"
FASTER = "every-4"
COMPARED = ("", FASTER, *BY_ALARM)  # "" is the usual calendar
USUALLY = [name_of(*REFITTED, start) for start in STARTS]
WATCHING = [
    name_of(forecaster, view, TUNER, start)
    for forecaster in WATCHED
    for view in ("none", VIEW)
    for start in STARTS
]
YARDSTICKS = [
    name_of(forecaster, "all-sales", TUNER, start) for forecaster in WATCHED for start in STARTS
]
SOON = WINDOW  # weeks after a change in which an alarm is taken to be about it


def key_of(name: str) -> str:
    """The name of its file, without the ending."""
    return name.replace("/", ".").replace(" ", ".")


def real_runs() -> Todo:
    """The name of each file and its run."""
    ways = [name_of(*REFITTED, start, way) for start in STARTS for way in ("", *WAYS)]
    names = dict.fromkeys([*ways, *WATCHING, *YARDSTICKS])
    return [(key_of(name), Run("vn2", VALIDATE, name, LOST[0])) for name in names]


@dataclass(frozen=True, eq=False)
class Life:
    """A planner's run from its first order to the end of the comparing year."""

    log: ShopLog
    planner: LevelPlanner
    ledger: Ledger
    past: int

    def size(self, week: int) -> Floats:
        """What each row sold in a week, as a mean of the 13 weeks before this one."""
        now = self.past + week
        mean: Floats = self.log.sold[:, max(now - WINDOW, 0) : now].mean(axis=1)
        return mean


class Lives:
    """The runs of many planners through the same sales. Each one is played once."""

    def __init__(self, study: Study) -> None:
        self.study = study
        self._lives: dict[str, Life] = {}
        self._mornings: dict[str, Mornings] = {}

    def of(self, name: str) -> Life:
        if name not in self._lives:
            shop, log = self.study.open(VALIDATE, LOST[0], all_sales_shown=False)
            done = replay_with_notes(shop, name, log)
            self._lives[name] = Life(
                done.log, planner_of(done), shop.ledger(), self.study.past(VALIDATE)
            )
        return self._lives[name]

    def mornings(self, name: str) -> Mornings:
        """What a shop with this planner would have seen on each morning."""
        if name not in self._mornings:
            life = self.of(name)
            self._mornings[name] = mornings_of(name, life.log, life.planner, life.past)
        return self._mornings[name]


def planner_of(done: Replayed) -> LevelPlanner:
    if not isinstance(done.planner, LevelPlanner):
        raise TypeError("this planner keeps no forecasts")
    return done.planner


def levels_of(name: str) -> AlarmSettings:
    return read_settings().alarms[name.partition("/")[0]]


def mornings_of(name: str, log: ShopLog, planner: LevelPlanner, past: int) -> Mornings:
    made = numbers_of(name.partition("/")[0], read_settings(), levels_of(name).usual)
    return look(log, planner.issued, made, past)


def listed(alarms: Sequence[Alarm], first: int = 0) -> list[list[Any]]:
    """Row, week since the first order and suspicion."""
    return [[alarm.row, alarm.since - first, alarm.kind] for alarm in alarms]


def rounded(values: Floats) -> list[list[float]]:
    found: list[list[float]] = np.round(values, 4).tolist()
    return found


# The real sales.


def real_result(run: Run, study: Study, registry: Registry) -> dict[str, Any]:
    """As in the grid, with what the judge needs week by week."""
    past, scored = study.past(VALIDATE), VALIDATE.scored
    name = run.planner

    def more(done: Replayed, ledger: Ledger) -> dict[str, Any]:
        planner, found = planner_of(done), dict[str, Any]()
        if isinstance(planner.refits, Trigger):
            found["trigger_alarms"] = listed(planner.refits.alarms, past)
        if name in WATCHING or name in YARDSTICKS:
            found["weekly"] = {"cost": ledger.cost[:, scored].tolist()}
        if name in WATCHING:
            found["weekly"]["numbers"] = numbers(name, done.log, planner.issued, past)
        if name in WATCHING and f"/{VIEW}/" in name:
            seen = mornings_of(name, done.log, planner, past)
            found["watched_row_years"] = round(float(seen.seen[:, scored].sum()) / 52, 1)
            found["alarms"] = {
                what: listed([one for one in seen.alarms(levels) if one.since >= scored.start])
                for what, levels in watching(levels_of(name)).items()
            }
        return found

    return measure(run, study, registry, more)


def numbers(name: str, log: ShopLog, issued: Floats, past: int) -> dict[str, Any]:
    """What each number is made of, on the mornings whose three weeks lie in the scored year. The
    plain score is among them.

    ``above`` and ``below`` are [row, morning]. The number of a morning is one sum by the other.
    """
    # A score doesn't depend on how far a forecast usually misses.
    made = numbers_of(name.partition("/")[0], read_settings(), Usual(1.0, 0.0), with_score=True)
    first, last = VALIDATE.scored.start + VN2.lead + 1, VALIDATE.periods
    found = {}
    for one in made:
        parts = [one.parts(log, issued, past + week) for week in range(first, last + 1)]
        above, below = (np.stack(part, axis=1) for part in zip(*parts, strict=True))
        found[one.name] = {"above": rounded(above), "below": rounded(below)}
    return found


# SIMULATED changes.


def simulated_label(change: Change, study: Study) -> dict[str, Any]:
    """What a simulated result says about itself, and a stamp that changes with any of it."""
    label = {
        "what": "SIMULATED: real sales that the computer changed from one week on",
        "study": study.name,
        "sales": study.digest,
        "span": VALIDATE.name,
        "scored_from": str(VALIDATE.score_from),
        "scored_to": str(VALIDATE.end),
        "change": {
            "kind": change.kind,
            "draw": change.draw,
            "week": change.week,
            "sales": change.applied(study).digest,
        },
        "lost_sale": LOST[0],
        "commit": commit(),
        "code": code_digest(),
        "settings": json.loads(json.dumps(asdict(read_settings()))),
        "libraries": libraries(),
        "machine": machine(),
    }
    return label | {"stamp": hashlib.sha256(json.dumps(label).encode()).hexdigest()}


def simulated_result(change: Change, real: Lives) -> dict[str, Any]:
    """The same change for every way to learn anew. Only what comes after it is counted.

    ``real`` holds the runs without the change. There, the same alarms go off for no such reason.
    """
    study, week = real.study, change.week
    world = Lives(change.applied(study))
    names = [name_of(*REFITTED, start, way) for start in STARTS for way in COMPARED]
    lives = {name: world.of(name) for name in names}
    watched = [name for name in WATCHING if f"/{VIEW}/" in name]
    return simulated_label(change, study) | {
        "cost": {
            name: life.ledger.cost[:, week:].sum(axis=1).tolist() for name, life in lives.items()
        },
        "refits": {name: life.planner.refitted for name, life in lives.items()},
        "alarms": {name: noticed(name, world, real, week) for name in watched},
    }


def noticed(name: str, world: Lives, real: Lives, week: int) -> dict[str, Any]:
    """Which of the rows that are watched when the change begins raise an alarm soon after it.

    Beside them stand those that would have raised one without the change. ``units`` is the share of
    the units that these rows sold before it. No row raises two alarms in so few weeks.
    """
    changed, same = world.mornings(name), real.mornings(name)
    rows, size = changed.seen[:, week], world.of(name).size(week)
    found = {}
    for what, levels in watching(levels_of(name)).items():
        noticed, without = (
            {
                alarm.row: alarm.kind
                for alarm in one.alarms(levels)
                if week < alarm.since <= week + SOON and rows[alarm.row]
            }
            for one in (changed, same)
        )
        units = [float(size[sorted(part)].sum() / size[rows].sum()) for part in (noticed, without)]
        found[what] = {
            "noticed": sorted(noticed),
            "without": sorted(without),
            "units": round(units[0], 5),
            "units_without": round(units[1], 5),
            "kinds": dict(Counter(noticed.values())),
            "kinds_without": dict(Counter(without.values())),
        }
    return {"rows": np.flatnonzero(rows).tolist(), "numbers": found}


# The whole step.


def share_of[T](jobs: Sequence[T], part: str) -> list[T]:
    """Every n-th job, beginning with the k-th, for a part named "k/n". All of them without one."""
    if not part:
        return list(jobs)
    k, _, n = part.partition("/")
    if not (k.isdigit() and n.isdigit() and 1 <= int(k) <= int(n)):
        raise ValueError(f"a part is named like 1/3, not {part!r}")
    return list(jobs[int(k) - 1 :: int(n)])


def play_all(study: Study, folder: Path, draws: int = DRAWS, part: str = "") -> int:
    """Do what isn't done yet, and return how many results there are in this part."""
    todo = share_of(real_runs(), part)
    run_all(todo, lambda name: study, folder, play=real_result)
    changes = share_of([Change(kind, draw) for draw in range(draws) for kind in KINDS], part)
    real = Lives(study)
    for change in changes:
        path = folder / f"{change.key}.json"
        found = read_result(path)
        if found is not None and found["stamp"] == simulated_label(change, study)["stamp"]:
            continue
        began = time.monotonic()
        save_result(path, simulated_result(change, real))
        print(f"done in {time.monotonic() - began:.1f} s: {change.key}", flush=True)
    return len(todo) + len(changes)


def main() -> int:
    parser = argparse.ArgumentParser(description="Play the comparing year with other refits.")
    parser.add_argument("--part", default="", help="only every n-th run, such as 1/3")
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--list", action="store_true", help="only show the names of the files")
    asked = parser.parse_args()
    if asked.list:
        changes = [Change(kind, draw).key for draw in range(DRAWS) for kind in KINDS]
        print("\n".join([key for key, _ in real_runs()] + changes))
        return 0
    if commit().endswith("-changed"):
        print("refits: commit your changes, or the results can't be traced", file=sys.stderr)
        return 2
    if not set(WATCHED) <= set(read_settings().alarms):
        print("refits: the alarm levels are missing: run eval/alarms.py", file=sys.stderr)
        return 2
    try:
        count = play_all(loader(asked.cache)("vn2"), asked.results, part=asked.part)
    except (DataError, StudyError, ValueError) as error:
        print(f"refits: {error}", file=sys.stderr)
        return 2
    print(f"{count} results there")
    return 0


if __name__ == "__main__":
    sys.exit(main())
