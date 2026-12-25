"""The settings that were chosen on the tuning period, read from ``settings.json``.

What isn't in the file has no default. A planner without its settings is not in the roster, so it
can't run.

A ``target`` for the share of empty shelves is learned from the true cost, on the tuning period
only. A real shop couldn't learn it that way, because it doesn't know its lost sales.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from shelffog.forecast import TreeSettings
from shelffog.monitor import Levels, Usual

FILE = Path(__file__).with_name("settings.json")
LOST = (10, 4, 2)  # costs of a lost sale


@dataclass(frozen=True)
class AlarmSettings:
    """When the numbers of a forecaster raise an alarm.

    ``usual``: how far its forecasts usually miss. ``alone``: the levels of each number for a shop
    that watches only this one. ``together``: their levels for a shop that watches all four. Either
    way the shop gets the same number of false alarms.
    """

    usual: Usual
    alone: Levels
    together: Levels

    @classmethod
    def parse(cls, found: Mapping[str, Any]) -> "AlarmSettings":
        def levels(part: Mapping[str, Any]) -> Levels:
            return {name: (low, high) for name, (low, high) in part.items()}

        return cls(Usual(**found["usual"]), levels(found["alone"]), levels(found["together"]))


@dataclass(frozen=True)
class Settings:
    """None where nothing was chosen yet.

    ``count_rounds`` and ``spread``, that of one week's demand, belong to the count trees. They take
    all else from ``trees``. ``targets[forecaster][lost]`` is the share of empty shelves that two of
    the tuners aim at. ``alarms[forecaster]`` belongs to the view "floor", the tuner "share" and a
    lost sale at ``LOST[0]``.
    """

    window: int | None = None
    alpha: float | None = None
    beta: float | None = None
    trees: TreeSettings | None = None
    count_rounds: int | None = None
    spread: float | None = None
    targets: Mapping[str, Mapping[int, float]] = field(default_factory=dict)
    alarms: Mapping[str, AlarmSettings] = field(default_factory=dict)

    @property
    def count_trees(self) -> TreeSettings | None:
        """How the count trees grow: as the trees do, but with their own number of rounds."""
        if self.trees is None or self.count_rounds is None:
            return None
        return replace(self.trees, rounds=self.count_rounds)

    @classmethod
    def parse(cls, found: Mapping[str, Any]) -> "Settings":
        known = {"window", "alpha", "beta", "trees", "count_rounds", "spread", "targets", "alarms"}
        unknown = set(found) - known
        if unknown:
            raise ValueError(f"unknown settings: {', '.join(sorted(unknown))}")
        trees = found.get("trees")
        return cls(
            window=found.get("window"),
            alpha=found.get("alpha"),
            beta=found.get("beta"),
            trees=None if trees is None else TreeSettings(**trees),
            count_rounds=found.get("count_rounds"),
            spread=found.get("spread"),
            targets={
                name: {int(lost): float(share) for lost, share in shares.items()}
                for name, shares in found.get("targets", {}).items()
            },
            alarms={
                name: AlarmSettings.parse(part) for name, part in found.get("alarms", {}).items()
            },
        )


def read_settings(path: Path = FILE) -> Settings:
    return Settings.parse(json.loads(path.read_text(encoding="utf-8")))
