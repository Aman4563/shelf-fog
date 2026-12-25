"""Every planner that an evaluation may run, by name.

``shop.replay`` runs nothing else, and the no-peeking tests go through this whole list, so no
planner can be measured without being tested. A setting is part of the entry: the same class with
another setting is another entry.

A name reads ``forecaster/view/tuner``, then the level it starts from or keeps, and at the end how
it learns anew if that isn't the usual calendar, or by how many weeks all its dates come later.

Two kinds of entries are yardsticks: one is shown all sales, the other has a level that the
evaluation picks with the true cost. No real shop could run them. Their names begin with
``YARDSTICK``, and no entry can have one without the other.
"""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import partial
from itertools import product
from types import MappingProxyType
from typing import Literal, get_args

from shelffog.forecast import CensoredTrees, CountTrees, Forecaster, MovingAverage, Trees, Tsb
from shelffog.level import (
    LEVELS,
    STARTS,
    STEP,
    WEEKLY,
    AdaptiveLevel,
    FixedLevel,
    ReplayTuner,
    ShareTuner,
    Tuner,
)
from shelffog.log import Planner
from shelffog.monitor import Watch, monitors
from shelffog.planner import LevelPlanner
from shelffog.repair import How
from shelffog.rules import Rules
from shelffog.settings import LOST, Settings, read_settings
from shelffog.trigger import USUAL, Calendar, Refits, Trigger

YARDSTICK = "YARDSTICK "
WEEK = timedelta(weeks=1)
FORECASTERS = ("average", "tsb", "trees", "count-trees")
View = Literal["none", "drop", "floor", "censored", "all-sales"]
VIEWS: tuple[View, ...] = get_args(View)
AIMING = ("share", "adaptive")  # the tuners that aim at a share of empty shelves
TUNERS = (*AIMING, "replay", "truth")
# The planner whose ways to learn anew are compared, with a lost sale at LOST[0]. Beside the usual
# calendar there is a faster one, two that go by alarms, and the usual one begun on other dates.
REFITTED: tuple[str, View, str] = ("trees", "floor", "share")
CALENDARS = {"every-4": (4, 0)} | {f"shifted-{weeks}": (USUAL, weeks) for weeks in range(1, USUAL)}
BY_ALARM = {"on-alarms": USUAL, "at-every-alarm": 0}  # quiet weeks whose alarms it waits for
WAYS = (*CALENDARS, *BY_ALARM)
# The final test runs each of its planners on four calendars: the usual one and one of these three.
# From the end of the first year on, all that a planner does at intervals comes so many weeks later:
# learning anew, and moving its level. ("shifted" moves the refits alone.) Below are the weeks
# between two refits, and the weeks later.
LATE = {f"late-{weeks}": (USUAL, weeks) for weeks in (3, 6, 9)} | {
    f"every-4-late-{weeks}": (4, weeks) for weeks in (3, 6, 9)
}
# The planners of the final test: the views, by forecaster and tuner.
FINAL: Mapping[tuple[str, str], tuple[View, ...]] = {
    ("trees", "share"): ("none", "drop", "floor", "all-sales"),
    ("trees", "replay"): ("none", "floor", "all-sales"),
    ("trees", "adaptive"): ("none", "floor", "all-sales"),
    ("trees", "truth"): ("none", "all-sales"),
    ("average", "share"): ("none", "drop", "floor", "all-sales"),
    ("average", "replay"): ("floor",),
    ("average", "adaptive"): ("floor",),
}


def views_of(forecaster: str) -> tuple[View, ...]:
    """The views that a forecaster can take.

    Only the count trees read the marks of a "censored" record. They are here for that one question,
    so they don't run "drop".
    """
    skipped = "drop" if forecaster == "count-trees" else "censored"
    return tuple(view for view in VIEWS if view != skipped)


@dataclass(frozen=True)
class Entry:
    """How to make a fresh planner.

    ``all_sales_shown``: its log holds all that was wanted. ``truth_tuned``: its level is picked by
    the true cost. Either makes it a yardstick, not a real planner.
    ``every``: the time between two periods it is made for. None: any.
    ``lost``: the costs of a lost sale that it has settings for. Empty: any.
    ``family``: entries that differ only in the first or fixed level, or in the dates on which they
    learn and move it. The no-peeking tests share their made-up shops among the members of a family.
    """

    make: Callable[[Rules], Planner]
    all_sales_shown: bool = False
    truth_tuned: bool = False
    every: timedelta | None = None
    lost: tuple[int, ...] = ()
    family: str = ""

    @property
    def yardstick(self) -> bool:
        return self.all_sales_shown or self.truth_tuned


def check_label(name: str, entry: Entry) -> None:
    if name.startswith(YARDSTICK) != entry.yardstick:
        raise ValueError(f"{name!r}: a yardstick, and nothing else, is named {YARDSTICK.strip()}")


def name_of(forecaster: str, view: str, tuner: str, level: float, way: str = "") -> str:
    """The name in the roster. ``level`` is fixed for "truth", and only the first one for others."""
    label = YARDSTICK if view == "all-sales" or tuner == "truth" else ""
    ending = f"@{level:.3f}" if tuner == "truth" else f"/from-{level:.1f}"
    return f"{label}{forecaster}/{view}/{tuner}{ending}{'/' if way else ''}{way}"


def _forecaster(name: str, view: View, settings: Settings, cover: int) -> Forecaster | None:
    """A fresh forecaster, or None if its settings are missing."""
    if name == "average" and settings.window is not None:
        return MovingAverage(settings.window)
    if name == "tsb" and settings.alpha is not None and settings.beta is not None:
        return Tsb(settings.alpha, settings.beta)
    if name == "trees" and settings.trees is not None:
        return Trees(settings.trees, cover)
    trees = settings.count_trees
    if name == "count-trees" and trees is not None and settings.spread is not None:
        kind = CensoredTrees if view == "censored" else CountTrees
        return kind(trees, settings.spread, cover)
    return None


def watch_of(settings: Settings, name: str, cover: int) -> Watch:
    """All four numbers of a forecaster, as a shop would watch them. See ``Settings.alarms``."""
    alarms, spread, planned = (
        settings.alarms[name],
        settings.spread,
        settings.targets[name][LOST[0]],
    )
    if spread is None:
        raise ValueError("reading an empty shelf as 'at least' needs a spread")
    return Watch(monitors(cover, planned, alarms.usual, spread), alarms.together)


def _refits(settings: Settings, name: str, way: str, cover: int) -> Refits | None:
    if way in BY_ALARM:
        return Trigger(watch_of(settings, name, cover), BY_ALARM[way])
    if way in LATE:
        every, weeks = LATE[way]
        return Calendar(every, weeks % every)
    return Calendar(*CALENDARS[way]) if way else None


def _planner(
    settings: Settings, name: str, view: View, tuner: str, level: float, way: str, rules: Rules
) -> Planner:
    times, cover = WEEKLY, rules.lead + 1
    how: How = "none" if view == "all-sales" else view
    tunes: Tuner
    if tuner in AIMING:
        target = settings.targets[name].get(rules.lost)
        if target is None:
            raise ValueError(f"no target was learned for a lost sale at {rules.lost}")
        if tuner == "share":
            tunes = ShareTuner(target, times.share_every, times.share_over)
        else:
            tunes = AdaptiveLevel(target, STEP)
    elif tuner == "replay":
        # A replay needs a number for each week, and "at least" is none. So the forecast then in
        # force stands in for an empty shelf, as it does with "floor".
        replayed: How = "floor" if how == "censored" else how
        tunes = ReplayTuner(replayed, cover, times.replay_every, times.replay_over, times.window)
    else:
        tunes = FixedLevel()
    forecaster = _forecaster(name, view, settings, cover)
    if forecaster is None:
        raise ValueError(f"the settings of {name} are missing")
    shown, refits = view == "all-sales", _refits(settings, name, way, cover)
    late = LATE[way][1] if way in LATE else 0
    return LevelPlanner(forecaster, how, tunes, rules, times, level, shown, refits, late)


def entries(settings: Settings) -> Iterator[tuple[str, Entry]]:
    """An entry for each planner whose settings are known, and for each level it starts from."""
    for name in FORECASTERS:
        if _forecaster(name, "none", settings, 1) is None:
            continue
        for view, tuner in product(views_of(name), TUNERS):
            # A target belongs to one cost of a lost sale. The others need none.
            costs: tuple[int, ...] = LOST
            if tuner in AIMING:
                costs = tuple(lost for lost in LOST if lost in settings.targets.get(name, {}))
            if not costs:
                continue
            for level in LEVELS if tuner == "truth" else STARTS:
                entry = Entry(
                    partial(_planner, settings, name, view, tuner, level, ""),
                    all_sales_shown=view == "all-sales",
                    truth_tuned=tuner == "truth",
                    every=WEEK,
                    lost=costs,
                    family=f"{name}/{view}/{tuner}",
                )
                yield name_of(name, view, tuner, level), entry
                if (name, view, tuner) == REFITTED and LOST[0] in costs:
                    yield from _other_ways(settings, level, entry)
                if view in FINAL.get((name, tuner), ()) and LOST[0] in costs:
                    yield from _later(settings, (name, view, tuner), level, entry)


def _other_ways(settings: Settings, level: float, usual: Entry) -> Iterator[tuple[str, Entry]]:
    """The same planner, learning anew at other times. Without alarm levels, by calendars only."""
    name, view, tuner = REFITTED
    known = name in settings.alarms and settings.spread is not None
    for way in WAYS if known else CALENDARS:
        make = partial(_planner, settings, name, view, tuner, level, way)
        family = f"{usual.family}/{'calendars' if way in CALENDARS else way}"
        yield (
            name_of(name, view, tuner, level, way),
            replace(usual, make=make, lost=LOST[:1], family=family),
        )


def _later(
    settings: Settings, planner: tuple[str, View, str], level: float, usual: Entry
) -> Iterator[tuple[str, Entry]]:
    """The same planner on the other calendars of the final test."""
    name, view, tuner = planner
    for way, (every, _) in LATE.items():
        if every != USUAL and planner != REFITTED:
            continue
        # There are few first levels, but so many fixed ones that each calendar is a family.
        family = f"{usual.family}/{way if tuner == 'truth' else 'late'}"
        make = partial(_planner, settings, name, view, tuner, level, way)
        yield (
            name_of(name, view, tuner, level, way),
            replace(usual, make=make, lost=LOST[:1], family=family),
        )


_roster: dict[str, Entry] = dict(entries(read_settings()))
for _name, _entry in _roster.items():
    check_label(_name, _entry)

ROSTER: Mapping[str, Entry] = MappingProxyType(_roster)
