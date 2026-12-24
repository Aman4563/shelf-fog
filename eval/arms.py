"""The cells of the grid: one planner, one cost of a lost sale and one set of sales each."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any

import yaml

from shelffog.level import STARTS
from shelffog.roster import FORECASTERS, TUNERS, VIEWS, YARDSTICK, name_of, views_of
from shelffog.settings import LOST

HERE = Path(__file__).resolve().parent
ARMS = HERE / "arms.yaml"
TRUTH = HERE / "truth.json"
STUDIES = ("vn2", "vn2-zeros")
# By forecaster, view and cost of a lost sale. None: the cheapest level was the
# highest there is, so a still cheaper one may lie beyond.
TruthLevels = Mapping[str, Mapping[str, Mapping[str, float | None]]]


class MissingLevel(Exception):
    """No level was picked for a truth-tuned yardstick, so it can't run."""


class LevelAtEdge(MissingLevel):
    """The cheapest level was the highest there is, so none was picked."""


@dataclass(frozen=True)
class Cell:
    """``start`` is the level that a tuned planner begins with. A fixed level has none."""

    study: str
    forecaster: str
    view: str
    tuner: str
    lost: int
    start: float | None = None

    def __post_init__(self) -> None:
        if (self.start is None) != (self.tuner == "truth"):
            raise ValueError("a tuned planner has a level to start from, and a fixed one has not")

    @property
    def yardstick(self) -> bool:
        return self.view == "all-sales" or self.tuner == "truth"

    @property
    def key(self) -> str:
        """Also the name of its file, so a yardstick can't be taken for a planner there either."""
        label = YARDSTICK.replace(" ", ".") if self.yardstick else ""
        ending = "" if self.start is None else f".from-{self.start:.1f}"
        name = f"{self.study}.{self.forecaster}.{self.view}.{self.tuner}.lost-{self.lost}"
        return f"{label}{name}{ending}"

    def planner(self, truth: TruthLevels) -> str:
        """The name in the roster."""
        if self.start is not None:
            return name_of(self.forecaster, self.view, self.tuner, self.start)
        try:
            level = truth[self.forecaster][self.view][str(self.lost)]
        except KeyError as error:
            raise MissingLevel(f"{self.key}: no level was picked yet") from error
        if level is None:
            raise LevelAtEdge(f"{self.key}: the cheapest level is the highest there is")
        return name_of(self.forecaster, self.view, self.tuner, level)


def _part(part: Mapping[str, Any]) -> list[Cell]:
    allowed: dict[str, tuple[Any, ...]] = {
        "studies": STUDIES,
        "forecasters": FORECASTERS,
        "views": VIEWS,
        "tuners": TUNERS,
        "lost": LOST,
        "starts": STARTS,
    }
    if set(part) != set(allowed):
        raise ValueError(f"expected {', '.join(allowed)}")
    for name, known in allowed.items():
        strange = [value for value in part[name] if value not in known]
        if strange or not part[name] or len(set(part[name])) != len(part[name]):
            raise ValueError(f"{name}: {part[name]} is not a choice from {known}")
    for forecaster in part["forecasters"]:
        unread = set(part["views"]) - set(views_of(forecaster))
        if unread:
            raise ValueError(f"{forecaster} can't take the views {sorted(unread)}")
    *names, last = allowed
    found = []
    for study, forecaster, view, tuner, lost in product(*(part[name] for name in names)):
        starts = [None] if tuner == "truth" else part[last]
        found += [Cell(study, forecaster, view, tuner, lost, start) for start in starts]
    return found


def read_cells(path: Path = ARMS) -> list[Cell]:
    parts = yaml.safe_load(path.read_text(encoding="utf-8"))
    cells = [cell for part in parts.values() for cell in _part(part)]
    if len(set(cells)) != len(cells):
        raise ValueError(f"{path.name}: a cell appears twice")
    return cells


def read_truth(path: Path = TRUTH) -> TruthLevels:
    if not path.exists():
        return {}
    found: TruthLevels = json.loads(path.read_text(encoding="utf-8"))
    return found
