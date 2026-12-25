"""The rule of the final test, as final.yaml says it, and the runs that it needs.

final.py plays these runs and gate_final.py judges them. Both read this one list, and the judge asks
again for everything that a question needs.
"""

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from shelffog.roster import YARDSTICK, name_of

RULE = Path(__file__).resolve().parent / "final.yaml"
STUDY, ZEROS = "vn2", "vn2-zeros"
JUDGE = "share"  # the tuner that is judged by, wherever a question doesn't say otherwise
SHOWN = "all-sales"
VIEWS = ("none", "drop", "floor")  # what a dashboard can choose from
FASTER = "every-4"
OUTCOMES = ("dearer", "cheaper", "not_shown")
CAUSES = ("ordering_too_much", "hidden_demand", "swinging_tuner", "none_named")


class RuleError(Exception):
    """The file doesn't say what a rule has to say."""


@dataclass(frozen=True)
class Arm:
    """A planner, from no particular level and on no particular calendar."""

    forecaster: str
    view: str
    tuner: str
    way: str = ""

    @classmethod
    def read(cls, text: str) -> "Arm":
        parts = text.split("/")
        if len(parts) not in (3, 4) or parts[3:] not in ([], [FASTER]):
            raise RuleError(f"{text!r} names no planner")
        return cls(*parts)

    def planner(self, level: float, weeks: int) -> str:
        """Its name in the roster. ``weeks``: how much later its dates come after the first year."""
        ways = [self.way, f"late-{weeks}" if weeks else ""]
        way = "-".join(part for part in ways if part)
        return name_of(self.forecaster, self.view, self.tuner, level, way)

    def __str__(self) -> str:
        label = YARDSTICK if self.view == SHOWN or self.tuner == "truth" else ""
        return label + "/".join(part for part in (*self._three, self.way) if part)

    @property
    def _three(self) -> tuple[str, str, str]:
        return self.forecaster, self.view, self.tuner


@dataclass(frozen=True)
class Cell:
    """One run: a planner from one level, on one calendar, with one set of sales."""

    study: str
    arm: Arm
    level: float
    weeks: int

    @property
    def planner(self) -> str:
        return self.arm.planner(self.level, self.weeks)

    @property
    def key(self) -> str:
        """The name of its file. That of a yardstick says so first."""
        label, _, name = self.planner.rpartition(" ")
        return ".".join(part for part in (label, self.study, name.replace("/", ".")) if part)


@dataclass(frozen=True)
class Question:
    """What ``arm`` costs more or less than ``against``. ``says``: a sentence for each outcome."""

    asks: str
    arm: Arm
    against: Arm
    says: Mapping[str, str]

    def but(self, **changed: str) -> "Question":
        """The same question with another tuner or another forecaster in both planners."""
        arm, against = (replace(one, **changed) for one in (self.arm, self.against))
        return replace(self, arm=arm, against=against)


@dataclass(frozen=True)
class Rule:
    """``sha``: the hash of the file. The other names are explained there."""

    sha: str
    label: str
    digest: str
    played_from: date
    scored_from: date
    scored_to: date
    lost_sale: int
    starts: tuple[float, ...]
    calendars: tuple[int, ...]
    draws: int
    seed: int
    error: float
    least: int
    questions: tuple[Question, ...]
    causes: Mapping[str, str]
    fixed: Mapping[Arm, float]
    other_tuners: tuple[Question, ...]
    seen_before: tuple[Question, ...]
    dashboard: tuple[str, ...]
    flagged_weeks_as_zero: tuple[Question, ...]

    def cells(self) -> list[Cell]:
        """Every run that the judge reads, each one once."""
        asked = (*self.questions, *self.other_tuners, *self.seen_before)
        arms = [(STUDY, arm) for one in asked for arm in (one.arm, one.against)]
        arms += [(STUDY, Arm(name, view, JUDGE)) for name in self.dashboard for view in VIEWS]
        zeros = self.flagged_weeks_as_zero
        arms += [(ZEROS, arm) for one in zeros for arm in (one.arm, one.against)]
        found = [
            Cell(study, arm, start, weeks)
            for study, arm in dict.fromkeys(arms)
            for start in self.starts
            for weeks in self.calendars
        ]
        return found + [
            Cell(STUDY, arm, level, weeks)
            for arm, level in self.fixed.items()
            for weeks in self.calendars
        ]


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _only(found: Any, names: Iterable[str], where: str) -> dict[str, Any]:
    """A part of the file with exactly these names in it."""
    if not isinstance(found, dict) or set(found) != set(names):
        raise RuleError(f"{where} has to say: {', '.join(names)}")
    return found


def _question(found: Any) -> Question:
    told = _only(found, ("asks", "arm", "against", *OUTCOMES), "a question")
    says = {outcome: str(told[outcome]) for outcome in OUTCOMES}
    return Question(told["asks"], Arm.read(told["arm"]), Arm.read(told["against"]), says)


SIMPLE = (
    *("label", "digest", "played_from", "scored_from", "scored_to", "lost_sale"),
    *("draws", "seed", "error", "least"),
)
BESIDE = ("other_tuners", "seen_before", "dashboard", "flagged_weeks_as_zero")


def read_rule(path: Path = RULE) -> Rule:
    content = path.read_bytes()
    names = (*SIMPLE, "starts", "calendars", "questions", "causes", "fixed", "beside")
    told = _only(yaml.safe_load(content), names, path.name)
    questions = tuple(map(_question, told["questions"]))
    beside = _only(told["beside"], BESIDE, "beside")

    def chosen(numbers: Iterable[int]) -> list[Question]:
        return [questions[number - 1] for number in numbers]

    tuners = _only(beside["other_tuners"], ("questions", "tuners"), "other_tuners")
    seen = _only(beside["seen_before"], ("questions", "forecaster"), "seen_before")
    return Rule(
        sha=digest(content),
        **{name: told[name] for name in SIMPLE},
        starts=tuple(map(float, told["starts"])),
        calendars=tuple(told["calendars"]),
        questions=questions,
        causes=_only(told["causes"], CAUSES, "causes"),
        fixed={Arm.read(f"{name}/truth"): level for name, level in told["fixed"].items()},
        other_tuners=tuple(
            one.but(tuner=tuner)
            for tuner in tuners["tuners"]
            for one in chosen(tuners["questions"])
        ),
        seen_before=tuple(
            one.but(forecaster=seen["forecaster"]) for one in chosen(seen["questions"])
        ),
        dashboard=tuple(beside["dashboard"]),
        flagged_weeks_as_zero=tuple(chosen(beside["flagged_weeks_as_zero"])),
    )
