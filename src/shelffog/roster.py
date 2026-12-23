"""Every planner that an evaluation may run, by name.

``shop.replay`` runs nothing else, and the no-peeking tests go through this whole list, so no
planner can be measured without being tested. A setting is part of the entry: the same class with
another setting is another entry.

A name reads ``dataset/forecaster/view/tuner``. Two kinds of entries are yardsticks: one is shown
all sales, the other has a level that the evaluation picks with the true cost. No real shop could
run them. Their names begin with ``YARDSTICK``, and no entry can have one without the other.
"""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from types import MappingProxyType
from typing import Literal, get_args

from shelffog.forecast import Forecaster, MovingAverage, Trees, Tsb
from shelffog.level import LEVELS, START, FixedLevel, ReplayTuner, ShareTuner, Tuner, cadence
from shelffog.log import Planner
from shelffog.planner import LevelPlanner
from shelffog.repair import How
from shelffog.rules import Rules
from shelffog.settings import LOST, Settings, read_settings

YARDSTICK = "YARDSTICK "
EVERY = {"vn2": timedelta(weeks=1), "lt": timedelta(days=1)}
FORECASTERS = ("average", "tsb", "trees")
View = Literal["none", "drop", "floor", "all-sales"]
VIEWS: tuple[View, ...] = get_args(View)
TUNERS = ("share", "replay", "truth")


@dataclass(frozen=True)
class Entry:
    """How to make a fresh planner.

    ``all_sales_shown``: its log holds all that was wanted. ``truth_tuned``: its level is picked by
    the true cost. Either makes it a yardstick, not a real planner.
    ``every``: the time between two periods it is made for. None: any.
    ``family``: entries that differ in the dataset or the fixed level only. The no-peeking tests
    share their made-up shops among the members of a family.
    """

    make: Callable[[Rules], Planner]
    all_sales_shown: bool = False
    truth_tuned: bool = False
    every: timedelta | None = None
    family: str = ""

    @property
    def yardstick(self) -> bool:
        return self.all_sales_shown or self.truth_tuned


def check_label(name: str, entry: Entry) -> None:
    if name.startswith(YARDSTICK) != entry.yardstick:
        raise ValueError(f"{name!r}: a yardstick, and nothing else, is named {YARDSTICK.strip()}")


def name_of(
    dataset: str, forecaster: str, view: str, tuner: str, level: float | None = None
) -> str:
    """The name in the roster. ``level`` belongs to the tuner "truth" and to no other."""
    if (level is not None) != (tuner == "truth"):
        raise ValueError('the tuner "truth" needs a level, and no other may have one')
    label = YARDSTICK if view == "all-sales" or tuner == "truth" else ""
    ending = "" if level is None else f"@{level:.3f}"
    return f"{label}{dataset}/{forecaster}/{view}/{tuner}{ending}"


def _forecaster(name: str, settings: Settings, cover: int) -> Forecaster | None:
    """A fresh forecaster, or None if its settings are missing."""
    if name == "average" and settings.window is not None:
        return MovingAverage(settings.window)
    if name == "tsb" and settings.alpha is not None and settings.beta is not None:
        return Tsb(settings.alpha, settings.beta)
    if name == "trees" and settings.trees is not None:
        return Trees(settings.trees, cover)
    return None


def _planner(
    settings: Settings, dataset: str, name: str, view: View, tuner: str, level: float, rules: Rules
) -> Planner:
    times, cover = cadence(EVERY[dataset]), rules.lead + 1
    how: How = "none" if view == "all-sales" else view
    tunes: Tuner
    if tuner == "share":
        targets = settings.targets[name]
        if rules.lost not in targets:
            raise ValueError(f"no target was learned for a lost sale at {rules.lost}")
        tunes = ShareTuner(targets[rules.lost], times.share_every, times.share_over)
    elif tuner == "replay":
        tunes = ReplayTuner(how, cover, times.replay_every, times.replay_over, times.window)
    else:
        tunes = FixedLevel()
    forecaster = _forecaster(name, settings, cover)
    if forecaster is None:
        raise ValueError(f"{dataset}: the settings of {name} are missing")
    shown = view == "all-sales"
    return LevelPlanner(forecaster, how, tunes, rules, times, level, shown)


def entries(settings: Mapping[str, Settings]) -> Iterator[tuple[str, Entry]]:
    """An entry for each planner whose settings are known, for all costs of a lost sale."""
    for dataset, chosen in settings.items():
        for name in FORECASTERS:
            if _forecaster(name, chosen, 1) is None:
                continue
            tuned = set(chosen.targets.get(name, {})) >= set(LOST)
            for view in VIEWS:
                for tuner in TUNERS:
                    if tuner == "share" and not tuned:
                        continue
                    for level in LEVELS if tuner == "truth" else (None,):
                        make = partial(_planner, chosen, dataset, name, view, tuner, level or START)
                        entry = Entry(
                            make,
                            all_sales_shown=view == "all-sales",
                            truth_tuned=tuner == "truth",
                            every=EVERY[dataset],
                            family=f"{name}/{view}/{tuner}",
                        )
                        yield name_of(dataset, name, view, tuner, level), entry


_roster: dict[str, Entry] = dict(entries(read_settings()))
for _name, _entry in _roster.items():
    check_label(_name, _entry)

ROSTER: Mapping[str, Entry] = MappingProxyType(_roster)
