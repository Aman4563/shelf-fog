"""The settings that were chosen on the tuning period, read from ``settings.json``.

What isn't in the file has no default. A planner without its settings is not in the roster, so it
can't run.

A ``target`` for the share of empty shelves is learned from the true cost, on the tuning period
only. A real shop couldn't learn it that way, because it doesn't know its lost sales.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shelffog.forecast import TreeSettings

FILE = Path(__file__).with_name("settings.json")
LOST = (10, 4, 2)  # costs of a lost sale


@dataclass(frozen=True)
class Settings:
    """None where nothing was chosen yet.

    ``spread`` is that of one week's demand, for the count trees. They take all else from ``trees``.
    ``targets[forecaster][lost]`` is the share of empty shelves that two of the tuners aim at.
    """

    window: int | None = None
    alpha: float | None = None
    beta: float | None = None
    trees: TreeSettings | None = None
    spread: float | None = None
    targets: Mapping[str, Mapping[int, float]] = field(default_factory=dict)

    @classmethod
    def parse(cls, found: Mapping[str, Any]) -> "Settings":
        unknown = set(found) - {"window", "alpha", "beta", "trees", "spread", "targets"}
        if unknown:
            raise ValueError(f"unknown settings: {', '.join(sorted(unknown))}")
        trees = found.get("trees")
        return cls(
            window=found.get("window"),
            alpha=found.get("alpha"),
            beta=found.get("beta"),
            trees=None if trees is None else TreeSettings(**trees),
            spread=found.get("spread"),
            targets={
                name: {int(lost): float(share) for lost, share in shares.items()}
                for name, shares in found.get("targets", {}).items()
            },
        )


def read_settings(path: Path = FILE) -> Settings:
    return Settings.parse(json.loads(path.read_text(encoding="utf-8")))
