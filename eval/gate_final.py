"""The judge of the final test. It reads finished runs and plays nothing.

Usage: uv run python eval/gate_final.py FOLDER
       uv run python eval/gate_final.py FOLDER --earlier OTHER    if the year was played before
       uv run python eval/gate_final.py FOLDER --earlier-left-nothing

final.yaml is the rule, written before any planner of this repository had played that year: what is
compared, what counts and what is said in each case. docs/final-test.md explains it.

- What a row costs is added up over the four calendars first. Then one planner is compared with
  another from each starting level: the difference as a share of the second one's cost.
- Whole products are drawn again 4,000 times, and whole stores as often. Each time, both costs come
  from the same ones.
- p is two-sided: twice the smaller share of draws on one side of zero, with 1 added above and below
  the line. The p of a question is the largest of its six, from three levels and two kinds of draws.
  Holm's method holds the five questions together.
- A difference is claimed only if Holm's method says so, if it is at least 3% from every level, and
  if it has the same sign in all twelve pairs of a level and a calendar. Everything else is "not
  shown".

What is printed beside the five questions is never claimed. A rehearsal says that it is one: it
plays the comparing year, which was known when the questions were chosen.
"""

import argparse
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np

if __name__ == "__main__":  # so that this file can be run by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.gate_loop import CantJudge
from eval.gate_loss import recovered
from eval.measure import read_result
from eval.periods import VALIDATE
from eval.rule import (
    FASTER,
    JUDGE,
    RULE,
    SHOWN,
    STUDY,
    VIEWS,
    ZEROS,
    Arm,
    Cell,
    Question,
    Rule,
    RuleError,
    read_rule,
)
from shelffog.repair import Floats

FINAL, REHEARSAL = "final", "rehearsal"
KINDS = {"product": "products", "store": "stores"}  # what is drawn, and where a result keeps it
# Weeks between two moves of the level, by tuner. The trees learn anew every 13 weeks, or every 4.
MOVES = {"share": 4, "replay": 13, "adaptive": 1, "truth": 1}
USUAL, FAST, YEAR = 13, 4, 52
TRUE = (3, 5, 10)  # percent. Could a true difference of this size have been seen?
Result = Mapping[str, Any]
Results = Mapping[Cell, Result]


# What is read.


def read(folder: Path, rule: Rule) -> dict[Cell, dict[str, Any]]:
    found = {}
    for cell in rule.cells():
        result = read_result(folder / f"{cell.key}.json")
        if result is None:
            raise CantJudge(f"no result for {cell.key}")
        found[cell] = result
    return found


def dates(every: int, weeks: int, first_year: int, periods: int) -> list[int]:
    """Before which orders a thing is done, counted from 0, on a calendar ``weeks`` later."""
    later = [week for week in range(YEAR + 1, periods) if (week - YEAR - weeks) % every == 0]
    return [*range(0, YEAR + 1, first_year), *later]


def calendar(cell: Cell, periods: int) -> dict[str, list[int]]:
    """When this planner has to learn anew, and when its level may move."""
    learns, moves = FAST if cell.arm.way == FASTER else USUAL, MOVES[cell.arm.tuner]
    return {
        "refits": dates(learns, cell.weeks, USUAL, periods),
        # Before the first order there is nothing to go by.
        "tuned": dates(moves, cell.weeks, moves, periods)[1:],
    }


def weeks_played(one: Result, rule: Rule) -> tuple[dict[str, Any], int]:
    """What a run of this kind says about its weeks, and how many it plays."""
    if one["door"]["kind"] == FINAL:
        days = (FINAL, rule.scored_from, rule.scored_to)
        periods = (rule.scored_to - rule.played_from).days // 7 + 1
    else:
        days = (VALIDATE.name, VALIDATE.score_from, VALIDATE.end)
        periods = VALIDATE.periods
    names = ("span", "scored_from", "scored_to")
    return dict(zip(names, map(str, days), strict=True)) | {"periods": YEAR}, periods


def check(results: Results, rule: Rule) -> None:
    """All there, each one what its name says, and all from one run under this rule."""
    needed = rule.cells()
    if set(results) != set(needed):
        raise CantJudge("these are not the runs that the rule asks for")
    one = results[needed[0]]
    if one["commit"].endswith("-changed"):
        raise CantJudge("the runs were made with changes that are in no commit")
    if one["door"]["rule"] != rule.sha:
        raise CantJudge("the runs were made under another rule than this one")
    if one["door"]["digest"] != rule.digest:
        raise CantJudge("the runs were made by other code than the rule names")
    known, periods = weeks_played(one, rule)
    everywhere = ("code", "commit", "libraries", "machine", "door", "rows", *KINDS.values())
    known |= {name: one[name] for name in everywhere} | {"lost_sale": rule.lost_sale}
    first: dict[str, Result] = {}
    for cell, result in results.items():
        same = first.setdefault(cell.study, result)
        facts = known | {name: same[name] for name in ("sales", "opened")}
        facts |= {"study": cell.study, "planner": cell.planner} | calendar(cell, periods)
        facts["all_sales_shown"] = cell.arm.view == SHOWN
        facts["truth_tuned"] = cell.arm.tuner == "truth"
        differs = [name for name, value in facts.items() if result[name] != value]
        if differs:
            raise CantJudge(f"{cell.key} is not what it should be in: {', '.join(differs)}")


# What is worked out.


def p_value(shares: Floats) -> float:
    """Two-sided, with 1 added above and below the line."""
    smaller = min(int((shares <= 0).sum()), int((shares >= 0).sum()))
    return min(2 * (1 + smaller) / (len(shares) + 1), 1.0)


def holm(values: Sequence[float]) -> list[float]:
    """The p of each question once all of them are held together, by Holm's method.

    The smallest is multiplied by their number, the next one by one less, and so on. None may end up
    below one that was smaller before.
    """
    found, highest = [0.0] * len(values), 0.0
    for done, place in enumerate(sorted(range(len(values)), key=values.__getitem__)):
        highest = max(highest, min((len(values) - done) * values[place], 1.0))
        found[place] = highest
    return found


@dataclass(frozen=True, eq=False)
class Gap:
    """How much more one planner costs than another from one level. Costs are in tenths of a euro.

    ``one`` and ``base``: [calendar, row]. ``lost``: units, over all calendars. ``clusters``: the
    product and the store of each row.
    """

    level: float
    one: Any
    base: Any
    lost: tuple[int, int]
    clusters: Mapping[str, Sequence[int]]
    rule: Rule

    @property
    def costs(self) -> tuple[int, int]:
        """Over all calendars."""
        return int(self.one.sum()), int(self.base.sum())

    @property
    def more(self) -> int:
        return self.costs[0] - self.costs[1]

    @property
    def share(self) -> float:
        return self.more / self.costs[1]

    @property
    def by_calendar(self) -> list[tuple[int, int]]:
        """The difference on each calendar, and the cost that it is a share of."""
        costs = zip(self.one.sum(axis=1), self.base.sum(axis=1), strict=True)
        return [(int(one) - int(base), int(base)) for one, base in costs]

    @cached_property
    def drawn(self) -> dict[str, Floats]:
        """The share in each draw of products, and in each draw of stores."""
        found = {}
        costs = (self.one.sum(axis=0), self.base.sum(axis=0))
        for kind, clusters in self.clusters.items():
            names, member = np.unique(np.asarray(clusters), return_inverse=True)
            totals = np.stack([np.bincount(member, cost) for cost in costs])
            size = (self.rule.draws, len(names))
            picks = np.random.default_rng(self.rule.seed).integers(0, len(names), size)
            mine, its = totals[:, picks].sum(axis=2)
            if not (its > 0).all():
                raise CantJudge(f"by {kind}: the cost to compare with is zero in a draw")
            found[kind] = mine / its - 1
        return found

    def interval(self, kind: str) -> tuple[float, float]:
        low, high = np.percentile(self.drawn[kind], [2.5, 97.5])
        return float(low), float(high)

    @property
    def p(self) -> float:
        return max(p_value(shares) for shares in self.drawn.values())

    @property
    def lost_sales(self) -> int:
        return self.rule.lost_sale * (self.lost[0] - self.lost[1])

    @property
    def holding(self) -> int:
        """The weekly goods never expire, so what isn't lost sales is holding cost."""
        return self.more - self.lost_sales

    @property
    def mostly_holding(self) -> bool:
        return self.holding > self.lost_sales


def gap(rule: Rule, level: float, ones: Sequence[Result], bases: Sequence[Result]) -> Gap:
    """Both on the same calendars, in the same order."""
    costs = [np.array([found["cost"] for found in some]) for some in (ones, bases)]
    lost = [sum(sum(found["lost_units"]) for found in some) for some in (ones, bases)]
    clusters = {kind: ones[0][where] for kind, where in KINDS.items()}
    return Gap(level, costs[0], costs[1], (lost[0], lost[1]), clusters, rule)


def gaps(results: Results, rule: Rule, question: Question, study: str = STUDY) -> list[Gap]:
    """One for each level that both planners start from. Calendars are paired by their number."""

    def runs(arm: Arm, level: float) -> list[Result]:
        return [results[Cell(study, arm, level, weeks)] for weeks in rule.calendars]

    return [
        gap(rule, level, runs(question.arm, level), runs(question.against, level))
        for level in rule.starts
    ]


def fixed_gap(results: Results, rule: Rule) -> Gap:
    """Both planners of the first question, each one at its own fixed level."""
    there = rule.questions[0].but(tuner="truth")
    ones, bases = (
        [results[Cell(STUDY, arm, rule.fixed[arm], weeks)] for weeks in rule.calendars]
        for arm in (there.arm, there.against)
    )
    return gap(rule, rule.fixed[there.arm], ones, bases)


@dataclass(frozen=True)
class Answer:
    """``p`` is the largest of the question's six, ``held`` the same after Holm's method."""

    question: Question
    gaps: Sequence[Gap]
    p: float
    held: float
    rule: Rule

    @property
    def sure(self) -> bool:
        return self.held <= self.rule.error

    @property
    def large(self) -> bool:
        """Worked out in whole numbers, so that 3% is 3%."""
        return all(100 * abs(one.more) >= self.rule.least * one.costs[1] for one in self.gaps)

    @property
    def signs(self) -> tuple[int, int]:
        """In how many pairs of a level and a calendar ``arm`` costs more, and less."""
        found = [more for one in self.gaps for more, _ in one.by_calendar]
        return sum(more > 0 for more in found), sum(more < 0 for more in found)

    @property
    def alike(self) -> bool:
        return len(self.rule.starts) * len(self.rule.calendars) in self.signs

    @property
    def outcome(self) -> str:
        if not (self.sure and self.large and self.alike):
            return "not_shown"
        return "dearer" if self.signs[0] else "cheaper"


def answers(results: Results, rule: Rule) -> list[Answer]:
    found = [gaps(results, rule, question) for question in rule.questions]
    values = [max(one.p for one in some) for some in found]
    parts = zip(rule.questions, found, values, holm(values), strict=True)
    return [Answer(*part, rule) for part in parts]


def cause(answer: Answer, fixed: Gap) -> str:
    """Why believing the record costs money, as docs/method.md finds it. A name in the rule."""
    if answer.outcome != "dearer":
        return "none_named"
    if any(one.mostly_holding for one in answer.gaps):
        return "ordering_too_much"
    if all(fixed.interval(kind)[0] > 0 for kind in KINDS):
        return "hidden_demand"
    return "swinging_tuner"


def chance(some: Sequence[Gap], true: float, error: float, least: float) -> float:
    """How often a true difference of this size would be claimed in a year as noisy as this one.

    ``true`` is above zero for a dearer planner and below it for a cheaper one, and the same from
    every level. A year shows it with the error of one draw, and each calendar lies as far from the
    others as here. What it shows must reach the least that is claimed, its interval must end before
    zero, and no calendar may say otherwise. That interval is as wide as here, and leaves out the
    share ``error`` of the draws. This is the smaller chance of the two kinds of draws.
    """
    sign = 1 if true > 0 else -1
    noise = [sign * np.stack([one.drawn[kind] - one.share for one in some]) for kind in KINDS]
    reach = [-np.percentile(off, 50 * error, axis=1) for off in noise]
    apart = [[sign * (more / base - one.share) for more, base in one.by_calendar] for one in some]
    needed = np.max([*reach, -np.min(apart, axis=1)], axis=0).clip(least)
    return min(float((abs(true) + off >= needed[:, None]).all(axis=0).mean()) for off in noise)


# What is printed.


def percent(share: float) -> str:
    return f"{share:+.1%}"


def listed(words: Iterable[str]) -> str:
    *some, last = words
    return f"{', '.join(some)} and {last}" if some else last


def in_words(day: str) -> str:
    """2023-04-17 as 17 April 2023."""
    year, month, date = map(int, day.split("-"))
    names = "January February March April May June July August September October November December"
    return f"{date} {names.split()[month - 1]} {year}"


def yes(value: bool) -> str:
    return "yes" if value else "no"


def sentence(answer: Answer, year: str) -> str:
    """What the rule says for this outcome, with the numbers in it."""
    shares = [one.share for one in answer.gaps]
    sizes = [abs(share) for share in shares]
    levels = listed(f"{one.level:g}" for one in answer.gaps)
    return answer.question.says[answer.outcome].format(
        range=f"{min(sizes):.1%} to {max(sizes):.1%}",
        each=f"{listed(map(percent, shares))} (from the levels {levels})",
        year=year,
    )


def verdict(number: int, answer: Answer, year: str) -> list[str]:
    more, less = answer.signs
    smallest = min(abs(one.share) for one in answer.gaps)
    return [
        f"   {number}. {answer.question.asks} {answer.outcome.replace('_', ' ').upper()}",
        f"      {sentence(answer, year)}",
        f"      p {answer.p:.4f}, by Holm's method {answer.held:.4f}: {yes(answer.sure)}; at least "
        f"{answer.rule.least}% from every level: {yes(answer.large)} (smallest {smallest:.2%}); "
        f"one sign in all pairs: {yes(answer.alike)} (dearer in {more}, cheaper in {less})",
    ]


class Printer:
    """All sections of the printout. A cost in it is the mean over the calendars."""

    def __init__(self, results: Results, rule: Rule) -> None:
        self.results, self.rule = results, rule
        self.answers = answers(results, rule)
        self.levels = f"the levels {listed(f'{level:g}' for level in rule.starts)}"
        arms = (cell.arm for cell in rule.cells() if cell.study == STUDY)
        self.arms = list(dict.fromkeys(arms))

    def euros(self, tenths: int) -> str:
        value = abs(tenths) / 10 / len(self.rule.calendars)
        return f"{'-' if tenths < 0 else ''}€{value:,.1f}"

    def against(self, one: Gap) -> str:
        ends = ((kind, *one.interval(kind)) for kind in KINDS)
        ranges = ", ".join(f"by {kind} {low:+.1%} to {high:+.1%}" for kind, low, high in ends)
        cost, base = map(self.euros, one.costs)
        return f"{ranges}; measured {percent(one.share)}: {cost} against {base}"

    def parts(self, one: Gap) -> str:
        units, base = (f"{lost / len(self.rule.calendars):,.0f}" for lost in one.lost)
        return (
            f"holding {self.euros(one.holding)}, lost sales {self.euros(one.lost_sales)}; "
            f"lost units {units} against {base}"
        )

    def pair(self, question: Question, study: str = STUDY) -> list[str]:
        found = gaps(self.results, self.rule, question, study)
        return [
            f"   {question.asks} {question.arm} against {question.against}",
            *(f"      from level {one.level:g}: {self.against(one)}" for one in found),
        ]

    def totals(self, arm: Arm, name: str) -> list[int]:
        """One sum for each starting level, over all rows and calendars."""
        return [
            sum(
                sum(self.results[Cell(STUDY, arm, level, weeks)][name])
                for weeks in self.rule.calendars
            )
            for level in self.rule.starts
        ]

    def head(self) -> list[str]:
        rule = self.rule
        one = self.results[rule.cells()[0]]
        door = one["door"]
        first = [rule.label]
        if door["kind"] != FINAL:
            first = [
                "REHEARSAL. It plays the comparing year once more, by the same code. That year was",
                "known when the questions were chosen, so nothing below is a finding.",
            ]
        products, stores = (len(set(one[where])) for where in KINDS.values())
        lines = [
            *first,
            "",
            "Dataset: the weekly sales of VN2 alone. Recorded sales stand in for demand, and the "
            "shelves are simulated.",
            f"Scored: {one['scored_from']} to {one['scored_to']}, {len(one['rows'])} rows, lost "
            f"sale at €{rule.lost_sale / 10:g}. The year is one draw, and nothing here shows how "
            "another would differ.",
            f"Each cost is the mean over the calendars begun {listed(map(str, rule.calendars))} "
            f"weeks later. Drawn again {rule.draws:,} times each: {products} products and "
            f"{stores} stores.",
            f"Rule {rule.sha}",
            f"Door {door['door']}",
            f"Digest {door['digest']}",
            f"Commit {one['commit']}, {'one' if door['merged'] else 'not one'} of main",
            f"Machine {one['machine']}",
        ]
        if door["reason"]:
            lines.append(f"NOT THE FIRST RUN. Why it was run once more: {door['reason']}")
        return lines

    def verdicts(self) -> list[str]:
        year = in_words(self.results[self.rule.cells()[0]]["scored_from"])
        lines = [f"1. THE FIVE QUESTIONS, held together at {self.rule.error:.0%} by Holm's method"]
        for number, answer in enumerate(self.answers, 1):
            lines += verdict(number, answer, year)
        return lines

    def numbers(self) -> list[str]:
        lines = ["2. THE NUMBERS BEHIND THEM, with 95% intervals"]
        return lines + [line for one in self.rule.questions for line in self.pair(one)]

    def why(self) -> list[str]:
        first, fixed = self.answers[0], fixed_gap(self.results, self.rule)
        said = self.rule.causes[cause(first, fixed)]
        levels = listed([f"{one.level:g}" for one in first.gaps if one.mostly_holding] or ["none"])
        there = " and ".join(f"{arm.view} at {level:g}" for arm, level in self.rule.fixed.items())
        return [
            "3. WHERE THE EXTRA COST OF THE FIRST QUESTION LIES, AND ITS CAUSE",
            *(f"   from level {one.level:g}: extra {self.parts(one)}" for one in first.gaps),
            f"   YARDSTICK, fixed levels, {there}: {self.against(fixed)}",
            f"   YARDSTICK, fixed levels: extra {self.parts(fixed)}",
            f"   Cause: {said.format(levels=levels)}",
        ]

    def each_calendar(self) -> list[str]:
        lines = ["4. EACH CALENDAR, the five questions. Of these, only the signs count above"]
        for number, answer in enumerate(self.answers, 1):
            for one in answer.gaps:
                shares = ", ".join(percent(more / base) for more, base in one.by_calendar)
                lines.append(f"   {number}. from level {one.level:g}: {shares}")
        return lines

    def moved(self) -> list[str]:
        lines = ["5. NOT CLAIMED: what the later calendars alone change in the cost of a planner"]
        for arm in self.arms:
            levels = [self.rule.fixed[arm]] if arm in self.rule.fixed else self.rule.starts
            found = []
            for level in levels:
                cells = (Cell(STUDY, arm, level, weeks) for weeks in self.rule.calendars)
                usual, *later = (sum(self.results[cell]["cost"]) for cell in cells)
                shares = ", ".join(percent(cost / usual - 1) for cost in later)
                found.append(f"at level {level:g} {shares}")
            lines.append(f"   {arm}: {'; '.join(found)}")
        return lines

    def other_tuners(self) -> list[str]:
        lines = ["6. NOT CLAIMED: the first three questions under the other tuners"]
        return lines + [line for one in self.rule.other_tuners for line in self.pair(one)]

    def seen_before(self) -> list[str]:
        lines = ["7. NOT CLAIMED, SEEN BEFORE: the first two questions with the moving average"]
        return lines + [line for one in self.rule.seen_before for line in self.pair(one)]

    def repaired(self) -> list[str]:
        lines = ['8. NOT CLAIMED: how much of the damage the repair "floor" takes away']
        for name in self.rule.dashboard:
            costs = [
                self.totals(Arm(name, view, JUDGE), "cost") for view in ("none", "floor", SHOWN)
            ]
            parts = [recovered(*three) for three in zip(*costs, strict=True)]
            words = ["no damage" if part is None else f"{part:.0%}" for part in parts]
            lines.append(f"   {seen(name)}, from {self.levels}: {', '.join(words)}")
        return lines

    def dashboard(self) -> list[str]:
        """It sees the forecast error on own sales, and no cost."""
        lines = ["9. NOT CLAIMED: which view a dashboard picks, by the forecast error on own sales"]
        for name in self.rule.dashboard:
            arms = {view: Arm(name, view, JUDGE) for view in VIEWS}
            missed, sold, costs = (
                {view: self.totals(arm, what) for view, arm in arms.items()}
                for what in ("forecast_error", "own_sales", "cost")
            )
            for i, level in enumerate(self.rule.starts):
                error = {view: missed[view][i] / max(sold[view][i], 1) for view in VIEWS}
                cost = {view: costs[view][i] for view in VIEWS}
                pick, best = (min(VIEWS, key=one.__getitem__) for one in (error, cost))
                each = ", ".join(f"{v} {error[v]:.1%} and {self.euros(cost[v])}" for v in VIEWS)
                lines.append(
                    f"   {seen(name)}, from level {level:g}: {each}; it picks {pick}, which costs "
                    f"{percent(cost[pick] / cost[best] - 1)} against the cheapest, {best}"
                )
        return lines

    def dead(self) -> list[str]:
        lines = ["10. NOT CLAIMED: dead rows at the end, and how many of them were still wanted"]
        size = len(self.rule.calendars)
        for arm in self.arms:
            if arm not in self.rule.fixed:
                both = (self.totals(arm, name) for name in ("dead", "dead_but_wanted"))
                each = (f"{a / size:g} and {b / size:g}" for a, b in zip(*both, strict=True))
                lines.append(f"   {arm}, from {self.levels}: {'; '.join(each)}")
        return lines

    def zeros(self) -> list[str]:
        lines = [
            "11. NOT CLAIMED: the five, if weeks marked as out of stock had been without demand"
        ]
        asked = self.rule.flagged_weeks_as_zero
        return lines + [line for one in asked for line in self.pair(one, ZEROS)]

    def could_be_seen(self) -> list[str]:
        rule = self.rule
        steps = (rule.error / len(rule.questions), rule.error)
        lines = [
            "12. HOW SMALL A DIFFERENCE CAN A YEAR LIKE THIS SHOW? Half the width of each",
            "    interval, by product and by store. Then how often a true difference would be",
            "    claimed in a year as noisy as this one, with calendars as far apart: if the",
            "    question had to pass the first step of Holm's method, and if only the last. A",
            "    true one that is just as large as the least that is claimed is measured below it",
            "    about half the time.",
        ]
        for number, answer in enumerate(self.answers, 1):
            for one in answer.gaps:
                half = [(high - low) / 2 for low, high in map(one.interval, KINDS)]
                lines.append(f"   {number}. from level {one.level:g}: {half[0]:.1%}, {half[1]:.1%}")
            for true in TRUE:
                said = []
                for word, size in (("dearer", true / 100), ("cheaper", -true / 100)):
                    often = (chance(answer.gaps, size, p, rule.least / 100) for p in steps)
                    said.append(f"{word} {' to '.join(f'{share:.0%}' for share in often)}")
                lines.append(f"   {number}. if it is {true}%: {', '.join(said)}")
        return lines

    def whole(self) -> str:
        """The order is fixed: how sure we are comes before how much it is."""
        parts = (
            *(self.head, self.verdicts, self.numbers, self.why, self.each_calendar, self.moved),
            *(self.other_tuners, self.seen_before, self.repaired, self.dashboard, self.dead),
            *(self.zeros, self.could_be_seen),
        )
        return "\n\n".join("\n".join(part()) for part in parts)


def seen(name: str) -> str:
    return f"{name} (partly SEEN BEFORE)" if name == "average" else name


def report(results: Results, rule: Rule) -> str:
    check(results, rule)
    return Printer(results, rule).whole()


def judged(folder: Path, rule: Rule, earlier: Sequence[Path] = (), nothing: bool = False) -> str:
    """The printout. If the year was played more than once, every result is shown."""
    results = read(folder, rule)
    said = [report(results, rule)]
    again = bool(results[rule.cells()[0]]["door"]["reason"])
    if again and not (earlier or nothing):
        raise CantJudge("this isn't the first run, and every result is shown: give the earlier one")
    if not again and (earlier or nothing):
        raise CantJudge("this run says that it is the first one")
    said += [f"AN EARLIER RUN\n\n{report(read(one, rule), rule)}" for one in earlier]
    return "\n\n\n".join([*said, "The earlier run left no result."] if nothing else said)


def main() -> int:
    parser = argparse.ArgumentParser(description="Judge the final test on its finished runs.")
    parser.add_argument("folder", type=Path, help="the runs as they were downloaded")
    before = parser.add_mutually_exclusive_group()
    before.add_argument("--earlier", type=Path, action="append", default=[], metavar="FOLDER")
    before.add_argument("--earlier-left-nothing", action="store_true", dest="nothing")
    parser.add_argument("--rule", type=Path, default=RULE)
    asked = parser.parse_args()
    try:
        print(judged(asked.folder, read_rule(asked.rule), asked.earlier, asked.nothing))
    except (CantJudge, RuleError) as error:
        print(f"CAN'T JUDGE: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
